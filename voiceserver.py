"""Mynah voice server: lets other apps on this PC speak with your saved voices.

Listens only on 127.0.0.1 (this computer). Websites can't use it: every request
needs the X-Mynah-Client header, which browsers won't send to another site
without permission, and Mynah never gives that permission.

    GET  /api/status   -> {"app": "mynah", "version", "ready", "loaded", "device", "prefer",
                           "voices", "styles", "features", "background"}
    POST /api/speak    {"text", "voice", "style"?, "speed"?, "format"?: "wav"|"mp3"} -> audio
    POST /api/warm     {"voice", "style"?}   get a voice ready so the first words come quickly
    POST /api/listen   body: a WAV recording -> {"text"}   (speech to text, on this PC)
    POST /api/mp3      body: a WAV file -> audio/mpeg
    POST /api/convert?voice=NAME   body: a short WAV (up to 30 s) -> WAV of it re-voiced as NAME
                       (the voice changer: speech, grunts, laughs… keep their timing and feeling)
    POST /api/live/start {"voice", "quality": "fast"|"balanced"|"best"} -> {"session"}   live voice (speech to speech)
    GET  /api/live/status?session=ID   -> {"state": "loading"|"ready"|"error"|"ended", "stage", "block", …}
    POST /api/live/audio?session=ID    body: `block` samples, 16-bit 48 kHz mono -> the same, in the new voice
    POST /api/live/voice {"session", "voice"}   switch voice while live (quick if cued)
    POST /api/live/cue {"session", "voices": [...]}   get voices ready for quick switching (also "cue" on start)
    POST /api/live/tune {"session", "tuning": {"gate", "hold", "steps", "cfg"}}   change while talking
    POST /api/live/stop {"session"}    POST /api/live/install   opens the one-time installer
    POST /api/load     load the speech model now (the Mynah Live app starts without it)
    POST /api/samples  add the sample voices that come with Mynah -> {"added": [...]}
    POST /api/unload   free graphics memory now (loads again when next needed)
    POST /api/device   {"device": "cuda"|"cpu"|"auto"}  where the models run
    POST /api/engine   {"engine": "Chatterbox"|"Chatterbox Turbo"|"Qwen3-TTS"}  switch the voice engine
                       (Turbo makes sound tags like [laugh] [sigh] [gasp] real; other engines skip them)
    GET  /api/update/check   -> {"current", "latest", "available", "notes", "owner": "live"|"mynah"}
    POST /api/update/apply   GET /api/update/status -> {"state": "idle"|"working"|"restarting"|"mynah"|"reopen"|"error", "msg"}
    POST /api/quit     stops a background server (only when started with --server)
    POST /api/sfx/hotkeys {"on", "mods"}  hotkeys in any app (Windows); GET /api/sfx/hotkeys/wait?since=N
    GET  /board/       the Sound board page (board/ folder; the same Sound board as the AI Coding Manager)
    POST /api/sfx/save?name=&pack=&sub=   body: a WAV -> saved in outputs/Sound board/<pack>/<sub>/
    POST /api/sfx/open {"pack"}            opens that folder

Used by the Local AI Coding Manager (reads chats aloud, voice chat), Stick
Explainer, 3D Explainer and Shelf Reader.
"""

import io
import json
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

PORT = 47830
MAX_TEXT = 4000
MAX_AUDIO = 60 << 20  # 60 MB of uploaded audio
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
BOARD_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
FEATURES = ["board", "speak", "warm", "listen", "mp3", "unload", "device", "engine", "soundtags", "natural", "convert", "live"]
MAX_CONVERT_SECS = 30


def _safe_name(s, default):
    import re
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(s or "")).strip().strip(".")[:80]
    return s or default


def sfx_dir(pack="", sub=""):
    from engine import OUTPUT_DIR
    d = OUTPUT_DIR / "Sound board"
    if str(pack or "").strip():
        d = d / _safe_name(pack, "Sound pack")
    if str(sub or "").strip():
        d = d / _safe_name(sub, "Character")
    return d


