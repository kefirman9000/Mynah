"""Live voice for the voice server: starts seedvc_live_worker.py and passes microphone blocks through it.

One live session at a time; starting a new one ends the one before. The model stays loaded after
stopping, so going live again is quick, until graphics memory is freed.
"""

import json
import secrets
import subprocess
import sys
import threading

import numpy as np

from engine import APP_DIR, seedvc_installed, seedvc_python

REF_SR = 22050
LOG = "seedvc-live-log.txt"
# block: frames of 20 ms. The worker makes it longer when the PC needs more time than that.
QUALITY = {"fast": {"block": 8, "steps": 4, "prompt": 3.0},
           "balanced": {"block": 12, "steps": 6, "prompt": 5.0},
           "best": {"block": 20, "steps": 10, "prompt": 8.0}}


def clean(t):
    """Settings from the page, checked and in the units the worker wants."""
    out, num = {}, lambda k, lo, hi: min(hi, max(lo, float(t[k])))
    try:
        if t.get("block") is not None:
            out["block"] = int(round(num("block", 100, 800) / 20))     # ms -> frames
        if t.get("steps") is not None:
            out["steps"] = int(num("steps", 2, 20))
        if t.get("cfg") is not None:
            out["cfg"] = num("cfg", 0, 1)
        if t.get("prompt") is not None:
            out["prompt"] = num("prompt", 2, 10)
        if t.get("hold") is not None:
            out["hold"] = num("hold", 0, 1500)
        if "gate" in t:
            out["gate"] = None if t["gate"] in (None, "auto", "") else num("gate", -80, -10)
    except (TypeError, ValueError):
        raise ValueError("A live voice setting isn't a number.") from None
    return out


def installed():
    return seedvc_installed() and (APP_DIR / "seedvc_live_worker.py").exists()


class NotInstalled(RuntimeError):
    pass


class Ended(LookupError):
    pass


