"""Mynah voice server: lets other apps on this PC speak with your saved voices.

Listens only on 127.0.0.1 (this computer). Websites can't use it: every request
needs the X-Mynah-Client header, which browsers won't send to another site
without permission, and Mynah never gives that permission.

    GET  /api/status   -> {"app": "mynah", "version", "ready", "device", "voices", "styles"}
    POST /api/speak    {"text", "voice", "style"?, "speed"?}  -> audio/wav
    POST /api/quit     stops a background server (only when started with --server)

Used by the Local AI Coding Manager to read chat replies aloud.
"""

import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

PORT = 47830
MAX_TEXT = 4000
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


def wav_bytes(audio, sr):
    """16-bit mono WAV, written with the standard library."""
    import wave

    pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm)
    return buf.getvalue()


class VoiceServer:
    """Runs next to the Mynah window (or on its own with --server)."""

    def __init__(self, engine, version="?", background=False, idle_exit=0, on_request=None):
        self.engine = engine
        self.version = version
        self.background = background
        self.idle_exit = idle_exit          # seconds without requests before a background server quits (0 = never)
        self.on_request = on_request        # optional callback(text) for the window's status line
        self.ready = False
        self.device = None
        self.last_used = time.time()
        self.httpd = None
        self.error = None

    # ------------------------------------------------------------ lifecycle
    def start(self):
        """Start listening. Returns False if another Mynah already serves on the port."""
        try:
            self.httpd = ThreadingHTTPServer(("127.0.0.1", PORT), self._handler())
        except OSError as e:
            self.error = str(e)
            return False
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        if self.background and self.idle_exit:
            threading.Thread(target=self._idle_watch, daemon=True).start()
        return True

    def take_over(self):
        """If a background Mynah server (no window) holds the port, ask it to quit and take its place.

        Only one copy of the voice engine then sits in graphics memory.
        """
        if self.start():
            return True
        import urllib.request
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/status", headers={"X-Mynah-Client": "Mynah window"})
            with urllib.request.urlopen(req, timeout=2) as r:  # noqa: S310
                info = json.loads(r.read())
            if not info.get("background"):
                return False  # another Mynah window is serving; leave it alone
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/quit", data=b"{}", method="POST",
                                         headers={"X-Mynah-Client": "Mynah window", "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=2).read()  # noqa: S310
        except Exception:  # noqa: BLE001
            return False
        for _ in range(20):
            time.sleep(0.25)
            if self.start():
                return True
        return False

    def set_ready(self, device):
        self.device = device
        self.ready = True

    def stop(self):
        if self.httpd:
            threading.Thread(target=self.httpd.shutdown, daemon=True).start()

    def _idle_watch(self):
        while True:
            time.sleep(30)
            if time.time() - self.last_used > self.idle_exit:
                print(f"[server] idle for {self.idle_exit}s, quitting to free memory")
                import os
                os._exit(0)

    # ------------------------------------------------------------ work
    def status(self):
        from engine import STYLES, Engine
        return {"app": "mynah", "version": self.version, "ready": self.ready, "device": self.device,
                "voices": Engine.list_voices(), "styles": list(STYLES), "background": self.background}

    def speak(self, req):
        from engine import STYLES, Engine

        text = str(req.get("text") or "").strip()[:MAX_TEXT]
        voice = str(req.get("voice") or "")
        style = str(req.get("style") or "Normal")
        if style not in STYLES:
            style = "Normal"
        if not text:
            raise ValueError("No text to say.")
        voices = {v.lower(): v for v in Engine.list_voices()}
        if voice.lower() not in voices:
            raise LookupError(f"There's no saved voice called '{voice}'.")
        voice = voices[voice.lower()]
        if not self.ready:
            raise RuntimeError("Mynah's voice engine is still starting.")

        parts = []
        sr = self.engine.model.sr
        pause = np.zeros(int(sr * 0.2), dtype=np.float32)
        for chunk in Engine.split_text(text):
            parts += [self.engine._generate(voice, chunk, style), pause]  # noqa: SLF001
        audio = np.concatenate(parts[:-1])

        import audiofx
        try:
            speed = float(req.get("speed") or 1.0)
        except (TypeError, ValueError):
            speed = 1.0
        speed = min(max(speed, 0.5), 2.0)
        if abs(speed - 1) > 0.01:
            audio = audiofx.speed_pitch(audio, sr, speed, 0.0)
        audio = audiofx.normalize_peak(np.asarray(audio, dtype=np.float32), 0.9)
        return wav_bytes(audio, sr)

    # ------------------------------------------------------------ http
    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "Mynah"

            def log_message(self, fmt, *args):  # quiet: only errors go to the log
                pass

            def _send(self, code, body, ctype="application/json"):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _allowed(self):
                if self.headers.get("Host", "") not in ALLOWED_HOSTS or not self.headers.get("X-Mynah-Client"):
                    self._send(403, {"error": "forbidden"})
                    return False
                server.last_used = time.time()
                return True

            def do_OPTIONS(self):  # never allow other websites in
                self._send(403, {"error": "forbidden"})

            def do_GET(self):
                if not self._allowed():
                    return
                if self.path.split("?")[0] == "/api/status":
                    return self._send(200, server.status())
                self._send(404, {"error": "not found"})

            def do_POST(self):
                if not self._allowed():
                    return
                path = self.path.split("?")[0]
                try:
                    n = min(int(self.headers.get("Content-Length") or 0), 100_000)
                    req = json.loads(self.rfile.read(n) or b"{}")
                except (ValueError, json.JSONDecodeError):
                    return self._send(400, {"error": "bad request"})
                if path == "/api/quit" and server.background:
                    self._send(200, {"ok": True})
                    import os
                    threading.Timer(0.3, lambda: os._exit(0)).start()
                    return None
                if path != "/api/speak":
                    return self._send(404, {"error": "not found"})
                client = str(self.headers.get("X-Mynah-Client"))[:40]
                if server.on_request:
                    server.on_request(client)
                try:
                    return self._send(200, server.speak(req), "audio/wav")
                except LookupError as e:
                    return self._send(404, {"error": str(e)})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                except RuntimeError as e:
                    return self._send(503, {"error": str(e)})
                except Exception as e:  # noqa: BLE001
                    import traceback
                    traceback.print_exc()
                    return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        return Handler


def run_background(idle_exit=0):
    """--server: no window. Load the engine and serve until quit (or idle)."""
    import updater
    from engine import Engine

    eng = Engine()
    srv = VoiceServer(eng, updater.local_version(), background=True, idle_exit=idle_exit)
    if not srv.start():
        print(f"[server] port {PORT} is busy (Mynah is probably already running): {srv.error}")
        return
    print(f"[server] listening on 127.0.0.1:{PORT}, loading the voice engine…")
    device = eng.load()
    srv.set_ready(device)
    print(f"[server] ready on {device}")
    while True:
        time.sleep(3600)