class Hotkeys:
    """Hotkeys that work in any app (Windows), for the Sound board page: presses wait here
    until the page picks them up (GET /api/sfx/hotkeys/wait?since=N)."""

    KEYS = [f"pad{i}" for i in range(1, 11)] + ["mute", "hold", "auto", "random", "live"]
    VKS = [ord(c) for c in "1234567890"] + [ord(c) for c in "MHSRL"]

    def __init__(self):
        self.seq, self.events, self.cond = 0, [], threading.Condition()
        self.tid, self.thread, self.on, self.mods = None, None, False, "ctrl+alt"

    def fire(self, name):
        with self.cond:
            self.seq += 1
            self.events = (self.events + [{"seq": self.seq, "name": name}])[-50:]
            self.cond.notify_all()

    def set(self, on, mods):
        self.mods = "ctrl+shift" if mods == "ctrl+shift" else "ctrl+alt"
        self.stop()
        err = None
        if on:
            err = self._start()
        self.on = bool(on) and err is None
        if err:
            raise RuntimeError(err)
        return {"on": self.on, "mods": self.mods, "seq": self.seq}

    def _start(self):
        import sys
        if not sys.platform.startswith("win"):
            return "Hotkeys that work in other apps are Windows only."
        import ctypes
        from ctypes import wintypes
        ready, result = threading.Event(), {}
        mods = (0x2 | (0x4 if self.mods == "ctrl+shift" else 0x1)) | 0x4000  # Ctrl + Shift/Alt, no repeat

        def run():
            user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
            self.tid = kernel32.GetCurrentThreadId()
            ok = sum(1 for i, vk in enumerate(self.VKS) if user32.RegisterHotKey(None, i + 1, mods, vk))
            if not ok:
                result["err"] = "Another app is already using those hotkeys: try the other key combination."
                ready.set()
                return
            ready.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and 1 <= msg.wParam <= len(self.KEYS):  # WM_HOTKEY
                    self.fire(self.KEYS[msg.wParam - 1])
            for i in range(len(self.VKS)):
                user32.UnregisterHotKey(None, i + 1)
            self.tid = None

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        ready.wait(3)
        return result.get("err")

    def stop(self):
        if self.tid and self.thread:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)  # WM_QUIT
            self.thread.join(2)
        self.thread = self.tid = None

    def wait(self, since, timeout=25):
        with self.cond:
            self.cond.wait_for(lambda: self.seq > since or since > self.seq, timeout)
            return {"seq": self.seq, "events": [e for e in self.events if e["seq"] > since]}


HOTKEYS = Hotkeys()


def wav_bytes(audio, sr):
    """16-bit mono WAV, written with the standard library."""
    pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm)
    return buf.getvalue()


