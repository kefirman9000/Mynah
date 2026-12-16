"""Mynah audio tools: sample cleanup, best-part picker and the output sound chain.

Everything here is plain DSP (numpy / scipy / librosa) so it works on any PC.
The optional AI enhancer (Resemble Enhance) is used only if it's installed.
"""

import importlib.util

import numpy as np
from scipy import signal

# ====================================================================== basics

def _db(x):
    return 20 * np.log10(np.maximum(x, 1e-9))


def _peaking(f0, gain_db, q, sr):
    a = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / sr
    alpha = np.sin(w0) / (2 * q)
    b = [1 + alpha * a, -2 * np.cos(w0), 1 - alpha * a]
    den = [1 + alpha / a, -2 * np.cos(w0), 1 - alpha / a]
    return np.array(b) / den[0], np.array(den) / den[0]


def _shelf(f0, gain_db, sr, high):
    a = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / sr
    alpha = np.sin(w0) / 2 * np.sqrt(2)
    cw, sa = np.cos(w0), 2 * np.sqrt(a) * alpha
    if high:
        b = [a * ((a + 1) + (a - 1) * cw + sa), -2 * a * ((a - 1) + (a + 1) * cw), a * ((a + 1) + (a - 1) * cw - sa)]
        den = [(a + 1) - (a - 1) * cw + sa, 2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - sa]
    else:
        b = [a * ((a + 1) - (a - 1) * cw + sa), 2 * a * ((a - 1) - (a + 1) * cw), a * ((a + 1) - (a - 1) * cw - sa)]
        den = [(a + 1) + (a - 1) * cw + sa, -2 * ((a - 1) + (a + 1) * cw), (a + 1) + (a - 1) * cw - sa]
    return np.array(b) / den[0], np.array(den) / den[0]


def eq(y, sr, bands):
    """bands: list of ("peak", f, gain, q) / ("low", f, gain) / ("high", f, gain)."""
    for band in bands:
        kind = band[0]
        if kind == "peak":
            b, a = _peaking(band[1], band[2], band[3], sr)
        else:
            b, a = _shelf(band[1], band[2], sr, high=(kind == "high"))
        y = signal.lfilter(b, a, y)
    return y.astype(np.float32)


def highpass(y, sr, f, order=2):
    return signal.sosfilt(signal.butter(order, f, "highpass", fs=sr, output="sos"), y).astype(np.float32)


def lowpass(y, sr, f, order=4):
    f = min(f, sr / 2 * 0.95)
    return signal.sosfilt(signal.butter(order, f, "lowpass", fs=sr, output="sos"), y).astype(np.float32)


def bandpass(y, sr, lo, hi, order=4):
    hi = min(hi, sr / 2 * 0.95)
    return signal.sosfilt(signal.butter(order, [lo, hi], "bandpass", fs=sr, output="sos"), y).astype(np.float32)


def compress(y, sr, thresh_db=-20.0, ratio=3.0, attack_ms=5.0, release_ms=80.0, makeup=True):
    """Simple block-based compressor (fast, no per-sample Python loop)."""
    if len(y) == 0:
        return y
    block = max(1, int(sr * 0.005))
    n = int(np.ceil(len(y) / block))
    padded = np.pad(y, (0, n * block - len(y)))
    level = _db(np.sqrt(np.mean(padded.reshape(n, block) ** 2, axis=1)))
    over = np.maximum(level - thresh_db, 0)
    target = -over * (1 - 1 / ratio)
    att = np.exp(-block / (sr * attack_ms / 1000))
    rel = np.exp(-block / (sr * release_ms / 1000))
    gain = np.empty(n)
    g = 0.0
    for i, t in enumerate(target):  # ~200 iterations per second of audio
        coef = att if t < g else rel
        g = coef * g + (1 - coef) * t
        gain[i] = g
    gain_lin = 10 ** (np.repeat(gain, block)[: len(y)] / 20)
    out = y * gain_lin
    if makeup:
        out *= 10 ** (-np.median(gain[level > -60]) / 20) if np.any(level > -60) else 1.0
    return out.astype(np.float32)


def saturate(y, drive=2.0):
    return (np.tanh(drive * y) / np.tanh(drive)).astype(np.float32)


