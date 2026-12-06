"""Mynah engine: saving voices and turning text into speech (Chatterbox TTS)."""

import json
import re
import shutil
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

    # ------------------------------------------------------------ model
    def load(self):
        import torch
        from chatterbox.tts import ChatterboxTTS

        device = "cpu"
        if torch.cuda.is_available():
            try:
                torch.zeros(1, device="cuda").add_(1)
                device = "cuda"
            except Exception:  # noqa: BLE001
                device = "cpu"
        self.device = device
        self.model = ChatterboxTTS.from_pretrained(device=device)
        return device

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

    def create_voice(self, name, paths):
        """Trim, join and save the clips. Returns seconds of reference audio."""
        import librosa
        import soundfile as sf

        name = self.clean_name(name)
        if not name:
            raise ValueError("Please type a name for the voice.")
        vdir = VOICES_DIR / name
        samples_dir = vdir / "samples"
        samples_dir.mkdir(parents=True, exist_ok=True)

        gap = np.zeros(int(0.25 * REF_SR), dtype=np.float32)
        pieces, total = [], 0.0
        for i, p in enumerate(paths):
            try:
                y, _ = librosa.load(str(p), sr=REF_SR, mono=True)
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"Couldn't open {Path(p).name}.\n\n{e}") from e
            y, _ = librosa.effects.trim(y, top_db=35)
            if len(y) < REF_SR * 0.5:
                continue
            shutil.copy(p, samples_dir / f"{i + 1:02d}{Path(p).suffix}")
            pieces += [y, gap]
            total += len(y) / REF_SR
            if total >= MAX_REF_SECONDS:
                break
        if not pieces:
            shutil.rmtree(vdir, ignore_errors=True)
            raise ValueError("Those files had no usable speech (each needs at least half a second).")

        ref = np.concatenate(pieces)[: int(MAX_REF_SECONDS * REF_SR)]
        ref = (ref / (float(np.max(np.abs(ref))) or 1.0) * 0.95).astype(np.float32)
        sf.write(vdir / "reference.wav", ref, REF_SR)
        secs = len(ref) / REF_SR
        (vdir / "info.json").write_text(json.dumps(
            {"name": name, "files": len(paths), "seconds": round(secs, 1),
             "created": time.strftime("%Y-%m-%d %H:%M")}, indent=2))
        self._forget(name)
        return name, secs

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
    def speak(self, voice, text, style="Normal", fmt="WAV", on_progress=None, should_stop=None):
        """Generate speech. Returns (wav_path_for_playback, saved_path), or None if stopped."""
        import torch

        if self.model is None:
            raise RuntimeError("The voice engine is still loading.")
        segments = self.parse_script(text, voice)
        if not segments:
            raise ValueError("Type something for the voice to say.")
        for v, _ in segments:
            if not v or not self.reference_path(v).exists():
                raise ValueError(f"Voice '{v}' is missing. Pick or make a voice first.")

        exag, cfg, temp = STYLES.get(style, STYLES["Normal"])
        jobs = [(v, c) for v, seg in segments for c in self.split_text(seg)]
        if not jobs:
            raise ValueError("Type something for the voice to say.")

        sr = self.model.sr
        pause = np.zeros(int(sr * 0.25), dtype=np.float32)
        speaker_pause = np.zeros(int(sr * 0.45), dtype=np.float32)
        audio = []
        for i, (v, chunk) in enumerate(jobs):
            if should_stop and should_stop():
                return None
            if on_progress:
                on_progress(i, len(jobs), v)
            self._use_voice(v, exag)
            with torch.inference_mode():
                wav = self.model.generate(chunk, exaggeration=exag, cfg_weight=cfg, temperature=temp)
            audio.append(wav.squeeze(0).detach().cpu().numpy().astype(np.float32))
            if i < len(jobs) - 1:
                audio.append(speaker_pause if jobs[i + 1][0] != v else pause)
        if on_progress:
            on_progress(len(jobs), len(jobs), None)

        out = np.concatenate(audio)
        first_text = jobs[0][1]
        speakers = list(dict.fromkeys(v for v, _ in jobs))
        who = speakers[0] if len(speakers) == 1 else "+".join(speakers)[:40]
        slug = re.sub(r"[^\w]+", "_", first_text[:30]).strip("_") or "speech"
        base = f"{who}_{time.strftime('%Y%m%d-%H%M%S')}_{slug}"
        ext = ".mp3" if fmt.upper() == "MP3" else ".wav"
        if ext == ".wav":
            saved = write_audio(OUTPUT_DIR / f"{base}.wav", out, sr)
            return saved, saved
        play = write_audio(TEMP_DIR / "last.wav", out, sr)
        saved = write_audio(OUTPUT_DIR / f"{base}.mp3", out, sr)
        return play, saved
