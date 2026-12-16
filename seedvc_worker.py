"""Seed-VC helper for Mynah. Runs inside .venv-seedvc (its own install), with the Seed-VC code in
the seed-vc folder (install-seedvc.bat sets both up).

Protocol: one JSON object per line on stdin, one JSON reply per line on stdout.
  -> {"cmd": "vc", "src": wav, "ref": wav, "out": wav, "steps": 30, "cfg": 0.7, "singing": false,
      "auto_f0": true, "shift": 0}
  <- {"ok": true, "out": path, "sr": 22050}   or   {"ok": false, "error": "..."}
  -> {"cmd": "quit"}
"""

import json
import os
import sys
import traceback
from pathlib import Path

_out = sys.stdout
sys.stdout = sys.stderr  # anything libraries print goes to the log, not to Mynah
HERE = Path(__file__).resolve().parent
SEED = HERE / "seed-vc"


def send(obj):
    _out.write(json.dumps(obj) + "\n")
    _out.flush()


def main():
    try:
        os.chdir(SEED)   # Seed-VC finds its configs and checkpoints relative to its own folder
        os.environ.setdefault("HF_HUB_CACHE", str(SEED / "checkpoints" / "hf_cache"))
        sys.path.insert(0, str(SEED))
        import soundfile as sf
        import torch
        from seed_vc_wrapper import SeedVCWrapper
        dev = torch.device(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("cuda", "cpu") else
                           ("cuda" if torch.cuda.is_available() else "cpu"))
        vc = SeedVCWrapper(device=dev)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        send({"ok": False, "error": f"{type(e).__name__}: {e}"})
        return
    send({"ok": True, "ready": True, "device": str(dev)})

    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if req.get("cmd") == "quit":
            break
        try:
            singing = bool(req.get("singing"))
            gen = vc.convert_voice(req["src"], req["ref"], diffusion_steps=int(req.get("steps", 30)),
                                   length_adjust=1.0, inference_cfg_rate=float(req.get("cfg", 0.7)),
                                   f0_condition=singing, auto_f0_adjust=bool(req.get("auto_f0", True)),
                                   pitch_shift=float(req.get("shift", 0)), stream_output=False)
            audio = None
            try:   # convert_voice is a generator: with stream_output=False its result is the return value
                while True:
                    next(gen)
            except StopIteration as stop:
                audio = stop.value
            if audio is None:
                raise RuntimeError("Seed-VC returned no sound")
            sr = 44100 if singing else 22050
            sf.write(req["out"], audio, sr)
            send({"ok": True, "out": req["out"], "sr": sr})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            send({"ok": False, "error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    main()