def reverb(y, sr, seconds=1.2, wet=0.22):
    rng = np.random.default_rng(7)
    n = int(sr * seconds)
    ir = rng.standard_normal(n) * np.exp(-np.linspace(0, 7, n))
    ir = lowpass(ir.astype(np.float32), sr, 6000)
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-9
    tail = signal.fftconvolve(y, ir)[: len(y) + n // 2]
    dry = np.pad(y, (0, len(tail) - len(y)))
    return ((1 - wet) * dry + wet * tail).astype(np.float32)


def normalize_peak(y, peak=0.95):
    m = float(np.max(np.abs(y))) if len(y) else 0.0
    return (y * (peak / m)).astype(np.float32) if m > 0 else y


# ====================================================================== 1. sample cleanup

def clean_noise(y, sr):
    """Remove steady background noise (hum, hiss, fans, room tone)."""
    try:
        import noisereduce as nr
    except ImportError:
        return y
    if len(y) < sr:
        return y
    out = nr.reduce_noise(y=y, sr=sr, stationary=False, prop_decrease=0.85)
    return highpass(np.asarray(out, dtype=np.float32), sr, 60)


# ====================================================================== 3. best-part picker

def score_regions(y, sr, skip_other_speakers=True, skip_music=True, piece=5.0, merge_gap=0.35):
    """Cut speech into pieces of up to `piece` seconds and score how clean each one is.

    Returns a list of dicts: s, e (samples), score, plus why a piece scored low
    ("other speaker", "music?", "noisy", "clipped") in "why".
    """
    import librosa

    intervals = librosa.effects.split(y, top_db=30, frame_length=2048, hop_length=512)
    # merge regions separated by short pauses, then cut long ones into ~piece-second bits
    merged = []
    for s, e in intervals:
        if merged and (s - merged[-1][1]) < merge_gap * sr:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    regions = []
    for s, e in merged:
        step = int(piece * sr)
        while e - s > step * 1.5:
            regions.append((s, s + step))
            s += step
        if e - s >= 0.8 * sr:
            regions.append((s, e))
    if not regions:
        return []

    frame_rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=512)[0]
    floor_db = float(np.percentile(_db(frame_rms), 10))

    feats = []
    for s, e in regions:
        seg = y[s:e]
        rms_db = float(_db(np.sqrt(np.mean(seg ** 2))))
        flat = float(np.mean(librosa.feature.spectral_flatness(y=seg)))
        clip = float(np.mean(np.abs(seg) > 0.98))
        mfcc = librosa.feature.mfcc(y=seg, sr=sr, n_mfcc=13)
        # speech changes pitch/timbre a lot; steady music & tones don't
        variability = float(np.mean(np.std(mfcc[1:], axis=1)))
        feats.append({"s": int(s), "e": int(e), "snr": rms_db - floor_db, "flat": flat, "clip": clip,
                      "var": variability, "mfcc": mfcc.mean(axis=1)})

    # main speaker = median voice; regions that sound like someone else score lower
    means = np.stack([f["mfcc"] for f in feats])
    center = np.median(means, axis=0)
    dist = np.linalg.norm(means - center, axis=1)
    mad = np.median(np.abs(dist - np.median(dist))) + 1e-6
    limit = np.median(dist) + 3.0 * mad
    var_med = np.median([f["var"] for f in feats])

    out = []
    for f, d in zip(feats, dist):
        score = f["snr"] - 25 * f["flat"] - 60 * f["clip"]
        why = []
        if skip_music and f["var"] < 0.6 * var_med:  # too steady: likely music / tone
            score -= 10
            why.append("music?")
        if skip_other_speakers and d > limit and len(feats) >= 4:
            score -= 25
            why.append("other speaker")
        if f["clip"] > 0.002:
            why.append("clipped")
        if f["snr"] < 12:
            why.append("noisy")
        out.append({"s": f["s"], "e": f["e"], "score": float(score), "why": ", ".join(why)})
    return out


def pick_best(y, sr, target=18.0, min_input=30.0):
    """From long audio, keep the clearest ~target seconds of the main speaker.

    Skips silence, very noisy or clipped bits, music-like bits and parts that sound
    like a different person. Short audio (< min_input s) is returned as-is.
    Returns (audio, info_text).
    """
    total = len(y) / sr
    if total < min_input:
        return y, ""
    feats = score_regions(y, sr)
    if not feats:
        return y, ""

    chosen, used = [], 0.0
    for f in sorted(feats, key=lambda f: f["score"], reverse=True):
        if used >= target:
            break
        chosen.append(f)
        used += (f["e"] - f["s"]) / sr
    chosen.sort(key=lambda f: f["s"])
    gap = np.zeros(int(0.25 * sr), dtype=np.float32)
    parts = []
    for f in chosen:
        parts += [y[f["s"]:f["e"]], gap]
    out = np.concatenate(parts).astype(np.float32)
    info = f"picked the clearest {used:.0f} s out of {total / 60:.1f} min" if total >= 90 else \
        f"picked the clearest {used:.0f} s out of {total:.0f} s"
    return out, info


def pick_across(sources, sr, target=18.0, min_score=None):
    """Choose the cleanest pieces from several sources.

    sources: list of {"regions": [...from score_regions], "weight": float}.
    Each source gets a share of `target` seconds by weight; a source that runs short
    hands its leftover time to the others. Returns a list of (source_index, region)
    in the order they should go into the voice: the best piece of each source first
    (round-robin), because the start of a voice sample counts most.
    """
    weights = [max(0.0, float(src.get("weight", 1.0))) for src in sources]
    total_w = sum(weights) or 1.0
    pools = []
    for i, src in enumerate(sources):
        regs = sorted(src["regions"], key=lambda r: r["score"], reverse=True)
        if min_score is not None:
            regs = [r for r in regs if r["score"] >= min_score]
        pools.append(regs if weights[i] > 0 else [])
    budget = [target * w / total_w for w in weights]
    picked = [[] for _ in sources]
    used = [0.0] * len(sources)

    gap = 0.25  # pause put between pieces

    def take(i, limit):
        k = 0
        while k < len(pools[i]) and used[i] < limit:
            r = pools[i][k]
            dur = (r["e"] - r["s"]) / sr + gap
            if used[i] + dur > limit + 1.0 and picked[i]:  # would overshoot: try a shorter good piece
                k += 1
                continue
            picked[i].append(pools[i].pop(k))
            used[i] += dur

    for i in range(len(sources)):
        take(i, budget[i])
    for _ in range(3):  # hand leftover time to sources that still have good pieces
        left = target - sum(used)
        if left <= 0.5:
            break
        open_ = [i for i in range(len(sources)) if pools[i]]
        if not open_:
            break
        w_open = sum(weights[i] for i in open_) or 1.0
        for i in open_:
            take(i, used[i] + left * weights[i] / w_open)

    order = []
    depth = max((len(p) for p in picked), default=0)
    for k in range(depth):
        row = [(i, picked[i][k]) for i in range(len(sources)) if k < len(picked[i])]
        row.sort(key=lambda t: weights[t[0]], reverse=True)
        order += row
    return order


# ====================================================================== 4. who is talking

def mfcc_embeddings(y, sr, regions):
    """Simple voice fingerprints (used when the speaker model isn't available)."""
    import librosa

    feats = []
    for r in regions:
        seg = y[r["s"]:r["e"]]
        m = librosa.feature.mfcc(y=seg, sr=sr, n_mfcc=20)
        feats.append(np.concatenate([m[1:].mean(axis=1), m[1:].std(axis=1)]))
    x = np.asarray(feats, dtype=np.float64)
    x = (x - x.mean(axis=0)) / (x.std(axis=0) + 1e-6)
    return x


