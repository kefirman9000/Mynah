"""Mynah engine: saving voices and turning text into speech (Chatterbox TTS)."""

import json
import re
import shutil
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
TEMP_DIR = APP_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)
TAG_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")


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


def convert_audio(src, dest):
    """Copy/convert a finished WAV to WAV or MP3."""
    import soundfile as sf

    data, sr = sf.read(str(src), dtype="float32")
    return write_audio(dest, data, sr)


class Engine:
    def __init__(self):
        self.model = None
        self.device = None
        self._conds = {}   # (voice, exaggeration) -> prepared conditionals
        self.lock = threading.RLock()  # the window and the voice server take turns on the model
        self.prefer = None                 # None (best available) or "cpu"

    # ------------------------------------------------------------ model
    def load(self, prefer=None):
        """Load the voice model. prefer="cpu" keeps it off the graphics card."""
        import torch
        from chatterbox.tts import ChatterboxTTS

        prefer = prefer or self.prefer
        device = "cpu"
        if prefer != "cpu" and torch.cuda.is_available():
            try:
                torch.zeros(1, device="cuda").add_(1)
                device = "cuda"
            except Exception:  # noqa: BLE001
                device = "cpu"
        try:
            self.model = ChatterboxTTS.from_pretrained(device=device)
        except Exception as e:  # noqa: BLE001  - not enough graphics memory: fall back to the processor
            if device != "cuda" or "out of memory" not in str(e).lower():
                raise
            torch.cuda.empty_cache()
            device = "cpu"
            self.model = ChatterboxTTS.from_pretrained(device=device)
        self.device = device
        self._conds = {}
        return device

    @property
    def sr(self):
        """Sample rate of the voice model (Chatterbox makes 24 kHz audio)."""
        m = self.model
        return int(getattr(m, "sr", 24000)) if m is not None else 24000

    def ensure_loaded(self):
        with self.lock:
            if self.model is None:
                self.load()
        return self.device

    def unload(self):
        """Free the voice model's memory (it loads again the next time it's needed)."""
        with self.lock:
            if self.model is None:
                return
            self.model = None
            self._conds = {}
            import gc

            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:  # noqa: BLE001
                pass

    def set_preference(self, prefer):
        """'cuda', 'cpu' or 'auto'. Takes effect the next time the model loads."""
        prefer = prefer if prefer in ("cuda", "cpu") else None
        if prefer != self.prefer:
            self.prefer = prefer
            if self.model is not None and prefer and prefer != self.device:
                self.unload()

    def warm(self, voice, style="Normal"):
        """Load the model and get a voice ready, so the first sentence starts quickly."""
        exag = STYLES.get(style, STYLES["Normal"])[0]
        with self.lock:
            self.ensure_loaded()
            self._use_voice(voice, exag)

    # ------------------------------------------------------------ voices
    @staticmethod
    def list_voices():
        return sorted(p.name for p in VOICES_DIR.iterdir() if (p / "reference.wav").exists())

    @staticmethod
    def clean_name(name):
        name = re.sub(r"[^\w\- ]+", "", (name or "").strip())
        return re.sub(r"\s+", " ", name)[:60]

    @staticmethod
    def reference_path(name):
        return VOICES_DIR / name / "reference.wav"

    def create_voice(self, name, paths, clean=True, progress=None):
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
        samples_dir.mkdir(parents=True, exist_ok=True)

        gap = np.zeros(int(0.25 * REF_SR), dtype=np.float32)
        pieces = []
        for i, p in enumerate(paths):
            say(f"Reading {Path(p).name}…")
            try:
                y, _ = librosa.load(str(p), sr=REF_SR, mono=True)
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"Couldn't open {Path(p).name}.\n\n{e}") from e
            y, _ = librosa.effects.trim(y, top_db=35)
            if len(y) < REF_SR * 0.5:
                continue
            shutil.copy(p, samples_dir / f"{i + 1:02d}{Path(p).suffix}")
            pieces += [y.astype(np.float32), gap]
        if not pieces:
            shutil.rmtree(vdir, ignore_errors=True)
            raise ValueError("Those files had no usable speech (each needs at least half a second).")

        notes = []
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
             "notes": notes, "created": time.strftime("%Y-%m-%d %H:%M")}, indent=2))
        self._forget(name)
        return name, secs, notes

    def delete_voice(self, name):
        shutil.rmtree(VOICES_DIR / name, ignore_errors=True)
        self._forget(name)

    def _forget(self, name):
        for k in [k for k in self._conds if k[0] == name]:
            del self._conds[k]

    def _use_voice(self, voice, exag):
        key = (voice, exag)
        if key not in self._conds:
            self.model.prepare_conditionals(str(self.reference_path(voice)), exaggeration=exag)
            self._conds[key] = self.model.conds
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
            if m:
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
    def _generate(self, voice, text, style):
        import torch

        exag, cfg, temp = STYLES.get(style, STYLES["Normal"])
        with self.lock, torch.inference_mode():
            self.ensure_loaded()
            self._use_voice(voice, exag)
            wav = self.model.generate(text, exaggeration=exag, cfg_weight=cfg, temperature=temp)
        return wav.squeeze(0).detach().cpu().numpy().astype(np.float32)

    def make_take(self, voice, text, style="Normal", on_progress=None, should_stop=None):
        """Generate every line. Returns a Take (dict) or None if stopped."""
        self.ensure_loaded()
        segments = self.parse_script(text, voice)
        for v, _ in segments:
            if not v or not self.reference_path(v).exists():
                raise ValueError(f"Voice '{v}' is missing. Pick or make a voice first.")
        jobs = [{"voice": v, "text": c} for v, seg in segments for c in self.split_text(seg)]
        if not jobs:
            raise ValueError("Type something for the voice to say.")
        for i, job in enumerate(jobs):
            if should_stop and should_stop():
                return None
            if on_progress:
                on_progress(i, len(jobs), job["voice"])
            job["audio"] = self._generate(job["voice"], job["text"], style)
        if on_progress:
            on_progress(len(jobs), len(jobs), None)
        speakers = list(dict.fromkeys(j["voice"] for j in jobs))
        who = speakers[0] if len(speakers) == 1 else "+".join(speakers)[:40]
        slug = re.sub(r"[^\w]+", "_", jobs[0]["text"][:30]).strip("_") or "speech"
        return {"lines": jobs, "style": style, "sr": self.sr,
                "name": f"{who}_{time.strftime('%Y%m%d-%H%M%S')}_{slug}"}

    def redo_line(self, take, index, new_text=None):
        """Regenerate one line (optionally with new wording). Every try sounds a bit different."""
        line = take["lines"][index]
        if new_text is not None and new_text.strip():
            line["text"] = re.sub(r"\s+", " ", new_text.strip())
        line["audio"] = self._generate(line["voice"], line["text"], take["style"])
        return line

    @staticmethod
    def assemble(take, only=None):
        sr = take["sr"]
        lines = take["lines"] if only is None else [take["lines"][only]]
        pause = np.zeros(int(sr * 0.25), dtype=np.float32)
        speaker_pause = np.zeros(int(sr * 0.45), dtype=np.float32)
        parts = []
        for i, line in enumerate(lines):
            parts.append(line["audio"])
            if i < len(lines) - 1:
                parts.append(speaker_pause if lines[i + 1]["voice"] != line["voice"] else pause)
        return np.concatenate(parts)

    def render(self, take, fx, fmt="MP3", only=None):
        """Apply the sound chain and write files.

        Full take -> (play_wav, saved_file, notes). Single line (only=i) -> (play_wav, None, notes).
        """
        import audiofx

        audio, sr, notes = audiofx.process(self.assemble(take, only), take["sr"], fx, self.device or "cpu")
        if only is not None:
            return write_audio(TEMP_DIR / "line.wav", audio, sr), None, notes
        play = write_audio(TEMP_DIR / "last.wav", audio, sr)
        ext = ".mp3" if fmt.upper() == "MP3" else ".wav"
        saved = write_audio(OUTPUT_DIR / f"{take['name']}{ext}", audio, sr)
        return play, saved, notes
