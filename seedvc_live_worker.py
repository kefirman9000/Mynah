"""Live voice helper for Mynah: your voice in, another voice out, while you talk. No text in between.

Runs inside .venv-seedvc with the Seed-VC code in the seed-vc folder (install-seedvc.bat sets both up).
Uses Seed-VC's small real-time model, the same way as its own real-time-gui.py.

Protocol: a JSON line, followed by `bytes` bytes of sound (float32, mono) when it says so. Both ways.
  -> {"cmd": "open", "key": "...", "bytes": N, "steps": 6, "cfg": 0.7, "prompt": 5.0, "block": 12}  + voice at 22050 Hz
  <- {"stage": "..."} (any number of these)   then   {"ok": true, "block": 11520, "ms": 90, "delay": 100}
  -> {"cmd": "audio", "bytes": N}  + one block at 48000 Hz
  <- {"ok": true, "bytes": N, "ms": 85}  + one block at 48000 Hz
  -> {"cmd": "voice", "key": "...", "prompt": 5.0, "use": true, "bytes": N}  + voice at 22050 Hz (N may be 0 if
     that key was prepared before)  prepares another voice; "use" switches to it from the next block
  <- {"ok": true, "need": false}   ("need": true: send its recording, it wasn't prepared)
  -> {"cmd": "set", "gate": -45 | null, "hold": 240, "steps": 6, "cfg": 0.7}   any of them, while live
  <- {"ok": true}
  -> {"cmd": "quit"}
"""

import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = HERE / "seed-vc"
MAX_BLOCK = 40      # frames of 20 ms: past 0.8 s it's no longer "live"


def tune(model, stream, req):
    """Settings that can change while talking."""
    if "steps" in req:
        model.steps = int(min(30, max(1, int(req["steps"]))))
    if "cfg" in req:
        model.cfg = float(min(1.0, max(0.0, float(req["cfg"]))))
    if stream is not None:
        if "gate" in req:
            stream.gate_db = None if req["gate"] is None else float(min(-5.0, max(-90.0, float(req["gate"]))))
        if "hold" in req:
            stream.hold = int(min(100, max(0, round(float(req["hold"]) / 20))))


class TooSlow(RuntimeError):
    pass


