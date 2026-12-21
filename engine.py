"""Mynah engine: voices, merging, pronunciations, subtitles and three speech engines.

Engines:
  Chatterbox        - original (styles change emotion)
  Chatterbox Turbo  - faster, understands [laugh] [sigh] [gasp] ...
  Qwen3-TTS         - runs in its own install (.venv-qwen) through qwen_worker.py
"""

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

APP_DIR = Path(__file__).resolve().parent
VOICES_DIR = APP_DIR / "voices"
OUTPUT_DIR = APP_DIR / "outputs"
VOICES_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

REF_SR = 24000
MAX_REF_SECONDS = 20.0
MAX_CHUNK_CHARS = 280

# Friendly presets instead of sliders: (exaggeration, cfg_weight, temperature)
STYLES = {
    "Normal": (0.5, 0.5, 0.8),
    "Calm": (0.35, 0.5, 0.6),
    "Expressive": (0.75, 0.35, 0.8),
    "Very dramatic": (1.1, 0.3, 0.9),
}

AUDIO_TYPES = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aac", ".wma", ".opus")
VIDEO_TYPES = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v", ".mpg", ".mpeg", ".ts",
               ".mts", ".3gp")
VOICE_SOURCE_TYPES = AUDIO_TYPES + VIDEO_TYPES  # what can be dropped/picked to make a voice
MAX_SOURCE_MINUTES = 30  # longer videos: only the start is read (plenty to find a clear 20 s)
TEMP_DIR = APP_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)
TAG_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")

ENGINES = {
    "Chatterbox": "The original. Styles like Expressive and Very dramatic work best here.",
    "Chatterbox Turbo": "Faster, and understands sound tags like [laugh] [sigh] [gasp].",
    "Qwen3-TTS": "Newest and most natural. Needs a one-time extra install (~3 GB).",
}
DEFAULT_ENGINE = "Chatterbox"
SOUND_TAGS = ["laugh", "chuckle", "sigh", "gasp", "cough", "groan", "sniff", "shush", "clear throat"]
SOUND_TAG_RE = re.compile(r"\[(?:%s)\]" % "|".join(re.escape(t) for t in SOUND_TAGS), re.IGNORECASE)
TURBO_MIN_REF = 5.5  # Turbo refuses reference audio of 5 s or less

QWEN_DIR = APP_DIR / ".venv-qwen"
QWEN_MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
PRON_FILE = APP_DIR / "pronunciations.json"
SETTINGS_FILE = APP_DIR / "settings.json"


def saved_engine():
    """The engine picked last in the window (also used by the background voice server)."""
    try:
        name = json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("engine")
    except (OSError, ValueError):
        name = None
    if name not in ENGINES or (name == "Qwen3-TTS" and not qwen_installed()):
        return DEFAULT_ENGINE
    return name


def strip_sound_tags(text):
    text = re.sub(r"\s{2,}", " ", SOUND_TAG_RE.sub(" ", text))
    return re.sub(r"\s+([.,!?;:…])", r"\1", text).strip()


# ---------------------------------------------------------------- pronunciations
def load_pronunciations():
    try:
        data = json.loads(PRON_FILE.read_text(encoding="utf-8"))
        return [d for d in data if d.get("word", "").strip() and d.get("say", "").strip()]
    except (OSError, ValueError):
        return []


def save_pronunciations(items):
    clean = [{"word": d["word"].strip(), "say": d["say"].strip()} for d in items
             if d.get("word", "").strip() and d.get("say", "").strip()]
    PRON_FILE.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    return clean


def apply_pronunciations(text, items=None):
    """Replace whole words (any capitalisation) with how they should be said."""
    items = load_pronunciations() if items is None else items
    for d in sorted(items, key=lambda d: len(d["word"]), reverse=True):
        pattern = r"(?<![\w])" + re.escape(d["word"].strip()) + r"(?![\w])"
        text = re.sub(pattern, lambda m, say=d["say"].strip(): say, text, flags=re.IGNORECASE)
    return text