def cluster_speakers(emb, durations, cut=0.22, n_people=None, min_share=0.06, min_seconds=4.0, max_people=6):
    """Group speech pieces by who is talking.

    emb: one fingerprint per piece. durations: seconds per piece.
    cut: how different two groups must sound to count as different people (cosine distance;
    0.22 suits Chatterbox's speaker model). n_people: force a number of people instead.
    Returns labels (0 = the person who talks most, 1 = next, ...).
    Tiny groups (a cough, a laugh) are folded into the closest real person.
    """
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import pdist

    n = len(emb)
    durations = np.asarray(durations, dtype=np.float64)
    if n < 2 or n_people == 1:
        return np.zeros(n, dtype=int)
    e = np.asarray(emb, dtype=np.float64)
    e = e / (np.linalg.norm(e, axis=1, keepdims=True) + 1e-9)
    tree = linkage(pdist(e, "cosine"), "average")
    total = durations.sum()
    floor = max(min_seconds, min_share * total) if not n_people else min(min_seconds, 0.03 * total)

    def fold(lab):  # fold groups too small to be a real person into the closest one
        lab = lab.copy()
        for _ in range(10):
            ids = np.unique(lab)
            time = {c: durations[lab == c].sum() for c in ids}
            big = [c for c in ids if time[c] >= floor]
            small = [c for c in ids if c not in big]
            if not small or not big:
                break
            cent = {c: e[lab == c].mean(axis=0) for c in big}
            for c in small:
                for i in np.flatnonzero(lab == c):
                    lab[i] = max(big, key=lambda bb: float(e[i] @ cent[bb]))
        return lab

    if n_people:  # split further until that many real (not tiny) groups exist
        want = min(int(n_people), n)
        lab = fold(fcluster(tree, want, "maxclust") - 1)
        for k in range(want + 1, min(n, want + 12) + 1):
            if len(np.unique(lab)) >= want:
                break
            lab = fold(fcluster(tree, k, "maxclust") - 1)
    else:
        lab = fcluster(tree, cut, "distance") - 1
        if len(np.unique(lab)) > max_people:
            lab = fcluster(tree, max_people, "maxclust") - 1
        lab = fold(lab)
    order = sorted(np.unique(lab), key=lambda c: -durations[lab == c].sum())  # 0 = talks the most
    remap = {c: i for i, c in enumerate(order)}
    return np.array([remap[c] for c in lab], dtype=int)


# ====================================================================== 5. enhance

def ai_enhance_available():
    return importlib.util.find_spec("resemble_enhance") is not None


_ai_ok = None  # None = not tried yet


def enhance(y, sr, device="cpu"):
    """Returns (audio, sr, method). Uses AI enhancer if installed, else built-in polish."""
    global _ai_ok
    if _ai_ok is not False and ai_enhance_available():
        try:
            import torch
            from resemble_enhance.enhancer.inference import enhance as re_enhance

            wav, new_sr = re_enhance(torch.from_numpy(np.ascontiguousarray(y)), sr, device,
                                     nfe=32, solver="midpoint", lambd=0.1, tau=0.5)
            _ai_ok = True
            return wav.detach().cpu().numpy().astype(np.float32), int(new_sr), "AI"
        except Exception as e:  # noqa: BLE001
            print(f"[enhance] AI enhancer failed, using built-in polish: {e}")
            _ai_ok = False
    return polish(y, sr), sr, "built-in"


def polish(y, sr):
    """Built-in 'studio' cleanup: rumble cut, less mud, more clarity and air, gentle leveling."""
    y = highpass(y, sr, 70)
    y = eq(y, sr, [("peak", 320, -2.0, 1.0), ("peak", 3200, 2.0, 0.9), ("high", 8500, 2.5)])
    return compress(y, sr, thresh_db=-22, ratio=2.0, attack_ms=8, release_ms=120)


# ====================================================================== 7. sound presets

PRESETS = ["Natural", "Podcast", "Radio", "Phone", "Megaphone", "Deep voice", "Big room", "Robot"]


def apply_preset(y, sr, name):
    if name == "Podcast":
        y = highpass(y, sr, 80)
        y = eq(y, sr, [("low", 180, 2.5), ("peak", 400, -2.0, 1.0), ("peak", 3500, 2.0, 1.0), ("high", 9000, 2.0)])
        y = compress(y, sr, thresh_db=-24, ratio=3.0)
    elif name == "Radio":
        y = bandpass(y, sr, 200, 5000)
        y = eq(y, sr, [("peak", 2000, 4.0, 0.8)])
        y = compress(y, sr, thresh_db=-28, ratio=5.0)
        y = saturate(normalize_peak(y, 0.9), 1.5)
    elif name == "Phone":
        import librosa
        y = bandpass(y, sr, 300, 3400)
        y = librosa.resample(librosa.resample(y, orig_sr=sr, target_sr=8000), orig_sr=8000, target_sr=sr)
        y = compress(np.asarray(y, dtype=np.float32), sr, thresh_db=-26, ratio=4.0)
        y = saturate(normalize_peak(y, 0.9), 2.0)
    elif name == "Megaphone":
        y = bandpass(y, sr, 600, 3000, order=6)
        y = eq(y, sr, [("peak", 1500, 6.0, 1.2)])
        y = saturate(normalize_peak(y, 0.9), 6.0)
    elif name == "Deep voice":
        import librosa
        y = librosa.effects.pitch_shift(y, sr=sr, n_steps=-3)
        y = eq(np.asarray(y, dtype=np.float32), sr, [("low", 200, 3.0)])
    elif name == "Big room":
        y = reverb(y, sr, seconds=1.6, wet=0.25)
    elif name == "Robot":
        t = np.arange(len(y)) / sr
        y = (y * np.sin(2 * np.pi * 45 * t)).astype(np.float32)
        y = saturate(normalize_peak(bandpass(y, sr, 150, 6000), 0.9), 1.5)
    return np.asarray(y, dtype=np.float32)