class LiveVoice:
    def __init__(self):
        self.proc = None
        self.keys = {}      # voice name -> its key, this session
        self.opts = {}
        self.io = threading.Lock()      # one request to the worker at a time
        self.lock = threading.Lock()    # guards the session fields below
        self.session, self.state, self.stage, self.error, self.info = None, "off", "", "", {}

    # ------------------------------------------------------------ session
    @staticmethod
    def _key(voice, ref):
        # the recording is part of the key, so a voice saved again under the same name is noticed
        return f"{voice}|{len(ref)}|{float(np.sum(np.abs(ref))):.3f}"

    def start(self, voice, quality, get_ref, device="auto", tuning=None, cue=None, ref_of=None):
        """Returns a session id at once; status() tells when it's ready. tuning: any of block (ms), steps,
        cfg, prompt (s), gate (dB or None), hold (ms); the rest come from the quality."""
        if not installed():
            raise NotInstalled("Live voice needs a one-time install (about 3 GB).")
        opts = dict(QUALITY.get(quality) or QUALITY["balanced"], cfg=0.7)
        opts.update(clean(tuning or {}))
        sid = secrets.token_hex(8)
        with self.lock:
            self.session, self.state, self.stage, self.error, self.info = sid, "loading", "Starting…", "", {}
            self.keys, self.opts = {}, opts
        threading.Thread(target=self._open, args=(sid, voice, opts, get_ref, device, cue or [], ref_of), daemon=True).start()
        return sid

    def _set(self, sid, **kw):
        with self.lock:
            if self.session == sid:
                self.__dict__.update(kw)

    def _open(self, sid, voice, opts, get_ref, device, cue, ref_of):
        try:
            ref = np.asarray(get_ref(), dtype="<f4")
            key = self._key(voice, ref)
            self.keys[voice] = key
            with self.io:
                if self.session != sid:
                    return
                if self.proc is None or self.proc.poll() is not None:
                    self._spawn(device)
                msg, _ = self._ask({"cmd": "open", "key": key, **opts}, ref.tobytes(), lambda m: self._set(sid, stage=m))
            self._set(sid, state="ready", stage="", info={k: msg[k] for k in ("block", "ms", "delay", "device")})
            if cue and ref_of:
                self.cue(sid, cue, ref_of)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self._set(sid, state="error", stage="", error=str(e) or type(e).__name__)

    def status(self, sid):
        with self.lock:
            if not sid or sid != self.session:
                return {"state": "ended"}
            return {"state": self.state, "stage": self.stage, "error": self.error, **self.info}

    def audio(self, sid, data):
        """One block of 16-bit sound at 48 kHz -> (the same in the new voice, ms the model took)."""
        with self.lock:
            if not sid or sid != self.session:
                raise Ended("This live session ended (another one started).")
            if self.state != "ready":
                raise RuntimeError(self.error or "Live voice isn't ready yet.")
            if len(data) != self.info["block"] * 2:
                raise ValueError("Wrong block size.")
        x = np.frombuffer(data, dtype="<i2").astype("<f4") / 32768.0
        try:
            with self.io:
                if self.session != sid:     # stopped while waiting its turn
                    raise Ended("This live session ended.")
                msg, out = self._ask({"cmd": "audio"}, x.tobytes())
        except Ended:
            raise
        except Exception as e:  # noqa: BLE001
            self._set(sid, state="error", error=str(e))
            raise
        y = np.clip(np.frombuffer(out, dtype="<f4"), -1, 1)
        return (y * 32767).astype("<i2").tobytes(), msg

    def _voice(self, sid, voice, ref_of, use):
        """Prepare a voice in the worker (if it isn't) and maybe switch to it."""
        key = self.keys.get(voice)
        req = {"cmd": "voice", "prompt": self.opts.get("prompt", 5.0), "use": use}
        with self.io:
            if self.session != sid:
                raise Ended("This live session ended.")
            if key:     # prepared before: no recording needed, so this is quick
                msg, _ = self._ask({**req, "key": key})
                if not msg.get("need"):
                    return
        ref = np.asarray(ref_of(voice), dtype="<f4")    # reading it from disk happens outside the lock
        key = self.keys[voice] = self._key(voice, ref)
        with self.io:
            if self.session != sid:
                raise Ended("This live session ended.")
            self._ask({**req, "key": key}, ref.tobytes())

    def switch(self, sid, voice, ref_of):
        """Use another voice from the next block on (quick if it was cued)."""
        with self.lock:
            if not sid or sid != self.session:
                raise Ended("This live session ended.")
            if self.state != "ready":
                raise RuntimeError("Live voice isn't ready yet.")
        self._voice(sid, voice, ref_of, True)

    def cue(self, sid, voices, ref_of):
        """Get voices ready in the background, so switching to them is quick."""
        def work():
            for v in voices:
                if self.session != sid:
                    return
                try:
                    self._voice(sid, v, ref_of, False)
                except Ended:
                    return
                except Exception as e:  # noqa: BLE001
                    print(f"[live] couldn't get {v} ready: {e}")
        threading.Thread(target=work, daemon=True).start()

    def tune(self, sid, tuning):
        """Change the threshold, release, detail or likeness while talking."""
        t = {k: v for k, v in clean(tuning).items() if k in ("gate", "hold", "steps", "cfg")}
        with self.lock:
            if not sid or sid != self.session:
                raise Ended("This live session ended.")
            ready = self.state == "ready"
        if t and ready:
            with self.io:
                if self.session == sid:
                    self._ask({"cmd": "set", **t})

    def stop(self, sid):
        with self.lock:
            if sid and sid == self.session:
                self.session, self.state, self.stage, self.error, self.info = None, "off", "", "", {}

    @property
    def active(self):
        return self.session is not None and self.state in ("loading", "ready")

    # ------------------------------------------------------------ worker
    def _spawn(self, device):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
        with open(APP_DIR / LOG, "w", encoding="utf-8") as log:
            self.keys = {}
            self.proc = subprocess.Popen([str(seedvc_python()), "-u", str(APP_DIR / "seedvc_live_worker.py"), device],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                         cwd=str(APP_DIR), creationflags=flags)

    def _ask(self, req, data=b"", on_stage=None):
        gone = RuntimeError(f"The live voice stopped unexpectedly. Details are in {LOG}.")
        try:
            self.proc.stdin.write((json.dumps({**req, "bytes": len(data)}) + "\n").encode() + data)
            self.proc.stdin.flush()
        except OSError:
            raise gone from None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise gone
            msg = json.loads(line)
            if "stage" in msg:
                if on_stage:
                    on_stage(msg["stage"])
                continue
            if not msg.get("ok"):
                raise RuntimeError(msg.get("error") or "Live voice failed.")
            out = self.proc.stdout.read(msg.get("bytes") or 0)
            if len(out) != (msg.get("bytes") or 0):
                raise gone
            return msg, out

    def close(self):
        """Free its graphics memory (does nothing while someone is live)."""
        if self.active:
            return
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            proc.kill()