# ---------------------------------------------------------------- subtitles
def _srt_time(t):
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def caption_chunks(text, max_chars=84):
    words, chunks, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            chunks.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def build_srt(timed_lines, speed=1.0):
    """timed_lines: [(start_s, end_s, text)] in raw timing. Long lines become several captions."""
    out, n = [], 0
    speed = speed or 1.0
    for start, end, text in timed_lines:
        text = strip_sound_tags(text)
        chunks = caption_chunks(text)
        if not chunks:
            continue
        total = sum(len(c) for c in chunks)
        t = start
        for c in chunks:
            dur = (end - start) * len(c) / total
            n += 1
            # wrap to two lines of ~42 characters
            if len(c) > 42:
                cut = c.rfind(" ", 0, len(c) // 2 + 10)
                if cut > 0:
                    c = c[:cut] + "\n" + c[cut + 1:]
            out.append(f"{n}\n{_srt_time(t / speed)} --> {_srt_time((t + dur) / speed)}\n{c}\n")
            t += dur
    return "\n".join(out)


# ---------------------------------------------------------------- Qwen helper process
def qwen_python():
    sub = "Scripts/python.exe" if sys.platform.startswith("win") else "bin/python"
    return QWEN_DIR / sub


def qwen_installed():
    return qwen_python().exists()


class QwenWorker:
    """Talks to qwen_worker.py (running in .venv-qwen) with one JSON line per request."""

    def __init__(self, device):
        self.device = device
        self.proc = None

    def start(self):
        log = open(APP_DIR / "qwen-log.txt", "w", encoding="utf-8")  # noqa: SIM115
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
        self.proc = subprocess.Popen(
            [str(qwen_python()), "-u", str(APP_DIR / "qwen_worker.py"), QWEN_MODEL, self.device],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
            bufsize=1, cwd=str(APP_DIR), creationflags=flags)
        msg = self._read()
        if not msg.get("ok"):
            self.close()
            raise RuntimeError(f"Qwen3-TTS couldn't start: {msg.get('error', '?')}\n\nDetails: qwen-log.txt")

    def _read(self):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("Qwen3-TTS stopped unexpectedly. Details are in qwen-log.txt.")
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except ValueError:
                    continue

    def generate(self, text, ref, ref_text, temperature, out_path):
        import soundfile as sf

        req = {"cmd": "gen", "text": text, "ref": str(ref), "ref_text": ref_text or "",
               "temperature": temperature, "language": "Auto", "out": str(out_path)}
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        msg = self._read()
        if not msg.get("ok"):
            raise RuntimeError(f"Qwen3-TTS: {msg.get('error', 'unknown error')}")
        audio, sr = sf.read(msg["out"], dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        return audio.astype(np.float32), int(sr)

    def close(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        self.proc = None


# ---------------------------------------------------------------- Seed-VC helper process
SEEDVC_DIR = APP_DIR / ".venv-seedvc"
VC_MODELS = {"Chatterbox": "Built in. Quick, good for most voices.",
             "Seed-VC": "Often closer to the new voice, and can do singing. One-time install (install-seedvc.bat)."}


def seedvc_python():
    sub = "Scripts/python.exe" if sys.platform.startswith("win") else "bin/python"
    return SEEDVC_DIR / sub


def seedvc_installed():
    return seedvc_python().exists() and (APP_DIR / "seed-vc" / "seed_vc_wrapper.py").exists()


class SeedVCWorker:
    """Talks to seedvc_worker.py (running in .venv-seedvc) with one JSON line per request."""

    def __init__(self, device):
        self.device = device
        self.proc = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        log = open(APP_DIR / "seedvc-log.txt", "w", encoding="utf-8")  # noqa: SIM115
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
        self.proc = subprocess.Popen(
            [str(seedvc_python()), "-u", str(APP_DIR / "seedvc_worker.py"), self.device or "auto"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
            bufsize=1, cwd=str(APP_DIR), creationflags=flags)
        msg = self._read()
        if not msg.get("ok"):
            self.close()
            raise RuntimeError(f"Seed-VC couldn't start: {msg.get('error', '?')}\n\nDetails: seedvc-log.txt")

    def _read(self):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("Seed-VC stopped unexpectedly. Details are in seedvc-log.txt.")
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except ValueError:
                    continue

    def convert(self, src, ref, out, steps=30, cfg=0.7, singing=False):
        import soundfile as sf

        req = {"cmd": "vc", "src": str(src), "ref": str(ref), "out": str(out), "steps": int(steps),
               "cfg": float(cfg), "singing": bool(singing), "auto_f0": True, "shift": 0}
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        msg = self._read()
        if not msg.get("ok"):
            raise RuntimeError(f"Seed-VC: {msg.get('error', 'unknown error')}")
        audio, sr = sf.read(msg["out"], dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        return audio.astype(np.float32), int(sr)

    def close(self):
        if self.alive():
            try:
                self.proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        self.proc = None


# ---------------------------------------------------------------- keeping the background
def separation_installed():
    import importlib.util
    return importlib.util.find_spec("demucs") is not None


def install_separation(progress=None):
    """pip-install Demucs (the voice / music separator) into Mynah's own install, without touching torch."""
    import importlib
    import torch
    say = progress or (lambda m: None)
    say("Installing the voice / music separator (Demucs)… one time, a minute or two.")
    cons = TEMP_DIR / "keep-torch.txt"
    vers = [f"torch=={torch.__version__}"]
    try:
        import torchaudio
        vers.append(f"torchaudio=={torchaudio.__version__}")
    except Exception:  # noqa: BLE001
        pass
    cons.write_text("\n".join(vers) + "\n", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    r = subprocess.run([sys.executable, "-m", "pip", "install", "demucs", "-c", str(cons)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=flags)
    if r.returncode != 0:
        raise RuntimeError("Couldn't install the separator:\n" + (r.stderr or r.stdout)[-600:])
    importlib.invalidate_caches()


def write_audio(path, data, sr):
    """Write WAV or MP3 (by file extension)."""
    import soundfile as sf

    path = Path(path)
    data = np.asarray(data, dtype=np.float32)
    if path.suffix.lower() != ".mp3":
        sf.write(path, data, sr)
        return path
    try:
        sf.write(path, data, sr, format="MP3")
        return path
    except Exception:  # noqa: BLE001  - older libsndfile without MP3: use LAME instead
        import lameenc

        enc = lameenc.Encoder()
        enc.set_bit_rate(192)
        enc.set_in_sample_rate(int(sr))
        enc.set_channels(1)
        enc.set_quality(2)
        pcm = (np.clip(data, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        path.write_bytes(enc.encode(pcm) + enc.flush())
        return path


def ffmpeg_exe():
    """ffmpeg bundled with imageio-ffmpeg, else one on PATH, else None."""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return shutil.which("ffmpeg")


def extract_audio(src, dest, sr=REF_SR, max_minutes=None, channels=1):
    """Take the sound out of a video (or an audio file soundfile can't read) as mono WAV."""
    exe = ffmpeg_exe()
    if not exe:
        raise ValueError("Mynah needs ffmpeg to read this file. Close Mynah and double-click setup.bat "
                         "to install it, then try again.")
    cmd = [exe, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    if max_minutes:
        cmd += ["-t", str(int(max_minutes * 60))]
    cmd += ["-vn", "-sn", "-dn", "-ac", str(int(channels)), "-ar", str(int(sr)), "-c:a", "pcm_s16le", "-f", "wav", str(dest)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=flags)
    err = (r.stderr or "").strip()
    if r.returncode != 0 or not Path(dest).exists() or Path(dest).stat().st_size <= 44:
        if "does not contain any stream" in err or "matches no streams" in err or not err:
            raise ValueError(f"{Path(src).name} has no sound in it.")
        raise ValueError(f"Couldn't read the sound from {Path(src).name}.\n\n{err[-400:]}")
    return Path(dest)


def load_voice_source(path, sr=REF_SR, tmp_name="source.wav", max_minutes=MAX_SOURCE_MINUTES):
    """Load an audio or video file as mono float32 at `sr`.

    Returns (audio, wav_path_or_None, note_or_None). wav_path is set when the sound had to be
    taken out with ffmpeg (videos, or audio formats soundfile can't open).
    """
    import librosa

    path = Path(path)
    is_video = path.suffix.lower() in VIDEO_TYPES
    if not is_video:
        try:
            y, _ = librosa.load(str(path), sr=sr, mono=True)
            return y, None, None
        except Exception:  # noqa: BLE001  - e.g. m4a/aac/wma without ffmpeg on PATH: decode it ourselves
            pass
    out = TEMP_DIR / tmp_name
    extract_audio(path, out, sr=sr, max_minutes=max_minutes)
    y, _ = librosa.load(str(out), sr=sr, mono=True)
    note = None
    if max_minutes and len(y) >= (max_minutes * 60 - 1) * sr:
        note = f"used the first {max_minutes} minutes of {path.name}"
    return y, out, note


def fmt_secs(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def unique_path(path):
    path = Path(path)
    k = 2
    while path.exists():
        path = path.with_name(f"{path.stem.rsplit(' #', 1)[0]} #{k}{path.suffix}")
        k += 1
    return path


def mux_audio(video, wav, dest):
    """Copy `video` to `dest` (MP4) with its sound replaced by `wav`."""
    exe = ffmpeg_exe()
    if not exe:
        raise ValueError("Mynah needs ffmpeg for videos. Close Mynah and double-click setup.bat, then try again.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    base = [exe, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-i", str(wav),
            "-map", "0:v:0", "-map", "1:a:0"]
    tail = ["-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(dest)]
    err = ""
    for vcodec in (["-c:v", "copy"], ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                      "-pix_fmt", "yuv420p"]):
        r = subprocess.run(base + vcodec + tail, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=flags)
        if r.returncode == 0 and Path(dest).exists() and Path(dest).stat().st_size > 0:
            return Path(dest)
        err = (r.stderr or "").strip()
    raise ValueError(f"Couldn't make the video.\n\n{err[-400:]}")


def convert_audio(src, dest):
    """Copy/convert a finished WAV to WAV or MP3."""
    import soundfile as sf

    data, sr = sf.read(str(src), dtype="float32")
    return write_audio(dest, data, sr)


class Engine:
    def __init__(self):
        self.model = None          # Chatterbox / Turbo model
        self.qwen = None           # QwenWorker
        self.engine_name = None    # engine currently loaded
        self.wanted = None         # engine to load when needed (None = the one picked last)
        self.device = None
        self.prefer = None         # None (best available) or "cpu" / "cuda"
        self._conds = {}           # (engine, voice, exaggeration, *merged voices) -> prepared conditionals
        self._src_audio = {}       # combine screen: source index -> audio
        self._ve = None            # speaker model (tells people apart); False = unavailable
        self._who = {}             # (file, mtime, skip_music) -> who talks when
        self._vc = None            # voice changer (Chatterbox speech-to-speech)
        self._vc_key = None        # which voice the voice changer is set to
        self.lock = threading.RLock()  # the window and the voice server take turns on the model
        self.stage = ""            # what loading is doing right now (shown to other apps)
        self.last_error = ""       # why the last load failed (shown to other apps)

    # ------------------------------------------------------------ model
    @property
    def ready(self):
        return self.model is not None or self.qwen is not None

    @property
    def sr(self):
        """Sample rate of the audio Mynah makes (all engines are brought to this rate)."""
        m = self.model
        return int(getattr(m, "sr", 24000)) if m is not None else 24000

    def _pick_device(self, prefer=None):
        import torch

        prefer = prefer or self.prefer
        if prefer != "cpu" and torch.cuda.is_available():
            try:
                torch.zeros(1, device="cuda").add_(1)
                return "cuda"
            except Exception:  # noqa: BLE001
                pass
        return "cpu"

    def unload(self):
        """Free the voice model's memory (it loads again the next time it's needed)."""
        with self.lock:
            self.model = None
            self._vc, self._vc_key = None, None
            if self.qwen:
                self.qwen.close()
                self.qwen = None
            if self.__dict__.get("_seed"):
                self._seed.close()
                self._seed = None
            self.__dict__.pop("_demucs", None)
            self._conds = {}
            self.engine_name = None
            try:
                import gc

                import torch
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:  # noqa: BLE001
                pass

    def _load_model(self, name, device):
        if name == "Qwen3-TTS":
            worker = QwenWorker(device)
            worker.start()
            self.qwen = worker
        elif name == "Chatterbox Turbo":
            from chatterbox.tts_turbo import ChatterboxTurboTTS
            # Download it ourselves (no Hugging Face account needed, and we can say what's happening),
            # then load it from the downloaded folder.
            path = self._turbo_files()
            self.stage = f"Loading Chatterbox Turbo on the {'graphics card' if device == 'cuda' else 'processor'}…"
            self.model = ChatterboxTurboTTS.from_local(path, device)
        else:
            from chatterbox.tts import ChatterboxTTS
            self.stage = f"Loading Chatterbox on the {'graphics card' if device == 'cuda' else 'processor'}…"
            self.model = ChatterboxTTS.from_pretrained(device=device)

    def _turbo_files(self):
        """Chatterbox Turbo's model files (downloaded once, about 2 GB)."""
        from huggingface_hub import snapshot_download

        kw = dict(repo_id="ResembleAI/chatterbox-turbo", token=os.environ.get("HF_TOKEN") or None,
                  allow_patterns=["*.safetensors", "*.json", "*.txt", "*.pt", "*.model"])
        try:
            return snapshot_download(local_files_only=True, **kw)
        except Exception:  # noqa: BLE001 - not downloaded yet
            pass
        self.stage = "Downloading Chatterbox Turbo (first time only, about 2 GB)…"
        try:
            return snapshot_download(**kw)
        except Exception as e:  # noqa: BLE001
            if "xet" in str(e).lower():  # some networks block Hugging Face's newer download method
                os.environ["HF_HUB_DISABLE_XET"] = "1"
                return snapshot_download(**kw)
            raise

    def load(self, name=None, prefer=None):
        """Load one engine (unloading the previous one to free the graphics card).

        name: "Chatterbox", "Chatterbox Turbo" or "Qwen3-TTS" (None = the one picked last).
        prefer="cpu" keeps it off the graphics card.
        """
        name = name or self.wanted or saved_engine()
        if name not in ENGINES:
            name = DEFAULT_ENGINE
        if name == "Qwen3-TTS" and not qwen_installed():
            raise RuntimeError("Qwen3-TTS isn't installed yet. Double-click install-qwen.bat (one time, ~3 GB), "
                               "then pick it again.")
        with self.lock:
            self.unload()
            self.stage, self.last_error = f"Starting {name}…", ""
            device = self._pick_device(prefer)
            try:
                try:
                    self._load_model(name, device)
                except Exception as e:  # noqa: BLE001  - not enough graphics memory: fall back to the processor
                    if device != "cuda" or "out of memory" not in str(e).lower():
                        raise
                    self.unload()
                    device = "cpu"
                    self._load_model(name, device)
            except Exception as e:
                self.last_error = f"{name} couldn't load: {type(e).__name__}: {e}"
                self.stage = ""
                raise
            self.stage = ""
            self.engine_name = name
            self.wanted = name
            self.device = device
            return device

    def ensure_loaded(self):
        with self.lock:
            if not self.ready:
                self.load()
        return self.device

    def set_preference(self, prefer):
        """'cuda', 'cpu' or 'auto'. Takes effect the next time the model loads."""
        prefer = prefer if prefer in ("cuda", "cpu") else None
        if prefer != self.prefer:
            self.prefer = prefer
            if self.ready and prefer and prefer != self.device:
                self.unload()

    def warm(self, voice, style="Normal"):
        """Load the model and get a voice ready, so the first sentence starts quickly."""
        exag = STYLES.get(style, STYLES["Normal"])[0]
        with self.lock:
            self.ensure_loaded()
            if self.model is not None:
                self._use_voice(voice, exag)

    # ------------------------------------------------------------ voices
    @staticmethod
    def list_voices():
        return sorted(p.name for p in VOICES_DIR.iterdir() if (p / "reference.wav").exists())

    @staticmethod
    def sample_voices(missing_only=False):
        """The computer-made voices that come with Mynah (samples/samples.json)."""
        try:
            items = json.loads((APP_DIR / "samples" / "samples.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items = [s for s in items if (APP_DIR / "samples" / s["file"]).exists()]
        return [s for s in items if not (VOICES_DIR / s["name"]).exists()] if missing_only else items

    @classmethod
    def add_samples(cls):
        """Add the sample voices that aren't there yet. Returns their names."""
        import soundfile as sf
        added = []
        for s in cls.sample_voices(missing_only=True):
            y, sr = sf.read(str(APP_DIR / "samples" / s["file"]), dtype="float32")
            d = VOICES_DIR / s["name"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "info.json").write_text(json.dumps(
                {"name": s["name"], "files": 1, "seconds": round(len(y) / sr, 1), "cleaned": False, "sample": True,
                 "notes": [s["about"], "computer-made sample voice"], "transcript": s["transcript"],
                 "created": time.strftime("%Y-%m-%d %H:%M")}, indent=2), encoding="utf-8")
            sf.write(str(d / "reference.wav"), y, sr)
            added.append(s["name"])
        return added

    @staticmethod
    def clean_name(name):
        name = re.sub(r"[^\w\- ]+", "", (name or "").strip())
        return re.sub(r"\s+", " ", name)[:60]

    @staticmethod
    def reference_path(name):
        return VOICES_DIR / name / "reference.wav"

    def create_voice(self, name, paths, clean=True, progress=None, extra_info=None):
        """Load clips, pick the best part of long audio, clean noise, save.

        Returns (name, seconds, notes).
        """
        import librosa
        import soundfile as sf

        import audiofx

        say = progress or (lambda m: None)
        name = self.clean_name(name)
        if not name:
            raise ValueError("Please type a name for the voice.")
        vdir = VOICES_DIR / name
        samples_dir = vdir / "samples"
        fresh = not vdir.exists()
        samples_dir.mkdir(parents=True, exist_ok=True)

        gap = np.zeros(int(0.25 * REF_SR), dtype=np.float32)
        pieces = []
        notes = []
        for i, p in enumerate(paths):
            is_video = Path(p).suffix.lower() in VIDEO_TYPES
            say(f"Taking the sound from {Path(p).name}…" if is_video else f"Reading {Path(p).name}…")
            try:
                y, wav, note = load_voice_source(p, REF_SR, tmp_name=f"source_{i}.wav")
            except ValueError:
                if fresh:
                    shutil.rmtree(vdir, ignore_errors=True)
                raise
            except Exception as e:  # noqa: BLE001
                if fresh:
                    shutil.rmtree(vdir, ignore_errors=True)
                raise ValueError(f"Couldn't open {Path(p).name}.\n\n{e}") from e
            if note:
                notes.append(note)
            y, _ = librosa.effects.trim(y, top_db=35)
            if len(y) < REF_SR * 0.5:
                if wav:
                    Path(wav).unlink(missing_ok=True)
                continue
            if is_video and wav:  # keep the sound only - no need to store a copy of the whole video
                shutil.move(str(wav), samples_dir / f"{i + 1:02d}.wav")
            else:
                shutil.copy(p, samples_dir / f"{i + 1:02d}{Path(p).suffix}")
                if wav:
                    Path(wav).unlink(missing_ok=True)
            pieces += [y.astype(np.float32), gap]
        if not pieces:
            shutil.rmtree(vdir, ignore_errors=True)
            raise ValueError("Those files had no usable speech (each needs at least half a second).")

        audio = np.concatenate(pieces)
        if len(audio) / REF_SR > 30:
            say("Finding the clearest part…")
            audio, info = audiofx.pick_best(audio, REF_SR, target=MAX_REF_SECONDS - 2)
            if info:
                notes.append(info)
        ref = audio[: int(MAX_REF_SECONDS * REF_SR)]
        if clean:
            say("Cleaning up background noise…")
            ref = audiofx.clean_noise(ref, REF_SR)
            notes.append("background noise cleaned")
        ref = audiofx.normalize_peak(np.asarray(ref, dtype=np.float32), 0.95)
        sf.write(vdir / "reference.wav", ref, REF_SR)
        secs = len(ref) / REF_SR
        (vdir / "info.json").write_text(json.dumps(
            {"name": name, "files": len(paths), "seconds": round(secs, 1), "cleaned": bool(clean),
             "notes": notes, "created": time.strftime("%Y-%m-%d %H:%M"), **(extra_info or {})}, indent=2))
        self._forget(name)
        return name, secs, notes

    def delete_voice(self, name):
        shutil.rmtree(VOICES_DIR / name, ignore_errors=True)
        self._forget(name)

    def used_by(self, name):
        """Merged voices that are built from this voice."""
        return [v for v in self.list_voices() if any(p["voice"] == name for p in (self.merge_parts(v) or []))]

    def _forget(self, name):
        for k in [k for k in self._conds if name in (k[1], *k[3:])]:
            del self._conds[k]
        for v in self.used_by(name):
            for k in [k for k in self._conds if k[1] == v]:
                del self._conds[k]

    # ---- info / transcript
    @staticmethod
    def voice_info(name):
        try:
            return json.loads((VOICES_DIR / name / "info.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def set_transcript(self, name, text):
        info = self.voice_info(name)
        info["transcript"] = (text or "").strip()
        (VOICES_DIR / name / "info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    def transcript(self, name):
        return self.voice_info(name).get("transcript", "")

    # ---- merged voices
    @staticmethod
    def merge_parts(name):
        try:
            parts = json.loads((VOICES_DIR / name / "merge.json").read_text(encoding="utf-8"))["parts"]
            return [p for p in parts if float(p.get("weight", 0)) > 0]
        except (OSError, ValueError, KeyError):
            return None

    def is_merged(self, name):
        return self.merge_parts(name) is not None

    @staticmethod
    def merge_options(name):
        """Extra merge settings saved with a merged voice (see _clean_options)."""
        try:
            data = json.loads((VOICES_DIR / name / "merge.json").read_text(encoding="utf-8"))
            return Engine._clean_options(data.get("options"))
        except (OSError, ValueError):
            return Engine._clean_options(None)

    @staticmethod
    def _clean_options(opts):
        """main: voice whose sample sets rhythm & texture ("" = strongest);
        blend_tone: mix the sound of the voices; blend_accent: mix the way they speak."""
        opts = opts or {}
        return {"main": str(opts.get("main") or ""),
                "blend_tone": bool(opts.get("blend_tone", True)),
                "blend_accent": bool(opts.get("blend_accent", True))}

    @staticmethod
    def _main_part(parts, opts):
        names = [p["voice"] for p in parts]
        return opts["main"] if opts["main"] in names else parts[0]["voice"]

    @staticmethod
    def _normalize_parts(parts):
        parts = [{"voice": p["voice"], "weight": float(p["weight"])} for p in parts if float(p["weight"]) > 0]
        total = sum(p["weight"] for p in parts)
        if len(parts) < 2 or total <= 0:
            raise ValueError("Pick at least two voices (with their sliders above zero) to merge.")
        for p in parts:
            p["weight"] = round(p["weight"] / total, 4)
        return sorted(parts, key=lambda p: p["weight"], reverse=True)

    def save_merged_voice(self, name, parts, options=None):
        name = self.clean_name(name)
        if not name:
            raise ValueError("Please type a name for the merged voice.")
        parts = self._normalize_parts(parts)
        for p in parts:
            if self.is_merged(p["voice"]):
                raise ValueError(f"“{p['voice']}” is already a merged voice — merge the original voices instead.")
            if not self.reference_path(p["voice"]).exists():
                raise ValueError(f"Voice “{p['voice']}” is missing.")
        if name in [p["voice"] for p in parts]:
            raise ValueError("Give the merged voice a new name (not one of the voices being merged).")
        opts = self._clean_options(options)
        if not opts["blend_tone"] and not opts["blend_accent"]:
            raise ValueError("Tick at least one of “Blend the sound” or “Blend the way they talk”.")
        main = self._main_part(parts, opts)
        if (VOICES_DIR / name / "reference.wav").exists() and not self.is_merged(name):
            raise ValueError(f"“{name}” is already one of your own voices. Pick a different name, "
                             "or delete that voice first.")
        vdir = VOICES_DIR / name
        if vdir.exists():
            shutil.rmtree(vdir)
        vdir.mkdir(parents=True)
        # the main voice's audio is used for "Hear it" and by Qwen3-TTS
        shutil.copy(self.reference_path(main), vdir / "reference.wav")
        (vdir / "merge.json").write_text(json.dumps({"parts": parts, "options": opts}, indent=2),
                                         encoding="utf-8")
        mix = " + ".join(f"{round(p['weight'] * 100)}% {p['voice']}" for p in parts)
        (vdir / "info.json").write_text(json.dumps(
            {"name": name, "merged": True, "mix": mix, "created": time.strftime("%Y-%m-%d %H:%M")}, indent=2))
        self._forget(name)
        return name, mix

    # ---- one voice from the clean parts of several sources
    # ---- who is talking (for clips with more than one person)
    def _speaker_encoder(self):
        """Chatterbox's speaker model: the one already loaded, else its small file (a few MB)."""
        if self._ve is False:
            return None
        if self._ve is not None:
            return self._ve
        try:
            ve = getattr(self.model, "ve", None) if self.model is not None else None
            if ve is None:
                from chatterbox.models.voice_encoder import VoiceEncoder
                from huggingface_hub import hf_hub_download
                from safetensors.torch import load_file

                try:
                    path = hf_hub_download("ResembleAI/chatterbox", "ve.safetensors")
                except Exception as e:  # noqa: BLE001
                    if "xet" not in str(e).lower():
                        raise
                    os.environ["HF_HUB_DISABLE_XET"] = "1"
                    path = hf_hub_download("ResembleAI/chatterbox", "ve.safetensors")
                ve = VoiceEncoder()
                ve.load_state_dict(load_file(path))
                ve.to("cpu").eval()
            self._ve = ve
        except Exception as e:  # noqa: BLE001
            print(f"[speakers] speaker model unavailable, using simple fingerprints: {e}")
            self._ve = False
            return None
        return self._ve

    def _fingerprints(self, y, sr, regions):
        import audiofx

        ve = self._speaker_encoder()
        self._fp_kind = "model"
        if ve is not None:
            try:
                import librosa

                ve_sr = int(getattr(getattr(ve, "hp", None), "sample_rate", 16000))
                # resample here (the model's own resampling needs an extra package Mynah doesn't install)
                y16 = librosa.resample(y, orig_sr=sr, target_sr=ve_sr) if sr != ve_sr else y
                wavs = []
                for r in regions:
                    w = y16[int(r["s"] * ve_sr / sr):int(r["e"] * ve_sr / sr)]
                    if len(w) < int(1.7 * ve_sr):  # the model needs ~1.6 s; repeat short bits
                        w = np.tile(w, int(np.ceil(1.7 * ve_sr / max(len(w), 1))))
                    wavs.append(w.astype(np.float32))
                with self.lock:
                    return np.asarray(ve.embeds_from_wavs(wavs, ve_sr, trim_top_db=None, batch_size=32))
            except Exception as e:  # noqa: BLE001
                print(f"[speakers] speaker model failed, using simple fingerprints: {e}")
        self._fp_kind = "simple"
        return audiofx.mfcc_embeddings(y, sr, regions)

    def who_talks(self, path, skip_music=True, progress=None, people=None, full=False):
        """Find the people talking in a file. Cached, so asking again is instant.

        people: None = work out how many people, or a number to split into.
        Returns {"y", "regions" (each with "spk"), "speakers": [{"id", "seconds", "share"}]}.
        Person 0 talks the most.
        """
        import audiofx

        say = progress or (lambda m: None)
        path = Path(path)
        base = (str(path), path.stat().st_mtime if path.exists() else 0, bool(skip_music), bool(full))
        key = base + (people,)
        if key in self._who:
            return self._who[key]
        prev = next((v for k, v in self._who.items() if k[:4] == base), None)
        if prev is not None:  # same file, another number of people: only regroup
            regions = [dict(r) for r in prev["regions"]]
            return self._group(path, prev["y"], regions, prev["emb"], prev["note"], people, key)
        say(f"Reading {path.name}…")
        y, wav, note = load_voice_source(path, REF_SR, tmp_name="who.wav",
                                         **({"max_minutes": None} if full else {}))
        if wav:
            Path(wav).unlink(missing_ok=True)
        y = y.astype(np.float32)
        say(f"Finding who is talking in {path.name}…")
        regions = audiofx.score_regions(y, REF_SR, skip_other_speakers=False, skip_music=skip_music,
                                        piece=2.5, merge_gap=0.2)
        if not regions and len(y) >= REF_SR * 0.8:  # short clip with no pauses: use it whole
            regions = [{"s": 0, "e": len(y), "score": 0.0, "why": ""}]
        durs = [(r["e"] - r["s"]) / REF_SR for r in regions]
        emb = None
        if sum(durs) >= 8 and len(regions) >= 3:
            emb = self._fingerprints(y, REF_SR, regions)
            emb = (emb, self._fp_kind)
        return self._group(path, y, regions, emb, note, people, key)

    def _group(self, path, y, regions, emb, note, people, key):
        import audiofx

        durs = [(r["e"] - r["s"]) / REF_SR for r in regions]
        labels = np.zeros(len(regions), dtype=int)
        if emb is not None:
            e, kind = emb
            labels = audiofx.cluster_speakers(e, durs, cut=0.22 if kind == "model" else 1.3, n_people=people)
        for r, lab in zip(regions, labels):
            r["spk"] = int(lab)
        total = sum(durs) or 1.0
        speakers = []
        for k in sorted(set(int(x) for x in labels)):
            secs = sum(d for d, lab in zip(durs, labels) if lab == k)
            speakers.append({"id": k, "seconds": round(secs, 1), "share": round(secs / total, 3)})
        info = {"y": y, "regions": regions, "speakers": speakers, "note": note, "emb": emb}
        if len(self._who) > 8:
            self._who.clear()
        self._who[key] = info
        return info

    def speaker_sample(self, path, spk, seconds=5.0, skip_music=True, people=None, full=False):
        """A few clear seconds of one person, to listen to. Returns a WAV path."""
        info = self.who_talks(path, skip_music, people=people, full=full)
        regs = sorted((r for r in info["regions"] if spk in ("all", r.get("spk"))), key=lambda r: -r["score"])
        parts, used = [], 0.0
        gap = np.zeros(int(0.2 * REF_SR), dtype=np.float32)
        for r in regs:
            if used >= seconds:
                break
            parts += [info["y"][r["s"]:r["e"]], gap]
            used += (r["e"] - r["s"]) / REF_SR
        if not parts:
            raise ValueError("Nothing to play.")
        return write_audio(TEMP_DIR / "speaker_sample.wav", np.concatenate(parts), REF_SR)

    # ---- one voice from the clean parts of several sources
    def analyze_sources(self, sources, target=18.0, skip_other_speakers=True, skip_music=True,
                        progress=None):
        """sources: [{"path": file, "weight": number, "speaker": person id or "all" (default: 0),
        "people": None (work it out) or how many people talk in it}].

        Each source is split by who is talking; only the chosen person is used.
        Returns (pieces, notes, people). Each piece: {"src": index, "name", "s", "e" (seconds), "score",
        "why", "use": bool, "spk"}. Pieces the picker chose come first (in voice order) with use=True,
        then the rest of the chosen people's pieces, best first, with use=False.
        people: per source, the list of people found (see who_talks).
        """
        import audiofx

        say = progress or (lambda m: None)
        self._src_audio = {}
        scored, notes, people = [], [], []
        for i, src in enumerate(sources):
            path = Path(src["path"])
            if len(sources) > 1:
                say(f"Looking at {path.name} ({i + 1} of {len(sources)})…")
            info = self.who_talks(path, skip_music, progress, people=src.get("people"))
            if info["note"]:
                notes.append(info["note"])
            self._src_audio[i] = info["y"]
            people.append(info["speakers"])
            want = src.get("speaker", 0)
            if want != "all" and want not in [p["id"] for p in info["speakers"]]:
                want = 0
            regs = [dict(r) for r in info["regions"] if want == "all" or r.get("spk", 0) == want]
            if want == "all" and skip_other_speakers and len(info["speakers"]) > 1:
                for r in regs:  # everyone wanted, but still prefer the main person a little
                    if r.get("spk", 0) != 0:
                        r["score"] -= 5
            scored.append({"regions": regs, "weight": src.get("weight", 1.0)})
        if not any(sc["regions"] for sc in scored):
            raise ValueError("No usable speech found in those files.")
        chosen = audiofx.pick_across(scored, REF_SR, target=target)
        chosen_ids = {(i, r["s"]) for i, r in chosen}
        rest = [(i, r) for i, sc in enumerate(scored) for r in sc["regions"] if (i, r["s"]) not in chosen_ids]
        rest.sort(key=lambda t: t[1]["score"], reverse=True)

        def piece(i, r, use):
            return {"src": i, "name": sources[i].get("title") or Path(sources[i]["path"]).name,
                    "s": r["s"] / REF_SR, "e": r["e"] / REF_SR, "score": round(r["score"], 1),
                    "why": r.get("why", ""), "use": use, "spk": r.get("spk", 0)}
        return [piece(i, r, True) for i, r in chosen] + [piece(i, r, False) for i, r in rest], notes, people

    def piece_audio(self, piece):
        y = self._src_audio[piece["src"]]
        return y[int(piece["s"] * REF_SR):int(piece["e"] * REF_SR)]

    def build_reference(self, pieces, clean=True):
        """Join the ticked pieces (in order) into one voice sample."""
        import audiofx

        use = [pc for pc in pieces if pc.get("use")]
        if not use:
            raise ValueError("Tick at least one part to use.")
        gap = np.zeros(int(0.25 * REF_SR), dtype=np.float32)
        audio = np.concatenate([x for pc in use for x in (self.piece_audio(pc), gap)])
        audio = audio[: int(MAX_REF_SECONDS * REF_SR)]
        if len(audio) < REF_SR * 2:
            raise ValueError("The ticked parts are too short. Tick a few more (aim for 10–20 seconds).")
        if clean:
            audio = audiofx.clean_noise(audio, REF_SR)
        return audiofx.normalize_peak(np.asarray(audio, dtype=np.float32), 0.95)

    def preview_reference(self, ref, text, style="Normal"):
        """Speak `text` with a voice sample that isn't saved yet. Returns a WAV path."""
        import soundfile as sf

        self.ensure_loaded()
        exag, cfg, temp = STYLES.get(style, STYLES["Normal"])
        ref = np.asarray(ref, dtype=np.float32)
        if self.engine_name == "Chatterbox Turbo" and len(ref) / REF_SR <= TURBO_MIN_REF:
            gap = np.zeros(int(0.3 * REF_SR), dtype=np.float32)
            ref = np.concatenate([np.concatenate([ref, gap])] * (int(TURBO_MIN_REF / max(len(ref) / REF_SR, 0.5)) + 2))
        # a new file name each time: Qwen3-TTS remembers voice samples by file name
        for old in TEMP_DIR.glob("combine_ref_*.wav"):
            old.unlink(missing_ok=True)
        ref_path = TEMP_DIR / f"combine_ref_{int(time.time() * 1000)}.wav"
        sf.write(ref_path, ref, REF_SR)
        text = apply_pronunciations(text)
        if self.engine_name == "Qwen3-TTS":
            with self.lock:
                audio, sr = self.qwen.generate(strip_sound_tags(text), ref_path, "", temp, TEMP_DIR / "qwen_line.wav")
            return write_audio(TEMP_DIR / "combine_preview.wav", audio, sr)
        import torch

        with self.lock, torch.inference_mode():
            if self.engine_name == "Chatterbox Turbo":
                self.model.prepare_conditionals(str(ref_path))
                wav = self.model.generate(text, temperature=temp)
            else:
                self.model.prepare_conditionals(str(ref_path), exaggeration=exag)
                wav = self.model.generate(strip_sound_tags(text), exaggeration=exag, cfg_weight=cfg,
                                          temperature=temp)
        return write_audio(TEMP_DIR / "combine_preview.wav", wav.squeeze(0).detach().cpu().numpy(), self.model.sr)

    def save_combined_voice(self, name, pieces, sources, clean=True):
        import soundfile as sf

        name = self.clean_name(name)
        if not name:
            raise ValueError("Please type a name for the voice.")
        if self.is_merged(name):
            raise ValueError(f"“{name}” is a merged voice. Pick a different name.")
        ref = self.build_reference(pieces, clean)
        vdir = VOICES_DIR / name
        if vdir.exists():
            shutil.rmtree(vdir)
        (vdir / "samples").mkdir(parents=True)
        use = [pc for pc in pieces if pc.get("use")]
        for k, pc in enumerate(use):
            sf.write(vdir / "samples" / f"{k + 1:02d}.wav", self.piece_audio(pc), REF_SR)
        sf.write(vdir / "reference.wav", ref, REF_SR)
        secs = len(ref) / REF_SR
        from_names = sorted({Path(sources[pc["src"]]["path"]).name for pc in use})
        (vdir / "info.json").write_text(json.dumps(
            {"name": name, "files": len(from_names), "seconds": round(secs, 1), "cleaned": bool(clean),
             "combined_from": from_names, "parts": len(use),
             "notes": [f"{len(use)} clean parts from {len(from_names)} source{'s' if len(from_names) != 1 else ''}"],
             "created": time.strftime("%Y-%m-%d %H:%M")}, indent=2))
        self._forget(name)
        return name, secs

    @staticmethod
    def voice_source_files(name):
        """Original files of a saved voice (for using it as a source); falls back to its sample."""
        sdir = VOICES_DIR / name / "samples"
        files = sorted(p for p in sdir.iterdir() if p.suffix.lower() in VOICE_SOURCE_TYPES) if sdir.exists() else []
        return files or [Engine.reference_path(name)]

    # ---- voice changer: re-voice the speech in a video or audio clip
    VC_CHUNK = 14.0  # seconds per piece (cut at pauses), so long clips fit in memory

    def _voice_changer(self, say):
        """Chatterbox's speech-to-speech model. Shares the loaded Chatterbox model when there is one."""
        from chatterbox.vc import ChatterboxVC

        if self.engine_name == "Chatterbox" and self.model is not None:
            if self._vc is None or getattr(self._vc, "s3gen", None) is not self.model.s3gen:
                try:
                    self._vc = ChatterboxVC(self.model.s3gen, self.device)
                except TypeError:
                    self._vc = None
                self._vc_key = None
            if self._vc is not None:
                return self._vc
        if self._vc is None:
            device = self._pick_device()
            say("Loading the voice changer (the first time it downloads about 1 GB)…")

            def load(dev):
                try:
                    return ChatterboxVC.from_pretrained(dev)
                except Exception as e:  # noqa: BLE001
                    if "xet" not in str(e).lower():
                        raise
                    os.environ["HF_HUB_DISABLE_XET"] = "1"  # some networks block this download method
                    return ChatterboxVC.from_pretrained(dev)
            try:
                self._vc = load(device)
            except Exception as e:  # noqa: BLE001  - not enough graphics memory: use the processor
                if device != "cuda" or "out of memory" not in str(e).lower():
                    raise
                self._vc = load("cpu")
            self._vc_key = None
        return self._vc

    def _vc_target(self, vc, voice):
        """Point the voice changer at a voice (merged voices are blended like in speech)."""
        key = (voice, json.dumps(self.merge_parts(voice)), json.dumps(self.merge_options(voice)))
        if self._vc_key == key:
            return
        parts = self.merge_parts(voice)
        if not parts:
            vc.set_target_voice(str(self.reference_path(voice)))
        else:
            import librosa

            parts = self._normalize_parts(parts)
            opts = self.merge_options(voice)
            main = self._main_part(parts, opts)
            dicts = {}
            for p in parts:
                vc.set_target_voice(str(self.reference_path(p["voice"])))
                dicts[p["voice"]] = vc.ref_dict
            ref = dict(dicts[main])
            if opts["blend_tone"] and all("embedding" in d for d in dicts.values()):
                ref["embedding"] = self._blend([(dicts[p["voice"]]["embedding"], p["weight"]) for p in parts])
            vc.ref_dict = ref
        self._vc_key = key

    @staticmethod
    def _vc_chunks(y, sr, max_len):
        """Cut audio into pieces at pauses: [(start, end)] in samples, silence left out."""
        import librosa

        spans = []
        for s, e in librosa.effects.split(y, top_db=40, frame_length=2048, hop_length=512):
            s, e = max(0, s - int(0.05 * sr)), min(len(y), e + int(0.05 * sr))  # keep soft edges
            if spans and s - spans[-1][1] < int(0.25 * sr) and e - spans[-1][0] <= max_len * sr:
                spans[-1][1] = e
            elif spans and e - spans[-1][0] <= max_len * sr and s - spans[-1][1] < int(0.6 * sr):
                spans[-1][1] = e
            else:
                spans.append([s, e])
        out = []
        step = int(max_len * sr)
        for s, e in spans:  # one long stretch with no pause: cut it at the quietest point near the limit
            while e - s > step:
                win = y[s + int(step * 0.7): s + step]
                frame = int(0.02 * sr)
                n = len(win) // frame
                cut = s + step
                if n > 1:
                    energy = (win[: n * frame].reshape(n, frame) ** 2).mean(axis=1)
                    cut = s + int(step * 0.7) + int(np.argmin(energy)) * frame
                out.append((s, cut))
                s = cut
            if e - s >= int(0.15 * sr):
                out.append((s, e))
        return out

    VC_DEFAULTS = {"pitch": 0.0, "tone": 0.0, "strength": 100.0, "effect": "Natural", "enhance": False,
                   "clean": False, "even": True, "volume": 0.0, "start": None, "end": None, "match": False, "style": False, "match_amt": 75.0, "body": 0.0, "clarity": 0.0, "crisp": 0.0, "likeness": 30.0, "breath": 30.0,
                   "passes": 1, "model": "Chatterbox", "steps": 30, "singing": False,
                   "keep_bg": False, "bg_level": 0.0, "draft": False, "fp16": True, "only_speech": True,
                   "people": None, "people_n": None}
    # people: None = change every voice to the chosen voice; or {"0": "Voice", "1": "" (keep as is), …}
    # for the people found by who_talks (people_n: how many people, None = work it out).

    @classmethod
    def voice_quality(cls, voice):
        """How good a saved voice's reference clip is (see audiofx.voice_quality)."""
        import soundfile as sf

        import audiofx
        y, sr = sf.read(str(cls.reference_path(voice)), dtype="float32", always_2d=False)
        if getattr(y, "ndim", 1) > 1:
            y = y.mean(axis=1)
        return audiofx.voice_quality(y, sr)

    def separate(self, src, say=None):
        """(voice, background) of a clip, both mono at REF_SR, lined up with load_voice_source. Remembered."""
        import librosa
        import torch
        say = say or (lambda m: None)
        src = Path(src)
        key = (str(src), src.stat().st_mtime if src.exists() else 0)
        memo = self.__dict__.setdefault("_sep_memo", {})
        if key in memo:
            return memo[key]
        # kept on disk too, so the same clip tomorrow skips this step
        import hashlib
        disk = TEMP_DIR / "separated" / (hashlib.sha1(repr((key, src.stat().st_size if src.exists() else 0))
                                                     .encode()).hexdigest()[:20] + ".npz")
        if disk.exists():
            try:
                z = np.load(disk)
                memo[key] = (z["voc"].astype(np.float32), z["bg"].astype(np.float32))
                return memo[key]
            except Exception:  # noqa: BLE001
                disk.unlink(missing_ok=True)
        if not separation_installed():
            install_separation(say)
        from demucs.apply import apply_model
        from demucs.pretrained import get_model
        say("Separating the voice from the music and sounds (the first time, a model of about 80 MB downloads)…")
        model = self.__dict__.get("_demucs")
        if model is None:
            model = get_model("htdemucs")
            model.eval()
            self._demucs = model
        msr = int(model.samplerate)
        if src.suffix.lower() in VIDEO_TYPES:
            wavp = extract_audio(src, TEMP_DIR / "sep_src.wav", sr=msr, channels=2)
            x, _ = librosa.load(str(wavp), sr=msr, mono=False)
            Path(wavp).unlink(missing_ok=True)
        else:
            x, _ = librosa.load(str(src), sr=msr, mono=False)
        x = np.atleast_2d(x).astype(np.float32)
        if x.shape[0] == 1:
            x = np.vstack([x, x])
        wav = torch.from_numpy(x[:2])
        ref = wav.mean(0)
        mu, sd = ref.mean(), ref.std() + 1e-8
        dev = self.device if self.device in ("cuda", "cpu") else ("cuda" if torch.cuda.is_available() else "cpu")
        with self.lock, torch.no_grad():
            out = apply_model(model, ((wav - mu) / sd)[None], device=dev, split=True, overlap=0.25, progress=False)[0]
        out = out * sd + mu
        voc = out[model.sources.index("vocals")].mean(0).cpu().numpy()
        bg = out.sum(0).mean(0).cpu().numpy() - voc
        voc = librosa.resample(voc, orig_sr=msr, target_sr=REF_SR).astype(np.float32)
        bg = librosa.resample(bg, orig_sr=msr, target_sr=REF_SR).astype(np.float32)
        if len(memo) > 2:
            memo.clear()
        memo[key] = (voc, bg)
        try:
            disk.parent.mkdir(parents=True, exist_ok=True)
            old = sorted(disk.parent.glob("*.npz"), key=lambda f: f.stat().st_mtime)
            for f in old[:-9]:   # keep the last 10 clips
                f.unlink(missing_ok=True)
            np.savez(disk, voc=voc.astype(np.float16), bg=bg.astype(np.float16))
        except OSError:
            pass
        return voc, bg

    def _seedvc(self, say):
        w = self.__dict__.get("_seed")
        if w is None or not w.alive():
            if not seedvc_installed():
                raise RuntimeError("Seed-VC isn't installed yet: double-click install-seedvc.bat (one time, about 3 GB), "
                                   "or pick the Chatterbox model.")
            say("Starting Seed-VC (the first time it downloads its models, about 1.5 GB)…")
            w = SeedVCWorker(self.device if self.device in ("cuda", "cpu") else None)
            w.start()
            self._seed = w
        return w

    def voice_audio(self, voice, sr=REF_SR):
        """A saved voice's reference clip (mono, at sr), remembered. Merged voices: their main voice."""
        import librosa
        import soundfile as sf
        parts = self.merge_parts(voice)
        if parts:
            voice = max(parts, key=lambda p: p.get("weight", 0))["voice"]
        ref = self.reference_path(voice)
        key = (str(ref), ref.stat().st_mtime if ref.exists() else 0, sr)
        memo = self.__dict__.setdefault("_ref_audio", {})
        if key not in memo:
            y, rsr = sf.read(str(ref), dtype="float32", always_2d=False)
            if getattr(y, "ndim", 1) > 1:
                y = y.mean(axis=1)
            memo[key] = librosa.resample(y, orig_sr=rsr, target_sr=sr) if rsr != sr else y
        return memo[key]

    def voice_colour(self, voice):
        import audiofx
        memo = self.__dict__.setdefault("_colour_memo", {})
        if voice not in memo:
            memo[voice] = audiofx.tone_colour(self.voice_audio(voice), REF_SR)
        return memo[voice]

    def voice_f0(self, voice):
        st = self.voice_pitch(voice)
        return st[0] if st else None

    def voice_pitch(self, voice):
        """(natural speaking pitch in Hz, pitch spread in semitones) of a saved voice, from its reference clip (remembered)."""
        import soundfile as sf

        import audiofx
        ref = self.reference_path(voice)
        key = (str(ref), ref.stat().st_mtime if ref.exists() else 0)
        memo = self.__dict__.setdefault("_f0_memo", {})
        if key not in memo:
            y, sr = sf.read(str(ref), dtype="float32", always_2d=False)
            if getattr(y, "ndim", 1) > 1:
                y = y.mean(axis=1)
            memo[key] = audiofx.f0_stats(y, sr)
        return memo[key]

    def _vc_raw(self, src, voice, clean, start, end, say, stop, match=False, style=False, people=None, people_n=None,
                passes=1, model="Chatterbox", steps=30, singing=False, keep_bg=False, draft=False, fp16=True,
                only_speech=True):
        """The slow part: the clip with its speech re-voiced (kept, so option changes are instant).

        Returns a dict: orig (original sound, mono), voice_in (the speech that was converted),
        raw (new voice, same length and timing, silent outside the converted part), a/b (samples).
        """
        import soundfile as sf

        import audiofx

        say = say or (lambda m: None)
        stop = stop or (lambda: False)
        if model != "Seed-VC":
            steps, singing = 0, False
        steps, singing = int(steps), bool(singing) and model == "Seed-VC"
        if draft:   # quick test quality: fewer model steps, one pass
            passes = 1
        t_start = time.time()
        src = Path(src)
        mtime = src.stat().st_mtime if src.exists() else 0
        key = (str(src), mtime, voice, json.dumps(self.merge_parts(voice)), json.dumps(self.merge_options(voice)),
               bool(clean), start, end, json.dumps(people, sort_keys=True), people_n, int(passes),
               model, int(steps), bool(singing), bool(keep_bg), bool(draft), bool(only_speech))
        cache = getattr(self, "_vc_cache", None)
        if cache and cache["key"] == key:
            return cache
        say(f"Reading {src.name}…")
        y, wav, _ = load_voice_source(src, REF_SR, tmp_name="convert_src.wav", max_minutes=None)
        if wav:
            Path(wav).unlink(missing_ok=True)
        y = y.astype(np.float32)
        if len(y) < REF_SR * 0.3:
            raise ValueError(f"{src.name} has no speech to convert.")
        full, bg = y, None
        if keep_bg:
            voc, bg = self.separate(src, say)
            n = len(y)
            voc = np.pad(voc[:n], (0, max(0, n - len(voc))))
            bg = np.pad(bg[:n], (0, max(0, n - len(bg))))
            y = voc.astype(np.float32)   # the voice alone is changed; the music goes back on top
        a = 0 if start is None else max(0, min(len(y), int(start * REF_SR)))
        b = len(y) if end is None else max(a, min(len(y), int(end * REF_SR)))
        if b - a < REF_SR * 0.3:
            raise ValueError("The part to change is too short (or past the end of the clip).")
        voice_in = y.copy()
        if clean:
            say("Cleaning up background noise…")
            voice_in[a:b] = audiofx.clean_noise(voice_in[a:b], REF_SR)[: b - a]
        mask, spans = None, None
        if people:
            # Only some people, or each person to their own voice: work out who talks when.
            info = self.who_talks(src, skip_music=False, progress=say, people=people_n, full=True)
            mask = np.zeros(len(y), dtype=np.float32)
            jobs = []
            for r in info["regions"]:
                to = people.get(str(r.get("spk", 0)), "")
                s0, e0 = max(a, r["s"]), min(b, r["e"])
                if not to or e0 - s0 < int(0.15 * REF_SR):
                    continue
                if not self.reference_path(to).exists():
                    raise ValueError(f"Voice “{to}” is missing.")
                for s, e in self._vc_chunks(voice_in[s0:e0], REF_SR, self.VC_CHUNK) or [(0, e0 - s0)]:
                    jobs.append((s0 + s, s0 + e, to))
                mask[s0:e0] = 1.0
            if not jobs:
                raise ValueError("Nobody is set to be changed: pick a voice for at least one person.")
            jobs.sort(key=lambda j: (j[2], j[0]))   # one voice at a time, so the voice changer switches less
            chunks = jobs
            spans = sorted(jobs, key=lambda j: j[0])
        elif only_speech:
            # only where someone talks: music, noise and sound effects are left exactly as they were
            say("Finding where someone talks…")
            found = audiofx.speech_spans(voice_in[a:b], REF_SR)
            if not found:
                raise ValueError(f"Nobody seems to talk in {src.name}" + (" in that part." if (a, b) != (0, len(y)) else ".")
                                 + " Untick “Only where someone talks” to change all of it.")
            mask = np.zeros(len(y), dtype=np.float32)
            chunks = []
            for s0, e0 in found:
                s0, e0 = a + s0, a + e0
                mask[s0:e0] = 1.0
                for s, e in self._vc_chunks(voice_in[s0:e0], REF_SR, self.VC_CHUNK) or [(0, e0 - s0)]:
                    chunks.append((s0 + s, s0 + e, voice))
        else:
            chunks = [(a + s, a + e, voice) for s, e in self._vc_chunks(voice_in[a:b], REF_SR, self.VC_CHUNK)]
        if not chunks:
            raise ValueError(f"No speech found in {src.name}" + (" in that part." if (a, b) != (0, len(y)) else "."))

        seed = model == "Seed-VC"
        if seed:
            sw = self._seedvc(say)
            vc, out_sr = None, REF_SR
        else:
            with self.lock:
                vc = self._voice_changer(say)
                self._vc_target(vc, voice)
            out_sr = int(getattr(vc, "sr", 24000))
        if out_sr != REF_SR:  # keep everything at one rate
            raise RuntimeError(f"Unexpected voice changer rate {out_sr}")
        raw = np.zeros(len(y), dtype=np.float32)
        seed_refs = {}
        piece_in = TEMP_DIR / "convert_piece.wav"
        for k, (s, e, to) in enumerate(chunks):
            if stop():
                raise InterruptedError("Stopped.")
            left = ""
            if k >= 2:   # time left, from how fast the parts so far went
                done_s = sum(e0 - s0 for s0, e0, _t in chunks[:k]) / REF_SR
                rest_s = sum(e0 - s0 for s0, e0, _t in chunks[k:]) / REF_SR
                eta = (time.time() - t_start) / max(done_s, 0.1) * rest_s
                left = f" · about {fmt_secs(eta)} left" if eta >= 5 else ""
            say(f"Changing the voice… part {k + 1} of {len(chunks)} "
                + (f"(→ {to})" if people else f"({fmt_secs((s - a) / REF_SR)} of {fmt_secs((b - a) / REF_SR)})") + left)
            sf.write(piece_in, voice_in[s:e], REF_SR)
            res = None
            for pas in range(max(1, int(passes))):
                if pas:   # an extra pass: the new voice through the voice changer again, closer to the target
                    sf.write(piece_in, res, REF_SR)
                if seed:
                    import librosa
                    ref_wav = seed_refs.get(to)
                    if ref_wav is None:
                        ref_wav = TEMP_DIR / f"seed_ref_{len(seed_refs)}.wav"
                        sf.write(ref_wav, self.voice_audio(to)[: REF_SR * 25], REF_SR)
                        seed_refs[to] = ref_wav
                    got, gsr = sw.convert(piece_in, ref_wav, TEMP_DIR / "seed_out.wav", min(steps, 10) if draft else steps,
                                          0.7, singing)
                    res = librosa.resample(got, orig_sr=gsr, target_sr=REF_SR) if gsr != REF_SR else got
                else:
                    with self.lock:
                        self._vc_target(vc, to)  # the voice server may have used the model in between
                        res = self._vc_generate(vc, piece_in, 5 if draft else 10, fp16)
                    res = np.asarray(res.squeeze(0).detach().cpu().numpy() if hasattr(res, "detach") else res,
                                     dtype=np.float32).reshape(-1)
            n = e - s
            res = res[:n] if len(res) >= n else np.pad(res, (0, n - len(res)))
            fade = min(int(0.01 * REF_SR), n // 4)
            if fade > 0:
                res[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
                res[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
            raw[s:e] += res
        took = time.time() - t_start
        secs = sum(e - s for s, e, _t in chunks) / REF_SR
        if secs > 5 and took > 0:
            self.__dict__.setdefault("_vc_speed", {})[(model, bool(draft))] = secs * max(1, int(passes)) / took
        self._vc_cache = {"key": key, "orig": y, "voice_in": voice_in, "raw": raw, "a": a, "b": b,
                          "src": str(src), "voice": voice, "mask": mask, "spans": spans,
                          "bg": bg, "full": full, "auto_mask": bool(only_speech and not people)}
        return self._vc_cache

    @staticmethod
    def _vc_key_tail(o):
        """The options that need a new conversion (the rest are quick knobs)."""
        seed = o["model"] == "Seed-VC"
        return (json.dumps(o["people"], sort_keys=True), o["people_n"], int(o["passes"]), o["model"],
                int(o["steps"]) if seed else 0, bool(o["singing"]) and seed, bool(o["keep_bg"]), bool(o["draft"]),
                bool(o["only_speech"]))

    @staticmethod
    def _vc_track(c, s0, e0, median):
        """The new voice's pitch per moment for samples s0..e0, worked out once per conversion."""
        import audiofx
        memo = c.setdefault("tracks", {})
        if (s0, e0) not in memo:
            if len(memo) > 64:
                memo.clear()
            memo[(s0, e0)] = audiofx.f0_track(c["raw"][s0:e0], REF_SR, 128, median)
        return memo[(s0, e0)]

    def _vc_generate(self, vc, piece, steps=10, fp16=True):
        """Chatterbox's voice changer with a choice of model steps (10 = its normal, 5 = draft) and, on an
        Nvidia card, half-precision (faster). Same steps as vc.generate, including its watermark."""
        import librosa
        import torch
        try:
            from chatterbox.models.s3tokenizer import S3_SR
        except Exception:  # noqa: BLE001
            S3_SR = 16000
        dev = str(getattr(vc, "device", "cpu"))
        try:
            with torch.inference_mode():
                a16, _ = librosa.load(str(piece), sr=S3_SR)
                a16 = torch.from_numpy(a16).float().to(vc.device)[None, ]
                tokens, _ = vc.s3gen.tokenizer(a16)
                use_half = fp16 and dev.startswith("cuda")
                with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=use_half):
                    wav, _ = vc.s3gen.inference(speech_tokens=tokens, ref_dict=vc.ref_dict, n_cfm_timesteps=int(steps))
                wav = wav.float().squeeze(0).detach().cpu().numpy()
                if use_half and not np.isfinite(wav).all():   # half-precision went wrong: do it again properly
                    wav, _ = vc.s3gen.inference(speech_tokens=tokens, ref_dict=vc.ref_dict, n_cfm_timesteps=int(steps))
                    wav = wav.float().squeeze(0).detach().cpu().numpy()
                wav = vc.watermarker.apply_watermark(wav, sample_rate=vc.sr)
            return wav
        except (TypeError, AttributeError):   # an older Chatterbox without the step setting
            return vc.generate(str(piece))

    def vc_estimate(self, seconds, model, draft):
        """Rough minutes for converting `seconds` of speech, from how fast the last conversions went."""
        sp = self.__dict__.get("_vc_speed", {}).get((model, bool(draft)))
        if not sp:
            return None
        return seconds / sp / 60

    def vc_warm(self, model):
        """Load the voice changer ahead of time (when the voice changer screen opens)."""
        try:
            if model == "Seed-VC":
                if seedvc_installed():
                    self._seedvc(lambda m: None)
            else:
                with self.lock:
                    self._voice_changer(lambda m: None)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()

    def _vc_pitch_plan(self, c, o, voice=None, parts=None):
        """How to move the new voice to the target's natural pitch / intonation (measured once per conversion).

        The converted voice is measured (the voice changer may already have moved it part of the way),
        so only what's still missing is changed."""
        import audiofx
        voice = voice or c["voice"]
        memo = c.setdefault("out_pitch", {})
        if voice not in memo:
            seg = (np.concatenate([c["raw"][s0:e0] for s0, e0 in parts]) if parts else c["raw"][c["a"]:c["b"]])
            memo[voice] = audiofx.f0_stats(seg, REF_SR)
        out, ref = memo[voice], self.voice_pitch(voice)
        if not out or not ref:
            return None
        amt = max(0.0, min(1.0, float(o.get("match_amt", 75)) / 100))
        # most of the way is usually best: the voice changer already moved the voice's tone, and the
        # last few semitones are where a voice starts to sound cartoonish (mousey or boomy)
        semis = float(np.clip(12 * np.log2(ref[0] / out[0]), -12, 12)) * amt if o["match"] else 0.0
        semis = float(np.clip(semis, -9, 9))
        factor = float(np.clip(ref[1] / out[1], 0.5, 2.0)) if o["style"] and out[1] > 0.3 else 1.0
        factor = 1 + (factor - 1) * amt
        if abs(semis) < 0.4:
            semis = 0.0
        if abs(factor - 1) < 0.08:
            factor = 1.0
        plan = {"semis": semis, "factor": factor, "median": out[0], "from": out[0], "to": ref[0]}
        if not c.get("plan"):
            c["plan"] = plan
        return plan if (semis or factor != 1.0) else None

    def _vc_render(self, c, opts, window=None):
        """The new voice (see _vc_render_voice), with the clip's music and sounds back on top when kept."""
        import audiofx
        out = self._vc_render_voice(c, opts, window)
        bg = c.get("bg")
        if bg is None:
            return out
        o = {**self.VC_DEFAULTS, **(opts or {})}
        if window:
            a, b = max(c["a"], window[0]), min(c["b"], window[1])
            seg_bg, seg_voc = bg[a:b], c["orig"][a:b]
        else:
            seg_bg, seg_voc = bg, c["orig"]
        n = min(len(out), len(seg_bg))
        # the background keeps its place next to the voice: scaled like the voice was
        lv, lo = audiofx.measure_lufs(out[:n], REF_SR), audiofx.measure_lufs(seg_voc[:n], REF_SR)
        g = float(10 ** (min(12.0, lv - lo) / 20)) if lv is not None and lo is not None else 1.0
        g *= float(10 ** (float(o.get("bg_level", 0)) / 20))
        mixed = out.copy()
        mixed[:n] = out[:n] + seg_bg[:n] * g
        return audiofx.smooth_limit(mixed.astype(np.float32), REF_SR, -1.0)

    def _vc_render_voice(self, c, opts, window=None):
        """The quick part: pitch, tone, strength, effect, enhance and volume on top of the new voice.

        window: (a, b) samples to render only a bit (previews). Returns mono audio at REF_SR.
        """
        import audiofx

        o = {**self.VC_DEFAULTS, **(opts or {})}
        a, b = c["a"], c["b"]
        if window:
            a, b = max(a, window[0]), min(b, window[1])
        sr = REF_SR
        v = audiofx.declick(c["raw"][a:b].copy(), sr)
        c["plan"] = {}
        if (o["match"] or o["style"]) and c.get("spans"):
            # each person's new voice moved to that voice's own natural pitch
            for to in sorted({sp[2] for sp in c["spans"]}):
                parts = [(s0, e0) for s0, e0, t in c["spans"] if t == to]
                m = self._vc_pitch_plan(c, o, to, parts)
                if not m:
                    continue
                for s0, e0 in parts:
                    s1, e1 = max(a, s0), min(b, e0)
                    if e1 - s1 > 64:
                        v[s1 - a:e1 - a] = audiofx.psola(v[s1 - a:e1 - a], sr, m["semis"], m["factor"], m["median"],
                                                         track=self._vc_track(c, s1, e1, m["median"]))[: e1 - s1]
        elif o["match"] or o["style"]:
            m = self._vc_pitch_plan(c, o)
            if m:
                v = audiofx.psola(v, sr, m["semis"], m["factor"], m["median"],
                                  track=self._vc_track(c, a, b, m["median"]))[: b - a]
        if abs(o["pitch"]) > 0.01:   # the Pitch knob: pitch only, the voice's tone stays (no chipmunk)
            v = audiofx.psola(v, sr, float(o["pitch"]))[: b - a]
        if abs(float(o.get("body", 0))) > 0.05:   # Body: bigger (+) or smaller (-), the pitch stays
            v = audiofx.body_shift(v, sr, -float(o["body"]))[: b - a]
        # Clarity: where the original was clear, the new voice is too (both are in step)
        mk = c["mask"][a:b] if c.get("mask") is not None else None
        voices_used = sorted({sp[2] for sp in c["spans"]}) if c.get("spans") else [c["voice"]]
        # Voice likeness: the target voice's own tone colour (per voice when people get different voices)
        if float(o.get("likeness", 0)) > 1:
            for to in voices_used:
                vm = None
                if c.get("spans"):
                    vm = np.zeros(b - a, np.float32)
                    for s0, e0, t in c["spans"]:
                        if t == to:
                            vm[max(0, s0 - a):max(0, e0 - a)] = 1
                    if not vm.any():
                        continue
                v = audiofx.match_colour(v, sr, self.voice_colour(to), float(o["likeness"]) / 100, vm)[: b - a]
        if float(o.get("clarity", 0)) > 1:
            ref = self.voice_audio(voices_used[0]) if len(voices_used) == 1 else None
            v = audiofx.clarity_match(v, c["voice_in"][a:b], sr, float(o["clarity"]) / 100, mk, ref)[: b - a]
        if float(o.get("crisp", 0)) > 1:
            v = audiofx.crisp_from(v, c["voice_in"][a:b], sr, float(o["crisp"]) / 100, mk)[: b - a]
        if float(o.get("breath", 0)) > 1:
            v = audiofx.breath_hiss(v, sr, float(o["breath"]) / 100, mk)[: b - a]
        if abs(o["tone"]) > 0.01:  # - deeper (more low end, softer highs)  + brighter
            t = float(o["tone"])
            v = audiofx.eq(v, sr, [("low", 220, -1.6 * t), ("high", 3200, 1.6 * t)])
        s = max(0.0, min(1.0, float(o["strength"]) / 100))
        if s < 0.999:  # mix some of the original voice back in (same timing, so it lines up)
            orig = c["voice_in"][a:b]
            lv, lo = audiofx.measure_lufs(v, sr), audiofx.measure_lufs(orig, sr)
            match = 10 ** ((lv - lo) / 20) if lv is not None and lo is not None else 1.0
            v = s * v + (1 - s) * orig * match
        if o["effect"] and o["effect"] != "Natural":
            v = audiofx.apply_preset(v, sr, o["effect"])[: b - a]
            v = np.pad(v, (0, max(0, (b - a) - len(v))))
        if o["enhance"]:
            import librosa

            v2, sr2, _ = audiofx.enhance(v, sr, self.device or "cpu")
            v = librosa.resample(np.asarray(v2, dtype=np.float32), orig_sr=sr2, target_sr=sr) if sr2 != sr else v2
            v = np.pad(np.asarray(v, dtype=np.float32)[: b - a], (0, max(0, (b - a) - len(v))))
        mask = c.get("mask")
        whole = (c["a"], c["b"]) == (0, len(c["orig"])) and mask is None
        # level: -16 LUFS ("even loudness") or the original's own level. When only part of the clip is
        # changed, always match the original there so it blends with the untouched parts.
        orig_part = c["orig"][c["a"]:c["b"]]
        if mask is not None:
            # only some people changed: their new voices at the original's level, everyone else untouched
            m = mask[a:b]
            ramp = np.convolve(m, np.ones(int(0.03 * sr)) / int(0.03 * sr), mode="same").astype(np.float32)
            on = m > 0
            lo = audiofx.measure_lufs(c["orig"][a:b][on], sr) if on.any() else None
            lv = audiofx.measure_lufs(np.asarray(v, dtype=np.float32)[on], sr) if on.any() else None
            if lo is not None and lv is not None:
                g_db = min(12.0, lo - lv + float(o["volume"]))
                pk = float(np.percentile(np.abs(np.asarray(v)[on]), 99.95)) + 1e-9 if on.any() else 1.0
                g_db = min(g_db, 20 * np.log10(0.89 / pk) + 4.0)   # at most 4 dB into the limiter
                v = np.asarray(v, dtype=np.float32) * float(10 ** (g_db / 20))
            mixed = (v * ramp + c["orig"][a:b] * (1 - ramp)).astype(np.float32)
            if c.get("auto_mask") and o["even"] and (c["a"], c["b"]) == (0, len(c["orig"])) and not window:
                mixed = audiofx.safe_loudness(mixed, sr, target_lufs=-16.0 + float(o["volume"]), ceiling_db=-2.0)
            mixed = audiofx.smooth_limit(mixed, sr, -1.0)
            if window:
                return mixed
            out = c["orig"].copy()
            out[a:b] = mixed
            return out.astype(np.float32)
        ol = audiofx.measure_lufs(orig_part, sr)
        target = -16.0 if (o["even"] and whole) or ol is None else min(ol, -12.0)
        v = audiofx.safe_loudness(np.asarray(v, dtype=np.float32), sr, target_lufs=target + float(o["volume"]),
                                  ceiling_db=-2.0)
        if window:
            return v
        out = c["orig"].copy()
        if not whole:  # untouched parts keep the original sound; short crossfades at the edges
            out = audiofx.smooth_limit(out, sr, -2.0)
            f = int(0.03 * sr)
            seg = out[a:b].copy()
            ramp = np.ones(b - a, dtype=np.float32)
            if a > 0:
                ramp[:f] = np.linspace(0, 1, min(f, b - a))[: f]
            if b < len(out):
                ramp[-f:] = np.minimum(ramp[-f:], np.linspace(1, 0, min(f, b - a)))
            out[a:b] = v * ramp + seg * (1 - ramp)
        else:
            out = v
        return out.astype(np.float32)

    def convert_media(self, src, voice, opts=None, out_kind="video", fmt="MP3", progress=None,
                      should_stop=None):
        """Re-voice the speech in `src` (video or audio) as `voice`, with options (see VC_DEFAULTS).

        Timing is kept: each piece goes back where it was, so videos stay in sync.
        out_kind: "video" (MP4 with the new sound) or "audio" (fmt MP3/WAV).
        Returns (output_path, preview_wav_path, notes).
        """
        say = progress or (lambda m: None)
        stop = should_stop or (lambda: False)
        o = {**self.VC_DEFAULTS, **(opts or {})}
        src = Path(src)
        if not self.reference_path(voice).exists():
            raise ValueError(f"Voice “{voice}” is missing.")
        c = self._vc_raw(src, voice, o["clean"], o["start"], o["end"], say, stop, people=o["people"], people_n=o["people_n"],
                         passes=o["passes"], model=o["model"], steps=o["steps"], singing=o["singing"],
                         keep_bg=o["keep_bg"], draft=o["draft"], fp16=o["fp16"],
                         only_speech=o["only_speech"])
        say("Adding the finishing touches…")
        out = self._vc_render(c, o)
        return self._vc_save(c, out, out_kind, fmt, say)

    def compare_convert(self, opts, seconds=5.0):
        """Before / after: a few seconds of the original, a short gap, then the same seconds in the new voice."""
        c = getattr(self, "_vc_cache", None)
        if not c:
            raise ValueError("Convert a clip first.")
        o = {**self.VC_DEFAULTS, **(opts or {})}
        nz = np.flatnonzero(np.abs(c["raw"][c["a"]:c["b"]]) > 1e-4)
        first = c["a"] + (int(nz[0]) if len(nz) else 0)
        win = (max(c["a"], first - int(0.2 * REF_SR)), min(c["b"], first + int(seconds * REF_SR)))
        new = self._vc_render(c, o, window=win)
        import audiofx
        old = (c.get("full") if c.get("full") is not None else c["orig"])[win[0]:win[1]].astype(np.float32)
        lo, ln = audiofx.measure_lufs(old, REF_SR), audiofx.measure_lufs(new, REF_SR)
        if lo is not None and ln is not None:
            old = old * float(10 ** ((ln - lo) / 20))  # the same loudness, so only the voice differs
        gap = np.zeros(int(0.6 * REF_SR), np.float32)
        both = np.concatenate([old, gap, new]).astype(np.float32)
        both = both / max(1.0, float(np.max(np.abs(both))) / 0.95)
        return write_audio(TEMP_DIR / "convert_compare.wav", both, REF_SR)

    def _vc_save(self, c, out, out_kind, fmt, say=None):
        say = say or (lambda m: None)
        src, voice = Path(c["src"]), c["voice"]
        out_kind = "video" if (out_kind == "video" and src.suffix.lower() in VIDEO_TYPES) else "audio"
        preview = write_audio(TEMP_DIR / "convert_result.wav", out, REF_SR)
        base = re.sub(r'[<>:"/\\|?*]+', "_", f"{src.stem} - {voice}")
        notes = []
        if c.get("auto_mask") and c.get("mask") is not None:
            talk = float(c["mask"].sum()) / REF_SR
            notes.append(f"changed the {fmt_secs(talk)} where someone talks, of {fmt_secs(len(c['orig']) / REF_SR)}")
        m = c.get("plan") or {}
        if m.get("semis"):
            notes.append(f"pitch matched: {m['from']:.0f} Hz → {m['to']:.0f} Hz ({m['semis']:+.1f} semitones)")
        if m.get("factor", 1) != 1:
            notes.append(f"intonation {'livelier' if m['factor'] > 1 else 'flatter'} ×{m['factor']:.2f}")
        if (c["a"], c["b"]) != (0, len(c["orig"])):
            notes.append(f"changed {fmt_secs(c['a'] / REF_SR)}–{fmt_secs(c['b'] / REF_SR)}")
        if out_kind == "audio":
            dest = unique_path(OUTPUT_DIR / f"{base}{'.mp3' if fmt.upper() == 'MP3' else '.wav'}")
            write_audio(dest, out, REF_SR)
            return dest, preview, notes
        say("Putting the new voice into the video…")
        dest = unique_path(OUTPUT_DIR / f"{base}.mp4")
        mux_audio(src, preview, dest)
        return dest, preview, notes

    def reapply_convert(self, opts, out_kind="video", fmt="MP3", replace=None):
        """Apply new pitch/tone/effect/volume… to the last conversion without converting again.

        Only for options that don't need converting again (not clean-up or the part to change).
        replace: the previous output file to overwrite (so retries don't pile up).
        """
        c = getattr(self, "_vc_cache", None)
        if not c:
            raise ValueError("Convert a clip first.")
        o = {**self.VC_DEFAULTS, **(opts or {})}
        if (bool(o["clean"]) != c["key"][5] or (o["start"], o["end"]) != c["key"][6:8]
                or self._vc_key_tail(o) != tuple(c["key"][8:17])):
            raise ValueError("Clean-up, who gets changed, the model, the extra pass, keeping the background and the "
                             "part to change need a new CONVERT.")
        out = self._vc_render(c, o)
        if replace and Path(replace).exists():
            Path(replace).unlink(missing_ok=True)
        return self._vc_save(c, out, out_kind, fmt)

    def preview_convert(self, src, voice, opts=None, seconds=10.0, progress=None, should_stop=None):
        """Convert just a few seconds (from the start of the part to change) to try settings."""
        o = {**self.VC_DEFAULTS, **(opts or {}), "draft": True}   # ▶ Try it is always quick
        say = progress or (lambda m: None)
        src = str(Path(src))
        mtime = Path(src).stat().st_mtime if Path(src).exists() else 0

        def fits(c, partial):
            if not c or c["src"] != src or c["voice"] != voice or c["key"][1] != mtime:
                return False
            if c["key"][3:5] != (json.dumps(self.merge_parts(voice)), json.dumps(self.merge_options(voice))):
                return False
            # a final-quality conversion is fine for a quick preview too
            return (c["key"][5] == bool(o["clean"]) and tuple(c["key"][8:15]) == self._vc_key_tail(o)[:7] and c["key"][16:17] == (bool(o["only_speech"]),)
                    and (partial or c["key"][6:8] == (o["start"], o["end"])))
        c = getattr(self, "_vc_cache", None)
        if not fits(c, False):
            c = getattr(self, "_vc_preview_cache", None)
            if not fits(c, True) or c["key"][6] != (o["start"] or 0.0):
                start = o["start"] or 0.0
                # convert a little more than needed (talking may start a bit in)
                end = start + seconds + 20
                if o["end"] is not None:
                    end = min(o["end"], end)
                full = getattr(self, "_vc_cache", None)
                c = self._vc_raw(src, voice, o["clean"], start, end, say, should_stop, people=o["people"], people_n=o["people_n"],
                                 passes=o["passes"], model=o["model"], steps=o["steps"], singing=o["singing"],
                                 keep_bg=o["keep_bg"], draft=True, fp16=o["fp16"],
                                 only_speech=o["only_speech"])
                self._vc_cache = full  # a partial conversion: keep the last full one for "Apply"
                self._vc_preview_cache = c
        nz = np.flatnonzero(np.abs(c["raw"][c["a"]:c["b"]]) > 1e-4)
        first = c["a"] + (int(nz[0]) if len(nz) else 0)
        win = (max(c["a"], first - int(0.2 * REF_SR)), first + int(seconds * REF_SR))
        v = self._vc_render(c, o, window=win)
        return write_audio(TEMP_DIR / "convert_preview.wav", v, REF_SR)

    # ---- preparing voices for Chatterbox / Turbo
    def _ref_for_model(self, voice):
        """Reference file for the current engine (Turbo needs > 5 s, so short clips are looped)."""
        ref = self.reference_path(voice)
        if self.engine_name != "Chatterbox Turbo":
            return ref
        import soundfile as sf
        info = sf.info(str(ref))
        if info.duration > TURBO_MIN_REF:
            return ref
        y, sr = sf.read(str(ref), dtype="float32")
        gap = np.zeros(int(0.3 * sr), dtype=np.float32)
        reps = int(np.ceil(TURBO_MIN_REF / max(info.duration, 0.5))) + 1
        looped = np.concatenate([np.concatenate([y, gap])] * reps)
        safe = re.sub(r"[^\w]+", "_", voice)  # (Python 3.11: no backslashes inside f-string braces)
        out = TEMP_DIR / f"turbo_ref_{safe}.wav"
        sf.write(out, looped, sr)
        return out

    def _prepare(self, voice, exag):
        ref = str(self._ref_for_model(voice))
        if self.engine_name == "Chatterbox Turbo":
            self.model.prepare_conditionals(ref)
        else:
            self.model.prepare_conditionals(ref, exaggeration=exag)
        return self.model.conds

    @staticmethod
    def _blend(tensors_weights):
        """Weighted average of speaker fingerprints, keeping their usual size."""
        import torch

        ref = tensors_weights[0][0]
        arrays = [(t.detach().float().cpu().numpy(), float(w)) for t, w in tensors_weights]
        acc = sum(a * w for a, w in arrays)
        target = np.mean([np.linalg.norm(a, axis=-1, keepdims=True) for a, _ in arrays], axis=0)
        acc = acc / np.maximum(np.linalg.norm(acc, axis=-1, keepdims=True), 1e-8) * target
        return torch.from_numpy(acc.astype(np.float32)).to(dtype=ref.dtype, device=ref.device)

    def _merged_conds(self, parts, exag, options=None):
        parts = self._normalize_parts(parts)
        opts = self._clean_options(options)
        main_name = self._main_part(parts, opts)
        prepared = [(p["weight"], self._prepare(p["voice"], exag), p["voice"]) for p in parts]
        main = next(c for _, c, v in prepared if v == main_name)  # keeps its speaking sample (rhythm, texture)
        t3 = copy.copy(main.t3)
        if opts["blend_accent"]:  # how they talk: accent, delivery
            t3.speaker_emb = self._blend([(c.t3.speaker_emb, w) for w, c, _ in prepared])
        gen = dict(main.gen)
        if opts["blend_tone"] and all("embedding" in c.gen for _, c, _ in prepared):  # the sound of the voice
            gen["embedding"] = self._blend([(c.gen["embedding"], w) for w, c, _ in prepared])
        return type(main)(t3, gen)

    def _use_voice(self, voice, exag):
        exag_key = exag if self.engine_name == "Chatterbox" else 0
        parts = self.merge_parts(voice)
        members = tuple(p["voice"] for p in parts) if parts else ()
        opts = self.merge_options(voice) if parts else None
        key = (self.engine_name, voice, exag_key, *members, json.dumps(opts, sort_keys=True))
        if key not in self._conds:
            self._conds[key] = self._merged_conds(parts, exag, opts) if parts else self._prepare(voice, exag)
        self.model.conds = self._conds[key]

    # ------------------------------------------------------------ text
    @staticmethod
    def split_text(text, max_chars=MAX_CHUNK_CHARS):
        text = re.sub(r"\s+", " ", (text or "").strip())
        if not text:
            return []
        chunks, cur = [], ""
        for s in re.split(r"(?<=[.!?…])\s+", text):
            parts = [s] if len(s) <= max_chars else re.split(r"(?<=[,;:])\s+", s)
            for part in parts:
                while len(part) > max_chars:
                    cut = part.rfind(" ", 0, max_chars)
                    cut = cut if cut > 0 else max_chars
                    if cur:
                        chunks.append(cur)
                        cur = ""
                    chunks.append(part[:cut].strip())
                    part = part[cut:].strip()
                if len(cur) + len(part) + 1 <= max_chars:
                    cur = f"{cur} {part}".strip()
                else:
                    if cur:
                        chunks.append(cur)
                    cur = part
        if cur:
            chunks.append(cur)
        return [c for c in chunks if c]

    # ------------------------------------------------------------ script
    def parse_script(self, text, default_voice):
        """Split text into [(voice, text)] using [Name] tags at line starts.

        Lines without a tag keep the previous speaker (the selected voice at the start).
        """
        voices = {v.lower(): v for v in self.list_voices()}
        segments, unknown, current = [], [], default_voice
        for line in (text or "").splitlines():
            m = TAG_RE.match(line)
            if m and not (m.group(1).strip().lower() in SOUND_TAGS and m.group(1).strip().lower() not in voices):
                tag = m.group(1).strip()
                current = voices.get(tag.lower())
                if current is None:
                    unknown.append(tag)
                    current = default_voice
                line = m.group(2)
            if not line.strip():
                continue
            if segments and segments[-1][0] == current:
                segments[-1] = (current, segments[-1][1] + "\n" + line)
            else:
                segments.append((current, line))
        if unknown:
            names = ", ".join(sorted(set(unknown)))
            have = ", ".join(self.list_voices()) or "none yet"
            raise ValueError(f"These names in [brackets] aren't saved voices: {names}\n\nYour voices: {have}")
        return segments

    # ------------------------------------------------------------ speech
    def _generate(self, voice, text, style, pron=None):
        """Make one line of speech. Returns mono float32 audio at self.sr (used by the voice server too)."""
        with self.lock:
            self.ensure_loaded()
            audio, sr = self._generate_raw(voice, text, style, pron)
            return self._to_sr(audio, sr, self.sr)

    def _generate_raw(self, voice, text, style, pron=None):
        exag, cfg, temp = STYLES.get(style, STYLES["Normal"])
        text = apply_pronunciations(text, pron)
        if self.engine_name == "Qwen3-TTS":
            spoken = strip_sound_tags(text)
            if not spoken:
                return np.zeros(int(self.sr * 0.4), dtype=np.float32), self.sr
            parts = self.merge_parts(voice)
            # Qwen can't merge: it uses the main (strongest) voice
            base = self._main_part(self._normalize_parts(parts), self.merge_options(voice)) if parts else voice
            out = TEMP_DIR / "qwen_line.wav"
            return self.qwen.generate(spoken, self.reference_path(base), self.transcript(base), temp, out)

        import torch

        self._use_voice(voice, exag)
        with torch.inference_mode():
            if self.engine_name == "Chatterbox Turbo":
                return self._turbo_say(text, temp)
            else:
                spoken = strip_sound_tags(text)
                if not spoken:
                    return np.zeros(int(self.model.sr * 0.4), dtype=np.float32), self.model.sr
                wav = self.model.generate(spoken, exaggeration=exag, cfg_weight=cfg, temperature=temp)
        return wav.squeeze(0).detach().cpu().numpy().astype(np.float32), self.model.sr

    # Chatterbox Turbo writes speech step by step and sometimes doesn't stop at the end of
    # the text: it says the sentence again ("restarts") until it runs out of room. So Turbo
    # gets one sentence (or a short group) at a time, and each result is checked against
    # how long those words can take to say: too long = it looped -> try again more strictly,
    # and if that's still too long, keep only the part that fits.
    TURBO_PIECE = 160

    @staticmethod
    def _turbo_pieces(text):
        sents = [x.strip() for x in re.findall(r"[^.!?…]+(?:[.!?…]+[\"')\]]*|$)", text) if x.strip()]
        out = []
        for st in sents:
            if out and len(out[-1]) + len(st) < Engine.TURBO_PIECE:
                out[-1] += " " + st
            else:
                out.append(st)
        return out or [text]

    @staticmethod
    def _turbo_max_seconds(text):
        tags = len(SOUND_TAG_RE.findall(text))
        words = strip_sound_tags(text)
        return 1.0 + 0.1 * len(words) + 1.5 * tags   # ~10 characters a second is already slow speech

    def _turbo_say(self, text, temp):
        sr = self.model.sr
        parts = []
        for piece in self._turbo_pieces(text):
            limit = self._turbo_max_seconds(piece)
            best = None
            for attempt, (t, rep) in enumerate([(temp, 1.2), (min(temp, 0.6), 1.4), (0.5, 1.6)]):
                wav = self.model.generate(piece, temperature=t, repetition_penalty=rep)
                a = wav.squeeze(0).detach().cpu().numpy().astype(np.float32)
                if best is None or len(a) < len(best):
                    best = a
                if len(a) / sr <= limit:
                    break
                print(f"[turbo] looped ({len(a) / sr:.1f}s for {len(piece)} characters), trying again ({attempt + 1})")
            if len(best) / sr > limit:   # still too long: keep the part that fits, with a short fade
                keep = int(limit * sr)
                fade = min(int(0.08 * sr), keep)
                best = best[:keep].copy()
                best[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
            parts += [best, np.zeros(int(0.12 * sr), dtype=np.float32)]
        return np.concatenate(parts[:-1]) if parts else np.zeros(int(0.4 * sr), dtype=np.float32), sr

    @staticmethod
    def _to_sr(audio, sr, target):
        if sr == target:
            return audio
        import librosa
        return librosa.resample(audio, orig_sr=sr, target_sr=target).astype(np.float32)

    def make_take(self, voice, text, style="Normal", on_progress=None, should_stop=None):
        """Generate every line. Returns a Take (dict) or None if stopped."""
        self.ensure_loaded()
        segments = self.parse_script(text, voice)
        for v, _ in segments:
            if not v or not self.reference_path(v).exists():
                raise ValueError(f"Voice '{v}' is missing. Pick or make a voice first.")
            for p in self.merge_parts(v) or []:
                if not self.reference_path(p["voice"]).exists():
                    raise ValueError(f"The merged voice “{v}” uses “{p['voice']}”, which was deleted.")
        jobs = [{"voice": v, "text": c} for v, seg in segments for c in self.split_text(seg)]
        if not jobs:
            raise ValueError("Type something for the voice to say.")
        pron = load_pronunciations()
        for i, job in enumerate(jobs):
            if should_stop and should_stop():
                return None
            if on_progress:
                on_progress(i, len(jobs), job["voice"])
            job["audio"] = self._generate(job["voice"], job["text"], style, pron)
        sr = self.sr
        if on_progress:
            on_progress(len(jobs), len(jobs), None)
        speakers = list(dict.fromkeys(j["voice"] for j in jobs))
        who = speakers[0] if len(speakers) == 1 else "+".join(speakers)[:40]
        slug = re.sub(r"[^\w]+", "_", strip_sound_tags(jobs[0]["text"])[:30]).strip("_") or "speech"
        return {"lines": jobs, "style": style, "sr": sr, "engine": self.engine_name,
                "name": f"{who}_{time.strftime('%Y%m%d-%H%M%S')}_{slug}"}

    def redo_line(self, take, index, new_text=None):
        """Regenerate one line (optionally with new wording). Every try sounds a bit different."""
        line = take["lines"][index]
        if new_text is not None and new_text.strip():
            line["text"] = re.sub(r"\s+", " ", new_text.strip())
        line["audio"] = self._to_sr(self._generate(line["voice"], line["text"], take["style"]), self.sr, take["sr"])
        return line

    def say(self, voice, text, style="Normal"):
        """Quick one-off line (for previews). Returns a WAV path."""
        audio = self._generate(voice, text, style)
        return write_audio(TEMP_DIR / "preview.wav", audio, self.sr)

    def preview_merge(self, parts, text, style="Normal", options=None):
        self.ensure_loaded()
        if self.qwen is not None or self.model is None:
            raise RuntimeError("Merging works with the Chatterbox and Chatterbox Turbo engines. "
                               "Switch engine to preview a merge.")
        import torch

        exag, cfg, temp = STYLES.get(style, STYLES["Normal"])
        with self.lock, torch.inference_mode():
            self.model.conds = self._merged_conds(parts, exag, options)
            if self.engine_name == "Chatterbox Turbo":
                wav = self.model.generate(apply_pronunciations(text), temperature=temp)
            else:
                wav = self.model.generate(strip_sound_tags(apply_pronunciations(text)),
                                          exaggeration=exag, cfg_weight=cfg, temperature=temp)
        return write_audio(TEMP_DIR / "merge_preview.wav", wav.squeeze(0).detach().cpu().numpy(), self.model.sr)

    @staticmethod
    def assemble(take, only=None, with_times=False):
        sr = take["sr"]
        lines = take["lines"] if only is None else [take["lines"][only]]
        pause = np.zeros(int(sr * 0.25), dtype=np.float32)
        speaker_pause = np.zeros(int(sr * 0.45), dtype=np.float32)
        parts, times, t = [], [], 0.0
        for i, line in enumerate(lines):
            dur = len(line["audio"]) / sr
            times.append((t, t + dur, line["text"]))
            parts.append(line["audio"])
            t += dur
            if i < len(lines) - 1:
                gap = speaker_pause if lines[i + 1]["voice"] != line["voice"] else pause
                parts.append(gap)
                t += len(gap) / sr
        audio = np.concatenate(parts)
        return (audio, times) if with_times else audio

    def render(self, take, fx, fmt="MP3", only=None, subtitles=False):
        """Apply the sound chain and write files.

        Full take -> (play_wav, saved_file, notes). Single line (only=i) -> (play_wav, None, notes).
        With subtitles=True an .srt file is written next to the saved file.
        """
        import audiofx

        raw, times = self.assemble(take, only, with_times=True)
        audio, sr, notes = audiofx.process(raw, take["sr"], fx, self.device or "cpu")
        if only is not None:
            return write_audio(TEMP_DIR / "line.wav", audio, sr), None, notes
        play = write_audio(TEMP_DIR / "last.wav", audio, sr)
        ext = ".mp3" if fmt.upper() == "MP3" else ".wav"
        saved = write_audio(OUTPUT_DIR / f"{take['name']}{ext}", audio, sr)
        srt_path = saved.with_suffix(".srt")
        if subtitles:
            speed = float((fx or {}).get("speed", 1.0) or 1.0)
            srt_path.write_text(build_srt(times, speed), encoding="utf-8")
            notes.append("subtitles saved")
        elif srt_path.exists():
            srt_path.unlink()  # don't leave out-of-date subtitles next to a re-rendered file
        return play, saved, notes
