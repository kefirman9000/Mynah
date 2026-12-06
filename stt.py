"""Speech to text for the voice server: turns a recording into words, on this PC.

Uses OpenAI's Whisper through the transformers library Mynah already has, so
nothing new needs installing. The model downloads once (like the voice model):
  - graphics card: whisper-large-v3-turbo (about 1.6 GB, fast and accurate)
  - processor:     whisper-base (small, so it stays quick without a graphics card)
"""

import threading

import numpy as np

GPU_MODEL = "openai/whisper-large-v3-turbo"
CPU_MODEL = "openai/whisper-base"


class Listener:
    def __init__(self):
        self.pipe = None
        self.device = None
        self.lock = threading.Lock()

    def load(self, prefer=None):
        import torch
        from transformers import pipeline

        use_gpu = prefer != "cpu" and torch.cuda.is_available()
        name = GPU_MODEL if use_gpu else CPU_MODEL
        dtype = torch.float16 if use_gpu else torch.float32
        try:
            self.pipe = pipeline("automatic-speech-recognition", model=name, dtype=dtype,
                                 device="cuda:0" if use_gpu else "cpu")
        except TypeError:  # older transformers call it torch_dtype
            self.pipe = pipeline("automatic-speech-recognition", model=name, torch_dtype=dtype,
                                 device="cuda:0" if use_gpu else "cpu")
        self.device = "cuda" if use_gpu else "cpu"

    def transcribe(self, audio, sr, prefer=None, language=None):
        """audio: mono float32 samples at sr Hz. Returns the words as text."""
        audio = np.asarray(audio, dtype=np.float32)
        if sr != 16000:
            import librosa

            audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
        if audio.size < 1600:  # under 0.1 s
            return ""
        peak = float(np.max(np.abs(audio)) or 1.0)
        audio = audio / peak * 0.9
        with self.lock:
            want_cpu = prefer == "cpu"
            if self.pipe is None or (want_cpu and self.device != "cpu"):
                self.unload()
                self.load(prefer)
            kw = {"return_timestamps": audio.size > 16000 * 30}
            gen = {"task": "transcribe"}
            if language:
                gen["language"] = language
            out = self.pipe({"raw": audio, "sampling_rate": 16000}, generate_kwargs=gen, **kw)
        text = (out.get("text") if isinstance(out, dict) else str(out)) or ""
        return text.strip()

    def unload(self):
        if self.pipe is None:
            return
        self.pipe = None
        import gc

        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
