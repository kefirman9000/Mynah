"""Qwen3-TTS helper for Mynah. Runs inside .venv-qwen (its own install, because Qwen3-TTS
needs a different version of the `transformers` library than Chatterbox).

Protocol: one JSON object per line on stdin, one JSON reply per line on stdout.
  -> {"cmd": "gen", "text": ..., "ref": wav path, "ref_text": transcript or "", "temperature": 0.8,
      "language": "Auto", "out": wav path}
  <- {"ok": true, "out": path, "sr": 24000}   or   {"ok": false, "error": "..."}
  -> {"cmd": "quit"}
"""

import json
import sys
import traceback

_out = sys.stdout
sys.stdout = sys.stderr  # anything libraries print goes to the log, not to Mynah


def send(obj):
    _out.write(json.dumps(obj) + "\n")
    _out.flush()


def load_model(model_id, device):
    import torch
    from qwen_tts import Qwen3TTSModel

    kw = {"device_map": "cuda:0" if device == "cuda" else "cpu",
          "dtype": torch.bfloat16 if device == "cuda" else torch.float32}
    try:  # flash-attention isn't available on Windows; the built-in "sdpa" is fast enough
        return Qwen3TTSModel.from_pretrained(model_id, attn_implementation="sdpa", **kw)
    except TypeError:
        return Qwen3TTSModel.from_pretrained(model_id, **kw)


def main():
    model_id, device = sys.argv[1], sys.argv[2]
    try:
        import numpy as np
        import soundfile as sf
        model = load_model(model_id, device)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        send({"ok": False, "error": f"{type(e).__name__}: {e}"})
        return
    send({"ok": True, "ready": True})

    prompts = {}
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if req.get("cmd") == "quit":
            break
        try:
            ref_text = (req.get("ref_text") or "").strip()
            key = (req["ref"], ref_text)
            if key not in prompts:
                prompts[key] = model.create_voice_clone_prompt(
                    ref_audio=req["ref"], ref_text=ref_text or None, x_vector_only_mode=not ref_text)
            args = {"text": req["text"], "language": req.get("language") or "Auto",
                    "voice_clone_prompt": prompts[key]}
            try:
                wavs, sr = model.generate_voice_clone(**args, temperature=float(req.get("temperature", 0.8)))
            except TypeError:  # older versions without generation settings
                wavs, sr = model.generate_voice_clone(**args)
            audio = np.asarray(wavs[0], dtype=np.float32).reshape(-1)
            sf.write(req["out"], audio, int(sr))
            send({"ok": True, "out": req["out"], "sr": int(sr)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            send({"ok": False, "error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    main()