# ====================================================================== 8. speed & pitch

def median_f0(y, sr, max_seconds=60):
    """The typical speaking pitch (Hz) of a voice, or None: the median pitch of the voiced, louder frames."""
    st = f0_stats(y, sr, max_seconds)
    return st[0] if st else None


def f0_track(y, sr, hop=256, median=None):
    """Pitch per frame (Hz, 0 where unvoiced or quiet) with the frame hop. Octave slips (a frame read
    at half or double the real pitch, common in real speech) are folded back next to the usual pitch."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    f0 = librosa.yin(y, fmin=60, fmax=500, sr=sr, frame_length=1024, hop_length=hop)
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=hop)[0][: len(f0)]
    f0 = f0[: len(rms)]
    loud = rms > max(float(np.percentile(rms, 90)) * 0.25, 1e-4)
    f0 = np.where(loud & (f0 > 62) & (f0 < 490), f0, 0.0)
    med = median
    if med is None:
        v = f0[f0 > 0]
        med = float(np.median(v)) if len(v) else None
    if med:
        for _ in range(2):
            f0 = np.where((f0 > 0) & (f0 > med * 1.6), f0 / 2, f0)
            f0 = np.where((f0 > 0) & (f0 < med / 1.6), f0 * 2, f0)
    return f0


def f0_stats(y, sr, max_seconds=60):
    """(median pitch in Hz, how much the pitch moves: spread in semitones) of a voice, or None."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if len(y) > max_seconds * sr:  # long clips: a few slices from across it are plenty
        n, step = int(10 * sr), len(y) // 6
        y = np.concatenate([y[i:i + n] for i in range(0, len(y) - n, step)][:6])
    if len(y) < sr * 0.3:
        return None
    if len(y) > 30 * sr:  # pyin is careful but slow: 30 s from across the clip is plenty
        n, k = int(5 * sr), 6
        step = max(1, (len(y) - n) // k)
        y = np.concatenate([y[i:i + n] for i in range(0, len(y) - n + 1, step)][:k])
    ys = librosa.resample(y, orig_sr=sr, target_sr=16000) if sr != 16000 else y
    f0, vflag, vprob = librosa.pyin(ys, fmin=60, fmax=500, sr=16000, frame_length=1024, hop_length=160)
    good = f0[np.asarray(vflag, bool) & (np.asarray(vprob) > 0.5) & np.isfinite(f0)]
    if len(good) < 20:
        return None
    med = float(np.median(good))
    semis = 12 * np.log2(good / med)
    spread = float(np.percentile(semis, 90) - np.percentile(semis, 10)) / 2
    return med, spread


_HANN = {}


def _hann(n):
    w = _HANN.get(n)
    if w is None:
        w = _HANN[n] = np.hanning(n).astype(np.float32)
    return w


def psola(y, sr, semis=0.0, factor=1.0, median=None, max_shift=12.0, stretch=1.0, track=None):
    """Pitch-synchronous pitch change that keeps the voice's own tone (formants) and timing.

    semis: move the whole voice up/down; factor: how much the pitch moves around its usual
    pitch (>1 livelier, <1 flatter); median: that usual pitch (Hz), else measured.
    Each pitch period is cut out with a small window and laid back at the new spacing, so
    the throat and mouth sound stays put and only the pitch changes (no chipmunk, no warble).
    """
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if (abs(semis) < 0.05 and abs(factor - 1) < 0.03 and abs(stretch - 1) < 0.005) or len(y) < sr // 4:
        return y
    hop = 128
    if track is None:   # (the voice changer screen passes a remembered one, so Apply is quick)
        track = f0_track(y, sr, hop, median)
    voiced = track[track > 0]
    if len(voiced) < 10:
        return y
    med = median or float(np.median(voiced))
    # smooth the track a little and fill tiny gaps, so periods don't jump around
    tr = track.copy()
    for i in range(1, len(tr) - 1):
        if tr[i] == 0 and tr[i - 1] > 0 and tr[i + 1] > 0:
            tr[i] = (tr[i - 1] + tr[i + 1]) / 2
    n = len(y)
    unv = int(0.01 * sr)

    def f0_at(t):
        i = min(len(tr) - 1, max(0, int(t // hop)))
        return tr[i]

    # analysis marks: one per pitch period, on the period's peak
    marks, periods, voiced_m = [], [], []
    t = 0
    while t < n:
        f = f0_at(t)
        if f > 0:
            p = int(sr / f)
            lo, hi = max(0, t - p // 4), min(n, t + p // 4 + 1)
            m = lo + int(np.argmax(y[lo:hi])) if hi > lo else t
            if marks and m <= marks[-1]:
                m = marks[-1] + max(1, p // 2)
            marks.append(m); periods.append(p); voiced_m.append(True)
            t = m + p
        else:
            marks.append(t); periods.append(unv); voiced_m.append(False)
            t += unv
    marks, periods = np.array(marks), np.array(periods)
    n_out = int(round(n * stretch))
    out = np.zeros(n_out + 2 * sr, np.float32)
    wsum = np.zeros(n_out + 2 * sr, np.float32)
    ts, k = float(marks[0]) * stretch, 0
    while ts < n_out:
        ta = ts / stretch   # where in the original this moment comes from
        while k + 1 < len(marks) and abs(marks[k + 1] - ta) < abs(marks[k] - ta):
            k += 1
        m, p = int(marks[k]), int(periods[k])
        if voiced_m[k]:
            f = sr / p
            st = semis + (factor - 1) * 12 * np.log2(f / med)
            st = float(np.clip(st, -max_shift, max_shift))
            step = p / (2 ** (st / 12))
        else:
            step = p
        a, b = m - p, m + p
        if a >= 0 and b <= n:
            w = _hann(b - a)
            g = y[a:b] * w
            o = int(round(ts)) - p
            if o >= 0:
                out[o:o + len(g)] += g
                wsum[o:o + len(g)] += w
        ts += max(8.0, step)
    res = out[:n_out] / np.maximum(wsum[:n_out], 0.25)
    # keep the overall level
    r_in, r_out = float(np.sqrt(np.mean(y ** 2))), float(np.sqrt(np.mean(res ** 2)))
    if r_out > 1e-7:
        res *= float(np.clip(r_in / r_out, 0.5, 2.0))
    return res.astype(np.float32)


def speech_spans(y, sr, min_len=0.25, gap=0.35, pad=0.15):
    """Where someone is talking: [(start, end)] in samples.

    Per 20 ms: loud enough (against the clip's own range), pitched like a voice (60–400 Hz) or right
    next to a pitched moment (consonants), and not noise-like. Short gaps are joined, blips dropped,
    and each span gets a little room. Works best on a voice alone (e.g. after separating the music).
    """
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if len(y) < sr // 4:
        return []
    hop = int(0.02 * sr)
    rms = librosa.feature.rms(y=y, frame_length=2 * hop, hop_length=hop)[0]
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    top = float(np.percentile(db, 95))
    loud = db > max(top - 35, float(np.percentile(db, 20)) + 6)
    f0 = librosa.yin(y, fmin=60, fmax=400, sr=sr, frame_length=4 * hop, hop_length=hop)[: len(db)]
    # yin returns a value everywhere: keep frames where the waveform really repeats (periodic)
    ac = np.zeros(len(db), bool)
    for i in range(len(db)):
        seg = y[i * hop:i * hop + 4 * hop]
        if len(seg) < 4 * hop or not loud[i]:
            continue
        p = int(sr / f0[i]) if f0[i] > 0 else 0
        if p <= 0 or p * 2 > len(seg):
            continue
        a_, b_ = seg[:-p], seg[p:]
        den = np.sqrt(np.dot(a_, a_) * np.dot(b_, b_)) + 1e-9
        ac[i] = np.dot(a_, b_) / den > 0.5
    flat = librosa.feature.spectral_flatness(y=y, n_fft=4 * hop, hop_length=hop)[0][: len(db)]
    near = np.convolve(ac.astype(float), np.ones(15), mode="same") > 0   # within ~150 ms of voicing
    speech = loud & (ac | (near & (flat < 0.35)))
    spans, start = [], None
    for i, on in enumerate(np.append(speech, False)):
        if on and start is None:
            start = i
        elif not on and start is not None:
            spans.append([start * hop, i * hop])
            start = None
    joined = []
    for s0, e0 in spans:
        if joined and s0 - joined[-1][1] < gap * sr:
            joined[-1][1] = e0
        else:
            joined.append([s0, e0])
    out = []
    for s0, e0 in joined:
        if e0 - s0 >= min_len * sr:
            out.append((max(0, s0 - int(pad * sr)), min(len(y), e0 + int(pad * sr))))
    return out


def clarity_match(conv, orig, sr, amount=0.6, mask=None, ref=None):
    """Bring back brightness where the new voice went dull but the original was clear.

    Both are in step (the voice changer keeps the timing), so every short moment the balance between
    the body (300–1000 Hz) and each higher band is compared and the new voice's highs are raised (or
    tamed) toward the original's balance. Smoothed over time; only on loud, voiced moments.
    """
    import librosa
    conv = np.asarray(conv, dtype=np.float32).reshape(-1)
    orig = np.asarray(orig, dtype=np.float32).reshape(-1)[: len(conv)]
    if amount < 0.02 or len(conv) < sr // 4:
        return conv
    orig = np.pad(orig, (0, len(conv) - len(orig)))
    n_fft, hop = 1024, 256
    C = librosa.stft(conv, n_fft=n_fft, hop_length=hop)
    O = librosa.stft(orig, n_fft=n_fft, hop_length=hop)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    pc, po = np.abs(C) ** 2 + 1e-12, np.abs(O) ** 2 + 1e-12
    body = (freqs >= 300) & (freqs < 1000)
    edges = [1000, 1800, 2800, 4000, 5500, 7500, sr / 2]
    bc, bo = pc[body].sum(0), po[body].sum(0)
    loud = (10 * np.log10(bc) > np.percentile(10 * np.log10(bc), 60) - 25) & (10 * np.log10(bo) > np.percentile(10 * np.log10(bo), 60) - 25)
    if mask is not None:
        m = np.asarray(mask, dtype=np.float32)[: len(conv)]
        mf = m[np.minimum(np.arange(C.shape[1]) * hop, len(m) - 1)] > 0.5
        loud &= mf
    shift = np.zeros(len(edges) - 1)
    if ref is not None:
        # follow the original's moment-to-moment brightness, but in the target voice's own colour
        R = np.abs(librosa.stft(np.asarray(ref, dtype=np.float32), n_fft=n_fft, hop_length=hop)) ** 2 + 1e-12
        rb = R[body].sum(0)
        rl = 10 * np.log10(rb) > np.percentile(10 * np.log10(rb), 60) - 25
        for i in range(len(edges) - 1):
            band = (freqs >= edges[i]) & (freqs < edges[i + 1])
            if band.any() and rl.any() and loud.any():
                shift[i] = (np.mean(10 * np.log10(R[band].sum(0)[rl] / rb[rl]))
                            - np.mean(10 * np.log10(po[band].sum(0)[loud] / bo[loud])))
        shift = np.clip(shift, -9, 9)
    gains_db = np.zeros((len(edges) - 1, C.shape[1]), np.float32)
    for i in range(len(edges) - 1):
        band = (freqs >= edges[i]) & (freqs < edges[i + 1])
        if not band.any():
            continue
        rc = 10 * np.log10(pc[band].sum(0) / bc)   # how bright the new voice is here
        ro = 10 * np.log10(po[band].sum(0) / bo) + shift[i]   # and the original (in the target's colour)
        ob = 10 * np.log10(po[band].sum(0))
        real = np.clip((ob - np.percentile(ob, 20) - 8) / 8, 0, 1)   # real sound in this band, not hiss
        g = np.clip((ro - rc) * amount, -4, 6)
        g = g * loud * real
        k = 95   # about 1 s: follows phrases, never wobbles within or between words
        g = np.convolve(g, np.ones(k) / k, mode="same")
        gains_db[i] = g
    # per-bin gain, smooth across frequency (band centres, interpolated)
    centres = np.array([(edges[i] + edges[i + 1]) / 2 for i in range(len(edges) - 1)])
    xs = np.concatenate([[700], centres])
    W = np.zeros((len(freqs), len(xs)), np.float32)   # linear interpolation weights, bins × points
    for j, f in enumerate(freqs):
        if f <= xs[0]:
            continue
        if f >= xs[-1]:
            W[j, -1] = 1
            continue
        i = int(np.searchsorted(xs, f)) - 1
        w = (f - xs[i]) / (xs[i + 1] - xs[i])
        W[j, i], W[j, i + 1] = 1 - w, w
    G = (10 ** ((W @ np.vstack([np.zeros((1, C.shape[1]), np.float32), gains_db])) / 20)).astype(np.float32)
    out = librosa.istft(C * G, hop_length=hop, length=len(conv))
    return out.astype(np.float32)


THIRDS = [100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000,
          6300, 8000, 10000]


def tone_colour(y, sr):
    """A voice's long-term tone colour: level (dB) in third-octave bands on its louder, voiced
    moments, relative to its average around 300–3000 Hz. None if there's too little sound."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if len(y) < sr // 2:
        return None
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512)) ** 2 + 1e-12
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    tot = S.sum(0)
    db = 10 * np.log10(tot)
    loud = db > np.percentile(db, 85) - 20
    if loud.sum() < 10:
        return None
    m = S[:, loud].mean(1)
    out = []
    for c in THIRDS:
        band = (freqs >= c / 2 ** (1 / 6)) & (freqs < c * 2 ** (1 / 6))
        out.append(10 * np.log10(m[band].mean()) if band.any() and c < sr / 2 * 0.95 else np.nan)
    out = np.array(out)
    mid = [i for i, c in enumerate(THIRDS) if 300 <= c <= 3000 and np.isfinite(out[i])]
    return out - np.mean(out[mid])


def match_colour(y, sr, target, amount=0.7, mask=None, limit=5.0):
    """Reshape a voice's long-term tone colour toward `target` (from tone_colour): a smooth EQ."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if amount < 0.02 or target is None:
        return y
    sel = y if mask is None else y[np.asarray(mask)[: len(y)] > 0.5]
    mine = tone_colour(sel, sr)
    if mine is None:
        return y
    d = np.where(np.isfinite(target) & np.isfinite(mine), target - mine, 0.0)
    d = np.convolve(np.pad(d, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")   # smooth: no sharp notches
    d = np.clip(d * amount, -limit, limit)
    # a dull target recording (phone, cheap mic) must not make the new voice muffled: from 2 kHz up,
    # cut by at most 2 dB
    d = np.where(np.array(THIRDS) >= 2000, np.maximum(d, -2.0), d)
    S = librosa.stft(y, n_fft=2048, hop_length=512)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    gd = np.interp(np.log(np.maximum(freqs, 20)), np.log(THIRDS), d, left=d[0], right=d[-1])
    out = librosa.istft(S * (10 ** (gd / 20))[:, None], hop_length=512, length=len(y)).astype(np.float32)
    if mask is not None:
        m = np.asarray(mask, dtype=np.float32)[: len(y)]
        out = out * m + y * (1 - m)
    return out


def crisp_from(conv, orig, sr, amount=0.4, mask=None, cutoff=6500):
    """Mix a little of the original's very top end (s, t, f, k, breath) into the new voice, in step.
    Those sounds carry clarity but hardly any of who's speaking."""
    conv = np.asarray(conv, dtype=np.float32).reshape(-1)
    if amount < 0.02 or sr < 2 * cutoff + 1000:
        return conv
    orig = np.asarray(orig, dtype=np.float32).reshape(-1)[: len(conv)]
    orig = np.pad(orig, (0, len(conv) - len(orig)))
    hi = highpass(orig, sr, cutoff)
    hi = highpass(hi, sr, cutoff)   # steeper
    lc, lo = float(np.sqrt(np.mean(conv ** 2)) + 1e-9), float(np.sqrt(np.mean(orig ** 2)) + 1e-9)
    hi = hi * (lc / lo) * amount * 1.4   # at the new voice's level
    from scipy.ndimage import uniform_filter1d
    he = 20 * np.log10(np.sqrt(np.maximum(uniform_filter1d(hi * hi, size=int(0.02 * sr), mode="nearest"), 0)) + 1e-9)
    gate = np.clip((he - (np.percentile(he, 30) + 10)) / 8, 0, 1)   # consonants, not hiss or breath
    hi = hi * uniform_filter1d(gate, size=int(0.01 * sr), mode="nearest").astype(np.float32)
    if mask is not None:
        hi = hi * np.asarray(mask, dtype=np.float32)[: len(conv)]
    return (conv + hi).astype(np.float32)


def body_shift(y, sr, amount):
    """Make the voice sound bigger (amount < 0) or smaller (> 0) without changing its pitch or timing:
    the whole sound is moved (pitch and tone together), then the pitch alone is moved back.
    amount is in semitones of tone (about -6..6)."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if abs(amount) < 0.1 or len(y) < sr // 4:
        return y
    a = 2 ** (amount / 12)
    moved = librosa.resample(y, orig_sr=sr, target_sr=int(round(sr / a)))   # played at sr: everything ×a, shorter
    back = psola(moved, sr, semis=-amount, stretch=len(y) / max(1, len(moved)))
    back = back[: len(y)]
    return np.pad(back, (0, len(y) - len(back))).astype(np.float32)


def scale_intonation(y, sr, factor, median=None):
    """Make the pitch move more (factor > 1) or less (< 1) around the speaker's usual pitch,
    keeping the timing: short overlapping windows, each moved by its own amount."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    if abs(factor - 1) < 0.05 or len(y) < sr // 2:
        return y
    hop = 256
    track = f0_track(y, sr, hop)
    voiced = track[track > 0]
    if len(voiced) < 20:
        return y
    med = median or float(np.median(voiced))
    win, step = int(0.3 * sr), int(0.15 * sr)
    w = np.hanning(win).astype(np.float32)
    out, norm = np.zeros(len(y) + win, np.float32), np.zeros(len(y) + win, np.float32)
    for s in range(0, len(y), step):
        seg = y[s:s + win]
        if len(seg) < 64:
            break
        fr = track[s // hop:(s + len(seg)) // hop + 1]
        fr = fr[fr > 0]
        semis = 0.0
        if len(fr) >= 3:
            semis = float(np.clip(12 * np.log2(np.median(fr) / med) * (factor - 1), -7, 7))
        seg2 = librosa.effects.pitch_shift(seg, sr=sr, n_steps=semis) if abs(semis) > 0.15 else seg
        ww = w[: len(seg)]
        out[s:s + len(seg)] += seg2[: len(seg)] * ww
        norm[s:s + len(seg)] += ww
    return (out[: len(y)] / np.maximum(norm[: len(y)], 1e-3)).astype(np.float32)


def voice_quality(y, sr):
    """How good a clip is for making a voice: {"score" 1-5, "issues": [...], "good": [...], "stats": {...}}."""
    import librosa
    y = np.asarray(y, dtype=np.float32).reshape(-1)
    issues, good, score = [], [], 5.0
    if len(y) < sr * 0.5:
        return {"score": 1, "issues": ["Almost no sound in it."], "good": [], "stats": {}}
    hop = 512
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop)[0]
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    speech_db, floor_db = float(np.percentile(db, 90)), float(np.percentile(db, 10))
    snr = speech_db - floor_db
    talking = float(np.sum(db > speech_db - 20) * hop / sr)
    clipped = float(np.mean(np.abs(y) > 0.985))
    roll = librosa.feature.spectral_rolloff(y=y, sr=sr, roll_percent=0.99)[0]
    band = float(np.median(roll[db > speech_db - 20])) if np.any(db > speech_db - 20) else 0.0
    flat_pause = librosa.feature.spectral_flatness(y=y, hop_length=hop)[0][: len(db)]
    pauses = db < floor_db + 6
    pause_flat = float(np.median(flat_pause[pauses])) if np.any(pauses) else 1.0
    if talking < 5:
        score -= 2.5 if talking < 3 else 1.5; issues.append(f"Short: about {talking:.0f} s of talking. 10–20 s of one person sounds best.")
    elif talking < 9:
        score -= 0.5; issues.append(f"A little short ({talking:.0f} s of talking): 10–20 s is best.")
    else:
        good.append(f"{talking:.0f} s of talking")
    if snr < 18:
        score -= 1.5; issues.append("Noisy background: tick 🧹 Clean up, or use a quieter recording.")
    elif snr < 28:
        score -= 0.5; issues.append("Some background noise: 🧹 Clean up helps.")
    else:
        good.append("quiet background")
    if pause_flat < 0.02 and snr < 35:
        score -= 1; issues.append("There seems to be music or other sounds behind the voice.")
    if clipped > 0.002:
        score -= 1; issues.append("Too loud in places (distorted): record a little further from the mic.")
    if band and band < 5500:
        score -= 1; issues.append("Muffled or phone-quality sound: a better mic or source will sound clearer.")
    elif band:
        good.append("clear sound")
    if speech_db < -38:
        score -= 0.5; issues.append("Very quiet recording.")
    score = int(max(1, min(5, round(score))))
    return {"score": score, "issues": issues, "good": good,
            "stats": {"talking": round(talking, 1), "snr": round(snr, 1), "band": round(band), "clipped": round(clipped, 4)}}


def speed_pitch(y, sr, speed=1.0, semitones=0.0):
    import librosa
    if abs(semitones) > 0.01:
        y = librosa.effects.pitch_shift(y, sr=sr, n_steps=float(semitones))
    if abs(speed - 1.0) > 0.01:
        y = librosa.effects.time_stretch(y, rate=float(speed))
    return np.asarray(y, dtype=np.float32)


# ====================================================================== 6. loudness

def measure_lufs(y, sr):
    """Integrated loudness in LUFS, or None if it can't be measured (too short / silent)."""
    try:
        import pyloudnorm as pyln

        if len(y) < int(0.5 * sr):
            return None
        v = pyln.Meter(sr).integrated_loudness(np.asarray(y, dtype=np.float64))
        return float(v) if np.isfinite(v) else None
    except Exception:  # noqa: BLE001
        return None


def smooth_limit(y, sr, ceiling_db=-1.5, lookahead_ms=6.0, release_ms=60.0):
    """Keep peaks under the ceiling by turning the volume down just before them.

    Unlike clipping (or bending each loud sample), the waveform keeps its shape, so
    there's no crackle. The gain is the smallest needed gain over a short window around
    each sample, then smoothed, so it never lets a peak through and never jumps.
    """
    from scipy.ndimage import minimum_filter1d, uniform_filter1d

    y = np.asarray(y, dtype=np.float32)
    if not len(y):
        return y
    ceiling = 10 ** (ceiling_db / 20)
    a = np.abs(y)
    if float(a.max()) <= ceiling:
        return y
    need = np.minimum(1.0, ceiling / np.maximum(a, 1e-9)).astype(np.float32)
    look = max(2, int(sr * lookahead_ms / 1000))
    hold = max(look, int(sr * release_ms / 1000))
    # smallest needed gain from `hold` samples back to `look` samples ahead:
    # turns down just before a peak, and stays down briefly after it (no flutter on low notes)
    size = hold + look + 1
    gain = minimum_filter1d(need, size=size, origin=hold - size // 2, mode="nearest")
    # smooth the steps; the averaging window lies inside the window above, so it never lets a peak through
    gain = uniform_filter1d(gain, size=look, mode="nearest")
    out = y * gain
    return np.clip(out, -ceiling, ceiling).astype(np.float32)  # only rounding leftovers reach this


def declick(y, sr, k=8.0):
    """Soften isolated spikes (clicks, pops) that stick far out above the sound around them."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    y = np.asarray(y, dtype=np.float32)
    if len(y) < sr // 10:
        return y
    from scipy.ndimage import median_filter
    a = np.abs(y)
    # the level around each moment, from 1 ms peaks and a median (a click doesn't raise it)
    blk = max(1, int(0.001 * sr))
    n = len(a) // blk
    peaks = a[: n * blk].reshape(n, blk).max(axis=1)
    level = median_filter(peaks, size=25, mode="nearest")
    level = np.repeat(level, blk)
    level = np.pad(level, (0, len(a) - len(level)), mode="edge") + 1e-4
    lim = k * level
    over = a > lim
    if not over.any():
        return y
    gain = np.where(over, lim / np.maximum(a, 1e-9), 1.0).astype(np.float32)
    gain = -maximum_filter1d(-gain, size=int(0.002 * sr) + 1)   # widen a little
    gain = uniform_filter1d(gain, size=int(0.001 * sr) + 1)
    return (y * gain).astype(np.float32)


def safe_loudness(y, sr, target_lufs=-16.0, ceiling_db=-1.5, max_limit_db=4.0):
    """Like loudness(), but never pushes the peaks more than max_limit_db into the limiter: if reaching
    the target would need heavier limiting (which sounds crushed, like clipping), it stops short."""
    y = np.asarray(y, dtype=np.float32)
    if len(y) < int(0.5 * sr):
        return normalize_peak(y, 0.9)
    lufs = measure_lufs(y, sr)
    if lufs is None:
        return smooth_limit(normalize_peak(y, 0.9), sr, ceiling_db)
    g = target_lufs - lufs
    pk = float(np.percentile(np.abs(y), 99.95)) + 1e-9
    over = 20 * np.log10(pk) + g - ceiling_db
    if over > max_limit_db:
        g -= over - max_limit_db
    return smooth_limit(y * float(10 ** (g / 20)), sr, ceiling_db)


def breath_hiss(y, sr, amount=0.5, mask=None):
    """Quieter breaths and hiss between words, without touching the voice itself.

    The words are left alone (no noise reducer runs over them: that is what made voices muffled and
    robotic). Hiss is taken out only using a sample of the quietest moments, gently, and the gaps between
    words are turned down smoothly."""
    from scipy.ndimage import uniform_filter1d, maximum_filter1d
    y = np.asarray(y, dtype=np.float32)
    if amount < 0.02 or len(y) < sr:
        return y
    import librosa
    hop = int(0.01 * sr)
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=hop)) + 1e-9
    db = 20 * np.log10(np.sqrt((S ** 2).mean(0)) + 1e-9)
    flat = np.exp(np.log(S[8:]).mean(0)) / S[8:].mean(0)   # near 1: noise (breath, hiss); low: voice
    speech = float(np.percentile(db, 90))
    th = speech - 10 - 8 * (1 - amount)
    quiet = np.clip((th - db) / 6, 0, 1)
    noisy = np.clip((flat - 0.25) / 0.2, 0, 1)
    below = np.maximum(quiet * noisy, np.clip((th - 14 - db) / 6, 0, 1))   # breath/hiss, or just silence
    # word edges stay whole: held off for 60 ms around anything that isn't breath or silence
    below = -maximum_filter1d(-below, size=7)
    below = uniform_filter1d(below, size=5, mode="nearest")
    red_f = below * (8 + 16 * amount)
    red = np.interp(np.arange(len(y)), np.arange(len(red_f)) * hop, red_f).astype(np.float32)
    out = y * (10 ** (-red / 20)).astype(np.float32)
    if mask is not None:
        m = np.asarray(mask, dtype=np.float32)[: len(y)]
        out = out * m + y * (1 - m)
    return out.astype(np.float32)


def loudness(y, sr, target_lufs=-14.0, ceiling_db=-1.5):
    """Level to a loudness target (YouTube/Spotify use -14 LUFS) with a smooth limiter so nothing clips."""
    if len(y) < int(0.5 * sr):
        return normalize_peak(y, 0.9)
    lufs = measure_lufs(y, sr)
    y = y * (10 ** ((target_lufs - lufs) / 20)) if lufs is not None else normalize_peak(y, 0.9)
    return smooth_limit(y, sr, ceiling_db)


# ====================================================================== the full output chain

DEFAULT_FX = {"enhance": False, "speed": 1.0, "pitch": 0.0, "preset": "Natural", "loudness": True}


def process(y, sr, fx, device="cpu"):
    """Apply enhance -> speed/pitch -> preset -> loudness. Returns (audio, sr, notes)."""
    fx = {**DEFAULT_FX, **(fx or {})}
    notes = []
    y = np.asarray(y, dtype=np.float32)
    if fx["enhance"]:
        y, sr, method = enhance(y, sr, device)
        notes.append(f"enhanced ({method})")
    if abs(fx["speed"] - 1) > 0.01 or abs(fx["pitch"]) > 0.01:
        y = speed_pitch(y, sr, fx["speed"], fx["pitch"])
    if fx["preset"] and fx["preset"] != "Natural":
        y = apply_preset(y, sr, fx["preset"])
        notes.append(fx["preset"].lower())
    if fx["loudness"]:
        y = loudness(y, sr)
    else:
        y = np.clip(y, -1, 1)
    return y.astype(np.float32), sr, notes