def read_wav(data):
    """WAV bytes -> (mono float32 samples, sample rate)."""
    with wave.open(io.BytesIO(data), "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 2:
        a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    elif width == 4:
        a = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648
    elif width == 1:
        a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128
    else:
        raise ValueError("That WAV format isn't supported.")
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, sr


# Written actions that Chatterbox Turbo can actually perform: *laughs*, (sighs), *clears throat* …
_ACTION_SOUNDS = [
    (r"laugh(?:s|ing|ed)?(?: softly| quietly| loudly| nervously)?", "laugh"),
    (r"chuckl(?:e|es|ing|ed)", "chuckle"), (r"giggl(?:e|es|ing|ed)", "chuckle"),
    (r"sigh(?:s|ing|ed)?", "sigh"), (r"gasp(?:s|ing|ed)?", "gasp"), (r"cough(?:s|ing|ed)?", "cough"),
    (r"groan(?:s|ing|ed)?", "groan"), (r"sniff(?:s|les|ling|ed)?", "sniff"), (r"shush(?:es|ing|ed)?|shh+", "shush"),
    (r"clears? (?:his |her |their |my )?throat|clearing (?:his |her |their |my )?throat", "clear throat"),
]


def actions_to_tags(text):
    """Turn sound actions into Turbo's sound tags: "*laughs*" / "(laughs)" -> "[laugh]"."""
    import re

    for pat, tag in _ACTION_SOUNDS:
        text = re.sub(r"(?:\*|\(|\[)\s*(?:" + pat + r")\s*[.!]?\s*(?:\*|\)|\])", f"[{tag}]", text, flags=re.IGNORECASE)
    return text


def mp3_bytes(audio, sr, bitrate=128):
    import lameenc

    enc = lameenc.Encoder()
    enc.set_bit_rate(bitrate)
    enc.set_in_sample_rate(int(sr))
    enc.set_channels(1)
    enc.set_quality(2)
    pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
    return bytes(enc.encode(pcm) + enc.flush())



def tidy_clip(y, sr):
    """Cut the uneven silence the voice model leaves at the start and end, with
    tiny fades so nothing clicks. Then the pauses between lines are ours."""
    if y.size < sr // 10:
        return y
    frame = max(1, int(sr * 0.01))
    n = y.size // frame
    if n < 3:
        return y
    rms = np.sqrt(np.mean(y[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    loud = rms > max(float(np.max(rms)) * 10 ** (-40 / 20), 1e-4)
    idx = np.flatnonzero(loud)
    if idx.size == 0:
        return y
    a = max(0, (idx[0] - 2) * frame)              # keep ~20 ms before the first sound
    b = min(y.size, (idx[-1] + 6) * frame)        # and ~60 ms after the last (breath / decay)
    y = y[a:b].copy()
    f = min(int(sr * 0.008), y.size // 4)
    if f > 1:
        ramp = np.linspace(0, 1, f, dtype=np.float32)
        y[:f] *= ramp
        y[-f:] *= ramp[::-1]
    return y


def pause_after(chunk):
    """How long to pause after a piece, by how it ends (like a person reading)."""
    c = chunk.rstrip(" \"')]")
    if c.endswith(("…", "...")):
        return 0.45
    if c.endswith("?"):
        return 0.34
    if c.endswith(("!", ".")):
        return 0.28
    if c.endswith((":", ";")):
        return 0.22
    if c.endswith(","):
        return 0.14
    return 0.1


class VoiceServer:
    """Runs next to the Mynah window (or on its own with --server)."""

    def __init__(self, engine, version="?", background=False, idle_exit=0, on_request=None):
        self.engine = engine
        self.version = version
        self.background = background
        self.idle_exit = idle_exit          # seconds without requests before a background server quits (0 = never)
        self.on_request = on_request        # optional callback(client, what) for the window's status line
        self.ready = False
        self.device = None
        self.last_used = time.time()
        self.httpd = None
        self.error = None
        self._listener = None
        self.warming = None
        self.switching = None
        self.load_error = ""
        self._live = None
        self.lazy = False                   # Mynah Live: load the speech model only when something needs it
        self.live_app = False               # this server belongs to the Mynah Live app (not Mynah's window)
        self.on_updated = None              # callback(version) once an update is installed
        self.update = {"state": "idle", "msg": ""}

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

    def load_in_background(self):
        """Load the engine without blocking: apps can see progress ("Downloading…") and errors meanwhile.
        If the chosen engine can't load, fall back to plain Chatterbox so voices still work."""
        def run():
            from engine import DEFAULT_ENGINE
            try:
                device = self.engine.load()
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                first = self.engine.last_error or f"{type(e).__name__}: {e}"
                if (self.engine.wanted or "") == DEFAULT_ENGINE:
                    self.load_error = first
                    return
                try:
                    print(f"[server] {first} -> falling back to {DEFAULT_ENGINE}")
                    device = self.engine.load(DEFAULT_ENGINE)
                    self.load_error = first + f" (using {DEFAULT_ENGINE} for now)"
                except Exception as e2:  # noqa: BLE001
                    traceback.print_exc()
                    self.load_error = first + f"; {DEFAULT_ENGINE} failed too: {e2}"
                    return
            self.set_ready(device)
            print(f"[server] ready on {device}")

        threading.Thread(target=run, daemon=True).start()

    def update_check(self):
        import updater
        return {**updater.check(), "owner": "live" if self.live_app else "mynah"}

    def update_apply(self):
        """Install the newest version in the background; update_status() tells how it goes."""
        if self.update["state"] in ("working", "restarting"):
            return
        self.update = {"state": "working", "msg": "Starting the update…"}

        def work():
            import updater
            try:
                new = updater.apply_update(progress=lambda m: self.update.update(msg=m))
            except Exception as e:  # noqa: BLE001
                self.update = {"state": "error", "msg": f"The update didn't work. Try again later, or run update.bat. ({e})"}
                return
            venv = updater.APP_DIR / ".venv" / "installed-requirements.txt"
            try:
                needs_setup = (updater.APP_DIR / "requirements.txt").read_bytes() != venv.read_bytes()
            except OSError:
                needs_setup = False
            if needs_setup and self.live_app:
                self.update = {"state": "reopen", "version": new,
                               "msg": f"Updated to {new}. It needs to install a few things: close this window and open Mynah Live again."}
            elif not self.live_app:
                self.update = {"state": "mynah", "version": new,
                               "msg": f"Updated to {new}. Mynah's main window is open: say yes there to restart, then this page reloads."}
            else:
                self.update = {"state": "restarting", "version": new, "msg": f"Updated to {new}. Restarting…"}
            if self.on_updated and not (needs_setup and self.live_app):     # Mynah's own restart installs them
                threading.Timer(0.8, self.on_updated, args=(new,)).start()   # time for the page to read the news
        threading.Thread(target=work, daemon=True).start()

    def need_engine(self):
        if self.ready:
            return
        if self.lazy:
            self.lazy = False
            self.load_in_background()
        raise RuntimeError("Mynah's voice engine is still starting.")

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

    @property
    def listener(self):
        if self._listener is None:
            import stt

            self._listener = stt.Listener()
        return self._listener

    @property
    def live(self):
        if self._live is None:
            import livevoice

            self._live = livevoice.LiveVoice()
        return self._live

    # ------------------------------------------------------------ work
    def status(self):
        from engine import ENGINES, SOUND_TAGS, STYLES, Engine, qwen_installed, saved_engine

        import livevoice

        loaded = self.engine.ready
        current = self.engine.engine_name if loaded else (self.engine.wanted or saved_engine())
        engines = [{"name": n, "about": about, "installed": n != "Qwen3-TTS" or qwen_installed(),
                    "soundTags": n == "Chatterbox Turbo"} for n, about in ENGINES.items()]
        return {"app": "mynah", "version": self.version, "ready": self.ready, "loaded": loaded,
                "engine": current, "engines": engines, "soundTags": SOUND_TAGS,
                "tagsWork": current == "Chatterbox Turbo", "switching": self.switching,
                "stage": self.engine.stage, "error": self.engine.last_error or self.load_error,
                "device": self.engine.device if loaded else None, "prefer": self.engine.prefer or "auto",
                "listenLoaded": self._listener is not None and self._listener.pipe is not None,
                "warming": self.warming, "voices": Engine.list_voices(), "styles": list(STYLES),
                "features": FEATURES, "lazy": self.lazy, "liveInstalled": livevoice.installed(),
                "samplesMissing": len(Engine.sample_voices(missing_only=True)), "background": self.background}

    def _voice(self, name):
        from engine import Engine

        voices = {v.lower(): v for v in Engine.list_voices()}
        if str(name or "").lower() not in voices:
            raise LookupError(f"There's no saved voice called '{name}'.")
        return voices[str(name).lower()]

    def speak(self, req):
        from engine import STYLES, Engine

        text = str(req.get("text") or "").strip()[:MAX_TEXT]
        style = str(req.get("style") or "Normal")
        if style not in STYLES:
            style = "Normal"
        if not text:
            raise ValueError("No text to say.")
        voice = self._voice(req.get("voice"))
        self.need_engine()
        if (self.engine.engine_name or self.engine.wanted) == "Chatterbox Turbo":
            text = actions_to_tags(text)

        if req.get("natural", True):
            import speechtext
            text = speechtext.prepare(text) or text
        sr = self.engine.sr
        parts = []
        chunks = Engine.split_text(text)
        for i, chunk in enumerate(chunks):
            y = tidy_clip(np.asarray(self.engine._generate(voice, chunk, style), dtype=np.float32), sr)  # noqa: SLF001
            parts.append(y)
            if i < len(chunks) - 1:
                parts.append(np.zeros(int(sr * pause_after(chunk)), dtype=np.float32))
        audio = np.concatenate([np.zeros(int(sr * 0.03), dtype=np.float32)] + parts + [np.zeros(int(sr * 0.08), dtype=np.float32)])

        import audiofx
        try:
            speed = float(req.get("speed") or 1.0)
        except (TypeError, ValueError):
            speed = 1.0
        speed = min(max(speed, 0.5), 2.0)
        if abs(speed - 1) > 0.01:
            audio = audiofx.speed_pitch(audio, sr, speed, 0.0)
        # the same loudness for every clip, so one line isn't quieter than the next
        audio = audiofx.loudness(np.asarray(audio, dtype=np.float32), sr, -18.0, -1.5)
        if str(req.get("format") or "").lower() == "mp3":
            return mp3_bytes(audio, sr), "audio/mpeg"
        return wav_bytes(audio, sr), "audio/wav"

    def convert(self, data, voice_name):
        """Re-voice a short recording (a line, a grunt, a laugh…) as one of the saved voices."""
        import soundfile as sf

        from engine import REF_SR, TEMP_DIR

        voice = self._voice(voice_name)
        self.need_engine()
        audio, sr = read_wav(data)
        y = np.asarray(audio, dtype=np.float32)
        if sr != REF_SR:
            import librosa
            y = librosa.resample(y, orig_sr=sr, target_sr=REF_SR)
        if len(y) < REF_SR * 0.08:
            raise ValueError("That sound is too short to change.")
        if len(y) > REF_SR * MAX_CONVERT_SECS:
            raise ValueError(f"Sounds up to {MAX_CONVERT_SECS} seconds can be changed here.")
        peak = float(np.max(np.abs(y))) or 1.0
        pad = np.zeros(int(REF_SR * 0.15), dtype=np.float32)
        y = np.concatenate([pad, y / peak * 0.9, pad])   # the model likes a little room around a sound
        eng = self.engine

        def say(msg):
            eng.stage = msg

        src = TEMP_DIR / f"server_convert_{threading.get_ident()}.wav"
        try:
            sf.write(src, y, REF_SR)
            with eng.lock:
                vc = eng._voice_changer(say)  # noqa: SLF001
                eng._vc_target(vc, voice)  # noqa: SLF001
                res = vc.generate(str(src))
        finally:
            eng.stage = ""
            src.unlink(missing_ok=True)
        res = np.asarray(res.squeeze(0).detach().cpu().numpy() if hasattr(res, "detach") else res,
                         dtype=np.float32).reshape(-1)
        out_sr = int(getattr(vc, "sr", 24000))
        import audiofx
        res = audiofx.normalize_peak(res, 0.9)
        return wav_bytes(res, out_sr)

    def live_start(self, req):
        """Live voice: start turning the microphone into a saved voice. Doesn't need the text engine."""
        import livevoice

        voice = self._voice(req.get("voice"))
        device = "cpu" if self.engine.prefer == "cpu" else "auto"
        return self.live.start(voice, str(req.get("quality") or ""),
                               lambda: self.engine.voice_audio(voice, livevoice.REF_SR), device, req.get("tuning") or {},
                               self._cue_list(req.get("cue")), self._ref_of)

    def _ref_of(self, voice):
        import livevoice
        return self.engine.voice_audio(voice, livevoice.REF_SR)

    def _cue_list(self, names):
        out = []
        for n in (names or [])[:12]:
            try:
                out.append(self._voice(n))
            except LookupError:
                pass    # deleted since: skip it
        return out

    @staticmethod
    def live_install():
        import subprocess
        import sys

        from engine import APP_DIR
        if not sys.platform.startswith("win"):
            raise ValueError("The installer (install-seedvc.bat) is for Windows.")
        subprocess.Popen(["cmd", "/c", "start", "", str(APP_DIR / "install-seedvc.bat")], cwd=str(APP_DIR))

    def warm(self, req):
        from engine import STYLES

        voice = self._voice(req.get("voice"))
        style = str(req.get("style") or "Normal")
        if style not in STYLES:
            style = "Normal"
        if self.warming or not self.ready:
            return

        def run():
            self.warming = voice
            try:
                self.engine.warm(voice, style)
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
            finally:
                self.warming = None

        threading.Thread(target=run, daemon=True).start()

    def set_engine(self, name):
        """Switch the voice engine (Chatterbox, Chatterbox Turbo, Qwen3-TTS) for every app, and remember it."""
        from engine import ENGINES, qwen_installed

        if name not in ENGINES:
            raise ValueError(f"Unknown voice engine '{name}'.")
        if name == "Qwen3-TTS" and not qwen_installed():
            raise ValueError("Qwen3-TTS isn't installed yet. Double-click install-qwen.bat in Mynah's folder first.")
        try:  # the window remembers it too
            import engine as eng_mod
            data = json.loads(eng_mod.SETTINGS_FILE.read_text(encoding="utf-8")) if eng_mod.SETTINGS_FILE.exists() else {}
            data["engine"] = name
            eng_mod.SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except (OSError, ValueError):
            pass
        if self.engine.engine_name == name:
            return
        self.engine.wanted = name
        if not self.engine.ready:
            return

        def run():  # load the new one now, so the next line doesn't wait
            self.switching = name
            self.load_error = ""
            try:
                self.engine.load(name)
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                self.load_error = self.engine.last_error or f"{type(e).__name__}: {e}"
                from engine import DEFAULT_ENGINE
                if name != DEFAULT_ENGINE:
                    try:
                        self.engine.load(DEFAULT_ENGINE)
                        self.load_error += f" (using {DEFAULT_ENGINE} for now)"
                    except Exception:  # noqa: BLE001
                        traceback.print_exc()
            finally:
                self.switching = None

        threading.Thread(target=run, daemon=True).start()

    def listen(self, data, language=None):
        audio, sr = read_wav(data)
        return self.listener.transcribe(audio, sr, prefer=self.engine.prefer, language=language)

    def unload(self):
        self.engine.unload()
        if self._live is not None:
            self._live.close()
        if self._listener is not None:
            self._listener.unload()

    def set_device(self, device):
        self.engine.set_preference(device)
        if self._listener is not None and device == "cpu" and self._listener.device != "cpu":
            self._listener.unload()

    # ------------------------------------------------------------ http
    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "Mynah"
            disable_nagle_algorithm = True   # small live-voice replies go out at once

            def log_message(self, fmt, *args):  # quiet: only errors go to the log
                pass

            def _query(self, name):
                from urllib.parse import parse_qs, urlparse
                return (parse_qs(urlparse(self.path).query).get(name) or [""])[0]

            def _send(self, code, body, ctype="application/json", headers=None):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (headers or {}).items():
                    self.send_header(k, str(v))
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
                path = self.path.split("?")[0].split("#")[0]
                if path in ("/board", "/board/") or path.startswith("/board/"):
                    # the Sound board page: static files, this PC only (no client header from a browser tab)
                    if self.headers.get("Host", "") not in ALLOWED_HOSTS:
                        return self._send(403, {"error": "forbidden"})
                    from engine import APP_DIR
                    name = path[len("/board/"):] or "index.html"
                    f = (APP_DIR / "board" / name).resolve()
                    root = (APP_DIR / "board").resolve()
                    if root not in f.parents or not f.is_file() or f.suffix not in BOARD_TYPES:
                        return self._send(404, {"error": "not found"})
                    return self._send(200, f.read_bytes(), BOARD_TYPES[f.suffix])
                if not self._allowed():
                    return
                if self.path.split("?")[0] == "/api/status":
                    return self._send(200, server.status())
                if self.path.split("?")[0] == "/api/update/status":
                    return self._send(200, server.update)
                if self.path.split("?")[0] == "/api/update/check":
                    try:
                        return self._send(200, server.update_check())
                    except Exception as e:  # noqa: BLE001
                        return self._send(502, {"error": f"Couldn't check for updates (are you online?) {e}"})
                if self.path.split("?")[0] == "/api/live/status":
                    return self._send(200, server.live.status(self._query("session")))
                if self.path.split("?")[0] == "/api/sfx/hotkeys/wait":
                    since = 0
                    if "since=" in self.path:
                        try:
                            since = int(self.path.split("since=", 1)[1].split("&")[0])
                        except ValueError:
                            since = 0
                    return self._send(200, HOTKEYS.wait(since))
                self._send(404, {"error": "not found"})

            def _body(self, limit):
                n = int(self.headers.get("Content-Length") or 0)
                if n > limit:
                    raise OverflowError("That's too much audio for one go.")
                return self.rfile.read(n) if n else b""

            def do_POST(self):
                if not self._allowed():
                    return
                path = self.path.split("?")[0]
                client = str(self.headers.get("X-Mynah-Client"))[:40]
                try:
                    if path == "/api/live/audio":
                        out, m = server.live.audio(self._query("session"), self._body(1 << 20))
                        return self._send(200, out, "application/octet-stream",
                                          {"X-Live-Ms": m["ms"], "X-Live-Db": m.get("db", -100), "X-Live-Thr": m.get("thr", -50),
                                           "X-Live-Talk": int(bool(m.get("talk")))})
                    if path == "/api/sfx/save":
                        from urllib.parse import parse_qs, urlparse
                        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                        data = self._body(MAX_AUDIO)
                        read_wav(data)  # must be a WAV
                        d = sfx_dir(q.get("pack"), q.get("sub"))
                        d.mkdir(parents=True, exist_ok=True)
                        from engine import unique_path
                        dest = unique_path(d / (_safe_name(q.get("name"), "sound").removesuffix(".wav") + ".wav"))
                        dest.write_bytes(data)
                        return self._send(200, {"path": str(dest), "name": dest.name, "dir": str(d)})
                    if path == "/api/convert":
                        data = self._body(MAX_AUDIO)
                        if server.on_request:
                            server.on_request(client, "changing a voice")
                        voice = ""
                        if "voice=" in self.path:
                            from urllib.parse import unquote
                            voice = unquote(self.path.split("voice=", 1)[1].split("&")[0])[:120]
                        return self._send(200, server.convert(data, voice), "audio/wav")
                    if path in ("/api/listen", "/api/mp3"):
                        data = self._body(MAX_AUDIO)
                        if path == "/api/listen":
                            if server.on_request:
                                server.on_request(client, "listening")
                            lang = None
                            if "lang=" in self.path:
                                lang = self.path.split("lang=", 1)[1].split("&")[0][:12] or None
                            return self._send(200, {"text": server.listen(data, lang)})
                        audio, sr = read_wav(data)
                        return self._send(200, mp3_bytes(audio, sr), "audio/mpeg")
                    try:
                        req = json.loads(self._body(200_000) or b"{}")
                    except (ValueError, json.JSONDecodeError):
                        return self._send(400, {"error": "bad request"})
                    if path == "/api/quit" and server.background:
                        self._send(200, {"ok": True})
                        import os
                        threading.Timer(0.3, lambda: os._exit(0)).start()
                        return None
                    if path == "/api/samples":
                        from engine import Engine
                        added = Engine.add_samples()
                        if server.on_request:
                            server.on_request(client, "adding sample voices")
                        return self._send(200, {"added": added})
                    if path == "/api/live/start":
                        import livevoice
                        if server.on_request:
                            server.on_request(client, "live voice")
                        try:
                            return self._send(200, {"session": server.live_start(req)})
                        except livevoice.NotInstalled as e:
                            return self._send(409, {"error": str(e), "needInstall": True})
                    if path == "/api/update/apply":
                        server.update_apply()
                        return self._send(200, {"ok": True})
                    if path == "/api/live/voice":
                        server.live.switch(str(req.get("session") or ""), server._voice(req.get("voice")), server._ref_of)
                        return self._send(200, {"ok": True})
                    if path == "/api/live/cue":
                        server.live.cue(str(req.get("session") or ""), server._cue_list(req.get("voices")), server._ref_of)
                        return self._send(200, {"ok": True})
                    if path == "/api/live/tune":
                        server.live.tune(str(req.get("session") or ""), req.get("tuning") or {})
                        return self._send(200, {"ok": True})
                    if path == "/api/live/stop":
                        server.live.stop(str(req.get("session") or ""))
                        return self._send(200, {"ok": True})
                    if path == "/api/live/install":
                        server.live_install()
                        return self._send(200, {"ok": True})
                    if path == "/api/speak":
                        if server.on_request:
                            server.on_request(client, "speaking")
                        body, ctype = server.speak(req)
                        return self._send(200, body, ctype)
                    if path == "/api/sfx/hotkeys":
                        return self._send(200, HOTKEYS.set(bool(req.get("on")), str(req.get("mods") or "")))
                    if path == "/api/sfx/open":
                        d = sfx_dir(req.get("pack"))
                        d.mkdir(parents=True, exist_ok=True)
                        import os
                        import subprocess
                        import sys
                        if sys.platform.startswith("win"):
                            os.startfile(d)  # noqa: S606
                        else:
                            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(d)])
                        return self._send(200, {"dir": str(d)})
                    if path == "/api/load":
                        if server.lazy:
                            server.lazy = False
                            server.load_in_background()
                        return self._send(200, {"ok": True})
                    if path == "/api/warm":
                        server.warm(req)
                        return self._send(200, {"ok": True})
                    if path == "/api/unload":
                        server.unload()
                        return self._send(200, {"ok": True})
                    if path == "/api/engine":
                        server.set_engine(str(req.get("engine") or ""))
                        return self._send(200, server.status())
                    if path == "/api/device":
                        server.set_device(str(req.get("device") or "auto"))
                        return self._send(200, server.status())
                    return self._send(404, {"error": "not found"})
                except LookupError as e:
                    return self._send(404, {"error": str(e)})
                except (ValueError, OverflowError, wave.Error, EOFError) as e:
                    return self._send(400, {"error": str(e) or "That audio couldn't be read."})
                except RuntimeError as e:
                    if "out of memory" in str(e).lower():
                        return self._send(507, {"error": "Not enough graphics memory. Close a big AI model, "
                                                         "or let Mynah use the processor."})
                    return self._send(503, {"error": str(e)})
                except Exception as e:  # noqa: BLE001
                    import traceback
                    traceback.print_exc()
                    return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        return Handler


def run_background(idle_exit=0, prefer=None):
    """--server: no window. Load the engine and serve until quit (or idle)."""
    import updater
    from engine import Engine

    eng = Engine()
    eng.prefer = prefer if prefer in ("cpu", "cuda") else None
    srv = VoiceServer(eng, updater.local_version(), background=True, idle_exit=idle_exit)
    if not srv.start():
        print(f"[server] port {PORT} is busy (Mynah is probably already running): {srv.error}")
        return
    print(f"[server] listening on 127.0.0.1:{PORT}, loading the voice engine…")
    srv.load_in_background()
    while True:
        time.sleep(3600)


def open_window(page, size):
    """A page of this server in a window of its own (Edge or Chrome). Returns its process, or None if it
    opened in the normal browser."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    from engine import TEMP_DIR
    url = f"http://127.0.0.1:{PORT}/board/{page}"
    if sys.platform.startswith("win"):
        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                exe = Path(base) / rel
                if base and exe.exists():
                    return subprocess.Popen([str(exe), f"--app={url}", f"--user-data-dir={TEMP_DIR / 'board-window'}",
                                             "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
                                             "--autoplay-policy=no-user-gesture-required", f"--window-size={size}"])
    import webbrowser
    webbrowser.open(url)
    return None


def window_closed(alive, quiet, opened_for):
    """Is the Mynah Live window gone? alive: its browser process still runs (None: unknown);
    quiet: seconds since the page last asked for something (it asks every 4 s)."""
    if alive:
        return False    # also when the PC slept, or a minimized page was slowed down
    if alive is None or opened_for < 10:    # handed to a browser that was already open: only silence tells
        return quiet > 100
    return quiet > 6


def run_live(attach=False):
    """--live: the Mynah Live app. Only the live voice page; the speech model isn't loaded.
    Uses the Mynah that's already open if there is one, and quits when its window closes.

    attach (--attach): the new version after an update. Serves the window the old one opened, and quits when
    the old one (still watching the window) closes its end of stdin, or when the page stops asking."""
    import os
    import subprocess
    import sys
    import urllib.request

    import updater
    from engine import Engine

    if not Engine.list_voices():
        Engine.add_samples()
    srv = VoiceServer(Engine(), updater.local_version(), background=True)
    srv.lazy = True
    srv.live_app = True
    child = []

    def free_gpu():
        if srv._live is not None and srv._live.proc is not None:  # noqa: SLF001
            srv._live.proc.kill()  # noqa: SLF001

    def restart(_version):
        """After an update: hand the window to the new code."""
        free_gpu()
        srv.httpd.shutdown()
        srv.httpd.server_close()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
        watched = proc is not None
        child.append(subprocess.Popen([sys.executable, str(updater.APP_DIR / "launch.py"), "--live", "--attach", *(["--watched"] if watched else [])],
                                      cwd=str(updater.APP_DIR), creationflags=flags,
                                      stdin=subprocess.PIPE if watched else subprocess.DEVNULL))
        if not watched:     # nothing for this one to watch: the new one watches the page itself
            os._exit(0)
    srv.on_updated = restart

    if attach:
        for _ in range(40):     # the old one is letting go of the port
            if srv.start():
                break
            time.sleep(0.25)
        else:
            raise RuntimeError(f"Couldn't take over port {PORT} after the update.")
        srv.last_used = time.time()
        if "--watched" in sys.argv:     # the old one watches the window and closes our stdin when it goes
            def parent_gone():
                try:
                    while os.read(0, 1024):
                        pass
                except OSError:
                    return      # no usable stdin: the page's silence decides instead
                free_gpu()
                os._exit(0)
            threading.Thread(target=parent_gone, daemon=True).start()
        proc = None
        while True:
            time.sleep(2)
            if time.time() - srv.last_used > 100:   # the page stopped asking (it asks every 4 s)
                free_gpu()
                os._exit(0)
    if not srv.start():
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/status", headers={"X-Mynah-Client": "Mynah Live"})
            with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
                ok = json.loads(r.read()).get("app") == "mynah"
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            raise RuntimeError(f"Another program is using port {PORT}, which Mynah needs.")
        open_window("live.html", "900,980")
        return
    proc = open_window("live.html", "900,980")
    t0 = time.time()
    srv.last_used = t0
    while True:
        time.sleep(2)
        now = time.time()
        if child:   # updated: the new version serves the page, this one only watches the window
            if child[-1].poll() is not None or proc.poll() is not None:
                if child[-1].poll() is None:
                    child[-1].stdin.close()     # tells the new one the window is gone
                    time.sleep(1)
                os._exit(0)
            continue
        if window_closed(None if proc is None else proc.poll() is None, now - srv.last_used, now - t0):
            free_gpu()
            os._exit(0)