class LiveModel:
    """Seed-VC's real-time model (seed-uvit-tat-xlsr-tiny)."""

    def __init__(self, device, say=lambda m: None):
        import torch
        import yaml
        from hf_utils import load_custom_model_from_hf
        from modules.audio import mel_spectrogram
        from modules.campplus.DTDNN import CAMPPlus
        from modules.commons import build_model, load_checkpoint, recursive_munch
        from modules.hifigan.f0_predictor import ConvRNNF0Predictor
        from modules.hifigan.generator import HiFTGenerator
        from transformers import Wav2Vec2Model

        self.torch, self.dev = torch, torch.device(device)
        self.half = self.dev.type == "cuda"
        say("Loading the live voice model (the first time, it downloads about 1.5 GB)…")
        ckpt, cfg_path = load_custom_model_from_hf("Plachta/Seed-VC", "DiT_uvit_tat_xlsr_ema.pth",
                                                   "config_dit_mel_seed_uvit_xlsr_tiny.yml")
        cfg = yaml.safe_load(Path(cfg_path).read_text(encoding="utf-8"))
        params = recursive_munch(cfg["model_params"])
        params.dit_type = "DiT"
        model = build_model(params, stage="DiT")
        model, _, _, _ = load_checkpoint(model, None, ckpt, load_only_params=True, ignore_modules=[], is_distributed=False)
        for k in model:
            model[k].eval().to(self.dev)
        model.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=8192)
        self.model = model

        style = CAMPPlus(feat_dim=80, embedding_size=192)
        style.load_state_dict(torch.load(load_custom_model_from_hf("funasr/campplus", "campplus_cn_common.bin", None),
                                         map_location="cpu"))
        self.style_model = style.eval().to(self.dev)

        hc = yaml.safe_load(Path("configs/hifigan.yml").read_text(encoding="utf-8"))
        voc = HiFTGenerator(**hc["hift"], f0_predictor=ConvRNNF0Predictor(**hc["f0_predictor"]))
        voc.load_state_dict(torch.load(load_custom_model_from_hf("FunAudioLLM/CosyVoice-300M", "hift.pt", None),
                                       map_location="cpu"))
        self.vocoder = voc.eval().to(self.dev)

        say("Loading the live speech model…")
        tok = params.speech_tokenizer
        w2v = Wav2Vec2Model.from_pretrained(tok.name)
        w2v.encoder.layers = w2v.encoder.layers[: tok.output_layer]
        w2v = w2v.eval().to(self.dev)
        self.w2v = w2v.half() if self.half else w2v

        sp = cfg["preprocess_params"]["spect_params"]
        self.sr, self.hop = int(cfg["preprocess_params"]["sr"]), int(sp["hop_length"])
        fmax = sp.get("fmax", "None")
        self.mel = lambda x: mel_spectrogram(x, n_fft=sp["n_fft"], win_size=sp["win_length"], hop_size=self.hop,
                                             num_mels=sp["n_mels"], sampling_rate=self.sr, fmin=sp.get("fmin", 0),
                                             fmax=None if fmax == "None" else 8000, center=False)
        self.key = None
        self.voices = {}    # key -> (style, ref_mel, ref_cond), ready to switch to
        self.steps, self.cfg = 6, 0.7

    def content(self, x):
        """What is being said and how (not who), 50 times a second."""
        x = (x - x.mean()) / self.torch.sqrt(x.var(unbiased=False) + 1e-7)
        return self.w2v((x.half() if self.half else x)[None]).last_hidden_state.float()

    KEEP = 12   # voices kept ready for quick switching

    def use(self, key):
        """Switch to a voice prepared before. False if it isn't."""
        v = self.voices.get(key)
        if v is None:
            return False
        self.voices[key] = self.voices.pop(key)     # most recently used last
        self.style, self.ref_mel, self.ref_cond = v
        self.key = key
        return True

    def set_voice(self, ref, key, switch=True):
        """ref: the new voice at self.sr. Prepares it (once) and, if switch, uses it."""
        if key in self.voices:
            if switch:
                self.use(key)
            return
        keep = (self.style, self.ref_mel, self.ref_cond, self.key) if self.key else None
        import torchaudio.compliance.kaldi as kaldi
        from scipy.signal import resample_poly
        torch = self.torch
        g = math.gcd(self.sr, 16000)
        r16 = resample_poly(ref, 16000 // g, self.sr // g).astype("float32")
        with torch.inference_mode():
            wav = torch.from_numpy(ref).to(self.dev)
            w16 = torch.from_numpy(r16).to(self.dev)
            feat = kaldi.fbank(w16[None], num_mel_bins=80, dither=0, sample_frequency=16000)
            self.style = self.style_model((feat - feat.mean(dim=0, keepdim=True))[None])
            self.ref_mel = self.mel(wav[None])
            n = torch.LongTensor([self.ref_mel.size(2)]).to(self.dev)
            content = self.content(w16)
            if self.half and not bool(torch.isfinite(content).all()):
                self._full()
                content = self.content(w16)
            self.ref_cond = self.model.length_regulator(content, ylens=n, n_quantizers=3, f0=None)[0]
        self.voices[key] = (self.style, self.ref_mel, self.ref_cond)
        while len(self.voices) > self.KEEP:
            del self.voices[next(k for k in self.voices if k not in (key, keep and keep[3]))]
        self.key = key
        if not switch and keep:
            self.style, self.ref_mel, self.ref_cond, self.key = keep

    def _full(self):
        """Half precision went wrong on this card: full precision from now on (a bit slower)."""
        print("[live] half precision failed, using full precision")
        self.half = False
        self.w2v = self.w2v.float()

    CE_ONLY = 100   # frames (2 s) only the speech model hears; the voice model gets the last part

    def convert(self, x16, frames, tail):
        torch = self.torch
        with torch.inference_mode():
            s = self.content(torch.from_numpy(x16).to(self.dev))[:, self.CE_ONLY:]
            total = len(x16) // 320 - self.CE_ONLY
            n = torch.LongTensor([total * self.sr // 50 // self.hop]).to(self.dev)
            cond = self.model.length_regulator(s, ylens=n, n_quantizers=3, f0=None)[0]
            mu = torch.cat([self.ref_cond, cond], dim=1)
            mel = self._mel(mu)
            if self.half and not bool(torch.isfinite(mel).all()):
                self._full()
                return self.convert(x16, frames, tail)      # from the start: the speech part may be broken too
            wav = self.vocoder(mel.float()).reshape(-1)
            # count from the end: `tail` frames of future, then the part we want
            out_n, tail_n = frames * self.sr // 50, tail * self.sr // 50
            return wav[len(wav) - out_n - tail_n: len(wav) - tail_n].float().cpu().numpy()

    def _mel(self, mu):
        torch = self.torch
        with torch.autocast(device_type=self.dev.type, dtype=torch.float16, enabled=self.half):
            out = self.model.cfm.inference(mu, torch.LongTensor([mu.size(1)]).to(self.dev), self.ref_mel, self.style, None,
                                           n_timesteps=self.steps, inference_cfg_rate=self.cfg)
        return out[:, :, self.ref_mel.size(-1):]


def trim_ref(y, sr, seconds):
    """The first `seconds` of actual talking in a voice's recording, at a steady level."""
    import numpy as np
    n = sr // 50
    if len(y) < n * 25:
        raise ValueError("That voice's recording is too short for live use.")
    fr = y[: len(y) // n * n].reshape(-1, n)
    db = 10 * np.log10(np.mean(fr * fr, axis=1) + 1e-10)
    start = int(np.argmax(db > np.max(db) - 30)) * n
    if len(y) - start < sr:
        start = 0
    y = y[start: start + int(sr * seconds)].astype(np.float32)
    rms, peak = float(np.sqrt(np.mean(y * y))), float(np.max(np.abs(y)))
    return y * min(0.08 / max(rms, 1e-5), 0.95 / max(peak, 1e-5))


def pick_block(run, wanted, make):
    """Time the model on this PC, and use blocks it can keep up with (30% to spare)."""
    import numpy as np
    from livestream import LEFT, RIGHT, SEARCH, XFADE
    bf = wanted
    for _ in range(4):
        frames = bf + XFADE + SEARCH
        x = (np.random.default_rng(0).standard_normal((LEFT + frames + RIGHT) * 320) * 0.05).astype(np.float32)
        times = []
        for k in range(5):
            t = time.perf_counter()
            run(x, frames, RIGHT)
            took = time.perf_counter() - t
            times.append(took)
            if k >= 1 and took > 3:
                break       # hopeless, don't make them wait
        took = float(np.median(times[1:]))
        need = math.ceil(took * 1.3 / 0.02)
        if need <= bf:
            return make(bf), took
        bf = need
        if bf > MAX_BLOCK:
            break
    raise TooSlow(f"This PC needs {took:.1f} s for each bit of speech, which is too slow for live. "
                  "Live voice needs an Nvidia graphics card with some free memory. Try ⚡ Quickest, or close "
                  "games and AI models that use the card.")


def main():
    import numpy as np

    # keep the real stdout for Mynah; whatever libraries print goes to the log
    pipe = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    os.environ["TQDM_DISABLE"] = "1"
    inp = sys.stdin.buffer

    def send(obj, data=b""):
        view = memoryview((json.dumps(obj) + "\n").encode() + data)
        while view:
            view = view[pipe.write(view):]

    def body(req):
        n = int(req.get("bytes") or 0)
        data = inp.read(n)
        if len(data) != n:
            raise EOFError
        return np.frombuffer(data, dtype=np.float32).copy()

    sys.path.insert(0, str(HERE))
    os.chdir(SEED)      # Seed-VC finds its configs and checkpoints relative to its own folder
    os.environ.setdefault("HF_HUB_CACHE", str(SEED / "checkpoints" / "hf_cache"))
    sys.path.insert(0, str(SEED))
    model = stream = None
    while True:
        line = inp.readline()
        if not line:
            break
        try:
            req = json.loads(line)
            cmd = req["cmd"]
        except (ValueError, KeyError, TypeError):
            continue
        if cmd == "quit":
            break
        try:
            data = body(req)
            if cmd == "open":
                import torch

                from livestream import DELAY_MS, VoiceStream
                stream = None
                if model is None:
                    want = sys.argv[1] if len(sys.argv) > 1 else "auto"
                    dev = want if want in ("cuda", "cpu") else ("cuda" if torch.cuda.is_available() else "cpu")
                    model = LiveModel(dev, lambda m: send({"stage": m}))
                send({"stage": "Getting the voice ready…"})
                tune(model, None, {"steps": req.get("steps", 6), "cfg": req.get("cfg", 0.7)})
                secs = float(req.get("prompt", 5))
                model.set_voice(trim_ref(data, model.sr, secs), f"{req.get('key')}|{secs}")
                stream, took = pick_block(model.convert, int(req.get("block", 12)),
                                          lambda bf: VoiceStream(model.convert, bf))
                tune(model, stream, {k: req[k] for k in ("gate", "hold") if k in req})
                send({"ok": True, "block": stream.block, "ms": round(took * 1000), "delay": DELAY_MS, "device": str(model.dev)})
            elif cmd == "audio":
                if stream is None:
                    raise RuntimeError("Live voice isn't started.")
                t = time.perf_counter()
                out = stream.push(data).astype("<f4").tobytes()
                send({"ok": True, "bytes": len(out), "ms": round((time.perf_counter() - t) * 1000),
                      "db": round(stream.last_db, 1), "thr": round(stream.threshold(), 1), "talk": not stream.skipped}, out)
            elif cmd == "voice":
                if model is None:
                    raise RuntimeError("Live voice isn't started.")
                secs = float(req.get("prompt", 5))
                key, switch = f"{req.get('key')}|{secs}", bool(req.get("use", True))
                if key in model.voices:
                    model.set_voice(None, key, switch)
                elif not len(data):
                    send({"ok": True, "need": True})
                    continue
                else:
                    model.set_voice(trim_ref(data, model.sr, secs), key, switch)
                send({"ok": True, "need": False})
            elif cmd == "set":
                tune(model, stream, req) if model is not None else None
                send({"ok": True})
            else:
                send({"ok": False, "error": f"unknown command {cmd}"})
        except EOFError:
            break
        except TooSlow as e:
            send({"ok": False, "error": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            msg = "Not enough graphics memory for live voice. Close a big AI model or a game, then try again." \
                if "out of memory" in str(e).lower() else f"{type(e).__name__}: {e}"
            send({"ok": False, "error": msg})


if __name__ == "__main__":
    main()
