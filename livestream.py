"""The streaming part of Mynah's live voice: small blocks of microphone sound in, the same-size
blocks of the new voice out, joined without clicks.

Runs inside seedvc_live_worker.py. Only needs numpy and scipy, so it can be tested without a model.

Every block, the model hears the last ~2.5 seconds (for context) and re-voices only the newest part.
Neighbouring results overlap a little: the overlap is lined up (SOLA) and crossfaded.
"""

import numpy as np
from scipy.signal import resample_poly

RATE = 48000            # in and out
IN_RATE = 16000         # what the speech model hears
MODEL_RATE = 22050      # what the voice model makes
F = RATE // 50          # everything is counted in frames of 20 ms
LEFT = 125              # frames of context before the new part (2.5 s)
RIGHT = 2               # frames of "future" the model may look at (40 ms)
XFADE = 2               # frames crossfaded between blocks
SEARCH = 1              # frames searched for the best place to join
DELAY_MS = (RIGHT + XFADE + SEARCH) * 20    # how far behind the output is, not counting block and model time


class VoiceStream:
    """convert(x16, frames, tail) -> the new voice at MODEL_RATE for the `frames` 20 ms frames that end
    `tail` frames before the end of x16."""

    def __init__(self, convert, block_frames):
        self.convert = convert
        self.bf = int(block_frames)
        self.block = self.bf * F
        self.out_frames = self.bf + XFADE + SEARCH
        self.total = LEFT + self.out_frames + RIGHT
        self.ring = np.zeros(self.total * F, dtype=np.float32)
        self.tail = np.zeros(XFADE * F, dtype=np.float32)
        t = np.linspace(0, 1, XFADE * F, endpoint=False, dtype=np.float32)
        self.fade_in = np.sin(0.5 * np.pi * t) ** 2
        self.levels = []        # recent loudness (dB per frame), to learn how loud the room is
        self.skipped = False    # the last block had no talking, so the model wasn't used
        self.gate_db = None     # the threshold: None learns it from the room, or a fixed level in dB
        self.hold = 12          # frames the gate stays open after a word
        self.last_db = -100.0   # loudest frame of the newest block, for the level meter

    # ---- only talking goes through the model: it would turn room noise into mumbling
    def threshold(self):
        if self.gate_db is not None:
            return float(self.gate_db)
        if len(self.levels) < 25:
            return -50.0
        return float(np.clip(np.percentile(self.levels, 10) + 9.0, -58.0, -38.0))

    def gate(self):
        """0..1 for each frame of the part being made: is someone talking there?"""
        x = self.ring.reshape(self.total, F)
        db = 10 * np.log10(np.mean(x * x, axis=1) + 1e-10)
        self.last_db = float(np.max(db[-self.bf:]))
        self.levels = (self.levels + [v for v in db[-self.bf:].tolist() if v > -90])[-750:]   # the last 15 s
        loud = db > self.threshold()
        talk = loud & (np.roll(loud, 1) | np.append(loud[1:], False))   # one loud frame alone is a click, not talking
        first = LEFT
        return np.array([1.0 if talk[max(0, i - self.hold): i + 2].any() else 0.0   # stay open a little after a word
                         for i in range(first, first + self.out_frames)], dtype=np.float32)

    def push(self, x):
        """One block in (float32, self.block samples) -> one block out."""
        x = np.nan_to_num(np.asarray(x, dtype=np.float32).reshape(-1))
        if len(x) != self.block:
            raise ValueError(f"expected {self.block} samples, got {len(x)}")
        self.ring = np.concatenate([self.ring[self.block:], x])
        gate = self.gate()
        self.skipped = not gate.any()
        n = self.out_frames * F
        if self.skipped:
            y = np.zeros(n, dtype=np.float32)
        else:
            x16 = resample_poly(self.ring, 1, 3).astype(np.float32)
            y = np.asarray(self.convert(x16, self.out_frames, RIGHT), dtype=np.float32).reshape(-1)
            y = np.nan_to_num(resample_poly(y, 320, 147).astype(np.float32))
            y = y[-n:] if len(y) >= n else np.concatenate([np.zeros(n - len(y), dtype=np.float32), y])
            at = (np.arange(self.out_frames) + 0.5) * F
            y = y * np.interp(np.arange(n), at, gate).astype(np.float32)
        off = self._join(y)
        y = y[off:].copy()
        k = len(self.tail)
        y[:k] = y[:k] * self.fade_in + self.tail * (1 - self.fade_in)
        self.tail = y[self.block: self.block + k].copy()
        out = y[: self.block]
        peak = float(np.max(np.abs(out))) if len(out) else 0.0
        return np.tanh(out) if peak > 0.98 else out

    def _join(self, y):
        """Where the new part lines up best with the end of the last one."""
        k, s = len(self.tail), SEARCH * F
        if float(np.max(np.abs(self.tail))) < 1e-4:
            return 0
        seg = y[: k + s]
        dot = np.correlate(seg, self.tail, mode="valid")
        e = np.concatenate([[0.0], np.cumsum(seg.astype(np.float64) ** 2)])
        return int(np.argmax(dot / np.sqrt(e[k:] - e[:-k] + 1e-6)))
