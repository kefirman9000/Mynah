"use strict";
// ===== Sound board (Chat page): grunts, laughs, yells, moans… for games and videos =====
// Sounds come from a built-in voice synthesizer (instant, works offline, no voice needed)
// or from a Mynah / Windows voice saying the sound. Then effects (pitch, gravel, robot,
// echo, reverb…) are applied. Takes can be saved as WAV files or as whole sound packs.
// The same effects can be put on a character's voice in chat, and replies can use
// [grunt] [yell] [scream]… tags that the board plays (Chat options → Game sounds).

// The same file runs in Mynah's Sound board window (board-host.js sets SFX_HOST = "mynah").
const SFX = (() => {
  const SOLO = typeof window !== "undefined" && !!window.MYNAH_LIVE_APP;   // the Mynah Live app: only the live panel (live.html)
  const HOST = (typeof window !== "undefined" && window.SFX_HOST) || "aicm";
  const SAVE_WHERE = HOST === "mynah" ? "Mynah's outputs\\Sound board" : "Documents\\Game Voice Sounds";
  const SR = 44100;
  let actx = null;
  function audioCtx() {
    if (!actx) actx = new AudioContext();
    if (actx.state === "suspended") actx.resume().catch(() => {});
    return actx;
  }
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  function rng(seed) {
    let a = seed >>> 0 || 1;
    return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  // ---------- the sounds ----------
  const SOUNDS = [
    ["grunt", "Grunt", "😤", "Action"], ["effort", "Strain", "🏋️", "Action"], ["hup", "Jump", "🦘", "Action"], ["hurt", "Hurt", "🤕", "Action"], ["death", "Death", "💀", "Action"],
    ["yell", "Yell", "📢", "Yells"], ["battle", "Battle cry", "⚔️", "Yells"], ["scream", "Scream", "😱", "Yells"], ["roar", "Roar", "🦁", "Yells"], ["growl", "Growl", "🐺", "Yells"],
    ["laugh", "Laugh", "😄", "Laughs"], ["evil", "Evil laugh", "😈", "Laughs"], ["chuckle", "Chuckle", "🙂", "Laughs"], ["giggle", "Giggle", "🤭", "Laughs"],
    ["groan", "Groan", "😩", "Moans & breaths"], ["moan", "Moan", "😫", "Moans & breaths"], ["sigh", "Sigh", "😮‍💨", "Moans & breaths"], ["gasp", "Gasp", "😮", "Moans & breaths"],
    ["pant", "Pant", "🥵", "Moans & breaths"], ["cough", "Cough", "😷", "Moans & breaths"], ["sneeze", "Sneeze", "🤧", "Moans & breaths"], ["sniff", "Sniff", "👃", "Moans & breaths"],
    ["throat", "Clear throat", "🗣", "Moans & breaths"], ["hmm", "Hmm", "🤔", "Moans & breaths"], ["hmph", "Hmph", "😒", "Moans & breaths"], ["shush", "Shush", "🤫", "Moans & breaths"],
    ["sob", "Sob", "😭", "Sad"], ["whimper", "Whimper", "🥺", "Sad"],
    ["attack", "Attack", "🗡️", "Combat"], ["oof", "Oof", "😵", "Combat"], ["knockout", "Knocked out", "💫", "Combat"],
    ["surprise", "Huh?", "😯", "Reactions"], ["aha", "Aha!", "💡", "Reactions"], ["disgust", "Ew", "🤢", "Reactions"], ["yawn", "Yawn", "🥱", "Reactions"], ["snore", "Snore", "😴", "Reactions"],
  ].map(([id, label, emoji, group]) => ({ id, label, emoji, group }));
  const KEYS = "1234567890qwertyuiopasdfghjklzxcvbnm";
  SOUNDS.forEach((s, i) => (s.key = KEYS[i] || ""));
  const byId = Object.fromEntries(SOUNDS.map((s) => [s.id, s]));
  // Chat tags -> sounds. The first nine are Mynah Chatterbox Turbo's own tags.
  const TAGS = {
    laugh: "laugh", chuckle: "chuckle", sigh: "sigh", gasp: "gasp", cough: "cough", groan: "groan", sniff: "sniff", shush: "shush", "clear throat": "throat",
    grunt: "grunt", effort: "effort", hurt: "hurt", yell: "yell", "battle cry": "battle", scream: "scream", growl: "growl", roar: "roar", moan: "moan",
    pant: "pant", sob: "sob", whimper: "whimper", giggle: "giggle", "evil laugh": "evil", hmph: "hmph", sneeze: "sneeze",
  };
  const TURBO = { laugh: "laugh", chuckle: "chuckle", sigh: "sigh", gasp: "gasp", cough: "cough", groan: "groan", sniff: "sniff", shush: "shush", throat: "clear throat" };
  // What a speaking voice says for each sound.
  const SAY = {
    grunt: ["Hngh!", "Hmph!", "Uhh!"], effort: ["Hnnnnngh!", "Hrrrrnngh!"], hup: ["Hup!", "Hah!"], hurt: ["Agh!", "Ow!", "Ugh!"], death: ["Aaaarrgh…", "Nooooo…"],
    yell: ["Hey!", "Aaah!"], battle: ["Raaaaaaah!", "Aaaaaargh!"], scream: ["Aaaaaaaaah!"], roar: ["Rraaaaaawr!"], growl: ["Grrrrrrr…"],
    laugh: ["Ha ha ha ha!", "Hahaha!"], evil: ["Mwahahaha!", "Mwa ha ha ha haaa!"], chuckle: ["Heh heh.", "Heh."], giggle: ["Hee hee hee!", "Tee hee!"],
    groan: ["Uhhhhh…", "Ughhhh…"], moan: ["Mmmmhhh…", "Ohhhh…"], sigh: ["Haaah…", "Hhhh…"], gasp: ["Hah!", "Huh!"], pant: ["Hah… hah… hah…"],
    cough: ["Cough cough!"], sneeze: ["Ah… ah… achoo!"], sniff: ["Sniff."], throat: ["Ahem."], hmm: ["Hmmmm…"], hmph: ["Hmph."], shush: ["Shhhhh!"],
    sob: ["Huh… huh… ohhh…"], whimper: ["Mmmnnh… nnh…"],
    attack: ["Hyah!", "Hah!", "Yah!"], oof: ["Oof!", "Ugh!"], knockout: ["Uhhhh…", "Ohhh…"], surprise: ["Huh?", "Wha?"], aha: ["Aha!"], disgust: ["Eugh!", "Ew!"],
    yawn: ["Aaaahhhmm…"], snore: ["Hhhrrrkk… pffff…"],
  };

  // ---------- built-in voice synthesizer ----------
  // A glottal pulse (with jitter, shimmer and period doubling for roughness) plus
  // breath noise, through four formant resonators that move between vowels.
  const VOW = {
    a: [[730, 1090, 2440, 3400], [1, 0.55, 0.3, 0.18]], ae: [[660, 1720, 2410, 3300], [1, 0.5, 0.3, 0.18]],
    e: [[530, 1840, 2480, 3500], [1, 0.45, 0.3, 0.18]], i: [[290, 2290, 3010, 3600], [1, 0.3, 0.25, 0.15]],
    o: [[570, 840, 2410, 3300], [1, 0.6, 0.2, 0.12]], u: [[310, 870, 2240, 3300], [1, 0.45, 0.15, 0.1]],
    uh: [[640, 1190, 2390, 3400], [1, 0.5, 0.28, 0.16]], er: [[490, 1350, 1690, 3300], [1, 0.5, 0.35, 0.15]],
    m: [[280, 1300, 2300, 3300], [1, 0.12, 0.06, 0.04]], sh: [[2400, 3300, 4500, 6000], [0.4, 1, 0.8, 0.5]],
  };
  const BW = [90, 110, 160, 220];
  function val(p, t) {
    if (typeof p !== "object") return p;
    if (t <= p[0][0]) return p[0][1];
    for (let k = 1; k < p.length; k++) if (t <= p[k][0]) { const [t0, v0] = p[k - 1], [t1, v1] = p[k]; return v0 + (v1 - v0) * ((t - t0) / (t1 - t0 || 1)); }
    return p[p.length - 1][1];
  }
  function vowelAt(v, t) {
    if (typeof v === "string") return VOW[v] || VOW.uh;
    let k = 1;
    while (k < v.length - 1 && t > v[k][0]) k++;
    const [t0, a] = v[k - 1], [t1, b] = v[k];
    const x = clamp((t - t0) / (t1 - t0 || 1), 0, 1), A = VOW[a] || VOW.uh, B = VOW[b] || VOW.uh;
    return [A[0].map((f, i) => f + (B[0][i] - f) * x), A[1].map((g, i) => g + (B[1][i] - g) * x)];
  }
  // Glottal pulse. Louder (effort) = a sharper closing, so a brighter, harder voice.
  function rosen(p, tp, tn) { return p < tp ? 0.5 * (1 - Math.cos((Math.PI * p) / tp)) : p < tp + tn ? Math.cos((Math.PI / 2) * ((p - tp) / tn)) : 0; }
  function synth(segs, v, seed, effort = 0.6) {
    const r = rng(seed);
    const total = segs.reduce((s, g) => s + g.dur + (g.gap || 0), 0) + 0.12;
    const out = new Float32Array(Math.ceil(total * SR));
    const res = [0, 1, 2, 3].map(() => ({ y1: 0, y2: 0, a0: 0, b1: 0, b2: 0, g: 0 }));
    let phase = 0, prevG = 0, per = 0, jit = 1, shim = 1, idx = 0, drift = 0;
    const tp = 0.46 - 0.1 * effort, tn = 0.24 - 0.14 * effort;
    const filt = (x) => {
      let y = 0;
      for (const q of res) { const o = q.a0 * x + q.b1 * q.y1 + q.b2 * q.y2; q.y2 = q.y1; q.y1 = o; y += o * q.g; }
      return y;
    };
    for (const g of segs) {
      const len = Math.max(1, Math.round(g.dur * SR));
      const att = g.att ?? 0.02, rel = g.rel ?? 0.08;
      for (let i = 0; i < len; i++, idx++) {
        const t = i / len, ts = i / SR;
        if ((i & 31) === 0) {
          const [fs, gs] = vowelAt(g.vowel || "uh", t);
          for (let k = 0; k < 4; k++) {
            const f = Math.min(fs[k] * v.size, SR * 0.45), bw = BW[k] * (1 + v.breath * 0.6) * (g.vowel === "sh" ? 3 : 1);
            const rr = Math.exp((-Math.PI * bw) / SR), q = res[k];
            q.b1 = 2 * rr * Math.cos((2 * Math.PI * f) / SR); q.b2 = -rr * rr; q.a0 = 1 - rr; q.g = gs[k];
          }
        }
        let f0 = v.pitch * val(g.f0 ?? 1, t);
        if (g.vib) f0 *= Math.pow(2, (g.vib.depth / 12) * Math.sin(2 * Math.PI * g.vib.rate * ts));
        const rough = clamp(val(g.rough ?? 0, t) + v.rough, 0, 1);
        f0 = clamp(f0 * jit * (1 + drift), 30, 1400);
        phase += f0 / SR;
        if (phase >= 1) {
          phase -= 1; per++;
          jit = 1 + (r() - 0.5) * (0.02 + rough * 0.14);
          drift = drift * 0.985 + (r() - 0.5) * 0.004;   // slow wander, like a real voice
          shim = 1 - r() * (0.08 + rough * 0.45);
          if (rough > 0.3 && per % 2) shim *= 1 - (rough - 0.3) * 1.1;   // period doubling: a growl
        }
        const gl = rosen(phase, tp, tn), dg = ((gl - prevG) * SR) / f0 / 10;
        prevG = gl;
        const voiced = val(g.voiced ?? 1, t);
        let e = Math.min(1, ts / att) * Math.min(1, (g.dur - ts) / rel);
        e = e <= 0 ? 0 : e * e * (3 - 2 * e);
        // breath at the start and end of a voiced sound (people don't switch on like a buzzer)
        const noise = val(g.noise ?? 0.1, t) + v.breath * 0.35 * voiced + (voiced > 0.3 ? 0.35 * (1 - e) * (1 - e) : 0);
        const nz = r() * 2 - 1, mod = voiced > 0.3 ? 0.55 + 0.45 * gl : 1;
        let amp = val(g.amp ?? 1, t) * e;
        if (g.trem) amp *= 1 - g.trem.depth * 0.5 * (1 + Math.sin(2 * Math.PI * g.trem.rate * ts));
        out[idx] = filt((voiced * dg * shim + noise * nz * 0.35 * mod) * amp);
      }
      const gap = Math.round((g.gap || 0) * SR);
      for (let i = 0; i < gap && idx < out.length; i++, idx++) out[idx] = filt(0);   // let the resonators ring out
    }
    for (; idx < out.length; idx++) out[idx] = filt(0);
    // Take out the low rumble, then fit the level.
    let px = 0, py = 0;
    const c = 1 - (2 * Math.PI * 50) / SR;
    for (let i = 0; i < out.length; i++) { const y = out[i] - px + c * py; px = out[i]; out[i] = py = y; }
    return normalize(out, 0.9);
  }
  // A segment: dur in seconds, plus how pitch (× the voice's), vowel, voicing, noise… move over it.
  const S = (dur, o = {}) => ({ dur, ...o });
  const pick = (r, a) => a[Math.floor(r() * a.length) % a.length];
  // Each recipe: (intensity 0..1, length ×, random) -> segments.
  const RECIPES = {
    grunt: (I, L, r) => [S((0.16 + 0.12 * I) * L * (0.9 + 0.2 * r()), { f0: [[0, 1 + 0.15 * I], [1, 0.75]], vowel: pick(r, ["uh", "o", "uh"]), voiced: [[0, 0], [0.12, 1]], noise: [[0, 0.6], [0.2, 0.12 + 0.1 * I]], rough: 0.3 + 0.4 * I, att: 0.015, rel: 0.1 })],
    effort: (I, L) => [
      S((0.45 + 0.35 * I) * L, { f0: [[0, 0.95], [0.7, 1.1 + 0.2 * I], [1, 0.9]], vowel: [[0, "m"], [0.72, "m"], [0.85, "uh"], [1, "uh"]], noise: [[0, 0.1], [0.8, 0.15], [1, 0.35]], rough: 0.4 + 0.4 * I, vib: { rate: 7, depth: 0.6 }, amp: [[0, 0.4], [0.75, 1], [1, 0.8]], att: 0.05, rel: 0.08 }),
      S(0.18 * L, { voiced: 0.2, noise: 0.8, vowel: "a", amp: 0.5, att: 0.01, rel: 0.12 })],
    hup: (I, L) => [S(0.16 * L, { f0: [[0, 1.1], [1, 1.35 + 0.2 * I]], voiced: [[0, 0], [0.25, 1]], noise: [[0, 0.8], [0.3, 0.1]], rough: 0.15, att: 0.01, rel: 0.06 })],
    hurt: (I, L, r) => [S((0.22 + 0.15 * I) * L, { f0: [[0, 1.5 + 0.6 * I], [0.3, 1.35 + 0.5 * I], [1, 1]], vowel: [[0, pick(r, ["a", "ae"])], [1, "uh"]], voiced: [[0, 0.3], [0.08, 1]], noise: [[0, 0.7], [0.15, 0.2]], rough: 0.35 + 0.3 * I, att: 0.005, rel: 0.12 })],
    death: (I, L) => [
      S((0.9 + 0.6 * I) * L, { f0: [[0, 1.6 + 0.4 * I], [0.25, 1.4 + 0.3 * I], [1, 0.6]], vowel: [[0, "a"], [0.5, "uh"], [1, "o"]], voiced: [[0, 0.5], [0.05, 1], [0.8, 0.7], [1, 0.2]], noise: [[0, 0.4], [0.5, 0.25], [1, 0.6]], rough: [[0, 0.3], [1, 0.8]], vib: { rate: 5, depth: 0.4 }, amp: [[0, 1], [0.6, 0.8], [1, 0.25]], att: 0.01, rel: 0.35 }),
      S(0.35 * L, { voiced: 0, noise: 0.5, vowel: "uh", amp: 0.22, att: 0.05, rel: 0.25 })],
    yell: (I, L, r) => [S((0.4 + 0.3 * I) * L, { f0: [[0, 1.7 + 0.5 * I], [0.2, 1.95 + 0.6 * I], [1, 1.6 + 0.4 * I]], vowel: [[0, pick(r, ["a", "e", "ae"])], [1, "a"]], noise: 0.2, rough: 0.25 + 0.3 * I, vib: { rate: 6, depth: 0.25 }, att: 0.02, rel: 0.12 })],
    battle: (I, L) => [S((1 + 0.6 * I) * L, { f0: [[0, 1.5], [0.3, 1.9 + 0.4 * I], [1, 1.85 + 0.4 * I]], vowel: [[0, "er"], [0.12, "er"], [0.25, "a"], [1, "a"]], noise: 0.25, rough: 0.5 + 0.3 * I, vib: { rate: 5.5, depth: 0.35 }, amp: [[0, 0.8], [0.3, 1], [1, 1]], att: 0.04, rel: 0.2 })],
    scream: (I, L) => [S((0.8 + 0.5 * I) * L, { f0: [[0, 2.6 + 0.8 * I], [0.15, 3.1 + 0.9 * I], [1, 2.7 + 0.6 * I]], vowel: [[0, "a"], [0.3, "ae"], [1, "e"]], noise: 0.3, rough: 0.45 + 0.3 * I, vib: { rate: 7, depth: 0.6 }, att: 0.02, rel: 0.25 })],
    roar: (I, L) => [S((1 + 0.5 * I) * L, { f0: [[0, 0.9], [0.3, 1.05], [1, 0.8]], vowel: [[0, "o"], [0.3, "a"], [1, "a"]], noise: 0.45, rough: 0.85, trem: { rate: 12, depth: 0.3 }, att: 0.08, rel: 0.3 })],
    growl: (I, L) => [S((0.8 + 0.4 * I) * L, { f0: [[0, 0.62], [0.5, 0.68], [1, 0.58]], vowel: [[0, "uh"], [1, "o"]], noise: 0.3, rough: 0.9, trem: { rate: 16, depth: 0.45 }, att: 0.1, rel: 0.2, amp: 0.9 })],
    laugh: (I, L, r) => {
      const n = 4 + Math.round(3 * I) + Math.floor(r() * 2), out = [];
      for (let k = 0; k < n; k++) {
        const p = (1.45 + 0.35 * I - k * 0.06) * (1 + (r() - 0.5) * 0.1), a = 1 - (k / n) * 0.45;
        out.push(S(0.045 * L, { voiced: 0, noise: 0.7, vowel: "a", amp: 0.5 * a, att: 0.01, rel: 0.02 }));
        out.push(S((0.085 + 0.02 * r()) * L, { f0: [[0, p], [1, p * 0.9]], vowel: k % 2 ? "ae" : "a", noise: 0.25, rough: 0.15, amp: a, att: 0.01, rel: 0.04, gap: 0.035 * L }));
      }
      return out;
    },
    evil: (I, L, r) => {
      const out = [S(0.35 * L, { f0: 0.85, vowel: [[0, "m"], [0.4, "m"], [0.55, "a"], [1, "a"]], noise: 0.15, rough: 0.3, att: 0.03, rel: 0.05, gap: 0.04 })];
      const n = 4 + Math.round(2 * I);
      for (let k = 0; k < n; k++) {
        const p = 0.9 + (k / n) * 0.4 + (r() - 0.5) * 0.05;
        out.push(S(0.05 * L, { voiced: 0, noise: 0.7, vowel: "a", amp: 0.5, att: 0.01, rel: 0.02 }));
        out.push(S(0.13 * L, { f0: [[0, p], [1, p * 0.94]], vowel: "a", noise: 0.2, rough: 0.35, att: 0.01, rel: 0.05, gap: 0.05 * L }));
      }
      out.push(S(0.6 * L, { f0: [[0, 1.3], [1, 1]], vowel: "a", noise: 0.25, rough: 0.35, vib: { rate: 5, depth: 0.4 }, att: 0.02, rel: 0.3 }));
      return out;
    },
    chuckle: (I, L, r) => {
      const out = [];
      for (let k = 0; k < 3; k++) {
        out.push(S(0.03 * L, { voiced: 0, noise: 0.6, vowel: "e", amp: 0.4, att: 0.008, rel: 0.015 }));
        out.push(S(0.06 * L, { f0: [[0, 1.15 - k * 0.05], [1, 1.05 - k * 0.05]], vowel: "e", voiced: 0.8, noise: 0.35, amp: 0.6 * (0.6 + 0.4 * I), att: 0.008, rel: 0.03, gap: (0.05 + 0.02 * r()) * L }));
      }
      return out;
    },
    giggle: (I, L, r) => {
      const n = 6 + Math.round(3 * I), out = [];
      for (let k = 0; k < n; k++) out.push(S((0.055 + 0.015 * r()) * L, { f0: [[0, 2.1 - k * 0.04], [1, 1.95 - k * 0.04]], vowel: "i", noise: 0.3, voiced: [[0, 0.2], [0.3, 1]], att: 0.006, rel: 0.025, amp: 0.8, gap: 0.03 * L }));
      return out;
    },
    groan: (I, L) => [S((0.7 + 0.4 * I) * L, { f0: [[0, 1.05], [0.3, 1.12], [1, 0.78]], vowel: [[0, "o"], [0.5, "uh"], [1, "uh"]], noise: 0.25, rough: 0.35 + 0.3 * I, vib: { rate: 4, depth: 0.3 }, amp: [[0, 0.7], [0.3, 1], [1, 0.6]], att: 0.08, rel: 0.3 })],
    moan: (I, L) => [S((1 + 0.5 * I) * L, { f0: [[0, 1], [0.5, 1.08 + 0.1 * I], [1, 0.85]], vowel: [[0, "m"], [0.35, "m"], [0.55, "o"], [1, "uh"]], noise: 0.3, rough: 0.15, att: 0.15, rel: 0.4 })],
    sigh: (I, L) => [S((0.8 + 0.3 * I) * L, { f0: [[0, 1.15], [1, 0.8]], vowel: [[0, "a"], [1, "uh"]], voiced: [[0, 0], [0.15, 0.35], [0.7, 0.25], [1, 0]], noise: [[0, 0.9], [1, 0.6]], att: 0.12, rel: 0.45, amp: 0.8 })],
    gasp: (I, L) => [S((0.32 + 0.15 * I) * L, { f0: 1.8, vowel: [[0, "a"], [1, "o"]], voiced: [[0, 0], [0.7, 0.1], [1, 0.35]], noise: 1, att: 0.2, rel: 0.05 })],
    pant: (I, L, r) => {
      const n = 3 + Math.round(2 * I), out = [];
      for (let k = 0; k < n; k++) {
        out.push(S((0.17 + 0.03 * r()) * L, { f0: 1.2, vowel: "a", voiced: 0.12, noise: 0.9, amp: 0.8, att: 0.03, rel: 0.08, gap: 0.03 * L }));
        out.push(S(0.14 * L, { vowel: "uh", voiced: 0, noise: 0.7, amp: 0.55, att: 0.04, rel: 0.06, gap: 0.05 * L }));
      }
      return out;
    },
    cough: (I, L) => {
      const n = 2 + (I > 0.6 ? 1 : 0), out = [];
      for (let k = 0; k < n; k++) {
        out.push(S(0.03, { voiced: 0, noise: 1, vowel: "a", att: 0.003, rel: 0.01 }));
        out.push(S(0.1 * L, { f0: [[0, 1.2], [1, 0.9]], vowel: "uh", noise: 0.5, rough: 0.6, att: 0.005, rel: 0.06, gap: 0.12 * L }));
      }
      return out;
    },
    sneeze: (I, L) => [
      S(0.25 * L, { f0: [[0, 1.3], [1, 1.5]], vowel: "a", voiced: 0.9, noise: 0.3, amp: [[0, 0.3], [1, 0.55]], att: 0.05, rel: 0.05, gap: 0.05 }),
      S(0.3 * L, { f0: [[0, 1.5], [1, 1.8]], vowel: "a", voiced: 0.9, noise: 0.3, amp: [[0, 0.4], [1, 0.7]], att: 0.05, rel: 0.05, gap: 0.12 }),
      S(0.07, { vowel: "sh", voiced: 0, noise: 1, att: 0.003, rel: 0.03 }),
      S((0.2 + 0.1 * I) * L, { f0: [[0, 1.6], [1, 1.1]], vowel: "u", voiced: 0.8, noise: 0.4, att: 0.005, rel: 0.12 })],
    sniff: (I, L) => [S(0.09 * L, { vowel: "i", voiced: 0, noise: 0.8, amp: 0.5, att: 0.02, rel: 0.03, gap: 0.07 }), S(0.11 * L, { vowel: "i", voiced: 0, noise: 0.8, amp: 0.6, att: 0.02, rel: 0.04 })],
    throat: (I, L) => [S(0.12 * L, { f0: 1, vowel: "uh", noise: 0.5, rough: 0.7, att: 0.01, rel: 0.04, gap: 0.06 }), S(0.18 * L, { f0: [[0, 1.05], [1, 0.95]], vowel: "uh", noise: 0.4, rough: 0.6, att: 0.01, rel: 0.08 })],
    hmm: (I, L) => [S(0.6 * L, { f0: [[0, 1], [0.4, 1.12], [1, 0.95]], vowel: "m", noise: 0.05, att: 0.05, rel: 0.15, amp: 0.8 })],
    hmph: (I, L) => [S(0.16 * L, { f0: [[0, 1.1], [1, 0.9]], vowel: "m", noise: 0.08, att: 0.01, rel: 0.05, amp: 0.8 }), S(0.1 * L, { vowel: "m", voiced: 0, noise: 0.9, amp: 0.6, att: 0.005, rel: 0.06 })],
    shush: (I, L) => [S((0.5 + 0.3 * I) * L, { vowel: "sh", voiced: 0, noise: 1, att: 0.06, rel: 0.2 })],
    sob: (I, L, r) => {
      const n = 3 + Math.round(I), out = [];
      for (let k = 0; k < n; k++) {
        out.push(S(0.12 * L, { vowel: "uh", voiced: 0, noise: 0.6, amp: 0.4, att: 0.03, rel: 0.04, gap: 0.03 }));
        const p = 1.9 + (r() - 0.5) * 0.2;
        out.push(S((0.22 + 0.06 * r()) * L, { f0: [[0, p], [0.5, p * 1.1], [1, p * 0.85]], vowel: [[0, "u"], [1, "uh"]], voiced: 0.9, noise: 0.35, vib: { rate: 9, depth: 0.8 }, rough: 0.3, att: 0.02, rel: 0.1, gap: 0.06 * L }));
      }
      return out;
    },
    attack: (I, L, r) => [S((0.15 + 0.08 * I) * L, { f0: [[0, 1.4 + 0.3 * I], [0.3, 1.55 + 0.4 * I], [1, 1.2]], vowel: [[0, "ae"], [1, "a"]], voiced: [[0, 0], [0.18, 1]], noise: [[0, 0.9], [0.25, 0.2]], rough: 0.3 + 0.3 * I, att: 0.005, rel: 0.07 })],
    oof: (I, L) => [S(0.05, { vowel: "u", voiced: 0, noise: 0.9, att: 0.003, rel: 0.02 }), S((0.16 + 0.06 * I) * L, { f0: [[0, 1.05], [1, 0.8]], vowel: [[0, "u"], [1, "uh"]], noise: 0.3, rough: 0.35, att: 0.005, rel: 0.08 })],
    knockout: (I, L) => [S((0.9 + 0.4 * I) * L, { f0: [[0, 1.15], [1, 0.62]], vowel: [[0, "uh"], [0.6, "o"], [1, "m"]], noise: [[0, 0.3], [1, 0.5]], rough: [[0, 0.2], [1, 0.6]], amp: [[0, 0.9], [1, 0.3]], att: 0.03, rel: 0.4 })],
    surprise: (I, L) => [S(0.04, { vowel: "uh", voiced: 0, noise: 0.7, att: 0.005, rel: 0.02 }), S((0.22 + 0.08 * I) * L, { f0: [[0, 1.1], [1, 1.6 + 0.4 * I]], vowel: [[0, "uh"], [1, "uh"]], noise: 0.15, att: 0.01, rel: 0.06 })],
    aha: (I, L) => [S(0.12 * L, { f0: [[0, 1.0], [1, 1.1]], vowel: "a", noise: [[0, 0.7], [0.3, 0.15]], voiced: [[0, 0.2], [0.3, 1]], att: 0.01, rel: 0.03, gap: 0.03 }), S(0.05, { vowel: "a", voiced: 0, noise: 0.8, amp: 0.6, att: 0.005, rel: 0.02 }), S((0.18 + 0.06 * I) * L, { f0: [[0, 1.5], [1, 1.25]], vowel: "a", noise: 0.15, att: 0.008, rel: 0.08 })],
    disgust: (I, L) => [S((0.35 + 0.15 * I) * L, { f0: [[0, 1.2], [0.4, 1.1], [1, 0.95]], vowel: [[0, "e"], [0.5, "u"], [1, "u"]], noise: 0.25, rough: 0.35, att: 0.02, rel: 0.12, size: 1 })],
    yawn: (I, L) => [S((1.2 + 0.4 * I) * L, { f0: [[0, 1.05], [0.35, 1.25], [1, 0.8]], vowel: [[0, "a"], [0.6, "a"], [0.85, "o"], [1, "m"]], voiced: [[0, 0.2], [0.2, 0.8], [1, 0.6]], noise: [[0, 0.8], [0.3, 0.4], [1, 0.3]], att: 0.25, rel: 0.3 })],
    snore: (I, L) => [S((0.8 + 0.3 * I) * L, { f0: 0.55, vowel: [[0, "uh"], [1, "o"]], voiced: 0.5, noise: 0.8, rough: 0.95, trem: { rate: 28, depth: 0.7 }, amp: [[0, 0.3], [0.5, 1], [1, 0.4]], att: 0.25, rel: 0.2, gap: 0.25 }),
      S((0.7 + 0.2 * I) * L, { vowel: "u", voiced: 0, noise: 0.7, amp: 0.4, att: 0.2, rel: 0.3 })],
    whimper: (I, L) => [0, 1].map(() => S(0.4 * L, { f0: [[0, 2.3], [0.4, 2.5], [1, 1.9]], vowel: [[0, "i"], [1, "u"]], noise: 0.35, vib: { rate: 8, depth: 0.7 }, amp: 0.55, att: 0.04, rel: 0.15, gap: 0.12 })),
  };
  // Voices for the synthesizer: pitch in Hz, size (formants; under 1 = a bigger body).
  const VOICES = {
    man: { label: "Man", pitch: 115, size: 1, rough: 0.1, breath: 0.15 }, woman: { label: "Woman", pitch: 210, size: 1.17, rough: 0.05, breath: 0.2 },
    kid: { label: "Kid", pitch: 290, size: 1.3, rough: 0.03, breath: 0.2 }, old: { label: "Old", pitch: 135, size: 0.97, rough: 0.3, breath: 0.3 },
    brute: { label: "Brute", pitch: 88, size: 0.86, rough: 0.35, breath: 0.15 }, creature: { label: "Creature", pitch: 68, size: 0.74, rough: 0.6, breath: 0.3 },
    tiny: { label: "Tiny", pitch: 420, size: 1.45, rough: 0.1, breath: 0.15 },
  };


  // ---------- DSP: a voice changer (pitch and body size apart, like a real voice changer) ----------
  function fft(re, im, inv) {
    const n = re.length;
    for (let i = 1, j = 0; i < n; i++) {
      let bit = n >> 1;
      for (; j & bit; bit >>= 1) j ^= bit;
      j ^= bit;
      if (i < j) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
    }
    for (let len = 2; len <= n; len <<= 1) {
      const ang = ((inv ? 2 : -2) * Math.PI) / len, wr = Math.cos(ang), wi = Math.sin(ang), h = len >> 1;
      for (let i = 0; i < n; i += len) {
        let cr = 1, ci = 0;
        for (let k = 0; k < h; k++) {
          const a = i + k, b = a + h, tr = re[b] * cr - im[b] * ci, ti = re[b] * ci + im[b] * cr;
          re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti;
          const nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr;
        }
      }
    }
    if (inv) for (let i = 0; i < n; i++) { re[i] /= n; im[i] /= n; }
  }
  // Phase vocoder: shifts the pitch (harmonics) and the body size (formants, from the
  // spectral envelope) separately, changes speed without changing pitch, and can whisper
  // (noise through the voice's own envelope) or growl (an octave below, underneath).
  function voiceChange(x, o) {
    const p0 = o.pitch || 0, s = o.size || 1, speed = o.speed || 1, wh = clamp(o.whisper || 0, 0, 1), sub = clamp(o.growl || 0, 0, 1);
    const bend = o.bend || 0, shake = clamp(o.shake || 0, 0, 1), shape = o.shape || "line";
    // pitch (in semitones) over the sound: the bend shape plus a shake (tremble)
    const curve = (t) => (shape === "arch" ? Math.sin(Math.PI * t) - 0.5 : shape === "dip" ? 0.5 - Math.sin(Math.PI * t) : shape === "wave" ? 0.5 * Math.sin(4 * Math.PI * t) : t - 0.5);
    if (Math.abs(p0) < 0.03 && Math.abs(bend) < 0.05 && shake < 0.01 && Math.abs(s - 1) < 0.005 && Math.abs(speed - 1) < 0.005 && wh < 0.01 && sub < 0.01) return x;
    const N = 2048, H = 512, half = N / 2, Hs = Math.max(64, Math.round(H / speed)), L = 36;
    const win = new Float64Array(N);
    for (let i = 0; i < N; i++) win[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / N);
    const frames = Math.ceil(x.length / H) + 3, outLen = frames * Hs + N;
    const out = new Float64Array(outLen), wsum = new Float64Array(outLen);
    const lastPh = new Float64Array(half + 1), sumPh = new Float64Array(half + 1), sumSub = new Float64Array(half + 1);
    const re = new Float64Array(N), im = new Float64Array(N), cre = new Float64Array(N), cim = new Float64Array(N);
    const mag = new Float64Array(half + 1), frq = new Float64Array(half + 1), env = new Float64Array(half + 1);
    const sM = new Float64Array(half + 1), sF = new Float64Array(half + 1), uM = new Float64Array(half + 1), uF = new Float64Array(half + 1);
    const r = rng(4242), expct = (2 * Math.PI * H) / N, step = (2 * Math.PI * Hs) / N;
    const envAt = (q) => { if (q >= half) return 0; const i = Math.floor(q), f = q - i; return env[i] * (1 - f) + env[Math.min(half, i + 1)] * f; };
    for (let f = 0; f < frames; f++) {
      const pos = f * H - half, tt = clamp((f * H) / x.length, 0, 1), ts = (f * H) / SR;
      const p = Math.pow(2, (p0 + bend * curve(tt) + shake * 0.9 * Math.sin(2 * Math.PI * 6.5 * ts) + shake * 0.3 * Math.sin(2 * Math.PI * 2.3 * ts)) / 12);
      for (let i = 0; i < N; i++) { const k = pos + i; re[i] = (k >= 0 && k < x.length ? x[k] : 0) * win[i]; im[i] = 0; }
      fft(re, im, false);
      for (let k = 0; k <= half; k++) {
        const m = Math.hypot(re[k], im[k]), ph = Math.atan2(im[k], re[k]);
        let d = ph - lastPh[k] - k * expct; lastPh[k] = ph;
        d -= 2 * Math.PI * Math.round(d / (2 * Math.PI));
        mag[k] = m; frq[k] = k + d / expct;
      }
      // spectral envelope (cepstral smoothing): where the formants are
      for (let i = 0; i < N; i++) { cre[i] = Math.log(mag[i <= half ? i : N - i] + 1e-7); cim[i] = 0; }
      fft(cre, cim, false);
      for (let i = L; i <= N - L; i++) { cre[i] = 0; cim[i] = 0; }
      fft(cre, cim, true);
      for (let k = 0; k <= half; k++) env[k] = Math.exp(cre[k]);
      sM.fill(0); sF.fill(0); uM.fill(0); uF.fill(0);
      for (let k = 0; k <= half; k++) {
        const fine = mag[k] / (env[k] + 1e-9), j = Math.round(k * p);
        if (j <= half) { sM[j] += fine; sF[j] = frq[k] * p; }
        if (sub > 0.01) { const j2 = Math.round(k * p * 0.5); if (j2 <= half) { uM[j2] += fine; uF[j2] = frq[k] * p * 0.5; } }
      }
      for (let j = 0; j <= half; j++) {
        const e = envAt(j / s);
        sumPh[j] += sF[j] * step;
        let a = sM[j] * e * (1 - wh * 0.9), R = a * Math.cos(sumPh[j]), I = a * Math.sin(sumPh[j]);
        if (sub > 0.01) { sumSub[j] += uF[j] * step; const b = uM[j] * e * sub * 0.9; R += b * Math.cos(sumSub[j]); I += b * Math.sin(sumSub[j]); }
        if (wh > 0.01) { const w = e * wh * 0.55, th = r() * 2 * Math.PI; R += w * Math.cos(th); I += w * Math.sin(th); }
        re[j] = R; im[j] = I;
      }
      im[0] = 0; im[half] = 0;
      for (let j = 1; j < half; j++) { re[N - j] = re[j]; im[N - j] = -im[j]; }
      fft(re, im, true);
      const o0 = f * Hs;
      for (let i = 0; i < N; i++) { out[o0 + i] += re[i] * win[i]; wsum[o0 + i] += win[i] * win[i]; }
    }
    let wmax = 0;
    for (let i = 0; i < outLen; i++) wmax = Math.max(wmax, wsum[i]);
    const n = Math.round(x.length / speed), y = new Float32Array(n);
    for (let i = 0; i < n; i++) { const k = i + half; y[i] = k < outLen ? out[k] / Math.max(wsum[k], wmax * 0.1) : 0; }
    if (shake > 0.01) for (let i = 0; i < n; i++) y[i] *= 1 - shake * 0.35 * (0.5 + 0.5 * Math.sin((2 * Math.PI * 6.5 * i) / SR));   // a trembling voice wavers in loudness too
    return y;
  }
  // Rasp: a rattle of breath that follows the voice (old, sick, monster, witch).
  function rasp(x, amt, seed) {
    if (amt < 0.01) return x;
    const r = rng(seed), y = new Float32Array(x.length);
    const res = (f, bw) => { const rr = Math.exp((-Math.PI * bw) / SR); return { b1: 2 * rr * Math.cos((2 * Math.PI * f) / SR), b2: -rr * rr, a0: 1 - rr, y1: 0, y2: 0 }; };
    const f1 = res(1700, 900), f2 = res(3600, 1800);
    let env = 0, pk = 0;
    for (let i = 0; i < x.length; i++) pk = Math.max(pk, Math.abs(x[i]));
    for (let i = 0; i < x.length; i++) {
      const a = Math.abs(x[i]); env += (a - env) * (a > env ? 0.02 : 0.0015);
      const n = r() * 2 - 1;
      let o1 = f1.a0 * n + f1.b1 * f1.y1 + f1.b2 * f1.y2; f1.y2 = f1.y1; f1.y1 = o1;
      let o2 = f2.a0 * n + f2.b1 * f2.y1 + f2.b2 * f2.y2; f2.y2 = f2.y1; f2.y1 = o2;
      const flutter = 0.55 + 0.45 * Math.sin((2 * Math.PI * 47 * i) / SR + Math.sin(i / 900) * 3);
      y[i] = x[i] + amt * 3.2 * env * (o1 + o2) * flutter * (pk ? 1 / pk : 1);
    }
    return y;
  }
  // ---------- enhance: clean-up and polish ----------
  // Noise reduction: learn the background hiss from the quietest moments and take it out.
  function denoise(x, amt) {
    if (amt < 0.01 || x.length < 4096) return x;
    const N = 2048, H = 512, half = N / 2, frames = Math.ceil(x.length / H) + 3;
    const win = new Float64Array(N);
    for (let i = 0; i < N; i++) win[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / N);
    const specs = [];
    const re = new Float64Array(N), im = new Float64Array(N);
    for (let f = 0; f < frames; f++) {
      const pos = f * H - half;
      for (let i = 0; i < N; i++) { const k = pos + i; re[i] = (k >= 0 && k < x.length ? x[k] : 0) * win[i]; im[i] = 0; }
      fft(re, im, false);
      specs.push([re.slice(0, half + 1), im.slice(0, half + 1)]);
    }
    // per-bin noise level: the 15th percentile over time
    const noise = new Float64Array(half + 1), col = new Float64Array(frames);
    for (let k = 0; k <= half; k++) {
      for (let f = 0; f < frames; f++) col[f] = Math.hypot(specs[f][0][k], specs[f][1][k]);
      const sorted = Array.from(col).sort((a, b) => a - b);
      noise[k] = sorted[Math.floor(frames * 0.15)];
    }
    const out = new Float64Array(frames * H + N), wsum = new Float64Array(frames * H + N), over = 1 + amt * 2.5, floor = 0.12 - amt * 0.09;
    for (let f = 0; f < frames; f++) {
      const [sr, si] = specs[f];
      for (let k = 0; k <= half; k++) {
        const m = Math.hypot(sr[k], si[k]), g = m > 1e-9 ? Math.max(floor, 1 - (over * noise[k]) / m) : 0;
        re[k] = sr[k] * g; im[k] = si[k] * g;
      }
      for (let k = 1; k < half; k++) { re[N - k] = re[k]; im[N - k] = -im[k]; }
      fft(re, im, true);
      const o0 = f * H;
      for (let i = 0; i < N; i++) { out[o0 + i] += re[i] * win[i]; wsum[o0 + i] += win[i] * win[i]; }
    }
    const y = new Float32Array(x.length);
    for (let i = 0; i < x.length; i++) { const k = i + half; y[i] = out[k] / Math.max(wsum[k], 0.1); }
    return y;
  }
  // Noise gate: silence between sounds (breaths, room) is pulled down smoothly.
  function gate(x, amt) {
    if (amt < 0.01) return x;
    let pk = 0;
    for (let i = 0; i < x.length; i++) pk = Math.max(pk, Math.abs(x[i]));
    const th = pk * Math.pow(10, (-46 + amt * 30) / 20), y = new Float32Array(x.length);
    let env = 0, g = 1;
    for (let i = 0; i < x.length; i++) {
      const a = Math.abs(x[i]); env += (a - env) * (a > env ? 0.01 : 0.0004);
      const want = env > th ? 1 : 0.03;
      g += (want - g) * (want > g ? 0.01 : 0.0006);
      y[i] = x[i] * g;
    }
    return y;
  }
  // De-esser: tames sharp "s" and hiss.
  function deess(x, amt) {
    if (amt < 0.01) return x;
    const f = 5500, q = 0.7, w = (2 * Math.PI * f) / SR, al = Math.sin(w) / (2 * q), c = Math.cos(w), a0 = 1 + al;
    const b0 = (1 + c) / 2 / a0, b1 = -(1 + c) / a0, b2 = b0, a1 = (-2 * c) / a0, a2 = (1 - al) / a0;
    let x1 = 0, x2 = 0, y1 = 0, y2 = 0, env = 0, envAll = 0;
    const y = new Float32Array(x.length);
    for (let i = 0; i < x.length; i++) {
      const hp = b0 * x[i] + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; x2 = x1; x1 = x[i]; y2 = y1; y1 = hp;
      env += (Math.abs(hp) - env) * 0.01; envAll += (Math.abs(x[i]) - envAll) * 0.01;
      const ratio = envAll > 1e-6 ? env / envAll : 0, over = Math.max(0, ratio - (0.45 - amt * 0.25));
      y[i] = x[i] - hp * Math.min(0.9, over * 2.5 * amt);
    }
    return y;
  }
  // Even loudness: the same perceived level for every take (good for game sound packs).
  function loudness(x, target = -16) {
    let s = 0, n = 0;
    for (let i = 0; i < x.length; i += 2) { const v = x[i]; if (Math.abs(v) > 1e-4) { s += v * v; n++; } }
    if (!n) return x;
    const g = Math.pow(10, target / 20) / Math.sqrt(s / n);
    for (let i = 0; i < x.length; i++) { const v = x[i] * g; x[i] = Math.abs(v) < 0.8 ? v : Math.sign(v) * (0.8 + 0.19 * Math.tanh((Math.abs(v) - 0.8) / 0.19)); }   // soft limit
    return x;
  }
  // Match a reference: the long-term tone (10 bands) and level of a voice you like.
  const BANDS = [63, 125, 250, 500, 1000, 2000, 4000, 8000, 12000, 16000];
  function bandsOf(x) {
    const N = 4096, half = N / 2, re = new Float64Array(N), im = new Float64Array(N), e = new Float64Array(BANDS.length);
    let pk = 0;
    for (let i = 0; i < x.length; i++) pk = Math.max(pk, Math.abs(x[i]));
    let frames = 0, ss = 0, sn = 0;
    for (let pos = 0; pos + N <= x.length || (pos === 0 && x.length); pos += N / 2) {
      let rms = 0;
      for (let i = 0; i < N; i++) { const v = x[pos + i] || 0; rms += v * v; re[i] = v * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / N)); im[i] = 0; }
      rms = Math.sqrt(rms / N);
      if (rms < pk * 0.03) continue;   // skip silence
      ss += rms * rms; sn++;
      fft(re, im, false); frames++;
      BANDS.forEach((c, b) => { const lo = Math.max(1, Math.floor(((c / Math.SQRT2) * N) / SR)), hi = Math.min(half, Math.ceil(((c * Math.SQRT2) * N) / SR)); let t = 0; for (let k = lo; k <= hi; k++) t += re[k] * re[k] + im[k] * im[k]; e[b] += t / (hi - lo + 1); });
      if (pos + N > x.length) break;
    }
    if (!frames) return null;
    const db = Array.from(e, (v) => 10 * Math.log10(v / frames + 1e-12));
    const mean = db.slice(2, 8).reduce((a, b) => a + b, 0) / 6;
    return { bands: db.map((v) => +(v - mean).toFixed(2)), loud: +(10 * Math.log10(ss / Math.max(1, sn) + 1e-12)).toFixed(2) };
  }
  function crush(x, amt) {
    if (amt < 0.01) return x;
    const bits = Math.round(16 - 12 * amt), q = Math.pow(2, bits - 1), hold = 1 + Math.floor(amt * 9), y = new Float32Array(x.length);
    let v = 0;
    for (let i = 0; i < x.length; i++) { if (i % hold === 0) v = Math.round(x[i] * q) / q; y[i] = v; }
    return y;
  }

  // ---------- effects ----------
  const FX0 = { denoise: 0, gate: 0, deess: 0, low: 0, mid: 0, high: 0, warmth: 0, punch: 0, double: 0, even: false,
    bend: 0, shape: "line", shake: 0, match: 0, matchBands: null, matchName: "",
    pitch: 0, size: 1, speed: 1, whisper: 0, growl: 0, rasp: 0, breath: false, gravel: 0, crush: 0, robot: 0, warble: 0, crowd: 0,
    room: "room", reverb: 0, echo: 0, distance: 0, speaker: "none", tone: 0, reverse: false, volume: 1 };
  const ROOMS = { room: ["Small room", 0.5, 0.5, [0.007, 0.013, 0.021]], bathroom: ["Bathroom", 0.9, 0.05, [0.004, 0.006, 0.009, 0.012, 0.015]],
    hall: ["Big hall", 2.2, 0.3, [0.02, 0.035, 0.05]], cave: ["Cave", 3.4, 0.55, [0.03, 0.07, 0.11, 0.16]], cathedral: ["Cathedral", 5, 0.25, [0.04, 0.07, 0.1]],
    forest: ["Forest / outside", 0.9, 0.8, [0.05, 0.12, 0.2]], tunnel: ["Metal tunnel", 1.7, 0.05, [0.003, 0.006, 0.009, 0.012, 0.018, 0.024]] };
  const SPEAKERS = { none: "None", phone: "Phone call", radio: "Radio", walkie: "Walkie-talkie", megaphone: "Megaphone", helmet: "Helmet / mask", underwater: "Underwater", record: "Old record" };
  // Presets, in groups. Missing values = the defaults (FX0).
  const PRESETS = {
    none: ["None", "", {}],
    orc: ["Orc", "Fantasy", { pitch: -3, size: 0.85, gravel: 0.3, rasp: 0.3, growl: 0.15, reverb: 0.15 }],
    goblin: ["Goblin", "Fantasy", { pitch: 4, size: 1.25, rasp: 0.35, gravel: 0.15 }],
    troll: ["Troll", "Fantasy", { pitch: -6, size: 0.72, growl: 0.4, rasp: 0.4, reverb: 0.2 }],
    dwarf: ["Dwarf", "Fantasy", { pitch: -2, size: 1.1, gravel: 0.25, rasp: 0.15 }],
    elf: ["Elf", "Fantasy", { pitch: 2, size: 1.08, reverb: 0.3, room: "hall", warble: 0.1 }],
    giant: ["Giant", "Fantasy", { pitch: -8, size: 0.65, speed: 0.9, reverb: 0.4, room: "cave" }],
    dragon: ["Dragon", "Fantasy", { pitch: -9, size: 0.6, growl: 0.6, rasp: 0.5, gravel: 0.3, reverb: 0.35, room: "cave" }],
    witch: ["Witch", "Fantasy", { pitch: 3, size: 1.05, rasp: 0.5, whisper: 0.2 }],
    wizard: ["Wizard", "Fantasy", { pitch: -1, reverb: 0.45, room: "cathedral", echo: 0.15 }],
    fairy: ["Fairy", "Fantasy", { pitch: 9, size: 1.4, warble: 0.3, reverb: 0.35, room: "hall" }],
    zombie: ["Zombie", "Horror", { pitch: -3, size: 0.9, rasp: 0.6, growl: 0.3, speed: 0.85, gravel: 0.2 }],
    ghost: ["Ghost", "Horror", { whisper: 0.5, warble: 0.6, reverb: 0.7, room: "cathedral", echo: 0.3 }],
    demon: ["Demon", "Horror", { pitch: -7, size: 0.7, growl: 0.55, gravel: 0.5, reverb: 0.4, crowd: 0.2 }],
    vampire: ["Vampire", "Horror", { pitch: -2, size: 0.95, whisper: 0.15, reverb: 0.35, room: "hall" }],
    possessed: ["Possessed", "Horror", { crowd: 0.5, growl: 0.4, pitch: -4, reverb: 0.3, warble: 0.2 }],
    spirit: ["Whispering spirit", "Horror", { whisper: 1, reverb: 0.6, room: "cathedral", echo: 0.3 }],
    monster: ["Monster", "Horror", { pitch: -6, size: 0.75, growl: 0.5, gravel: 0.5, tone: -0.3 }],
    robot: ["Robot", "Sci-fi", { robot: 0.7, gravel: 0.1, tone: 0.15 }],
    cyborg: ["Cyborg", "Sci-fi", { robot: 0.35, speaker: "helmet", gravel: 0.15 }],
    alien: ["Alien", "Sci-fi", { pitch: 3, size: 1.3, robot: 0.3, warble: 0.5 }],
    ai: ["Computer AI", "Sci-fi", { robot: 0.2, crush: 0.15, echo: 0.15, tone: 0.1 }],
    marine: ["Space marine", "Sci-fi", { speaker: "helmet", gravel: 0.2, pitch: -1 }],
    walkie: ["Walkie-talkie", "Real world", { speaker: "walkie" }], phone: ["Phone call", "Real world", { speaker: "phone" }],
    radio: ["Radio", "Real world", { speaker: "radio" }], megaphone: ["Megaphone", "Real world", { speaker: "megaphone" }],
    far: ["Far away", "Real world", { distance: 0.7, room: "forest", reverb: 0.3 }], underwater: ["Underwater", "Real world", { speaker: "underwater" }],
    cave: ["Cave", "Real world", { room: "cave", reverb: 0.8, echo: 0.4 }], hall: ["Big hall", "Real world", { room: "hall", reverb: 0.6 }],
    bathroom: ["Bathroom", "Real world", { room: "bathroom", reverb: 0.5 }], army: ["Army (crowd)", "Real world", { crowd: 1, reverb: 0.25, room: "hall" }],
    chipmunk: ["Chipmunk", "Fun", { pitch: 9, size: 1.4, speed: 1.15 }], retro: ["Retro 8-bit", "Fun", { crush: 0.75 }],
    slowmo: ["Slow motion", "Fun", { speed: 0.55, pitch: -7 }], tiny: ["Tiny", "Fun", { pitch: 12, size: 1.6 }],
  };
  const pc = (v) => Math.round(v * 100) + "%";
  const fmtDb = (v) => (v > 0 ? "+" : "") + v + " dB";
  const SL = {
    Enhance: [["denoise", "Clean up", 0, 1, 0.05, (v) => (v < 0.02 ? "off" : pc(v))], ["gate", "Gate", 0, 1, 0.05, (v) => (v < 0.02 ? "off" : pc(v))], ["deess", "De-ess", 0, 1, 0.05, (v) => (v < 0.02 ? "off" : pc(v))],
      ["low", "Bass", -12, 12, 1, fmtDb], ["mid", "Mids", -12, 12, 1, fmtDb], ["high", "Treble", -12, 12, 1, fmtDb], ["warmth", "Warmth", 0, 1, 0.05, pc], ["punch", "Punch", 0, 1, 0.05, pc], ["double", "Double", 0, 1, 0.05, pc], ["match", "Match", 0, 1, 0.05, (v) => (v < 0.02 ? "off" : pc(v))]],
    Voice: [["pitch", "Pitch", -12, 12, 0.5, (v) => { v = Math.round(v * 2) / 2; return (v > 0 ? "+" : "") + v + " st"; }], ["size", "Body", 0.6, 1.6, 0.01, (v) => (v < 0.9 ? "bigger" : v > 1.12 ? "smaller" : "same")],
      ["speed", "Speed", 0.5, 1.6, 0.01, (v) => v.toFixed(2) + "×"],
      ["bend", "Bend", -12, 12, 0.5, (v) => (Math.abs(v) < 0.3 ? "flat" : (v > 0 ? "up " : "down ") + Math.abs(Math.round(v * 2) / 2) + " st")], ["shake", "Shake", 0, 1, 0.05, (v) => (v < 0.02 ? "steady" : pc(v))], ["whisper", "Whisper", 0, 1, 0.05, pc], ["growl", "Growl", 0, 1, 0.05, pc], ["rasp", "Rasp", 0, 1, 0.05, pc]],
    Texture: [["gravel", "Gravel", 0, 1, 0.05, pc], ["crush", "8-bit", 0, 1, 0.05, pc], ["robot", "Robot", 0, 1, 0.05, pc], ["warble", "Warble", 0, 1, 0.05, pc],
      ["crowd", "Crowd", 0, 1, 0.05, (v) => (v < 0.05 ? "just one" : 1 + Math.round(v * 5) + " voices")]],
    Space: [["reverb", "Room", 0, 1, 0.05, pc], ["echo", "Echo", 0, 1, 0.05, pc], ["distance", "Distance", 0, 1, 0.05, (v) => (v < 0.05 ? "close" : pc(v))]],
    Mix: [["tone", "Tone", -1, 1, 0.05, (v) => (v < -0.02 ? "darker" : v > 0.02 ? "brighter" : "normal")], ["volume", "Volume", 0, 1.5, 0.05, pc]],
  };
  const ALLSL = Object.values(SL).flat();
  const ENH = new Set(SL.Enhance.map((x) => x[0]).concat(["even", "match", "matchBands", "matchName"]));
  const SHAPES = { line: "Straight", arch: "Up, then down", dip: "Down, then up", wave: "Wavy" };
  // One click: a cleaner, fuller, punchier voice at an even level.
  const AUTO_ENHANCE = { denoise: 0.35, gate: 0.25, deess: 0.35, low: 2, mid: 0, high: 3, warmth: 0.25, punch: 0.45, double: 0, even: true };
  function fixFx(f) {
    f = { ...FX0, ...(f || {}) };
    if (f.radio > 0.3 && f.speaker === "none") f.speaker = "radio";   // effects saved by 1.9.0
    delete f.radio;
    if (!ROOMS[f.room]) f.room = "room";
    if (!SPEAKERS[f.speaker]) f.speaker = "none";
    if (!SHAPES[f.shape]) f.shape = "line";
    return f;
  }
  // A random effect. wild: 0 = small changes around the deck's own effect, 1 = anything goes.
  function randomFx(base, wild, r = Math.random) {
    const f = fixFx(base);
    if (wild > 0.5 && r() < 0.5) {
      const keys = Object.keys(PRESETS).filter((k) => k !== "none");
      Object.assign(f, FX0, PRESETS[keys[Math.floor(r() * keys.length)]][2]);
      f.preset = "";
    }
    const j = (k, a, b, amt) => (f[k] = clamp(f[k] + (r() * 2 - 1) * amt * (b - a), a, b));
    const amt = 0.08 + wild * 0.35;
    for (const [k, , a, b] of ALLSL) if (k !== "volume" && !ENH.has(k)) j(k, a, b, k === "pitch" || k === "size" || k === "speed" ? amt : amt * (f[k] > 0.02 || r() < wild * 0.3 ? 1 : 0));
    if (r() < wild * 0.25) f.speaker = pick(r, Object.keys(SPEAKERS));
    if (r() < wild * 0.35) f.room = pick(r, Object.keys(ROOMS));
    f.breath = r() < 0.3 ? !f.breath : f.breath;
    if (r() < wild * 0.3) f.shape = pick(r, Object.keys(SHAPES));
    return f;
  }
  function driveCurve(k) {
    const n = 1024, c = new Float32Array(n), a = 1 + k * 30;
    for (let i = 0; i < n; i++) { const x = (i / (n - 1)) * 2 - 1; c[i] = Math.tanh(a * x) / Math.tanh(a); }
    return c;
  }
  const impCache = {};
  function impulse(c, room) {
    const key = room + c.sampleRate;
    const [, secs, damp, early] = ROOMS[room] || ROOMS.room;
    if (impCache[key] && impCache[key].sampleRate === c.sampleRate) { const b = c.createBuffer(2, impCache[key].length, c.sampleRate); for (let ch = 0; ch < 2; ch++) b.copyToChannel(impCache[key].data[ch], ch); return b; }
    const len = Math.floor(c.sampleRate * secs), b = c.createBuffer(2, len, c.sampleRate), r = rng(7), data = [];
    for (let ch = 0; ch < 2; ch++) {
      const d = b.getChannelData(ch);
      let y = 0;
      for (let i = 0; i < len; i++) {
        const t = i / len, k = 1 - damp * t * 0.95;   // the tail gets darker as it dies away
        y += (r() * 2 - 1 - y) * clamp(k, 0.02, 1);
        d[i] = y * Math.pow(10, (-3 * t)) ;
      }
      early.forEach((tm, n) => { const i = Math.floor(tm * c.sampleRate * (1 + ch * 0.07)); if (i < len) d[i] += (0.8 - n * 0.1) * (n % 2 ? -1 : 1); });
      data.push(d.slice());
    }
    impCache[key] = { sampleRate: c.sampleRate, length: len, data };
    return b;
  }
  function tailOf(f) { return Math.min(6, 0.1 + (f.echo > 0.01 ? 1.4 + f.echo * 1.6 : 0) + (f.reverb > 0.01 || f.distance > 0.01 ? ROOMS[f.room][1] : 0)); }
  // Effects after the voice changer, as an audio graph (rendered offline).
  function chain(c, input, f) {
    const starts = [];
    let node = input;
    const link = (n) => { node.connect(n); node = n; return n; };
    const bq = (type, freq, q, gain) => { const b = c.createBiquadFilter(); b.type = type; b.frequency.value = freq; if (q) b.Q.value = q; if (gain) b.gain.value = gain; return b; };
    const shaper = (k) => { const w = c.createWaveShaper(); w.curve = driveCurve(k); w.oversample = "4x"; return w; };
    // enhance first: match a reference, EQ, warmth, punch
    link(bq("highpass", 70, 0.7));   // rumble out
    if (f._matchGains) f._matchGains.forEach((g, b) => { if (Math.abs(g) > 0.3) link(bq(b === 0 ? "lowshelf" : b === BANDS.length - 1 ? "highshelf" : "peaking", BANDS[b], 1.4, g)); });
    if (Math.abs(f.low) > 0.4) link(bq("lowshelf", 140, 0, f.low));
    if (Math.abs(f.mid) > 0.4) link(bq("peaking", 1100, 0.8, f.mid));
    if (Math.abs(f.high) > 0.4) link(bq("highshelf", 5000, 0, f.high));
    if (f.warmth > 0.01) {
      link(bq("lowshelf", 260, 0, f.warmth * 4)); link(bq("highshelf", 9000, 0, -f.warmth * 3));
      const pre = c.createGain(); pre.gain.value = 1 + f.warmth * 1.5; link(pre); link(shaper(f.warmth * 0.12));
      const post = c.createGain(); post.gain.value = 1 / (1 + f.warmth * 1.2); link(post);
    }
    if (f.punch > 0.01) {
      const k = c.createDynamicsCompressor();
      k.threshold.value = -12 - f.punch * 26; k.ratio.value = 2 + f.punch * 6; k.knee.value = 8; k.attack.value = 0.004 + (1 - f.punch) * 0.01; k.release.value = 0.12;
      link(k);
      const mk = c.createGain(); mk.gain.value = Math.pow(10, (f.punch * 10) / 20); link(mk);
    }
    if (f.gravel > 0.01) {
      const pre = c.createGain(); pre.gain.value = 1 + f.gravel * 4; link(pre); link(shaper(f.gravel));
      const post = c.createGain(); post.gain.value = 1 / (1 + f.gravel * 2); link(post);
    }
    if (f.robot > 0.01) {
      const dry = c.createGain(), ring = c.createGain(), mix = c.createGain(), osc = c.createOscillator();
      dry.gain.value = 1 - f.robot * 0.85; ring.gain.value = 0; osc.frequency.value = 35 + f.robot * 55; osc.connect(ring.gain); starts.push(osc);
      const comb = c.createDelay(0.05), fb = c.createGain(), wet = c.createGain();
      comb.delayTime.value = 0.0065; fb.gain.value = 0.35 + f.robot * 0.35; wet.gain.value = f.robot * 1.5;
      node.connect(dry); node.connect(ring); ring.connect(comb); comb.connect(fb); fb.connect(comb); comb.connect(wet); ring.connect(wet);
      dry.connect(mix); wet.connect(mix); node = mix;
    }
    if (f.warble > 0.01 || f.speaker === "underwater") {
      const w = Math.max(f.warble, f.speaker === "underwater" ? 0.7 : 0);
      const d = c.createDelay(0.05), lfo = c.createOscillator(), lg = c.createGain();
      d.delayTime.value = 0.012; lfo.frequency.value = 4 + w * 3; lg.gain.value = 0.0015 + w * 0.005;
      lfo.connect(lg); lg.connect(d.delayTime); starts.push(lfo); link(d);
    }
    switch (f.speaker) {
      case "phone": link(bq("highpass", 400, 0.7)); link(bq("lowpass", 3200, 0.7)); link(shaper(0.25)); break;
      case "radio": link(bq("highpass", 320, 0.9)); link(bq("lowpass", 3800, 0.9)); link(bq("peaking", 1500, 1, 4)); link(shaper(0.4)); break;
      case "walkie": link(bq("highpass", 550, 1.2)); link(bq("lowpass", 2700, 1.2)); link(bq("peaking", 1800, 1.4, 8)); link(shaper(0.75)); break;
      case "megaphone": link(bq("highpass", 650, 1)); link(bq("lowpass", 4200, 1)); link(bq("peaking", 1800, 1.2, 10)); link(shaper(0.85)); break;
      case "helmet": {
        const d = c.createDelay(0.02), fb = c.createGain(), mix = c.createGain();
        d.delayTime.value = 0.0013; fb.gain.value = 0.55; node.connect(mix); node.connect(d); d.connect(fb); fb.connect(d); d.connect(mix); node = mix;
        link(bq("peaking", 900, 1.5, 7)); link(bq("lowpass", 3200, 0.8)); break;
      }
      case "underwater": link(bq("lowpass", 520, 3)); link(bq("peaking", 300, 1, 6)); break;
      case "record": link(bq("highpass", 260, 0.8)); link(bq("lowpass", 3000, 0.8)); link(bq("peaking", 1200, 0.8, 3)); link(shaper(0.2)); break;
    }
    if (f.tone < -0.02) link(bq("lowpass", 12000 * Math.pow(500 / 12000, -f.tone), 0.7));
    else if (f.tone > 0.02) { link(bq("highpass", 40 * Math.pow(600 / 40, f.tone), 0.7)); link(bq("highshelf", 3500, 0, 6 * f.tone)); }
    if (f.distance > 0.01) link(bq("lowpass", 1400 + 15000 * Math.pow(1 - f.distance, 2), 0.7));
    const out = c.createGain(), dry = c.createGain();
    node.connect(dry); dry.connect(out);
    dry.gain.value = 1 - f.distance * 0.7;
    if (f.echo > 0.01) {
      const d = c.createDelay(2), fb = c.createGain(), wet = c.createGain(), lp = bq("lowpass", 3500);
      d.delayTime.value = 0.18 + f.echo * 0.25; fb.gain.value = 0.25 + f.echo * 0.4; wet.gain.value = 0.3 + f.echo * 0.4;
      node.connect(d); d.connect(lp); lp.connect(fb); fb.connect(d); lp.connect(wet); wet.connect(out);
    }
    const rv = clamp(f.reverb + f.distance * 0.6, 0, 1);
    if (rv > 0.01) {
      const cv = c.createConvolver(), wet = c.createGain();
      cv.buffer = impulse(c, f.room); wet.gain.value = rv * 0.8; dry.gain.value *= 1 - rv * 0.4;
      node.connect(cv); cv.connect(wet); wet.connect(out);
    }
    return { out, starts };
  }
  function normalize(d, peak) {
    let m = 0;
    for (let i = 0; i < d.length; i++) { const a = Math.abs(d[i]); if (a > m) m = a; }
    if (m > 1e-6) { const g = peak / m; for (let i = 0; i < d.length; i++) d[i] *= g; }
    return d;
  }
  // Cut silence at the start and end (voices leave some), with tiny fades.
  function trim(d, keepStart) {
    let m = 0;
    for (let i = 0; i < d.length; i++) m = Math.max(m, Math.abs(d[i]));
    const th = Math.max(m * 0.01, 1e-4);
    let a = 0, b = d.length - 1;
    if (!keepStart) while (a < b && Math.abs(d[a]) < th) a++;
    while (b > a && Math.abs(d[b]) < th) b--;
    a = Math.max(0, a - 220); b = Math.min(d.length - 1, b + 880);
    const out = d.slice(a, b + 1), f = Math.min(128, out.length >> 2);
    for (let i = 0; i < f; i++) { if (!keepStart) out[i] *= i / f; out[out.length - 1 - i] *= i / f; }
    return out;
  }
  // Every effect on a sound (Float32Array, 44.1 kHz). extraSemis: the take's random variation.
  async function applyFx(data, fx, extraSemis = 0, seed = 1) {
    const f = fixFx(fx);
    let x = deess(gate(denoise(data, f.denoise), f.gate), f.deess);
    if (f.reverse) x = x.slice().reverse();
    x = voiceChange(x, { pitch: f.pitch + extraSemis, size: f.size, speed: f.speed, whisper: f.whisper, growl: f.growl, bend: f.bend, shape: f.shape, shake: f.shake });
    x = rasp(x, f.rasp, seed);
    if (f.match > 0.01 && f.matchBands && f.matchBands.bands) {
      const mine = bandsOf(x);
      if (mine) f._matchGains = f.matchBands.bands.map((v, b) => clamp((v - mine.bands[b]) * f.match, -10, 10));
    }
    if (f.breath) {
      const inh = normalize(synth([S(0.38, { vowel: [[0, "a"], [1, "uh"]], voiced: 0, noise: 1, amp: [[0, 0.3], [1, 0.8]], att: 0.2, rel: 0.04 })], { pitch: 150, size: f.size, rough: 0, breath: 0 }, seed), 0.22);
      let pk = 0; for (let i = 0; i < x.length; i++) pk = Math.max(pk, Math.abs(x[i]));
      const y = new Float32Array(inh.length + Math.round(SR * 0.05) + x.length);
      for (let i = 0; i < inh.length; i++) y[i] = inh[i] * (pk || 1);
      y.set(x, inh.length + Math.round(SR * 0.05)); x = y;
    }
    const crowdN = f.crowd > 0.04 ? Math.round(f.crowd * 5) : 0;
    const len = Math.ceil((x.length / SR + tailOf(f) + (crowdN ? 0.08 : 0)) * SR);
    const oc = new OfflineAudioContext(1, len, SR);
    const b = oc.createBuffer(1, x.length, SR); b.copyToChannel(x, 0);
    const mix = oc.createGain();
    const srcs = [];
    const add = (rate, at, gain) => { const s = oc.createBufferSource(), g = oc.createGain(); s.buffer = b; s.playbackRate.value = rate; g.gain.value = gain; s.connect(g); g.connect(mix); srcs.push([s, at]); };
    add(1, 0, 1);
    if (f.double > 0.02) { add(Math.pow(2, 0.09 / 12), 0.017, f.double * 0.7); add(Math.pow(2, -0.08 / 12), 0.026, f.double * 0.55); }   // a tight double: fuller, like two takes
    const r = rng(seed + 9);
    for (let k = 0; k < crowdN; k++) add(Math.pow(2, ((r() * 2 - 1) * (0.2 + 0.3 * r())) / 12), 0.012 + r() * 0.05, 0.75);   // other voices, a little off
    const ch = chain(oc, mix, f);
    ch.out.connect(oc.destination); ch.starts.forEach((o) => o.start(0)); srcs.forEach(([s, at]) => s.start(at));
    const res = await oc.startRendering();
    let out = crush(res.getChannelData(0).slice(), f.crush);
    out = trim(out, true);
    const matchLoud = f.match > 0.01 && f.matchBands && f.matchBands.loud ? clamp(f.matchBands.loud, -30, -8) : null;
    if (f.even || matchLoud !== null) { out = loudness(out, (matchLoud ?? -16) + 6 * (Math.min(1.5, f.volume) - 1) - f.distance * 7); return out; }
    return normalize(out, 0.9 * Math.min(1, f.volume) * (1 - f.distance * 0.55));
  }
  const fxActive = (f) => { f = fixFx(f); return Object.keys(FX0).some((k) => (k === "matchBands" || k === "matchName" || k === "shape" ? false : typeof FX0[k] === "number" ? Math.abs(f[k] - FX0[k]) > 0.01 : f[k] !== FX0[k] && !(k === "room" && f.reverb < 0.01 && f.distance < 0.01))) || (f.match > 0.01 && !!f.matchBands); };

  // ---------- sounds from speaking voices, recordings, and Mynah's voice changer ----------
  async function decodeMono(ab) {
    const b = await new OfflineAudioContext(1, 1, SR).decodeAudioData(ab);
    const d = b.getChannelData(0).slice();
    if (b.numberOfChannels > 1) { const e = b.getChannelData(1); for (let i = 0; i < d.length; i++) d[i] = (d[i] + e[i]) / 2; }
    return d;
  }
  const turboOn = () => { const i = voice.info; return !!(i && i.running && i.mynah && i.mynah.tagsWork); };
  function sayText(id, I, r) {
    if (TURBO[id] && turboOn()) return "[" + TURBO[id] + "]";
    return pick(r, SAY[id] || ["Hm."]);
  }
  const hdr = () => ({ "X-AICM-Token": TOKEN, "Content-Type": "application/json" });
  async function errOf(resp, m) { try { m = (await resp.json()).error || m; } catch {} return new Error(m); }
  async function speakWith(sel, text, style, strict) {
    let resp;
    if (sel.startsWith("mynah:")) {
      if (!(await voiceReady(sel))) throw new Error("Mynah's voice isn't ready");
      resp = await fetch("/api/voice/speak", { method: "POST", headers: hdr(), body: JSON.stringify({ text, voice: sel.slice(6), style, speed: 1 }) });
    } else if (sel.startsWith("win:")) {
      resp = await fetch("/api/voice/win-wav", { method: "POST", headers: hdr(), body: JSON.stringify({ text, voice: sel.slice(4), speed: 1, strict: !!strict }) });
    } else throw new Error("Pick a voice");
    if (!resp.ok) throw await errOf(resp, "The voice couldn't make that sound.");
    return trim(await decodeMono(await resp.arrayBuffer()));
  }
  const ttsCache = new Map();   // key -> up to 4 takes, reused so pads answer instantly
  async function ttsTake(sel, id, text, I, force, r) {
    const style = I < 0.35 ? "Calm" : I < 0.7 ? "Expressive" : "Very dramatic";
    text = text || sayText(id, I, r);
    const key = sel + "|" + text + "|" + style;
    const have = ttsCache.get(key) || [];
    if (have.length >= 4 && !force) return have[Math.floor(r() * have.length)];
    const d = await speakWith(sel, text, style);
    have.push(d); if (have.length > 6) have.shift();
    ttsCache.set(key, have);
    return d;
  }
  const canRevoice = () => !!(voice.info && voice.info.canConvert);
  const revoiceCache = new WeakMap();
  // Mynah's voice changer: the same sound (its timing and feeling) in a cloned voice.
  async function revoice(d, name, cache) {
    if (cache) { const m = revoiceCache.get(d); if (m && m[name]) return m[name]; }
    if (!(await voiceReady("mynah:" + name))) throw new Error("Mynah's voice isn't ready");
    const p = (async () => {
      const resp = await fetch("/api/voice/convert?voice=" + encodeURIComponent(name), { method: "POST", headers: { "X-AICM-Token": TOKEN, "Content-Type": "audio/wav" }, body: wav(d) });
      if (!resp.ok) throw await errOf(resp, "Mynah couldn't change the voice.");
      return normalize(trim(await decodeMono(await resp.arrayBuffer())), 0.9);
    })();
    if (cache) { const m = revoiceCache.get(d) || {}; m[name] = p; revoiceCache.set(d, m); p.catch(() => delete m[name]); }
    return p;
  }
  // Your own recordings and sound files, kept in the browser's storage for this app.
  const clips = [];
  let db = null;
  function openDb() {
    if (db) return db;
    db = new Promise((res, rej) => { const q = indexedDB.open("aicm-sfx", 1); q.onupgradeneeded = () => q.result.createObjectStore("clips", { keyPath: "id" }); q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
    return db;
  }
  async function dbDo(mode, fn) { const d = await openDb(); return new Promise((res, rej) => { const t = d.transaction("clips", mode), s = t.objectStore("clips"); const q = fn(s); t.oncomplete = () => res(q && q.result); t.onerror = () => rej(t.error); }); }
  async function loadClips() {
    try { const all = (await dbDo("readonly", (s) => s.getAll())) || []; clips.splice(0, clips.length, ...all.sort((a, b) => a.at - b.at)); } catch (e) { console.error(e); }
  }
  async function addClip(name, data, extra = {}) {
    const c = { id: "c" + Date.now() + Math.floor(Math.random() * 1e4), name: String(name).slice(0, 40), data: trim(normalize(data, 0.9)), at: Date.now(), ...extra };
    clips.push(c);
    try { await dbDo("readwrite", (s) => s.put(c)); } catch (e) { console.error(e); }
    return c;
  }
  const loose = () => clips.filter((c) => !c.session);
  async function removeClip(id) { const i = clips.findIndex((c) => c.id === id); if (i >= 0) clips.splice(i, 1); try { await dbDo("readwrite", (s) => s.delete(id)); } catch {} }

  // Emotions and age: they reshape any sound (synth, voice, recording) through the effect.
  const EMOTIONS = {
    neutral: ["😐 Neutral", {}],
    angry: ["😠 Angry", { fx: { pitch: -1, rasp: 0.15, gravel: 0.15, punch: 0.3, bend: -3 }, synth: { rough: 0.25 }, I: 0.25, L: -0.1 }],
    scared: ["😨 Scared", { fx: { pitch: 3, shake: 0.55, whisper: 0.1, speed: 0.08, bend: 3 }, synth: { breath: 0.2 }, I: 0.1 }],
    hurt: ["🤕 Hurt", { fx: { pitch: 2, rasp: 0.2, shake: 0.25, bend: -4 }, synth: { rough: 0.15 }, I: 0.2 }],
    sad: ["😢 Sad", { fx: { pitch: 1, shake: 0.3, whisper: 0.1, bend: -3 }, synth: { breath: 0.25 }, I: -0.2, L: 0.2 }],
    tired: ["😴 Tired", { fx: { pitch: -2, speed: -0.18, whisper: 0.15, bend: -2 }, synth: { breath: 0.3 }, I: -0.35, L: 0.3 }],
    happy: ["😄 Happy", { fx: { pitch: 2, high: 2, speed: 0.05, bend: 2, shape: "arch" }, I: 0.1 }],
    smug: ["😏 Smug", { fx: { pitch: -1, speed: -0.08, bend: 1.5, shape: "dip" }, I: -0.1, L: 0.15 }],
    crazy: ["🤪 Crazy", { fx: { pitch: 2, shake: 0.4, warble: 0.2, bend: 5, shape: "wave" }, I: 0.3 }],
  };
  // ---------- two decks (A and B), each with its own voice and effect ----------
  const DECK0 = () => ({ src: "synth", voice: "man", synth: { ...VOICES.man }, intensity: 0.6, length: 1, vary: { pitch: 0.7, length: 0.1, intensity: 0.1, fx: 0 }, emotion: "neutral", emoAmt: 0.7, age: 0, fx: { ...FX0 }, preset: "none", revoice: "",
    jam: { group: "all", wild: 0.4, gap: 0.6, randomFx: true } });
  const saved = (() => { try { return JSON.parse(localStorage.getItem("sfxState") || "{}"); } catch { return {}; } })();
  const st = { cur: 0, pack: saved.pack || "My game", chatSrc: saved.chatSrc || "voice", decks: [] };
  if (Array.isArray(saved.decks) && saved.decks.length === 2) st.decks = saved.decks.map((d) => ({ ...DECK0(), ...d, jam: { ...DECK0().jam, ...(d.jam || {}) } }));
  else {   // 1.9.0 kept one set of settings
    const a = { ...DECK0() };
    for (const k of ["src", "voice", "synth", "intensity", "length", "variation", "fx", "preset"]) if (saved[k] !== undefined) a[k] = saved[k];
    st.decks = [a, { ...DECK0(), voice: "brute", synth: { ...VOICES.brute }, fx: fixFx(PRESETS.orc[2]), preset: "orc" }];
  }
  st.decks.forEach((d) => {
    d.fx = fixFx(d.fx);
    if (!d.vary) { const v = d.variation ?? 0.35; d.vary = { pitch: v * 2, length: v * 0.3, intensity: v * 0.3, fx: 0 }; }
    d.emotion = EMOTIONS[d.emotion] ? d.emotion : "neutral"; d.emoAmt = d.emoAmt ?? 0.7; d.age = d.age || 0;
  });
  st.layer = { on: false, balance: 0.5, offset: 0, ...(saved.layer || {}) };
  st.cur = saved.cur === 1 ? 1 : 0;
  const D = () => st.decks[st.cur];
  const save = () => { try { localStorage.setItem("sfxState", JSON.stringify(st)); } catch {} };
  let custom = (() => { try { return JSON.parse(localStorage.getItem("sfxCustom") || "{}"); } catch { return {}; } })();
  const saveCustom = () => { try { localStorage.setItem("sfxCustom", JSON.stringify(custom)); } catch {} };
  let voiceFx = (() => { try { return JSON.parse(localStorage.getItem("voiceFx") || "{}"); } catch { return {}; } })();
  const saveVoiceFx = () => { try { localStorage.setItem("voiceFx", JSON.stringify(voiceFx)); } catch {} };
  const takes = [];   // this session's takes, newest first

  // The deck's effect with its emotion and age folded in.
  function deckMods(d, fx, synthV, I, L) {
    const f = fixFx(fx), v = { ...synthV };
    const [, e] = EMOTIONS[d.emotion] || EMOTIONS.neutral, a = d.emoAmt ?? 0.7;
    for (const [k, x] of Object.entries(e.fx || {})) {
      if (k === "shape") { if (Math.abs(f.bend) < 0.3) f.shape = x; }
      else if (k === "speed") f.speed *= 1 + x * a;
      else f[k] = (f[k] || 0) + x * a;
    }
    for (const [k, x] of Object.entries(e.synth || {})) v[k] = clamp((v[k] || 0) + x * a, 0, 1);
    I = clamp(I + (e.I || 0) * a, 0, 1); L = Math.max(0.4, L * (1 + (e.L || 0) * a));
    const age = d.age || 0;
    if (age < -0.02) { const c = -age; f.pitch += c * 6; f.size *= 1 + c * 0.3; f.speed *= 1 + c * 0.05; }
    else if (age > 0.02) { f.rasp += age * 0.35; f.shake += age * 0.35; f.speed *= 1 - age * 0.12; f.whisper += age * 0.1; f.size *= 1 - age * 0.03; f.pitch -= age; v.breath = clamp((v.breath || 0) + age * 0.2, 0, 1); v.rough = clamp((v.rough || 0) + age * 0.2, 0, 1); }
    for (const k of ["rasp", "shake", "whisper", "gravel", "punch", "warble"]) f[k] = clamp(f[k], 0, 1);
    return { fx: f, synth: v, I, L };
  }
  // How much takes differ: pitch (semitones), length, intensity and effect.
  function varyOf(d, o) {
    if (o.variation !== undefined) { const v = o.variation; return { pitch: v * 2, length: v * 0.3, intensity: v * 0.3, fx: 0 }; }
    return d.vary || { pitch: 0.7, length: 0.1, intensity: 0.1, fx: 0 };
  }
  // Sessions: your own recordings, one (or more) per pad.
  const sessions = () => [...new Set(clips.filter((c) => c.session).map((c) => c.session))];
  function sessionClips(name, id) { return clips.filter((c) => c.session === name && (!id || c.sid === id)); }

  // One take of a sound. o: deck (default the open one), fx, src, text, force, clip…
  async function makeTake(id, o = {}) {
    const d = o.deck || D();
    const seed = (Math.random() * 1e9) | 0, r = rng(seed);
    const src = o.src || d.src, vy = varyOf(d, o);
    let fx = o.fx || d.fx;
    if (vy.fx > 0.01) fx = randomFx(fx, vy.fx * 0.25, r);
    const m = deckMods(d, fx, o.synth || d.synth, o.intensity ?? d.intensity, o.length ?? d.length);
    const I = clamp(m.I + (r() * 2 - 1) * vy.intensity, 0, 1), L = Math.max(0.3, m.L * (1 + (r() * 2 - 1) * vy.length));
    let raw;
    if (!o.clip && src === "rec") {
      const lc = loose();
      if (!lc.length) throw new Error(`Voice ${"AB"[st.decks.indexOf(d)] || ""} has no recordings yet`);
      o = { ...o, clip: lc[Math.floor(r() * lc.length)] };
    }
    if (!o.clip && src.startsWith("session:")) {
      const list = sessionClips(src.slice(8), id);
      if (!list.length) throw new Error(`There's no ${(byId[id] || { label: id }).label} in the session "${src.slice(8)}" yet. Record one with 🎙 Record a session.`);
      o = { ...o, clip: list[Math.floor(r() * list.length)] };
    }
    if (o.clip) {
      raw = o.clip.data;
      if (Math.abs(L - 1) > 0.03) m.fx.speed *= 1 / L;   // Length works on recordings too
    } else if (src === "synth") {
      const v = { ...m.synth };
      v.pitch *= 1 + (r() - 0.5) * vy.pitch * 0.06;
      raw = synth((RECIPES[id] || RECIPES.grunt)(I, L, r), v, seed, I);
    } else raw = await ttsTake(src, id, o.text, I, o.force, r);
    const rv = o.revoice !== undefined ? o.revoice : d.revoice;
    if (rv && canRevoice()) raw = await revoice(raw, rv, src !== "synth" || !!o.clip);
    return applyFx(raw, m.fx, (r() * 2 - 1) * vy.pitch, seed);
  }

  // Layer A + B: the same sound from both decks, mixed into one (a human yell over a monster growl…).
  async function layerTake(id, o = {}) {
    const L = st.layer;
    const [a, b] = await Promise.all([0, 1].map((k) => makeTake(id, { ...o, deck: st.decks[k], fx: o.fxs ? o.fxs[k] : undefined })));
    const off = Math.round(Math.abs(L.offset) * SR), ga = Math.min(1, 2 * (1 - L.balance)), gb = Math.min(1, 2 * L.balance);
    const oa = L.offset < 0 ? off : 0, ob = L.offset > 0 ? off : 0;
    const out = new Float32Array(Math.max(a.length + oa, b.length + ob));
    for (let i = 0; i < a.length; i++) out[i + oa] += a[i] * ga;
    for (let i = 0; i < b.length; i++) out[i + ob] += b[i] * gb;
    return (o.fxs ? o.fxs[0] : st.decks[0].fx).even || st.decks[1].fx.even ? loudness(out) : normalize(out, 0.9);
  }

  // ---------- playing and saving ----------
  function playData(d, onEnd, noLive) {
    if (!noLive && typeof live !== "undefined" && live.on && live.sendPads && !live.toApp) {   // live to the speakers: play it once, through the live output
      const h = liveSend(d);
      if (h) { const ms = (d.length / SR) * 1000; const t = setTimeout(() => onEnd && onEnd(), ms); return { pause() { clearTimeout(t); h.pause(); onEnd && onEnd(); } }; }
    }
    if (!noLive && typeof live !== "undefined" && live.on && live.sendPads && live.toApp) liveSend(d);   // and into the virtual mic / other output
    const c = audioCtx(), b = c.createBuffer(1, d.length, SR);
    b.copyToChannel(d, 0);
    const s = c.createBufferSource(); s.buffer = b; s.connect(c.destination);
    let done = false;
    const end = () => { if (!done) { done = true; onEnd && onEnd(); } };
    s.onended = end; s.start();
    return { pause() { try { s.stop(); } catch {} end(); } };
  }
  function wav(d) {
    const n = d.length, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, SR, true); v.setUint32(28, SR * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
    for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, clamp(d[i], -1, 1) * 32767, true);
    return buf;
  }
  async function saveWav(d, name, pack, sub) {
    const q = new URLSearchParams({ name, pack: pack || "", sub: sub || "" });
    const r = await fetch("/api/sfx/save?" + q, { method: "POST", headers: { "X-AICM-Token": TOKEN, "Content-Type": "audio/wav" }, body: wav(d) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || "Couldn't save the sound");
    return j;
  }
  const slug = (s) => String(s || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "sound";
  function fxLabel(d, fx) {
    if (fx && fx.preset === "") return "random effect";
    const p = (fx && fx.preset) || d.preset;
    if (!p || p === "custom") return fxActive(fx || d.fx) ? "custom effect" : "";
    if (p.startsWith("custom:")) return p.slice(7);
    return PRESETS[p] ? (p === "none" ? "" : PRESETS[p][0]) : p;
  }
  function srcName(d, src) {
    src = src || d.src;
    if (src === "synth") return (VOICES[d.voice] || {}).label || "Synth";
    if (src === "rec") return "Recording";
    return src.replace(/^\w+:/, "").replace(/^Microsoft\s+/, "").replace(/\s*-\s*.*$/, "");
  }

  // ---------- chat ----------
  function parseFx(s) { if (!s) return null; if (typeof s === "object") return s; try { const o = JSON.parse(s); return o && typeof o === "object" ? o : null; } catch { return null; } }
  const gameSoundsOn = () => { const o = chatOpts(); return !!o.gameSounds && !o.noSounds; };
  // The effect for a piece read in chat: its character's, else the voice's own.
  function fxForItem(it) {
    let id = it.who !== undefined ? idForName(it.who) : undefined;
    if (id === undefined && chat.cur) {
      id = castOf().find((x) => voiceForChar(x) === it.sel);
      if (id === undefined && it.sel === currentVoice()) id = chat.cur.character || "";
    }
    const ch = id ? charById(id) : null;
    const f = (ch && parseFx(ch.fx)) || voiceFx[it.sel] || null;
    return f && f.preset !== "none" && fxActive(f) ? f : null;
  }
  // A chat line (WAV from Mynah or Windows) through a character's effect.
  async function renderVoice(ab, fx) { return applyFx(trim(await decodeMono(ab)), fx, 0, 1); }
  function synthFor(sel) {
    const n = String(sel || "").toLowerCase();
    if (/zira|hazel|susan|jenny|aria|eva|linda|heera|helena|hortense|elsa|sabina|haruka|huihui|female|woman|girl|her\b/.test(n)) return VOICES.woman;
    if (/kid|child|boy/.test(n)) return VOICES.kid;
    return VOICES.man;
  }
  // A sound tag in a chat reply ("grunt", "evil laugh"…), ready to play.
  async function chatClip(tag, sel, fx) {
    const id = TAGS[String(tag).toLowerCase()] || "grunt";
    const useVoice = st.chatSrc === "voice" && sel && sel.startsWith("mynah:") && voice.info && voice.info.running;
    const o = { fx: fx || {}, intensity: 0.65, length: 1, variation: 0.3, revoice: "", deck: DECK0() };
    if (useVoice) { try { return await makeTake(id, { ...o, src: sel }); } catch {} }
    return makeTake(id, { ...o, src: "synth", synth: synthFor(sel) });
  }

  // ---------- auto-play: random sounds with random effects, made ahead while one plays ----------
  const jams = [0, 1].map(() => ({ on: false, queue: [], filling: false, waiting: false, now: null, player: null, timer: 0 }));
  function jamPool(d) {
    if (d.src === "rec") return loose().map((c) => ({ id: "rec", clip: c }));
    if (d.src.startsWith("session:")) { const have = new Set(sessionClips(d.src.slice(8)).map((c) => c.sid)); return SOUNDS.filter((x) => have.has(x.id) && (d.jam.group === "all" || x.group === d.jam.group || (d.jam.group === "last" && x.id === d.last))).map((x) => ({ id: x.id })); }
    const g = d.jam.group;
    const list = g === "all" ? SOUNDS : g === "last" ? SOUNDS.filter((s) => s.id === (d.last || "grunt")) : SOUNDS.filter((s) => s.group === g);
    return (list.length ? list : SOUNDS).map((s) => ({ id: s.id }));
  }
  async function jamMake(k) {
    const d = st.decks[k], pool = jamPool(d);
    if (!pool.length) throw new Error("Record or add a sound first");
    const p = pool[Math.floor(Math.random() * pool.length)];
    const fx = d.jam.randomFx ? randomFx(d.fx, d.jam.wild) : d.fx;
    const layered = st.layer.on && !p.clip && st.decks[1 - k].src !== "rec";
    const data = layered
      ? await layerTake(p.id, { force: Math.random() < 0.5, fxs: k === 0 ? [fx, st.decks[1].fx] : [st.decks[0].fx, fx] })
      : await makeTake(p.id, { deck: d, fx, clip: p.clip, force: d.src !== "synth" && Math.random() < 0.5 });
    const s = p.clip ? { label: p.clip.name, emoji: "🎙" } : byId[p.id];
    return { id: p.clip ? "rec" : p.id, label: s.label, emoji: s.emoji, data, fx, deck: k, src: srcName(d), fxName: d.jam.randomFx ? "random effect" : fxLabel(d) };
  }
  async function jamFill(k) {
    const j = jams[k];
    if (j.filling) return;
    j.filling = true;
    try {
      while (j.on && j.queue.length < 2) {
        const t = await jamMake(k);
        if (!j.on) break;
        j.queue.push(t);
        drawJam(k);
        if (j.waiting) { j.waiting = false; jamNext(k); }
      }
    } catch (e) { toast((k ? "Voice B: " : "Voice A: ") + (e.message || e), true); jamStop(k); }
    finally { j.filling = false; }
  }
  function jamNext(k) {
    const j = jams[k];
    if (!j.on) return;
    const t = j.queue.shift();
    if (!t) { j.waiting = true; j.now = null; drawJam(k); return; }
    j.now = t;
    addTake(t);
    if (isOpen() && st.cur === k) drawWave(t.data);
    j.player = playData(t.data, () => {
      j.player = null;
      if (!j.on) return;
      j.timer = setTimeout(() => jamNext(k), st.decks[k].jam.gap * 1000);
    });
    drawJam(k);
    jamFill(k);
  }
  function jamStart(k) {
    const j = jams[k];
    if (j.on) return;
    audioCtx();
    j.on = true; j.queue = []; j.waiting = true;
    drawJam(k); jamFill(k);
  }
  function jamStop(k) {
    const j = jams[k];
    j.on = false; j.queue = []; j.waiting = false; clearTimeout(j.timer);
    if (j.player) j.player.pause();
    j.now = null; drawJam(k);
  }
  function drawJam(k) {
    if (!el) return;
    const j = jams[k];
    el.querySelectorAll(`[data-jamtab="${k}"]`).forEach((b) => b.classList.toggle("live", j.on));
    const box = $(`#sfxJam${k}`, el);
    if (!box) return;
    const btn = $(".sfx-jambtn", box);
    btn.textContent = j.on ? "■ Stop" : "▶ Start";
    btn.classList.toggle("danger", j.on); btn.classList.toggle("primary", !j.on);
    const now = $(".sfx-now", box);
    now.innerHTML = j.on ? (j.now ? `<b>Now:</b> ${j.now.emoji} ${esc(j.now.label)} <span class="faint">· ${esc(j.now.fxName || "no effect")}</span>` : `<span class="spin"></span> Making the first ones…`) +
      (j.on ? ` <span class="faint">· ${j.queue.length} ready</span>` : "") : `<span class="faint">Plays random sounds${st.decks[k].jam.randomFx ? " with random effects" : ""}, one after another. The next ones are made while one plays.</span>`;
    const keep = $(".sfx-keep", box); if (keep) keep.disabled = !j.now;
  }

  // ---------- hotkeys that work in any app (a game, Discord…) ----------
  const hot = { on: false, mods: (saved.hot && saved.hot.mods) || "ctrl+alt", seq: -1, looping: false, err: "" };
  const HOT_KEYS = [["1–0", "pads 1–10 of the open voice"], ["R", "a random pad"], ["S", "start / stop auto-play"], ["L", "go live / stop"], ["M", "mute the live mic"], ["H", "hold music"]];
  const modsLabel = () => (hot.mods === "ctrl+shift" ? "Ctrl+Shift" : "Ctrl+Alt");
  async function hotSet(on) {
    try {
      const r = await act("sfx-hotkeys", { on, mods: hot.mods });
      hot.on = !!(r && r.on); hot.err = on && !hot.on ? "Couldn't turn them on" : "";
      if (r && typeof r.seq === "number" && hot.seq < 0) hot.seq = r.seq;
    } catch (e) { hot.on = false; hot.err = e.message || String(e); }
    st.hot = { on: hot.on, mods: hot.mods }; save();
    if (hot.on) hotLoop();
    drawHot();
  }
  async function hotLoop() {
    if (hot.looping) return;
    hot.looping = true;
    while (hot.on) {
      try {
        const r = await fetch("/api/sfx/hotkeys/wait?since=" + Math.max(0, hot.seq), { headers: { "X-AICM-Token": TOKEN } });
        if (!r.ok) { await new Promise((z) => setTimeout(z, 2000)); continue; }
        const j = await r.json();
        if (hot.seq < 0) { hot.seq = j.seq; continue; }
        for (const e of j.events || []) if (e.seq > hot.seq) hotFire(e.name);
        hot.seq = Math.max(hot.seq, j.seq);
      } catch { await new Promise((z) => setTimeout(z, 2000)); }
    }
    hot.looping = false;
  }
  function hotFire(name) {
    if (SOLO && name.startsWith("pad")) { const i = +name.slice(3) - 1; if (i < 8) qsKey(i); return; }
    if (SOLO && !["live", "mute", "hold"].includes(name)) return;
    const d = D();
    if (name.startsWith("pad")) {
      const i = +name.slice(3) - 1;
      if (d.src === "rec") { const lc = loose(); if (lc[i]) fireClip(lc[i].id); }
      else if (SOUNDS[i]) fire(SOUNDS[i].id);
    } else if (name === "random") {
      if (d.src === "rec") { const lc = loose(); if (lc.length) fireClip(lc[Math.floor(Math.random() * lc.length)].id); }
      else fire(SOUNDS[Math.floor(Math.random() * SOUNDS.length)].id);
    } else if (name === "auto") jams[st.cur].on ? jamStop(st.cur) : jamStart(st.cur);
    else if (name === "live") live.on ? liveStop() : liveStart();
    else if (name === "mute") { if (live.on) muteToggle(); }
    else if (name === "hold") { if (live.on) holdToggle(); }
  }
  function hotHTML() {
    return `<div class="sfx-box" id="sfxHot"><div class="sfx-bt">⌨ Hotkeys in other apps</div>
      <label class="row small" style="gap:8px"><input type="checkbox" id="sfxHotOn" ${hot.on ? "checked" : ""}> On: ${SOLO ? "" : "play pads and "}control the live mic from a game, Discord…</label>
      <label class="small muted" style="display:block;margin-top:6px">Keys <select id="sfxHotMods"><option value="ctrl+alt">Ctrl + Alt + key</option><option value="ctrl+shift">Ctrl + Shift + key</option></select></label>
      <div class="small muted" style="margin-top:6px">${(SOLO ? [["1–8", "switch to quick switch voice 1–8"], ...HOT_KEYS.filter(([k]) => "LMH".includes(k))] : HOT_KEYS).map(([k, w]) => `<div><kbd>${modsLabel()}+${k}</kbd> ${esc(w)}</div>`).join("")}</div>
      ${hot.err ? `<div class="small sfx-warn" style="margin-top:6px">${esc(hot.err)}</div>` : ""}
      <div class="small faint" style="margin-top:6px">Keep this window open (it can be minimized).${SOLO ? "" : " Pads go into the call when Live mic is on."}</div>
    </div>`;
  }
  function drawHot() {
    const box = el && $("#sfxHot", el);
    if (!box) return;
    box.outerHTML = hotHTML();
    wireHot();
  }
  function wireHot() {
    if (!el || !$("#sfxHot", el)) return;
    $("#sfxHotMods", el).value = hot.mods;
    $("#sfxHotOn", el).onchange = (e) => hotSet(e.target.checked);
    $("#sfxHotMods", el).onchange = (e) => { hot.mods = e.target.value; if (hot.on) hotSet(true); else { st.hot = { on: false, mods: hot.mods }; save(); drawHot(); } };
  }
  if (saved.hot && saved.hot.on) setTimeout(() => hotSet(true), 1500);   // back on after a restart

  // ---------- the board ----------
  let el = null, lastPlay = null, clipsLoaded = false;
  function isOpen() { return !!(el && !el.hidden); }
  function toggle(on) {
    const main = $("#page-chat .chat-main");
    if (!main) return;
    if (!el) { el = document.createElement("div"); el.className = "sfx"; el.id = "sfxPanel"; el.hidden = true; main.appendChild(el); }
    on = on === undefined ? el.hidden : on;
    el.hidden = !on;
    for (const s of ["#chatScroll", ".chat-input"]) { const x = $(s, main); if (x) x.hidden = on; }
    const cb = $("#castBar"); if (cb && on) cb.hidden = true; else if (!on && typeof drawCast === "function") drawCast();
    const b = $("#chatSfxBtn"); if (b) b.classList.toggle("on", on);
    if (on) {
      stopReading();
      if (!clipsLoaded) { clipsLoaded = true; loadClips().then(draw); }
      draw();
    }   // decks keep playing when the board is closed (until Stop)
  }
  function srcOptions() {
    const my = mynahVoices().map((n) => `<option value="mynah:${esc(n)}">🐦 ${esc(n)}</option>`).join("");
    const win = voice.winVoices.map((v) => `<option value="win:${esc(v.name)}">${esc(v.name.replace(/^Microsoft\s+/, "").replace(/\s*-\s*.*$/, ""))}</option>`).join("");
    const ses = sessions().map((n) => `<option value="session:${esc(n)}">🎙 ${esc(n)}</option>`).join("");
    return `<option value="synth">🎛 Built-in synth (instant)</option><option value="rec">🎙 Your recordings and files</option>` + (ses ? `<optgroup label="Your recorded sessions (a recording per pad)">${ses}</optgroup>` : "") + (my ? `<optgroup label="Your voices (Mynah)">${my}</optgroup>` : "") + (win ? `<optgroup label="Windows voices">${win}</optgroup>` : "");
  }
  const slider = (k, label, min, max, step, value, fmt) =>
    `<label class="sfx-sl"><span>${label}</span><input type="range" data-k="${k}" min="${min}" max="${max}" step="${step}" value="${value}"><b data-v="${k}">${fmt(+value)}</b></label>`;
  const FMT = {
    intensity: (x) => (x < 0.35 ? "soft" : x < 0.7 ? "medium" : "extreme"), length: (x) => x.toFixed(2) + "×", variation: (x) => (x < 0.05 ? "same every time" : pc(x)),
    "s.pitch": (x) => Math.round(x) + " Hz", "s.size": (x) => (x < 0.9 ? "big" : x > 1.2 ? "small" : "normal"), "s.rough": pc, "s.breath": pc,
    age: (x) => (x < -0.6 ? "child" : x < -0.2 ? "young" : x <= 0.2 ? "adult" : x <= 0.6 ? "older" : "elderly"), emoAmt: (x) => (x < 0.35 ? "a little" : x < 0.75 ? "clearly" : "very"),
    "vary.pitch": (x) => (x < 0.05 ? "none" : "± " + x.toFixed(1) + " st"), "vary.length": (x) => (x < 0.01 ? "none" : "± " + Math.round(x * 100) + "%"),
    "vary.intensity": (x) => (x < 0.01 ? "none" : "± " + Math.round(x * 100) + "%"), "vary.fx": (x) => (x < 0.02 ? "none" : x < 0.4 ? "a little" : x < 0.75 ? "more" : "lots"),
    "layer.balance": (x) => (x < 0.45 ? "more A" : x > 0.55 ? "more B" : "even"), "layer.offset": (x) => (Math.abs(x) < 0.005 ? "together" : x > 0 ? Math.round(x * 1000) + " ms after A" : Math.round(-x * 1000) + " ms before A"),
    "jam.wild": (x) => (x < 0.25 ? "subtle" : x < 0.6 ? "varied" : "wild"), "jam.gap": (x) => x.toFixed(1) + " s",
  };
  for (const [k, , , , , f] of ALLSL) FMT["fx." + k] = f;
  function padsHTML(d) {
    if (d.src === "rec") {
      const list = loose().map((c, i) => `<button class="sfx-pad" data-clip="${esc(c.id)}" title="${esc(c.name)}: click to play it with this deck's effect (key ${(KEYS[i] || "").toUpperCase()}). Right-click to rename or delete."><span class="e">🎙</span><span class="l">${esc(c.name)}</span><kbd>${(KEYS[i] || "").toUpperCase()}</kbd></button>`).join("");
      return `<div class="sfx-group"><div class="sfx-gt">Your recordings and files</div>
        <div class="row wrap" style="gap:8px;margin-bottom:10px"><button class="btn sm primary" id="sfxRec">🎙 Record</button><button class="btn sm" id="sfxAddFile">📂 Add sound files</button><input type="file" id="sfxFileIn" accept="audio/*,.wav,.mp3,.ogg,.m4a,.flac" multiple hidden>
          <span class="small muted">Do the grunt, laugh or yell yourself, then make it an orc, a robot, a crowd… You can also drop sound files here.</span></div>
        <div class="sfx-pads">${list || `<div class="small faint">Nothing yet.</div>`}</div></div>`;
    }
    const groups = [...new Set(SOUNDS.map((s) => s.group))];
    const ses = d.src.startsWith("session:") ? new Set(sessionClips(d.src.slice(8)).map((c) => c.sid)) : null;
    return groups.map((g) => `<div class="sfx-group"><div class="sfx-gt">${esc(g)}</div><div class="sfx-pads">${SOUNDS.filter((s) => s.group === g).map((s) =>
      `<button class="sfx-pad ${ses && !ses.has(s.id) ? "missing" : ""}" data-snd="${s.id}" title="${esc(s.label)}: click for a new take (key ${s.key.toUpperCase()}). Shift+click: always a fresh take from a speaking voice."><span class="e">${s.emoji}</span><span class="l">${esc(s.label)}</span><kbd>${s.key.toUpperCase()}</kbd></button>`).join("")}</div></div>`).join("");
  }
  function presetsHTML(d) {
    const groups = [...new Set(Object.values(PRESETS).map((p) => p[1]).filter(Boolean))];
    const chip = (k, n) => `<button class="chip ${d.preset === k ? "on" : ""}" data-preset="${k}">${esc(n)}</button>`;
    return `<div class="sfx-presets"><div class="chips">${chip("none", "None")}<button class="chip" id="sfxRandFx" title="A random effect">🎲 Random</button></div>` +
      groups.map((g) => `<div class="sfx-pg"><span>${esc(g)}</span><div class="chips">${Object.entries(PRESETS).filter(([, p]) => p[1] === g).map(([k, p]) => chip(k, p[0])).join("")}</div></div>`).join("") +
      (Object.keys(custom).length ? `<div class="sfx-pg"><span>Yours</span><div class="chips">${Object.keys(custom).map((n) => `<button class="chip ${d.preset === "custom:" + n ? "on" : ""}" data-preset="custom:${esc(n)}" title="Your effect. Right-click to delete.">★ ${esc(n)}</button>`).join("")}</div></div>` : "") + `</div>`;
  }
  function draw() {
    if (!el) return;
    if (SOLO) {
      el.className = "sfx-solo";
      el.innerHTML = liveHTML();
      wireLive(); wireHot();
      return;
    }
    const d = D(), k = st.cur, f = d.fx;
    const voices = Object.entries(VOICES).map(([vk, v]) => `<button class="chip ${d.voice === vk ? "on" : ""}" data-voice="${vk}">${esc(v.label)}</button>`).join("");
    const chatChars = (chat.chars || []).map((c) => `<option value="char:${esc(c.id)}">${esc(c.emoji || "🎭")} ${esc(c.name)}</option>`).join("");
    const vlist = mynahVoices().map((n) => `<option value="voice:mynah:${esc(n)}">🐦 ${esc(n)} (any chat)</option>`).join("") +
      voice.winVoices.map((v) => `<option value="voice:win:${esc(v.name)}">${esc(v.name.replace(/^Microsoft\s+/, "").replace(/\s*-\s*.*$/, ""))} (any chat)</option>`).join("");
    const my = mynahVoices();
    const revoiceBox = my.length ? `<label class="sfx-sl" style="grid-template-columns:64px 1fr" title="Mynah's voice changer turns the sound into one of your cloned voices: the most realistic option. ${canRevoice() ? "" : "Needs Mynah 1.9.1 (Settings → Voice → Update Mynah)."}"><span>Re-voice</span>
        <select id="sfxRevoice" ${canRevoice() ? "" : "disabled"}><option value="">Off</option>${my.map((n) => `<option value="${esc(n)}">🐦 as ${esc(n)}</option>`).join("")}</select></label>
        ${canRevoice() ? `<div class="small faint">Real human sound: Mynah turns each take into your voice. Slower (a second or two a take).</div>` : `<div class="small faint">Update Mynah to 1.9.1 to turn takes into your cloned voices.</div>`}` : "";
    const groups = [...new Set(SOUNDS.map((s) => s.group))];
    el.innerHTML = `
      <div class="sfx-head"><b>🎭 Sound board</b>
        <div class="seg sfx-tabs">${[0, 1].map((i) => `<button data-tab="${i}" data-jamtab="${i}" class="${i === k ? "on" : ""} ${jams[i].on ? "live" : ""}">Voice ${"AB"[i]} <span class="small">· ${esc(srcName(st.decks[i]))}${fxLabel(st.decks[i]) ? " · " + esc(fxLabel(st.decks[i])) : ""}</span></button>`).join("")}</div>
        <span class="spacer"></span><button class="btn sm" id="sfxStopAll" title="Stop both decks (Esc)">■ Stop all</button>${HOST === "aicm" ? `<button class="btn sm" id="sfxBack">✕ Back to chat</button>` : ""}</div>
      <div class="sfx-body">
        <div class="sfx-left">
          <div class="sfx-jam" id="sfxJam${k}">
            <button class="btn sfx-jambtn primary">▶ Start</button>
            <div class="sfx-jamopts">
              <label class="small muted">Sounds <select id="sfxJamGroup" ${d.src === "rec" ? "disabled" : ""}><option value="all">All</option>${groups.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("")}<option value="last">Only the last pad I clicked</option></select></label>
              <label class="row small" style="gap:6px"><input type="checkbox" id="sfxJamFx" ${d.jam.randomFx ? "checked" : ""}> Random effects</label>
              ${slider("jam.wild", "How wild", 0, 1, 0.05, d.jam.wild, FMT["jam.wild"])}
              ${slider("jam.gap", "Gap", 0, 3, 0.1, d.jam.gap, FMT["jam.gap"])}
            </div>
            <div class="sfx-now"></div>
            <button class="btn sm sfx-keep" title="Put the effect of the sound playing now on this deck's sliders">🎚 Keep this effect</button>
          </div>
          <div class="sfx-layer">
            <label class="row small" style="gap:6px" title="Every pad plays the sound from Voice A and Voice B mixed together, as one take: a human yell over a monster growl, a crowd of two different creatures…"><input type="checkbox" id="sfxLayer" ${st.layer.on ? "checked" : ""}> <b>🔗 Layer A + B</b> into one sound</label>
            ${st.layer.on ? slider("layer.balance", "Balance", 0, 1, 0.05, st.layer.balance, FMT["layer.balance"]) + slider("layer.offset", "B starts", -0.3, 0.3, 0.01, st.layer.offset, FMT["layer.offset"]) : `<span class="small faint">Or keep them apart: both decks can ▶ Start at once.</span>`}
          </div>
          <div class="row wrap" style="gap:8px;margin-bottom:10px"><button class="btn sm ${live.open || live.on ? "on" : ""}" id="sfxLiveBtn" title="Talk through the effect live, or use it as a microphone in other apps">🎙 Live mic${live.on ? " ●" : ""}</button>
            <button class="btn sm" id="sfxSession" title="Record your own voice for every pad, one after another">🎙 Record a session</button></div>
          ${live.open || live.on ? liveHTML() : ""}
          ${padsHTML(d)}
          <div class="sfx-say" ${d.src === "synth" || d.src === "rec" ? "hidden" : ""}><input id="sfxText" placeholder="Or type any sound for this voice to say, e.g. Hrrraaagh!"><button class="btn sm" id="sfxSay">▶ Say it</button></div>
          <canvas id="sfxWave" height="70"></canvas>
          <div class="sfx-takes" id="sfxTakes"></div>
        </div>
        <div class="sfx-right">
          <div class="sfx-box"><div class="sfx-bt">Character <span class="spacer"></span><span class="small faint">${d.charName ? "Voice " + "AB"[k] + " is " + esc(d.charName) : ""}</span></div>
            <div class="row" style="gap:6px"><select id="sfxChar" style="flex:1"><option value="">${Object.keys(chars).length ? "Load a saved character…" : "No saved characters yet"}</option>${Object.keys(chars).sort().map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("")}</select>
              <button class="btn sm" id="sfxCharSave" title="Save Voice ${"AB"[k]} (voice, emotion, age, variation, effect and enhance) as a character">💾 Save as…</button>${d.charName && chars[d.charName] ? `<button class="btn sm ghost" id="sfxCharDel" title="Delete ${esc(d.charName)}">🗑</button>` : ""}</div>
            <div class="small faint" style="margin-top:4px">A character is everything on this deck, saved by name, like "Orc captain" or "Old wizard". Sound packs can be made for several characters at once.</div>
          </div>
          <div class="sfx-box"><div class="sfx-bt">Voice ${"AB"[k]}</div>
            <select id="sfxSrc" style="width:100%">${srcOptions()}</select>
            <div ${d.src === "synth" ? "" : "hidden"} style="margin-top:8px"><div class="chips" style="margin-bottom:8px">${voices}</div>
              ${slider("s.pitch", "Pitch", 50, 500, 1, d.synth.pitch, FMT["s.pitch"])}${slider("s.size", "Body", 0.65, 1.5, 0.01, d.synth.size, FMT["s.size"])}
              ${slider("s.rough", "Rough", 0, 1, 0.05, d.synth.rough, pc)}${slider("s.breath", "Breathy", 0, 1, 0.05, d.synth.breath, pc)}</div>
            <div style="margin-top:6px">${slider("intensity", "Intensity", 0, 1, 0.05, d.intensity, FMT.intensity)}${slider("length", "Length", 0.5, 2, 0.05, d.length, FMT.length)}</div>
            <label class="sfx-sl" style="grid-template-columns:64px 1fr"><span>Emotion</span><select id="sfxEmo">${Object.entries(EMOTIONS).map(([k, e]) => `<option value="${k}">${esc(e[0])}</option>`).join("")}</select></label>
            ${d.emotion !== "neutral" ? slider("emoAmt", "How much", 0, 1, 0.05, d.emoAmt, FMT.emoAmt) : ""}
            ${slider("age", "Age", -1, 1, 0.05, d.age, FMT.age)}
            <div class="sfx-sub">Variation between takes</div>
            ${slider("vary.pitch", "Pitch", 0, 6, 0.1, d.vary.pitch, FMT["vary.pitch"])}${slider("vary.length", "Length", 0, 0.5, 0.01, d.vary.length, FMT["vary.length"])}
            ${slider("vary.intensity", "Intensity", 0, 0.5, 0.01, d.vary.intensity, FMT["vary.intensity"])}${slider("vary.fx", "Effect", 0, 1, 0.05, d.vary.fx, FMT["vary.fx"])}
            ${revoiceBox}
          </div>
          <div class="sfx-box"><div class="sfx-bt">Effects <span class="spacer"></span><button class="link small" id="sfxResetFx">Reset</button>&nbsp;·&nbsp;<button class="link small" id="sfxSaveFx">★ Save</button></div>
            ${presetsHTML(d)}
            ${Object.entries(SL).map(([g, list]) => `<div class="sfx-sub">${g}</div>` + list.map(([kk, l, a, b, s, fm]) => slider("fx." + kk, l, a, b, s, f[kk], fm)).join("") +
              (g === "Enhance" ? `<label class="row small" style="gap:8px;margin:2px 0 0 72px" title="Every take at the same loudness: good for game sound packs"><input type="checkbox" id="sfxEven" ${f.even ? "checked" : ""}> Even loudness</label>
                <div class="row" style="gap:6px;margin:6px 0 0 72px"><button class="btn sm" id="sfxAuto" title="Clean up, de-ess, a little warmth, punch and treble, even loudness">✨ Auto enhance</button><button class="btn sm ghost" id="sfxEnhOff">Off</button></div>
                <div class="row" style="gap:6px;margin:6px 0 0 72px;align-items:center"><button class="btn sm" id="sfxMatch" title="Pick a recording of a voice you like: its tone (EQ) and loudness are copied onto your takes">🎯 Match a reference…</button>${f.matchBands ? `<span class="small muted" title="Matching ${esc(f.matchName)}">${esc((f.matchName || "reference").slice(0, 22))}</span><button class="link small" id="sfxMatchOff">✕</button>` : ""}<input type="file" id="sfxMatchIn" accept="audio/*,.wav,.mp3,.ogg,.m4a,.flac" hidden></div>` : "") +
              (g === "Voice" ? `<label class="sfx-sl" style="grid-template-columns:64px 1fr"><span>Bend shape</span><select id="sfxShape">${Object.entries(SHAPES).map(([sk, n]) => `<option value="${sk}">${esc(n)}</option>`).join("")}</select></label>
                <label class="row small" style="gap:8px;margin:2px 0 0 72px"><input type="checkbox" id="sfxBreath" ${f.breath ? "checked" : ""}> Breath in before</label>` : "") +
              (g === "Space" ? `<label class="sfx-sl" style="grid-template-columns:64px 1fr"><span>Place</span><select id="sfxRoom">${Object.entries(ROOMS).map(([rk, r]) => `<option value="${rk}">${esc(r[0])}</option>`).join("")}</select></label>
                <label class="sfx-sl" style="grid-template-columns:64px 1fr"><span>Speaker</span><select id="sfxSpeaker">${Object.entries(SPEAKERS).map(([sk, n]) => `<option value="${sk}">${esc(n)}</option>`).join("")}</select></label>` : "") +
              (g === "Mix" ? `<label class="row small" style="gap:8px;margin:2px 0 0 72px"><input type="checkbox" id="sfxRev" ${f.reverse ? "checked" : ""}> Backwards</label>` : "")).join("")}
          </div>
          <div class="sfx-box"><div class="sfx-bt">Save</div>
            <label class="small muted">Pack name (folder and file names)<input id="sfxPack" value="${esc(st.pack)}"></label>
            <div class="row wrap" style="gap:6px;margin-top:8px"><button class="btn sm primary" id="sfxMakePack">📦 Make a sound pack…</button><button class="btn sm" id="sfxOpen">📂 Open folder</button></div>
            <div class="small faint" style="margin-top:6px">WAV files go to ${SAVE_WHERE}.</div>
          </div>
          ${hotHTML()}
          ${HOST !== "aicm" ? "" : `<div class="sfx-box"><div class="sfx-bt">Use in chat</div>
            <div class="small muted">Put Voice ${"AB"[k]}'s effect on a character's voice (or a voice in every chat) when replies are read aloud.</div>
            <div class="row" style="gap:6px;margin-top:6px"><select id="sfxUseOn" style="flex:1"><option value="">Pick a character or voice…</option>${chatChars}${vlist}</select><button class="btn sm" id="sfxUse">Use</button></div>
            <label class="row small" style="gap:8px;margin-top:8px"><input type="checkbox" id="sfxGame" ${gameSoundsOn() ? "checked" : ""}> Game sounds in replies: [grunt] [yell] [scream]…</label>
            <label class="small muted" style="display:block;margin-top:6px">Chat sounds are made with
              <select id="sfxChatSrc"><option value="voice">the character's own 🐦 voice, when it has one</option><option value="synth">the built-in synth</option></select></label>
          </div>`}
        </div>
      </div>`;
    const ss = $("#sfxSrc", el); ss.value = d.src; if (ss.value !== d.src) { d.src = "synth"; ss.value = "synth"; }
    $("#sfxRoom", el).value = f.room; $("#sfxSpeaker", el).value = f.speaker;
    $("#sfxJamGroup", el).value = d.jam.group;
    const rvs = $("#sfxRevoice", el); if (rvs) rvs.value = d.revoice || "";
    $("#sfxEmo", el).value = d.emotion; $("#sfxShape", el).value = f.shape;
    if (d.charName && chars[d.charName]) $("#sfxChar", el).value = "";
    wireLive(); wireHot();
    if (HOST === "aicm") $("#sfxChatSrc", el).value = st.chatSrc;
    wire();
    drawJam(0); drawJam(1);
    drawTakes(); drawWave(takes[0] && takes[0].data);
  }
  function setPreset(key) {
    const d = D();
    d.preset = key;
    const keep = {};
    for (const k of ENH) keep[k] = d.fx[k];   // the enhance settings stay when you switch effects
    d.fx = key.startsWith("custom:") ? fixFx(custom[key.slice(7)]) : fixFx({ ...(PRESETS[key] || PRESETS.none)[2], ...keep });
    save(); draw(); liveRefresh();
  }
  function fxChanged() { liveRefresh(); const d = D(); d.preset = "custom"; el.querySelectorAll("[data-preset]").forEach((c) => c.classList.remove("on")); save(); }
  function wire() {
    const d = D();
    const bk = $("#sfxBack", el); if (bk) bk.onclick = () => toggle(false);
    $("#sfxStopAll", el).onclick = () => { jamStop(0); jamStop(1); if (lastPlay) lastPlay.pause(); };
    el.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => { st.cur = +b.dataset.tab; save(); draw(); }));
    $(".sfx-jambtn", el).onclick = () => (jams[st.cur].on ? jamStop(st.cur) : jamStart(st.cur));
    $(".sfx-keep", el).onclick = () => {
      const t = jams[st.cur].now; if (!t) return;
      d.fx = fixFx(t.fx); d.preset = "custom"; d.jam.randomFx = false; save(); draw();
      toast("Kept that effect on Voice " + "AB"[st.cur] + ". Random effects are off now, so you hear it on every sound");
    };
    $("#sfxJamGroup", el).onchange = (e) => { d.jam.group = e.target.value; save(); };
    $("#sfxJamFx", el).onchange = (e) => { d.jam.randomFx = e.target.checked; save(); drawJam(st.cur); };
    $("#sfxSrc", el).onchange = (e) => {
      d.src = e.target.value; save();
      if (d.src.startsWith("mynah:")) voiceReady(d.src).then((ok) => ok && warmVoice(d.src));
      draw();
    };
    const rvs = $("#sfxRevoice", el);
    if (rvs) rvs.onchange = (e) => { d.revoice = e.target.value; save(); if (d.revoice) voiceReady("mynah:" + d.revoice); };
    el.querySelectorAll(".sfx-pad[data-snd]").forEach((b) => (b.onclick = (e) => fire(b.dataset.snd, e.shiftKey)));
    el.querySelectorAll(".sfx-pad[data-clip]").forEach((b) => {
      b.onclick = () => fireClip(b.dataset.clip);
      b.oncontextmenu = (e) => { e.preventDefault(); clipMenu(b.dataset.clip); };
    });
    el.querySelectorAll("input[type=range]").forEach((inp) => (inp.oninput = () => {
      const k = inp.dataset.k, v = +inp.value;
      if (k.startsWith("fx.")) { d.fx[k.slice(3)] = v; fxChanged(); }
      else if (k.startsWith("s.")) { d.synth[k.slice(2)] = v; d.voice = ""; el.querySelectorAll("[data-voice]").forEach((c) => c.classList.remove("on")); }
      else if (k.startsWith("jam.")) d.jam[k.slice(4)] = v;
      else if (k.startsWith("layer.")) st.layer[k.slice(6)] = v;
      else if (k.startsWith("vary.")) d.vary[k.slice(5)] = v;
      else d[k] = v;
      const lab = $(`[data-v="${k}"]`, el);
      if (lab) lab.textContent = (FMT[k] || pc)(v);
      save();
      if (live.on && live.deck === st.cur && !k.startsWith("jam.") && !k.startsWith("layer.")) liveRefresh();
    }));
    el.querySelectorAll("[data-preset]").forEach((b) => {
      b.onclick = () => setPreset(b.dataset.preset);
      if (b.dataset.preset.startsWith("custom:")) b.oncontextmenu = async (e) => {
        e.preventDefault();
        const n = b.dataset.preset.slice(7);
        if (await confirmBox(`Delete the effect "${n}"?`, "Characters already using it keep it.", "Delete", true)) { delete custom[n]; saveCustom(); st.decks.forEach((x) => { if (x.preset === "custom:" + n) x.preset = "custom"; }); save(); }
        draw();
      };
    });
    $("#sfxRandFx", el).onclick = () => { d.fx = randomFx(FX0, 0.8); d.preset = "custom"; save(); draw(); fire(d.last || "grunt"); };
    $("#sfxResetFx", el).onclick = () => setPreset("none");
    el.querySelectorAll("[data-voice]").forEach((b) => (b.onclick = () => { d.voice = b.dataset.voice; d.synth = { ...VOICES[d.voice] }; save(); draw(); }));
    $("#sfxBreath", el).onchange = (e) => { d.fx.breath = e.target.checked; fxChanged(); };
    $("#sfxRev", el).onchange = (e) => { d.fx.reverse = e.target.checked; fxChanged(); };
    $("#sfxEven", el).onchange = (e) => { d.fx.even = e.target.checked; fxChanged(); };
    $("#sfxShape", el).onchange = (e) => { d.fx.shape = e.target.value; fxChanged(); };
    $("#sfxEmo", el).onchange = (e) => { d.emotion = e.target.value; save(); draw(); liveRefresh(); fire(d.last || "grunt"); };
    $("#sfxChar", el).onchange = (e) => { const n = e.target.value; if (!n) return; loadChar(n); draw(); liveRefresh(); toast(`Voice ${"AB"[st.cur]} is now ${n}`); };
    $("#sfxCharSave", el).onclick = () => {
      modal(`<h2>Save Voice ${"AB"[st.cur]} as a character</h2><p>Its voice, emotion, age, variation, effect and enhance are all saved.</p><input id="mChName" placeholder="e.g. Orc captain" style="width:100%" value="${esc(d.charName || "")}">
        <div class="actions"><button class="btn" data-close>Cancel</button><button class="btn primary" id="mChOk">Save</button></div>`, (close) => {
        const ok = () => { const n = $("#mChName").value.trim().slice(0, 40); if (!n) return; chars[n] = snap(d); saveChars(); d.charName = n; save(); close(); draw(); toast("Saved the character " + n); };
        $("#mChOk").onclick = ok; $("#mChName").onkeydown = (e) => { if (e.key === "Enter") ok(); }; $("#mChName").focus();
      });
    };
    const cd = $("#sfxCharDel", el);
    if (cd) cd.onclick = async () => { if (await confirmBox(`Delete the character "${d.charName}"?`, "Voice " + "AB"[st.cur] + " keeps its current settings.", "Delete", true)) { delete chars[d.charName]; saveChars(); d.charName = ""; save(); draw(); } };
    $("#sfxMatch", el).onclick = () => $("#sfxMatchIn", el).click();
    $("#sfxMatchIn", el).onchange = async (e) => {
      const file = e.target.files[0]; if (!file) return;
      try {
        const b = bandsOf(await decodeMono(await file.arrayBuffer()));
        if (!b) throw new Error("no sound in it");
        d.fx.matchBands = b; d.fx.matchName = file.name.replace(/\.[^.]+$/, ""); d.fx.match = d.fx.match > 0.05 ? d.fx.match : 0.8; fxChanged(); draw(); fire(d.last || "grunt");
      } catch (err) { toast("Couldn't use that file: " + (err.message || err), true); }
    };
    const mo = $("#sfxMatchOff", el); if (mo) mo.onclick = () => { d.fx.matchBands = null; d.fx.matchName = ""; d.fx.match = 0; fxChanged(); draw(); };
    $("#sfxLiveBtn", el).onclick = async () => { live.open = !live.open || live.on; if (live.open && !live.devices.ins.length) await listDevices(true); draw(); };
    $("#sfxSession", el).onclick = sessionDialog;
    $("#sfxAuto", el).onclick = () => { Object.assign(d.fx, AUTO_ENHANCE); if (d.src === "synth") d.fx.denoise = 0; fxChanged(); draw(); fire(d.last || "grunt"); };
    $("#sfxEnhOff", el).onclick = () => { for (const k of ENH) d.fx[k] = FX0[k]; fxChanged(); draw(); };
    $("#sfxLayer", el).onchange = (e) => { st.layer.on = e.target.checked; save(); draw(); };
    $("#sfxRoom", el).onchange = (e) => { d.fx.room = e.target.value; if (d.fx.reverb < 0.05) { d.fx.reverb = 0.4; } fxChanged(); draw(); };
    $("#sfxSpeaker", el).onchange = (e) => { d.fx.speaker = e.target.value; fxChanged(); };
    $("#sfxSaveFx", el).onclick = () => {
      modal(`<h2>Save this effect</h2><p>Give it a name. It shows up with the other effects, and in the character editor.</p><input id="mFxName" placeholder="e.g. Cave troll" style="width:100%" value="${esc(d.preset.startsWith("custom:") ? d.preset.slice(7) : "")}">
        <div class="actions"><button class="btn" data-close>Cancel</button><button class="btn primary" id="mFxOk">Save</button></div>`, (close) => {
        const ok = () => { const n = $("#mFxName").value.trim().slice(0, 40); if (!n) return; custom[n] = { ...d.fx }; saveCustom(); d.preset = "custom:" + n; save(); close(); draw(); toast("Saved the effect " + n); };
        $("#mFxOk").onclick = ok; $("#mFxName").onkeydown = (e) => { if (e.key === "Enter") ok(); }; $("#mFxName").focus();
      });
    };
    $("#sfxPack", el).oninput = (e) => { st.pack = e.target.value; save(); };
    $("#sfxOpen", el).onclick = () => act("sfx-open", { pack: st.pack });
    $("#sfxMakePack", el).onclick = packDialog;
    const say = () => { const t = $("#sfxText", el).value.trim(); if (t) fire("custom", true, t); };
    $("#sfxSay", el).onclick = say; $("#sfxText", el).onkeydown = (e) => { if (e.key === "Enter") say(); };
    if (HOST === "aicm") {
    $("#sfxUse", el).onclick = useInChat;
    $("#sfxGame", el).onchange = async (e) => { const o = { ...chatOpts(), gameSounds: e.target.checked }; if (e.target.checked) o.noSounds = false; const r = await act("chat-options", { options: o }); if (r && S && S.config) S.config.chatOptions = r; };
    $("#sfxChatSrc", el).onchange = (e) => { st.chatSrc = e.target.value; save(); };
    }
    // recordings
    const rb = $("#sfxRec", el);
    if (rb) rb.onclick = () => recordDialog();
    const af = $("#sfxAddFile", el);
    if (af) { af.onclick = () => $("#sfxFileIn", el).click(); $("#sfxFileIn", el).onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; }; }
    el.ondragover = (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { e.preventDefault(); el.classList.add("drop"); } };
    el.ondragleave = (e) => { if (e.target === el) el.classList.remove("drop"); };
    el.ondrop = (e) => { e.preventDefault(); el.classList.remove("drop"); const fs = [...(e.dataTransfer.files || [])].filter((f) => /^audio\//.test(f.type) || /\.(wav|mp3|ogg|m4a|flac|aac|webm)$/i.test(f.name)); if (fs.length) addFiles(fs); };
  }
  async function addFiles(files) {
    let n = 0;
    for (const f of files) {
      try { await addClip(f.name.replace(/\.[^.]+$/, ""), await decodeMono(await f.arrayBuffer())); n++; }
      catch { toast(`Couldn't read ${f.name} as sound`, true); }
    }
    if (n) { D().src = "rec"; save(); draw(); toast(`Added ${n} sound${n > 1 ? "s" : ""}`); }
  }
  function recordDialog() {
    let rec = null, stream = null, chunks = [], t0 = 0, tick = 0;
    modal(`<h2>🎙 Record a sound</h2><p>Grunt, laugh, yell… anything. Effects, variation and re-voicing are added afterwards.</p>
      <label class="small muted">Name <input id="mRecName" value="${esc("Take " + (clips.length + 1))}" style="width:100%"></label>
      <div class="sfx-recstate" id="mRecState">Press Record, make the sound, then Stop.</div>
      <div class="actions"><button class="btn" data-close>Close</button><button class="btn primary" id="mRecGo">● Record</button></div>`, (close) => {
      const go = $("#mRecGo"), stEl = $("#mRecState");
      const finish = () => { clearInterval(tick); if (stream) stream.getTracks().forEach((t) => t.stop()); };
      $("#modalBox").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => { if (rec && rec.state === "recording") { rec.onstop = null; rec.stop(); } finish(); }));
      go.onclick = async () => {
        if (rec && rec.state === "recording") { rec.stop(); return; }
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: false } }); }
        catch { stEl.textContent = "The microphone isn't available (or wasn't allowed)."; return; }
        chunks = []; rec = new MediaRecorder(stream);
        rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        rec.onstop = async () => {
          finish();
          try {
            const data = await decodeMono(await new Blob(chunks, { type: rec.mimeType }).arrayBuffer());
            const c = await addClip($("#mRecName").value.trim() || "Take", data);
            close(); D().src = "rec"; save(); draw();
            playData(c.data);
            toast("Saved the recording. Click it to play it through this deck's effect");
          } catch (e) { stEl.textContent = "Couldn't use that recording: " + (e.message || e); go.textContent = "● Record"; }
        };
        rec.start(); t0 = Date.now(); go.textContent = "■ Stop"; go.classList.add("danger");
        tick = setInterval(() => { stEl.innerHTML = `<span class="rec-dot"></span> Recording… ${((Date.now() - t0) / 1000).toFixed(1)} s`; if (Date.now() - t0 > 30000) rec.stop(); }, 100);
      };
    });
  }
  function clipMenu(id) {
    const c = clips.find((x) => x.id === id); if (!c) return;
    modal(`<h2>🎙 ${esc(c.name)}</h2><label class="small muted">Name <input id="mClipName" value="${esc(c.name)}" style="width:100%"></label>
      <div class="actions"><button class="btn danger" id="mClipDel">Delete</button><span class="spacer"></span><button class="btn" data-close>Cancel</button><button class="btn primary" id="mClipOk">Save</button></div>`, (close) => {
      $("#mClipOk").onclick = async () => { c.name = $("#mClipName").value.trim().slice(0, 40) || c.name; try { await dbDo("readwrite", (s) => s.put(c)); } catch {} close(); draw(); };
      $("#mClipDel").onclick = async () => { await removeClip(id); close(); draw(); };
    });
  }
  function currentFx(d) { return { ...d.fx, preset: d.preset.startsWith("custom:") ? d.preset.slice(7) : d.preset }; }
  async function useInChat() {
    const v = $("#sfxUseOn", el).value, d = D();
    if (!v) return toast("Pick a character or a voice first", true);
    const f = currentFx(d), none = d.preset === "none" || !fxActive(f);
    if (v.startsWith("char:")) {
      const c = charById(v.slice(5));
      if (!c) return;
      const saved = await act("char-save", { character: { ...c, fx: none ? "" : JSON.stringify(f) } });
      if (saved) { await loadChars(); toast(none ? `${c.name} has no voice effect now` : `${c.name} now sounds like this in chat${c.voice || voiceForChar(c.id) ? "" : " (give them a voice to hear it)"}`); }
    } else {
      const sel = v.slice(6);
      if (none) delete voiceFx[sel]; else voiceFx[sel] = f;
      saveVoiceFx(); toast(none ? "That voice has no effect now" : "That voice uses this effect in every chat (characters with their own effect keep theirs)");
    }
  }
  function addTake(t) {
    takes.unshift({ ...t, at: Date.now() });
    if (takes.length > 30) takes.pop();
    drawTakes();
  }
  const busy = new Set();
  async function fire(id, force, text) {
    const d = D(), k = st.cur, pad = el && $(`.sfx-pad[data-snd="${id}"]`, el);
    const slow = d.src !== "synth" || (d.revoice && canRevoice());
    const key = k + id + (text || "");
    if (slow && busy.has(key)) return;
    if (id !== "custom") d.last = id;
    if (slow) { busy.add(key); pad && pad.classList.add("busy"); }
    try {
      const data = st.layer.on && id !== "custom" ? await layerTake(id, { force }) : await makeTake(id === "custom" ? "grunt" : id, { force, text });
      if (pad) { pad.classList.add("hit"); setTimeout(() => pad.classList.remove("hit"), 160); }
      lastPlay = playData(data);
      const s = byId[id] || { label: text || "Sound", emoji: "💬", id: "custom" };
      if (st.layer.on && id !== "custom") addTake({ id: s.id, label: s.label, emoji: s.emoji, data, fx: { ...d.fx }, deck: k, src: "A + B", fxName: [0, 1].map((i) => fxLabel(st.decks[i]) || "plain").join(" + ") });
      else addTake({ id: s.id, label: s.label, emoji: s.emoji, data, fx: { ...d.fx }, deck: k, src: srcName(d), fxName: fxLabel(d) });
      drawWave(data);
    } catch (e) { toast(e.message || String(e), true); }
    finally { busy.delete(key); pad && pad.classList.remove("busy"); }
  }
  async function fireClip(cid) {
    const c = clips.find((x) => x.id === cid), d = D(), k = st.cur;
    if (!c) return;
    const pad = $(`.sfx-pad[data-clip="${cid}"]`, el);
    pad && pad.classList.add("busy");
    try {
      const data = await makeTake("rec", { clip: c });
      lastPlay = playData(data);
      addTake({ id: "rec", label: c.name, emoji: "🎙", data, fx: { ...d.fx }, deck: k, src: "Recording", fxName: fxLabel(d) });
      drawWave(data);
    } catch (e) { toast(e.message || String(e), true); }
    finally { pad && pad.classList.remove("busy"); }
  }
  const takeName = (t) => `${slug(st.pack)}_${slug(t.id === "custom" || t.id === "rec" ? t.label : t.id)}`;
  function drawTakes() {
    const box = el && $("#sfxTakes", el);
    if (!box) return;
    box.innerHTML = takes.length ? `<div class="sfx-gt">Takes (newest first)</div>` + takes.map((t, i) =>
      `<div class="sfx-take"><button class="btn ghost sm" data-tp="${i}" title="Play">▶</button><span class="sfx-deckdot d${t.deck}">${"AB"[t.deck]}</span><span>${t.emoji} ${esc(t.label)} <span class="faint small">${esc(t.src)}${t.fxName ? " · " + esc(t.fxName) : ""} · ${(t.data.length / SR).toFixed(2)} s</span></span><span class="spacer"></span>
        <button class="btn ghost sm" data-tk="${i}" title="Put this take's effect on Voice ${"AB"[st.cur]}">🎚 Use effect</button><button class="btn ghost sm" data-ts="${i}" title="Save as a WAV file">💾 Save</button></div>`).join("")
      : `<div class="small faint" style="padding:10px 2px">Your takes show up here, ready to save as WAV files. Sounds from ▶ Start land here too, so you can save the good ones.</div>`;
    box.querySelectorAll("[data-tp]").forEach((b) => (b.onclick = () => { const t = takes[+b.dataset.tp]; lastPlay = playData(t.data); drawWave(t.data); }));
    box.querySelectorAll("[data-tk]").forEach((b) => (b.onclick = () => { const t = takes[+b.dataset.tk], d = D(); d.fx = fixFx(t.fx); d.preset = "custom"; d.jam.randomFx = false; save(); draw(); toast(`Voice ${"AB"[st.cur]} now uses that effect`); }));
    box.querySelectorAll("[data-ts]").forEach((b) => (b.onclick = async () => {
      const t = takes[+b.dataset.ts];
      try { const r = await saveWav(t.data, takeName(t), st.pack); toast("Saved " + r.name); } catch (e) { toast(e.message, true); }
    }));
  }
  function drawWave(d) {
    const cv = el && $("#sfxWave", el);
    if (!cv) return;
    cv.width = cv.clientWidth * (window.devicePixelRatio || 1) || 600; cv.height = 70 * (window.devicePixelRatio || 1);
    const g = cv.getContext("2d"), w = cv.width, h = cv.height;
    g.clearRect(0, 0, w, h);
    if (!d) return;
    g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--accent") || "#4f5bd5";
    const step = d.length / w;
    for (let x = 0; x < w; x++) {
      let m = 0;
      for (let i = Math.floor(x * step), e = Math.floor((x + 1) * step); i < e; i++) m = Math.max(m, Math.abs(d[i]));
      const y = m * h * 0.48;
      g.fillRect(x, h / 2 - y, 1, Math.max(1, y * 2));
    }
  }
  function packDialog() {
    const d = D(), groups = [...new Set(SOUNDS.map((s) => s.group))];
    const items = d.src === "rec" ? clips.map((c) => ({ id: c.id, label: c.name, emoji: "🎙", group: "Your recordings", on: true })) : SOUNDS.map((s) => ({ ...s, on: s.group === "Action" || s.group === "Yells" }));
    const gs = d.src === "rec" ? ["Your recordings"] : groups;
    modal(`<h2>📦 Make a sound pack with Voice ${"AB"[st.cur]}</h2>
      <p>Several takes of each sound you pick, with this deck's voice and effect, saved as WAV files in <b>${SAVE_WHERE}\\${esc(st.pack || "My game")}</b>.</p>
      <div class="row" style="gap:10px"><label class="small muted">Takes of each sound <input type="number" id="mPackN" min="1" max="12" value="4" style="width:70px"></label>
        <label class="row small" style="gap:6px"><input type="checkbox" id="mPackRand"> A different random effect for each take</label>
        <span class="spacer"></span><button class="link small" id="mPackAll">All</button><button class="link small" id="mPackNone">None</button></div>
      <div class="sfx-packlist">${gs.map((g) => `<div><div class="sfx-gt">${esc(g)}</div>${items.filter((s) => s.group === g).map((s) => `<label class="row small" style="gap:6px"><input type="checkbox" data-pk="${esc(s.id)}" ${s.on ? "checked" : ""}> ${s.emoji} ${esc(s.label)}</label>`).join("")}</div>`).join("")}</div>
      ${Object.keys(chars).length ? `<div class="sfx-gt" style="margin-top:8px">Make it for these characters too (each in its own folder)</div><div class="chips">${Object.keys(chars).sort().map((n) => `<label class="chip"><input type="checkbox" data-pc="${esc(n)}"> ${esc(n)}</label>`).join("")}</div>
        <div class="small faint">With none ticked, the pack is made with Voice ${"AB"[st.cur]} as it is now.</div>` : ""}
      ${d.src === "synth" && !d.revoice ? "" : `<p class="small">Each take is made fresh by a voice, so this can take a while.</p>`}
      <div class="small" id="mPackProg"></div>
      <div class="actions"><button class="btn" data-close>Close</button><button class="btn primary" id="mPackGo">Make the pack</button></div>`, (close) => {
      $("#modalBox").classList.add("wide-ish");
      const boxes = () => [...$("#modalBox").querySelectorAll("[data-pk]")];
      $("#mPackAll").onclick = () => boxes().forEach((b) => (b.checked = true));
      $("#mPackNone").onclick = () => boxes().forEach((b) => (b.checked = false));
      let running = false, stop = false;
      $("#modalBox").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => (stop = true)));
      $("#mPackGo").onclick = async () => {
        if (running) { stop = true; return; }
        const ids = boxes().filter((b) => b.checked).map((b) => b.dataset.pk), n = clamp(+$("#mPackN").value || 4, 1, 12), rand = $("#mPackRand").checked;
        if (!ids.length) return toast("Pick at least one sound", true);
        const who = [...$("#modalBox").querySelectorAll("[data-pc]:checked")].map((b) => b.dataset.pc);
        const decks = who.length ? who.map((nm) => ({ name: nm, deck: { ...DECK0(), ...JSON.parse(JSON.stringify(chars[nm])), fx: fixFx(chars[nm].fx) } })) : [{ name: "", deck: d }];
        running = true; $("#mPackGo").textContent = "Stop";
        const prog = $("#mPackProg"), total = ids.length * n * decks.length;
        let done = 0, skipped = 0;
        try {
          for (const { name: who1, deck: dk } of decks) for (const id of ids) for (let k = 1; k <= n; k++) {
            if (stop) throw new Error("stopped");
            const clip = d.src === "rec" ? clips.find((c) => c.id === id) : null;
            const label = clip ? clip.name : byId[id].label;
            prog.textContent = `Making ${who1 ? who1 + ": " : ""}${label} ${k} of ${n}… (${done} of ${total} done)`;
            let data;
            try { data = await makeTake(clip ? "rec" : id, { deck: dk, clip, force: true, fx: rand ? randomFx(dk.fx, 0.5) : dk.fx }); }
            catch (e) { if (/session/.test(e.message)) { skipped++; continue; } throw e; }   // a session without that sound
            await saveWav(data, `${slug(who1 || st.pack)}_${slug(clip ? clip.name : id)}_${String(k).padStart(2, "0")}`, st.pack, who1);
            done++;
          }
          if (skipped) toast(`${skipped} takes were skipped: the session has no recording of those sounds`);
          prog.innerHTML = `✓ Saved ${done} sounds. <button class="link small" id="mPackOpen">Open the folder</button>`;
        } catch (e) {
          prog.innerHTML = `${e.message === "stopped" ? "Stopped" : esc(e.message)}: saved ${done} of ${total}. ${done ? '<button class="link small" id="mPackOpen">Open the folder</button>' : ""}`;
        }
        const o = $("#mPackOpen"); if (o) o.onclick = () => act("sfx-open", { pack: st.pack });
        running = false; stop = false; const g = $("#mPackGo"); if (g) g.textContent = "Make the pack";
      };
    });
  }
  // Pads on the keyboard while the board is open. Esc stops everything.
  document.addEventListener("keydown", (e) => {
    if (SOLO || !isOpen() || page !== "chat" || e.ctrlKey || e.metaKey || e.altKey || !$("#modal").hidden) return;
    if (e.target.closest && e.target.closest("input, textarea, select, [contenteditable]")) return;
    if (e.key === "Escape") { jamStop(0); jamStop(1); if (lastPlay) lastPlay.pause(); return; }
    if (e.key === " ") { e.preventDefault(); jams[st.cur].on ? jamStop(st.cur) : jamStart(st.cur); return; }
    const key = e.key.toLowerCase(), i = KEYS.indexOf(key);
    if (i < 0 || e.repeat) return;
    if (D().src === "rec") { const lc = loose(); if (lc[i]) { e.preventDefault(); fireClip(lc[i].id); } return; }
    const s = SOUNDS[i];
    if (s) { e.preventDefault(); fire(s.id, e.shiftKey); }
  });


  // ---------- characters: a whole deck (voice, emotion, age, effect, enhance) saved by name ----------
  let chars = (() => { try { return JSON.parse(localStorage.getItem("sfxChars") || "{}"); } catch { return {}; } })();
  const saveChars = () => { try { localStorage.setItem("sfxChars", JSON.stringify(chars)); } catch {} };
  const snap = (d) => { const c = JSON.parse(JSON.stringify(d)); delete c.jam; delete c.last; delete c.charName; return c; };
  function loadChar(name, k = st.cur) {
    const c = chars[name]; if (!c) return;
    const d = st.decks[k];
    Object.assign(d, JSON.parse(JSON.stringify(c)), { jam: d.jam, charName: name });
    d.fx = fixFx(d.fx);
    save();
  }

  // ---------- record a session: your own voice for every pad, one after another ----------
  function sessionDialog() {
    const groups = [...new Set(SOUNDS.map((s) => s.group))], have = sessions();
    modal(`<h2>🎙 Record a session</h2>
      <p>The board walks you through the sounds one at a time: make the sound, and it stops by itself when you go quiet. Afterwards, pick the session as the voice and every pad plays your real recordings (with effects, emotion, variation and Re-voice on top).</p>
      <div class="row wrap" style="gap:10px"><label class="small muted">Session name <input id="mSesName" list="mSesList" value="${esc(have[0] || "My voice")}"><datalist id="mSesList">${have.map((n) => `<option value="${esc(n)}">`).join("")}</datalist></label>
        <label class="small muted">Takes of each <input type="number" id="mSesN" min="1" max="5" value="2" style="width:60px"></label>
        <label class="row small" style="gap:6px"><input type="checkbox" id="mSesMissing" checked> Only sounds this session doesn't have yet</label>
        <span class="spacer"></span><button class="link small" id="mSesAll">All</button><button class="link small" id="mSesNone">None</button></div>
      <div class="sfx-packlist">${groups.map((g) => `<div><div class="sfx-gt">${esc(g)}</div>${SOUNDS.filter((s) => s.group === g).map((s) => `<label class="row small" style="gap:6px"><input type="checkbox" data-ss="${s.id}" checked> ${s.emoji} ${esc(s.label)}</label>`).join("")}</div>`).join("")}</div>
      <div class="actions"><button class="btn" data-close>Cancel</button><button class="btn primary" id="mSesGo">Start recording</button></div>`, (close) => {
      $("#modalBox").classList.add("wide-ish");
      const boxes = () => [...$("#modalBox").querySelectorAll("[data-ss]")];
      $("#mSesAll").onclick = () => boxes().forEach((b) => (b.checked = true));
      $("#mSesNone").onclick = () => boxes().forEach((b) => (b.checked = false));
      $("#mSesGo").onclick = () => {
        const name = $("#mSesName").value.trim().slice(0, 30) || "My voice", n = clamp(+$("#mSesN").value || 2, 1, 5);
        let ids = boxes().filter((b) => b.checked).map((b) => b.dataset.ss);
        if ($("#mSesMissing").checked) ids = ids.filter((id) => !sessionClips(name, id).length);
        if (!ids.length) return toast("Nothing to record: pick some sounds (or untick 'Only sounds… yet')", true);
        close();
        runSession(name, ids.flatMap((id) => Array.from({ length: n }, (_, k) => [id, k + 1, n])));
      };
    });
  }
  async function runSession(name, queue) {
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: false } }); }
    catch { return toast("The microphone isn't available (or wasn't allowed)", true); }
    const c = new AudioContext(), srcN = c.createMediaStreamSource(stream), an = c.createAnalyser();
    an.fftSize = 1024; srcN.connect(an);
    const buf = new Float32Array(an.fftSize);
    let i = 0, rec = null, chunks = [], heard = false, quietSince = 0, t0 = 0, raf = 0, saved = 0, last = null;
    const level = () => { an.getFloatTimeDomainData(buf); let m = 0; for (const v of buf) m = Math.max(m, Math.abs(v)); return m; };
    const stop = () => { cancelAnimationFrame(raf); try { stream.getTracks().forEach((t) => t.stop()); } catch {} c.close().catch(() => {}); };
    modal(`<h2>🎙 Session: ${esc(name)}</h2><div class="sfx-sesbig" id="mSesNow"></div><div class="sfx-meter"><div id="mSesMeter"></div></div>
      <div class="small muted" id="mSesHint" style="min-height:20px"></div>
      <div class="actions"><button class="btn" id="mSesRedo" disabled>↺ Redo last</button><button class="btn" id="mSesSkip">Skip</button><span class="spacer"></span><button class="btn" id="mSesDone">Done</button><button class="btn primary" id="mSesRec">● Record (Space)</button></div>`, (close) => {
      const show = () => {
        if (i >= queue.length) { $("#mSesNow").innerHTML = `✓ All done: ${saved} recordings`; $("#mSesRec").disabled = true; $("#mSesSkip").disabled = true; $("#mSesHint").textContent = "Pick the session as the voice to use it."; return; }
        const [id, k, n] = queue[i], s = byId[id];
        $("#mSesNow").innerHTML = `<span class="e">${s.emoji}</span> ${esc(s.label)}${n > 1 ? ` <span class="small faint">take ${k} of ${n}</span>` : ""}<div class="small muted">Like: “${esc((SAY[id] || [""])[0])}” · ${i + 1} of ${queue.length}</div>`;
        $("#mSesHint").textContent = "Press Record (or Space), make the sound. It stops when you go quiet.";
      };
      const loop = () => {
        const m = level(), bar = $("#mSesMeter"); if (!bar) return;
        bar.style.width = Math.min(100, m * 140) + "%";
        if (rec && rec.state === "recording") {
          const now = performance.now();
          if (m > 0.06) { heard = true; quietSince = now; }
          if ((heard && now - quietSince > 700) || now - t0 > 8000) rec.stop();
        }
        raf = requestAnimationFrame(loop);
      };
      const start = () => {
        if (i >= queue.length || (rec && rec.state === "recording")) return;
        chunks = []; heard = false; t0 = quietSince = performance.now();
        rec = new MediaRecorder(stream);
        rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        rec.onstop = async () => {
          $("#mSesRec").textContent = "● Record (Space)"; $("#mSesRec").classList.remove("danger");
          if (!heard) { $("#mSesHint").textContent = "Didn't hear anything. Try again, a bit closer to the mic."; return; }
          try {
            const data = await decodeMono(await new Blob(chunks, { type: rec.mimeType }).arrayBuffer());
            const [id, k] = queue[i];
            const cl = await addClip(`${byId[id].label} ${k}`, data, { session: name, sid: id });
            last = cl; saved++; i++;
            $("#mSesRedo").disabled = false;
            playData(cl.data);
            show();
          } catch (e) { $("#mSesHint").textContent = "Couldn't use that: " + (e.message || e); }
        };
        rec.start(); $("#mSesRec").textContent = "■ Stop"; $("#mSesRec").classList.add("danger"); $("#mSesHint").textContent = "Listening…";
      };
      $("#mSesRec").onclick = () => (rec && rec.state === "recording" ? rec.stop() : start());
      $("#mSesSkip").onclick = () => { i++; show(); };
      $("#mSesRedo").onclick = async () => { if (!last) return; await removeClip(last.id); saved--; i--; last = null; $("#mSesRedo").disabled = true; show(); start(); };
      const finish = () => { stop(); close(); D().src = "session:" + name; save(); draw(); if (saved) toast(`Saved ${saved} recordings in “${name}”`); };
      $("#mSesDone").onclick = finish;
      $("#modalBox").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", stop));
      $("#modalBox").onkeydown = (e) => { if (e.key === " " && !e.target.closest("input")) { e.preventDefault(); $("#mSesRec").click(); } };
      $("#modalBox").tabIndex = -1; $("#modalBox").focus();
      show(); loop();
    });
  }

  // ---------- live mic: talk through a deck's effect, and send it to other apps ----------
  // mode: "fx" (your voice through effects), "ai" (turned into another voice as you talk) or "accent" (re-spoken).
  // dest: "me" (just your headphones) or "app" (a fake microphone other apps can pick).
  // Live voice settings. block, steps and prompt come from the speed preset unless changed.
  const AI_PRESET = { fast: { block: 160, steps: 4, prompt: 3 }, balanced: { block: 240, steps: 6, prompt: 5 }, best: { block: 400, steps: 10, prompt: 8 } };
  const QS_MAX = 8;   // voices in the quick switch grid
  // fallback: what goes out while the new voice is starting, reconnecting or stopped: "voice" (your own) or "silent"
  const AI_DEFAULT = { fallback: "voice", gate: "auto", hold: 240, gain: 1, vol: 1, denoise: true, cfg: 0.7 };
  function aiFix(a) {
    a = { voice: "", quality: "balanced", ...(a || {}) };
    return { ...AI_DEFAULT, ...(AI_PRESET[a.quality] || AI_PRESET.balanced), ...a, grid: Array.isArray(a.grid) ? a.grid.slice(0, QS_MAX) : [] };
  }
  const live = { muted: false, accent: { voice: "", fx: true, ...(saved.accent || {}) }, winList: null, log: [], hold: false, holdVol: 0.5, holdClip: saved.holdClip || "", sendPads: saved.liveSendPads ?? true, on: false, ctx: null, stream: null, node: null, chain: null, mon: null, rec: null, level: 0, deck: 0,
    inId: saved.liveIn || "", dest: saved.liveDest || "", monId: saved.liveMonId || "", cableId: saved.liveCable || "", monitor: saved.liveMon ?? true, mode: saved.liveMode || ((saved.accent || {}).on ? "accent" : SOLO ? "ai" : "fx"), auto: saved.liveAuto ?? true,
    ai: aiFix(saved.liveAi), aiRun: null, aiSay: null, test: "", testing: false, open: false, devices: { ins: [], outs: [] } };
  if (HOST !== "mynah" && live.mode === "ai") live.mode = "fx";
  const keepLive = (write = true) => {
    Object.assign(st, { liveIn: live.inId, liveDest: live.dest, liveMonId: live.monId, liveCable: live.cableId, liveMon: live.monitor, liveMode: live.mode, liveAuto: live.auto, liveAi: live.ai, accent: { ...live.accent, on: live.mode === "accent" }, liveSendPads: live.sendPads, holdClip: live.holdClip });
    if (write) save();
  };
  keepLive(false);   // so that saving anything else on the board doesn't forget these
  Object.defineProperty(live, "toApp", { get: () => live.dest === "app" });
  Object.defineProperty(live, "outId", { get: () => (live.dest === "app" ? live.cableId : live.monId) });
  const isCable = (label) => /cable in|vb-audio|voicemeeter|blackhole|virtual audio/i.test(label || "");
  // The first two entries the browser lists are aliases ("Default - …"), not devices of their own.
  const real = (list) => list.filter((d) => d.deviceId && d.deviceId !== "default" && d.deviceId !== "communications");
  const cables = () => real(live.devices.outs).filter((d) => isCable(d.label)).sort((a, b) => /cable input/i.test(b.label) - /cable input/i.test(a.label));
  const cable = () => cables().find((d) => d.deviceId === live.cableId) || null;
  // What the other end of a cable is called: that's what other apps list as a microphone.
  const cableMic = (out) => {
    if (!out) return null;
    const cands = real(live.devices.ins).filter((d) => isCable(d.label));
    const strip = (t) => t.replace(/\b(input|output|in|out)\b/gi, "").replace(/\s+/g, " ").trim().toLowerCase();
    return (out.groupId && cands.find((d) => d.groupId === out.groupId)) || cands.find((d) => strip(d.label) === strip(out.label)) || null;
  };
  const cableMicName = (out) => { const m = cableMic(out); return m ? m.label : out ? out.label.replace(/\bInput\b/, "Output").replace(/\bIn\b/, "Out") : "CABLE Output"; };
  const defaultIs = (list) => (list.find((d) => d.deviceId === "default") || list[0] || {}).label || "";
  async function listDevices(ask) {
    try {
      if (ask) { const s = await navigator.mediaDevices.getUserMedia({ audio: true }); s.getTracks().forEach((t) => t.stop()); }
      const all = await navigator.mediaDevices.enumerateDevices();
      live.devices.ins = all.filter((d) => d.kind === "audioinput");
      live.devices.outs = all.filter((d) => d.kind === "audiooutput");
    } catch (e) { console.error(e); }
    const cs = cables();
    if (!live.dest) {   // first time, or settings from before 1.18
      const old = saved.liveOut || "";
      live.dest = cs.some((d) => d.deviceId === old) ? "app" : "me";
      if (live.dest === "app") live.cableId = old; else live.monId = old;
    }
    if (live.devices.outs.some((d) => d.label)) {   // names are only known once the mic is allowed
      if (!cable() && cs.length) live.cableId = cs[0].deviceId;
      if (!live.devices.outs.some((d) => d.deviceId === live.monId)) live.monId = "";
      if (!live.devices.ins.some((d) => d.deviceId === live.inId)) live.inId = "";
    }
    keepLive(false);
  }
  if (navigator.mediaDevices && navigator.mediaDevices.addEventListener)
    navigator.mediaDevices.addEventListener("devicechange", async () => { if (live.open || live.on) { await listDevices(false); drawLive(); } });
  const aiOn = () => live.mode === "ai", accentOn = () => live.mode === "accent";
  async function liveStart() {
    if (live.on || live.starting) return;
    live.starting = true;
    try { await liveGo(); } finally { live.starting = false; }
  }
  async function liveGo() {
    if (!live.devices.ins.length) await listDevices(true);
    const inLabel = live.inId ? (live.devices.ins.find((x) => x.deviceId === live.inId) || {}).label : defaultIs(live.devices.ins);
    if (isCable(inLabel)) { toast("Step 1 is set to the fake mic itself. Pick your real microphone there", true); return; }
    if (live.toApp && !cable()) { toast("There's no fake microphone on this PC yet. See step 3", true); return; }
    if (aiOn() && !mynahVoices().includes(live.ai.voice)) { toast("Pick the voice to turn into first (step 2)", true); return; }
    const d = st.decks[live.deck];
    const m = deckMods(d, d.fx, d.synth, d.intensity, d.length), f = m.fx;
    try {
      live.stream = await navigator.mediaDevices.getUserMedia({ audio: { deviceId: live.inId ? { exact: live.inId } : undefined, echoCancellation: false, noiseSuppression: aiOn() ? live.ai.denoise !== false : f.denoise > 0.05, autoGainControl: false } });
    } catch { toast("The microphone isn't available (or wasn't allowed)", true); return; }
    const c = (live.ctx = new AudioContext(aiOn() ? { latencyHint: "interactive", sampleRate: 48000 } : { latencyHint: "interactive" }));
    try { await c.audioWorklet.addModule("sfx-live.js"); } catch (e) { toast("Live mode couldn't start: " + e.message, true); liveStop(); return; }
    if (live.outId) {
      try { await c.setSinkId(live.outId); }
      catch {
        if (live.toApp) { toast("Couldn't send sound to the fake mic. Open this window in Edge or Chrome, and check step 3", true); liveStop(); return; }
        toast("Couldn't use those headphones; using the default speakers", true);
      }
    }
    if (live.ctx !== c) return;   // stopped meanwhile
    const src = c.createMediaStreamSource(live.stream);
    const node = (live.node = new AudioWorkletNode(c, "aicm-live"));
    node.parameters.get("pitch").value = f.pitch + (f.speed !== 1 ? 0 : 0);
    node.parameters.get("shake").value = f.shake; node.parameters.get("rasp").value = f.rasp; node.parameters.get("gate").value = f.gate;
    node.parameters.get("growl").value = f.growl;
    const meter = (v) => { live.level = v; const b = el && $("#sfxLiveMeter", el); if (b) b.style.width = Math.min(100, v * 140) + "%"; };
    if (!aiOn()) node.port.onmessage = (e) => meter(e.data);
    const micGain = (live.micGain = c.createGain());
    micGain.gain.value = live.hold || live.muted ? 0 : 1;
    let conv = null;
    if (aiOn()) {
      conv = live.conv = new AudioWorkletNode(c, "mynah-live-convert");
      const gin = (live.aiIn = c.createGain()), gout = (live.aiOut = c.createGain());
      gin.gain.value = live.ai.gain; gout.gain.value = live.ai.vol;
      src.connect(gin); gin.connect(conv); conv.connect(gout); gout.connect(node); conv.port.addEventListener("message", (e) => e.data.level !== undefined && meter(e.data.level)); conv.port.start(); }
    else src.connect(node);
    // Body can't be reshaped live like on takes, so it's imitated with EQ: bigger = fuller and darker.
    const body = c.createBiquadFilter(), body2 = c.createBiquadFilter(), bs = clamp(f.size, 0.6, 1.6);
    body.type = "lowshelf"; body.frequency.value = 320; body.gain.value = bs < 1 ? (1 - bs) * 18 : -(bs - 1) * 10;
    body2.type = "highshelf"; body2.frequency.value = 2800; body2.gain.value = bs < 1 ? -(1 - bs) * 14 : (bs - 1) * 10;
    node.connect(body); body.connect(body2);
    const ch = chain(c, body2, { ...f, reverse: false });
    ch.starts.forEach((o) => o.start());
    const vol = c.createGain(); vol.gain.value = Math.min(1.5, f.volume);
    // everything that goes out (your voice, pads, hold music) meets on one bus
    const bus = (live.bus = c.createGain());
    ch.out.connect(vol); vol.connect(micGain); micGain.connect(bus); bus.connect(c.destination);
    // when the sound goes to a virtual cable, you can still hear yourself in your headphones
    if (live.monitor && live.toApp) {
      const md = c.createMediaStreamDestination(); bus.connect(md);
      const a = new Audio(); a.srcObject = md.stream; live.mon = a;
      if (live.monId && a.setSinkId) await a.setSinkId(live.monId).catch(() => {});
      if (live.ctx !== c) return;
      a.play().catch(() => {});
    }
    live.on = true; live.fx = f;
    if (live.mode === "fx" && !fxActive(d.fx) && d.emotion === "neutral" && Math.abs(d.age || 0) < 0.02) toast(`Voice ${"AB"[live.deck]} has no effect yet, so you'll sound like you. Pick an effect, or another voice, in step 2`, true);
    if (live.hold) holdPlay();
    if (conv) aiGo(c, conv);
    if (accentOn()) {
      live.micGain.gain.value = 0;   // your own voice isn't sent: the re-spoken one is
      if (!(await ensureMynahNow("to understand what you say"))) accentLog(`<span class="faint">⚠ Accents need Mynah to understand speech. Typing below still works.</span>`);
      else accentListen();
    }
    drawLive();
  }
  function liveStop() {
    live.on = false; clearTimeout(live.accentTimer);
    aiEnd();
    try { live.stream && live.stream.getTracks().forEach((t) => t.stop()); } catch {}
    try { live.mon && (live.mon.pause(), (live.mon.srcObject = null)); } catch {}
    try { live.ctx && live.ctx.close(); } catch {}
    live.stream = live.ctx = live.node = live.mon = live.bus = live.micGain = live.holdSrc = live.aiIn = live.aiOut = live.conv = null;
    if (live.rec && live.rec.state === "recording") live.rec.stop();
    drawLive();
  }
  // ---------- live voice: what you say, in another voice, as you say it (speech to speech, no text) ----------
  const AI_SPEED = { fast: ["⚡ Quickest", "least delay, a bit rougher"], balanced: ["Balanced", "a good start"], best: ["✨ Best sound", "more delay"] };
  async function aiPost(what, body) {
    const r = await fetch("/api/live/" + what, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: what === "stop" });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || "Live voice isn't available");
    return j;
  }
  function aiSay(cls, text) { live.aiSay = text ? [cls, text] : null; const b = el && $("#sfxAiState", el); if (b) b.outerHTML = aiStateHTML(); }
  const aiStateHTML = () => { const [c, t] = live.aiSay || ["muted", ""]; return `<div class="small ${c}" id="sfxAiState" role="status">${esc(t)}</div>`; };
  function aiEnd() {
    const run = live.aiRun; live.aiRun = null;
    if (run && run.session) aiPost("stop", { session: run.session }).catch(() => {});
    if (run && !run.failed) aiSay("", "");
  }
  // Mynah itself restarted (for example, its window was opened and took over): wait for it and carry on.
  const ownVoice = () => live.ai.fallback !== "silent";
  const meanwhile = () => (ownVoice() ? "your own voice goes out meanwhile" : "silent until it's ready");
  async function aiAgain(c, node, mine) {
    node.port.postMessage({ pass: ownVoice() });
    aiSay("muted", `Lost Mynah for a moment. Reconnecting… (${meanwhile()})`);
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      if (!mine()) return true;
      try { if ((await fetch("/api/status")).ok) { if (mine()) aiGo(c, node); return true; } } catch {}
    }
    return false;
  }
  async function aiGo(c, node) {
    const run = (live.aiRun = { session: "", failed: false }), mine = () => live.on && live.ctx === c && live.aiRun === run;
    const fail = async (e) => {
      if (!mine() || run.failed) return;
      if (e instanceof TypeError && await aiAgain(c, node, mine)) return;   // the server didn't answer at all
      if (!mine()) return;
      if (e instanceof TypeError) e = new Error("Mynah was closed. Close this window and open it again.");
      run.failed = true;
      node.port.postMessage({ pass: ownVoice() });
      aiSay("sfx-warn", "⚠ " + (e.message || e) + (ownVoice() ? " Your own voice is going out instead." : " Nothing is being sent: your own voice stays private.")); toast(e.message || String(e), true); };
    try {
      node.port.postMessage({ pass: ownVoice() });
      aiSay("muted", `Starting the live voice… (${meanwhile()})`);
      const a = live.ai, session = (await aiPost("start", { voice: a.voice, quality: a.quality, cue: a.grid.filter((v) => v !== a.voice), tuning: { block: a.block, steps: a.steps, cfg: a.cfg, prompt: a.prompt, gate: a.gate, hold: a.hold } })).session;
      if (!mine()) { aiPost("stop", { session }).catch(() => {}); return; }
      run.session = session;
      let s;
      for (;;) {
        s = await (await fetch("/api/live/status?session=" + session)).json();
        if (!mine()) return;
        if (s.state === "ready") break;
        if (s.state !== "loading") throw new Error(s.error || "Live voice stopped.");
        aiSay("muted", `${s.stage || "Loading…"} (${meanwhile()})`);
        await new Promise((r) => setTimeout(r, 500));
        if (!mine()) return;
      }
      const q = [], blockMs = s.block / 48, skips = [];
      let busy = false, ms = s.ms, lead = 40, shown = 0;
      const show = () => {
        const now = performance.now();
        if (now - shown < 1000) return;
        shown = now;
        while (skips.length && now - skips[0] > 15000) skips.shift();
        if (skips.length > 3) aiSay("sfx-warn", "⚠ This PC can't quite keep up, so bits get lost. Try ⚡ Quickest, or close games and AI models that use the graphics card.");
        else aiSay("sfx-ok", `● You're ${live.ai.voice} now, about ${((blockMs + ms + s.delay + lead) / 1000).toFixed(1)} s behind you`);
      };
      const pump = async () => {
        if (busy) return;
        busy = true;
        try {
          while (q.length && mine()) {
            while (q.length > 2) { q.shift(); skips.push(performance.now()); }   // too far behind: drop the oldest
            const x = q.shift(), pcm = new Int16Array(x.length);
            for (let i = 0; i < x.length; i++) pcm[i] = Math.max(-1, Math.min(1, x[i])) * 32767;
            const r = await fetch("/api/live/audio?session=" + session, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: pcm });
            if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Live voice stopped.");
            const got = new Int16Array(await r.arrayBuffer());
            if (!mine()) return;
            const y = new Float32Array(got.length);
            for (let i = 0; i < y.length; i++) y[i] = got[i] / 32768;
            const took = +r.headers.get("X-Live-Ms") || 0;
            if (took > 5) ms += (took - ms) * 0.1;   // silent blocks don't use the model
            gateShow(+r.headers.get("X-Live-Db"), +r.headers.get("X-Live-Thr"), r.headers.get("X-Live-Talk") === "1");
            node.port.postMessage({ pcm: y }, [y.buffer]);
            show();
          }
        } catch (e) { q.length = 0; node.port.onmessage = null; fail(e); }
        busy = false;
      };
      node.port.onmessage = ({ data }) => { if (data.pcm) { q.push(data.pcm); pump(); } if (data.lead) lead = data.lead * 1000; };
      run.ready = true;
      node.port.postMessage({ block: s.block });
      show();
    } catch (e) { fail(e); }
  }
  function aiHTML() {
    const my = mynahVoices(), a = live.ai, ready = voice.status && voice.status.liveInstalled;
    if (voice.status && !ready) return `<div class="sfx-callout warn"><b>One-time setup (about 3 GB)</b>
      <div class="small">Live voice uses Seed-VC, the same add-on as Mynah's voice changer. It needs an Nvidia graphics card.</div>
      <button class="btn sm primary" id="sfxAiInstall">⬇ Install live voice</button></div>`;
    return `<div class="row wrap" style="gap:8px 14px;align-items:center">
        <label class="small muted">Become <select id="sfxAiVoice"><option value="">Pick a voice…</option>${my.map((n) => `<option value="${esc(n)}">🐦 ${esc(n)}</option>`).join("")}</select></label>
        ${(voice.status || {}).samplesMissing ? `<button class="btn sm" id="sfxSamples">🎁 Add sample voices</button>` : ""}
        <label class="small muted">Speed <select id="sfxAiQ">${Object.entries(AI_SPEED).map(([k, [n, t]]) => `<option value="${k}">${n} (${t})</option>`).join("")}${live.ai.quality === "custom" ? `<option value="custom">Custom (see fine-tuning)</option>` : ""}</select></label>
      </div>
      ${aiStateHTML()}
      ${qsHTML()}
      <label class="small muted">While it's starting or if it stops <select id="sfxAiFallback"><option value="voice">send my normal voice</option><option value="silent">stay silent (my real voice stays private)</option></select></label>
      ${tuneHTML()}
      <div class="small faint">Your speech is turned straight into the other voice as you talk: your words, timing and feeling stay, and nothing is written down or re-read. Your accent mostly stays too. ${my.length ? "" : "<b>Add the sample voices, or make a voice in Mynah first.</b> "}Only use voices you have permission to use.</div>`;
  }
  // ---------- live voice: quick switch grid. Voices you pick are got ready when you go live, so
  // switching to one takes effect within a moment, while you talk. ----------
  const qsName = (n) => { const i = n.indexOf(" - "); return i > 0 ? [n.slice(0, i), n.slice(i + 3)] : [n, ""]; };
  function qsHTML() {
    const my = mynahVoices(), g = live.ai.grid.filter((n) => my.includes(n)), keys = SOLO;
    const left = my.filter((n) => !g.includes(n));
    const tile = (n, i) => { const [a, b] = qsName(n), on = n === live.ai.voice;
      return `<div class="sfx-tile${on ? " on" : ""}${live.qsBusy === n ? " busy" : ""}"><button class="sfx-tile-go" data-qs="${esc(n)}" aria-pressed="${on}" title="${on ? "You're this voice now" : live.on ? "Switch to this voice now" : "Use this voice"}">${keys ? `<kbd>${i + 1}</kbd>` : ""}<b>${esc(a)}</b>${b ? `<small>${esc(b)}</small>` : ""}</button><button class="sfx-tile-x" data-qsx="${esc(n)}" title="Take ${esc(a)} out of quick switch" aria-label="Remove ${esc(n)}">✕</button></div>`; };
    return `<div class="sfx-qs"><div class="small muted"><b>⚡ Quick switch</b> ${g.length ? (keys ? "· click a voice or press its number to switch while you talk" : "· click a voice to switch while you talk") : "· pick up to 8 voices to flip between while you talk"}</div>
      <div class="sfx-grid">${g.map(tile).join("")}
        ${g.length < QS_MAX && left.length ? `<label class="sfx-tile sfx-tile-add"><span>＋ Add a voice</span><select id="sfxQsAdd" aria-label="Add a voice to quick switch"><option value="">＋ Add a voice</option>${left.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("")}</select></label>` : ""}
      </div></div>`;
  }
  function qsDraw() {
    const box = el && el.querySelector(".sfx-qs");
    if (box) { box.outerHTML = qsHTML(); wireQs(); }
    const s = el && $("#sfxAiVoice", el); if (s) s.value = live.ai.voice;
  }
  async function qsSwitch(name) {
    if (!name || !mynahVoices().includes(name)) return;
    const run = live.aiRun;
    if (name === live.ai.voice && !live.qsBusy) return;
    live.ai.voice = name; keepLive();
    if (!(live.on && aiOn() && run && run.session && !run.failed)) { qsDraw(); return; }
    live.qsBusy = name; qsDraw();
    try {
      await aiPost("voice", { session: run.session, voice: name });
      if (live.qsBusy === name) aiSay("sfx-ok", `● You're ${name} now`);
    } catch (e) { toast(e.message, true); }
    if (live.qsBusy === name) live.qsBusy = ""; qsDraw();
  }
  function qsCue() {
    const run = live.aiRun;
    if (run && run.session && !run.failed) aiPost("cue", { session: run.session, voices: live.ai.grid }).catch(() => {});
  }
  function wireQs() {
    if (!el) return;
    el.querySelectorAll("[data-qs]").forEach((b) => (b.onclick = () => qsSwitch(b.dataset.qs)));
    el.querySelectorAll("[data-qsx]").forEach((b) => (b.onclick = () => { live.ai.grid = live.ai.grid.filter((n) => n !== b.dataset.qsx); keepLive(); qsDraw(); }));
    const add = $("#sfxQsAdd", el);
    if (add) add.onchange = () => { const n = add.value; if (!n) return; live.ai.grid = [...live.ai.grid.filter((x) => x !== n), n].slice(0, QS_MAX); keepLive(); qsDraw(); qsCue(); };
  }
  // In Mynah Live, 1–8 (and Ctrl+Alt+1–8 from other apps) switch to the voices in the grid.
  function qsKey(i) { const g = live.ai.grid.filter((n) => mynahVoices().includes(n)); if (g[i] && aiOn()) qsSwitch(g[i]); }
  if (SOLO) document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || !$("#modal").hidden) return;
    if (e.target.closest && e.target.closest("input, textarea, select, [contenteditable]")) return;
    const i = "12345678".indexOf(e.key);
    if (i >= 0) { e.preventDefault(); qsKey(i); }
  });
  // ---------- Mynah Live: updates (the same update as Mynah's own button) ----------
  const upd = { info: null, busy: false, say: "", going: false };
  function updHTML() {
    if (!SOLO) return "";
    if (upd.say) return `<div class="sfx-callout${upd.warn ? " warn" : ""}" role="status" style="margin-bottom:12px">${esc(upd.say)}</div>`;
    const i = upd.info;
    if (!i || !i.available) return "";
    return `<div class="sfx-callout" style="margin-bottom:12px"><div>✨ <b>Mynah ${esc(i.latest)}</b> is out. You have ${esc(i.current)}.</div>
      <div class="row wrap" style="gap:8px;align-items:center"><button class="btn sm primary" id="sfxUpdGo">⬇ Update now</button><button class="link small" id="sfxUpdNotes">What's new</button></div></div>`;
  }
  function updSay(text, warn) { upd.say = text; upd.warn = !!warn; drawLive(); }
  async function updCheck(manual) {
    if (upd.busy || upd.going) return;
    upd.busy = true; if (manual) drawLive();
    try {
      const r = await fetch("/api/update/check"), j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || "Couldn't check for updates");
      upd.info = j;
      if (manual && !j.available) toast(`You're up to date (version ${j.current})`);
    } catch (e) { if (manual) toast(e.message, true); }
    upd.busy = false; drawLive();
  }
  const notesHTML = () => `<pre class="sfx-notes">${esc(((upd.info || {}).notes || "No notes for this version.").slice(0, 2500))}</pre>`;
  function updNotes() { modal(`<h2>What's new in ${esc(upd.info.latest)}</h2>${notesHTML()}<div class="actions"><button class="btn" data-close>Close</button></div>`); }
  async function updGo() {
    const i = upd.info;
    const yes = await new Promise((res) => modal(`<h2>Update to Mynah ${esc(i.latest)}?</h2>
      <p>The live voice stops for a few seconds while it updates. ${live.auto ? "Then it goes live again by itself." : "Then press 🎙 Go live again."} Your voices and settings are kept.</p>
      ${notesHTML()}
      <div class="actions"><button class="btn" data-close>Not now</button><button class="btn primary" id="mOk">⬇ Update now</button></div>`, (close) => {
      $("#mOk").onclick = () => { close(); res(true); };
      $("#modalBox").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => res(false)));
    }));
    if (!yes) return;
    upd.going = true;
    if (live.on) liveStop();
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    try {
      const r = await fetch("/api/update/apply", { method: "POST", body: "{}" });
      if (!r.ok) throw new Error("The update couldn't start");
      let s;
      for (;;) {
        await wait(500);
        s = await (await fetch("/api/update/status")).json();
        if (s.state !== "working") break;
        updSay("⬇ " + s.msg);
      }
      if (s.state === "error") throw new Error(s.msg);
      if (s.state === "reopen") { updSay("✅ " + s.msg); return; }
      updSay("✅ " + s.msg);
      // wait for the new version to answer, then load its page
      for (let n = 0; n < (s.state === "mynah" ? 600 : 120); n++) {
        await wait(1000);
        try { const v = await (await fetch("/api/status")).json(); if (v.version === s.version) { location.reload(); return; } } catch {}
      }
      updSay("It updated but didn't come back by itself. Close this window and open Mynah Live again.", true);
    } catch (e) {
      upd.going = false; upd.say = ""; drawLive(); toast(e.message || String(e), true);
    }
  }
  // ---------- live voice: threshold and fine-tuning ----------
  // [key, label, min, max, step, format, what it does, how it applies: "now" (worker), "mix" (in this page), "restart"]
  const fmtMs = (v) => (v >= 1000 ? (v / 1000).toFixed(1) + " s" : Math.round(v) + " ms");
  const TUNE = [
    ["gate", "Threshold", -80, -10, 1, (v) => v + " dB", "Sound quieter than this is treated as silence, so room noise, keyboard clicks and breathing don't turn into mumbling. Raise it if noise gets through; lower it if your quiet words get cut.", "now"],
    ["hold", "Release", 0, 1000, 20, fmtMs, "How long it keeps listening after you stop, so the ends of words aren't clipped.", "now"],
    ["gain", "Mic boost", 0.5, 4, 0.1, (v) => v.toFixed(1) + "×", "Louder in: helps a quiet microphone. Too much can distort.", "mix"],
    ["vol", "Output", 0, 2, 0.05, pc, "How loud the new voice comes out.", "mix"],
    ["block", "Smoothness", 100, 800, 20, fmtMs, "Bigger chunks sound smoother but come later. Mynah makes them bigger by itself if your PC needs it.", "restart"],
    ["steps", "Detail", 2, 20, 1, (v) => String(v), "More steps: cleaner sound, but more work for the graphics card.", "now"],
    ["cfg", "Likeness", 0, 1, 0.05, pc, "How strongly it pushes toward the other voice. Too high can sound harsh.", "now"],
    ["prompt", "Voice sample", 2, 10, 0.5, (v) => v + " s", "How much of the voice's recording it listens to. Longer can sound more like them, and is slower.", "restart"],
  ];
  const tuneRow = ([k, label, min, max, step, fmt, help]) => {
    const auto = k === "gate" && live.ai.gate === "auto", v = auto ? (live.gateThr ?? -50) : live.ai[k];
    return `<label class="sfx-sl sfx-tune" title="${esc(help)}"><span>${label}</span><input type="range" data-ai="${k}" min="${min}" max="${max}" step="${step}" value="${v}" ${auto ? "disabled" : ""}><b data-aiv="${k}">${auto ? "Auto" : fmt(+v)}</b></label>`;
  };
  function tuneHTML() {
    const changed = Object.keys(AI_DEFAULT).some((k) => live.ai[k] !== AI_DEFAULT[k]);
    return `<details class="sfx-more sfx-tunebox" id="sfxAiTune" ${live.tuneOpen ? "open" : ""}><summary class="small">🎚 Threshold and fine-tuning</summary>
      <div class="sfx-gatebar" title="Your microphone level. The mark is the threshold: only sound past it is turned into the other voice."><div id="sfxGateLvl"></div><i id="sfxGateThr" style="left:${((live.gateThr ?? -50) + 80) / 0.8}%"></i></div>
      <div class="small muted" id="sfxGateSay">${live.on ? "" : "Go live to see your level here."}</div>
      <label class="row small" style="gap:6px"><input type="checkbox" id="sfxGateAuto" ${live.ai.gate === "auto" ? "checked" : ""}> Set the threshold by itself (learns how quiet your room is)</label>
      ${TUNE.slice(0, 4).map(tuneRow).join("")}
      <label class="row small" style="gap:6px"><input type="checkbox" id="sfxAiDenoise" ${live.ai.denoise !== false ? "checked" : ""}> Reduce background noise (fans, hum)</label>
      <div class="sfx-sub">Sound quality</div>
      ${TUNE.slice(4).map(tuneRow).join("")}
      <div class="small faint">Smoothness, voice sample and noise reduction restart the voice for a second. The rest change while you talk. ${changed || live.ai.quality === "custom" ? `<button class="link small" id="sfxAiReset">Back to the defaults</button>` : ""}</div>
    </details>`;
  }
  // The level meter and threshold mark, from what the live voice just heard.
  function gateShow(db, thr, talk) {
    if (!isFinite(db) || !el) return;
    live.gateThr = thr;
    const lvl = $("#sfxGateLvl", el), mark = $("#sfxGateThr", el), say = $("#sfxGateSay", el), pos = (v) => Math.max(0, Math.min(100, (v + 80) / 0.8));
    if (lvl) { lvl.style.width = pos(db) + "%"; lvl.classList.toggle("on", talk); }
    if (mark) mark.style.left = pos(thr) + "%";
    if (say) say.textContent = talk ? "🗣 Hearing you" : "🤫 Quiet: nothing is sent";
    if (live.ai.gate === "auto") {
      const s = el.querySelector('[data-ai="gate"]'), b = el.querySelector('[data-aiv="gate"]');
      if (s) s.value = thr; if (b) b.textContent = `Auto (${Math.round(thr)} dB)`;
    }
  }
  let tuneTimer = 0;
  function tuneApply(kind) {
    keepLive();
    if (!live.on || !aiOn()) return;
    if (kind === "mix") {
      const t = live.ctx.currentTime;
      if (live.aiIn) live.aiIn.gain.setTargetAtTime(live.ai.gain, t, 0.03);
      if (live.aiOut) live.aiOut.gain.setTargetAtTime(live.ai.vol, t, 0.03);
    } else if (kind === "restart") liveRefresh();
    else {
      clearTimeout(tuneTimer);
      tuneTimer = setTimeout(() => {
        const run = live.aiRun, a = live.ai;
        if (run && run.session) aiPost("tune", { session: run.session, tuning: { gate: a.gate, hold: a.hold, steps: a.steps, cfg: a.cfg } }).catch((e) => toast(e.message, true));
      }, 150);
    }
  }
  // The speed picker shows "Custom" once smoothness, detail or voice sample are changed by hand.
  function aiQuality() {
    const a = live.ai, hit = Object.entries(AI_PRESET).find(([, p]) => p.block === a.block && p.steps === a.steps && p.prompt === a.prompt);
    a.quality = hit ? hit[0] : "custom";
  }
  function wireTune() {
    const box = el && $("#sfxAiTune", el);
    if (!box) return;
    box.ontoggle = () => (live.tuneOpen = box.open);
    box.querySelectorAll("[data-ai]").forEach((s) => {
      const row = TUNE.find((r) => r[0] === s.dataset.ai), [k, , , , , fmt, , kind] = row;
      s.oninput = () => { live.ai[k] = +s.value; $(`[data-aiv="${k}"]`, box).textContent = fmt(+s.value); if (kind === "mix") tuneApply(kind); };
      s.onchange = () => {
        live.ai[k] = +s.value;
        if (["block", "steps", "prompt"].includes(k)) { aiQuality(); const q = $("#sfxAiQ", el); if (q) q.value = live.ai.quality; }
        tuneApply(kind);
      };
    });
    $("#sfxGateAuto", box).onchange = (e) => {
      live.ai.gate = e.target.checked ? "auto" : Math.round(live.gateThr ?? -50);
      const s = box.querySelector('[data-ai="gate"]'), b = box.querySelector('[data-aiv="gate"]');
      s.disabled = e.target.checked; s.value = live.gateThr ?? -50;
      b.textContent = e.target.checked ? "Auto" : s.value + " dB";
      tuneApply("now");
    };
    $("#sfxAiDenoise", box).onchange = (e) => { live.ai.denoise = e.target.checked; tuneApply("restart"); };
    const rs = $("#sfxAiReset", box);
    if (rs) rs.onclick = () => { Object.assign(live.ai, AI_DEFAULT, AI_PRESET.balanced, { quality: "balanced" }); keepLive(); drawLive(); if (live.on && aiOn()) liveRefresh(); };
  }
  // ---------- hold music: mute the mic and play a loop to whoever's listening ----------
  let holdTune = null;
  // A built-in "please hold" tune: soft electric piano chords, a walking bass and brushes. 16 s, loops.
  function makeHoldTune() {
    if (holdTune) return holdTune;
    const bpm = 96, beat = 60 / bpm, bars = 8, len = Math.round(bars * 4 * beat * SR), y = new Float32Array(len), r = rng(31);
    const hz = (m) => 440 * Math.pow(2, (m - 69) / 12);
    const prog = [[62, 65, 69, 72], [67, 71, 74, 77], [60, 64, 67, 71], [60, 64, 67, 71], [62, 65, 69, 72], [67, 71, 74, 77], [64, 67, 71, 74], [69, 73, 76, 79]];
    const bass = [[50, 53, 57, 55], [43, 47, 50, 52], [48, 52, 55, 57], [48, 47, 45, 43], [50, 53, 57, 55], [43, 47, 50, 52], [52, 55, 59, 57], [45, 49, 52, 43]];
    const note = (t0, f, dur, amp, bright) => {
      const a = Math.round(t0 * SR), n = Math.min(len - a, Math.round(dur * SR));
      for (let i = 0; i < n; i++) {
        const t = i / SR, e = Math.exp(-t * (2.2 + bright)) * Math.min(1, t * 400);
        y[a + i] += amp * e * (Math.sin(2 * Math.PI * f * t) + 0.25 * bright * Math.sin(4 * Math.PI * f * t) * Math.exp(-t * 6) + 0.06 * Math.sin(6 * Math.PI * f * t));
      }
    };
    for (let b = 0; b < bars; b++) {
      const t = b * 4 * beat;
      for (const [k, m] of prog[b].entries()) { note(t + k * 0.012, hz(m), beat * 3.6, 0.07, 1); note(t + 2.5 * beat + k * 0.01, hz(m), beat * 1.4, 0.045, 1); }
      bass[b].forEach((m, k) => note(t + k * beat, hz(m), beat * 0.95, 0.16, 0.2));
      for (let k = 0; k < 8; k++) { const a = Math.round((t + k * beat * 0.5) * SR); for (let i = 0; i < 2600 && a + i < len; i++) y[a + i] += (r() * 2 - 1) * 0.02 * Math.exp(-i / 700) * (k % 2 ? 1 : 0.6); }
    }
    const fade = 2000;
    for (let i = 0; i < fade; i++) { y[i] *= i / fade; y[len - 1 - i] *= i / fade; }
    return (holdTune = normalize(y, 0.6));
  }
  const holdMusic = () => (live.holdClip && clips.find((c) => c.id === live.holdClip)) || null;
  function holdPlay() {
    if (!live.ctx || !live.bus) return;
    const c = live.ctx, d = holdMusic() ? loopable(holdMusic().data) : makeHoldTune();
    const b = c.createBuffer(1, d.length, SR); b.copyToChannel(d, 0);
    const s = c.createBufferSource(), g = c.createGain(), t = c.currentTime;
    s.buffer = b; s.loop = true;
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(live.holdVol, t + 2.5);   // a slow fade in
    s.connect(g); g.connect(live.bus);
    s.start(t, Math.random() * Math.max(0, d.length / SR - 3));   // from a random point, like real hold music
    live.holdSrc = { s, g };
    live.micGain.gain.setTargetAtTime(0, t, 0.15);   // your mic fades out
  }
  // Loop a music file smoothly: its end crossfades into its start.
  const loopCache = new WeakMap();
  function loopable(d) {
    if (loopCache.has(d)) return loopCache.get(d);
    const x = Math.min(Math.round(SR * 1.5), Math.floor(d.length / 4));
    if (x < 1000) return d;
    const y = d.slice(0, d.length - x);
    for (let i = 0; i < x; i++) { const k = i / x; y[i] = d[i] * Math.sqrt(k) + d[d.length - x + i] * Math.sqrt(1 - k); }
    loopCache.set(d, y);
    return y;
  }
  function holdStop() {
    if (live.holdSrc && live.ctx) {
      const { s, g } = live.holdSrc, t = live.ctx.currentTime;
      g.gain.cancelScheduledValues(t); g.gain.setValueAtTime(g.gain.value, t); g.gain.linearRampToValueAtTime(0, t + 1.8);   // fade out
      setTimeout(() => { try { s.stop(); } catch {} }, 1900);
      if (!live.muted && !accentOn()) live.micGain.gain.setTargetAtTime(1, t + 1.2, 0.15);   // your mic fades back in as the music goes
    }
    live.holdSrc = null;
  }
  function muteToggle() {
    live.muted = !live.muted;
    if (live.micGain && live.ctx && !live.hold && !accentOn()) live.micGain.gain.setTargetAtTime(live.muted ? 0 : 1, live.ctx.currentTime, 0.03);
    drawLive();
    if (!isOpen() || document.hidden) toast(live.muted ? "🔇 Live mic muted" : "🎙 Live mic on");
  }
  function holdToggle() {
    live.hold = !live.hold;
    if (live.on) (live.hold ? holdPlay() : holdStop());
    drawLive();
  }
  // While live, pads go out through the live output too (into the call / the virtual mic).
  function liveSend(d, force) {
    if (!live.on || !live.bus || (!live.sendPads && !force)) return false;
    const c = live.ctx, b = c.createBuffer(1, d.length, SR); b.copyToChannel(d, 0);
    const s = c.createBufferSource(), g = c.createGain(); g.gain.value = 0.9;
    s.buffer = b; s.connect(g); g.connect(live.bus); s.start();
    return { pause() { try { s.stop(); } catch {} } };
  }
  // ---------- accents: re-speak what you say in another voice (Windows voices by language, or a Mynah voice) ----------
  const ACCENTS = { "en-IN": "🇮🇳 English (India)", "en-GB": "🇬🇧 English (UK)", "en-AU": "🇦🇺 English (Australia)", "en-US": "🇺🇸 English (US)", "en-CA": "🇨🇦 English (Canada)",
    "en-IE": "🇮🇪 English (Ireland)", "en-NZ": "🇳🇿 English (New Zealand)", "en-ZA": "🇿🇦 English (South Africa)", "en-SG": "🇸🇬 English (Singapore)", "en-PH": "🇵🇭 English (Philippines)",
    "fr-FR": "🇫🇷 French", "de-DE": "🇩🇪 German", "es-ES": "🇪🇸 Spanish (Spain)", "es-MX": "🇲🇽 Spanish (Mexico)", "it-IT": "🇮🇹 Italian", "ru-RU": "🇷🇺 Russian", "ja-JP": "🇯🇵 Japanese", "zh-CN": "🇨🇳 Chinese", "hi-IN": "🇮🇳 Hindi", "pt-BR": "🇧🇷 Portuguese (Brazil)" };
  async function loadWinList() {
    if (live.winList) return live.winList;
    try { live.winList = (await act("win-voices", {})) || []; } catch { live.winList = []; }
    return live.winList;
  }
  const accentQ = [];
  let accentBusy = false;
  function accentLog(line) { live.log.unshift(line); live.log.length = Math.min(live.log.length, 4); const b = el && $("#sfxAccLog", el); if (b) b.innerHTML = live.log.map((l) => `<div>${l}</div>`).join(""); }
  async function respeak(text) {
    text = String(text || "").trim();
    if (!text || !live.accent.voice) return;
    accentQ.push(text);
    if (accentBusy) return;
    accentBusy = true;
    try {
      while (accentQ.length) {
        const t = accentQ.shift(), sel = live.accent.voice;
        try {
          if (sel.startsWith("mynah:") && !(await voiceReady(sel))) throw new Error("Mynah's voice isn't ready");
          let d = await speakWith(sel, t, "Normal", true);
          if (live.accent.fx) { const dk = st.decks[live.deck]; d = await applyFx(d, deckMods(dk, dk.fx, dk.synth, dk.intensity, dk.length).fx, 0, 3); }
          if (live.on) liveSend(d, true); else playData(d, null, true);
          accentLog(`🗣 ${esc(t)}`);
        } catch (e) { accentLog(`<span class="faint">⚠ ${esc(e.message || String(e))}</span>`); }
      }
    } finally { accentBusy = false; }
  }
  // Listen for phrases on the live mic: a phrase ends after a short pause.
  function accentListen() {
    if (!live.on || !accentOn()) return;
    const c = live.ctx, an = c.createAnalyser();
    an.fftSize = 1024; c.createMediaStreamSource(live.stream).connect(an);
    const buf = new Float32Array(an.fftSize);
    let rec = null, chunks = [], heard = 0, quiet = 0, t0 = 0;
    const tick = () => {
      if (!live.on || !accentOn()) { if (rec && rec.state === "recording") rec.stop(); return; }
      an.getFloatTimeDomainData(buf);
      let m = 0; for (const v of buf) m = Math.max(m, Math.abs(v));
      const now = performance.now();
      if (m > 0.05) {
        quiet = now;
        if (!rec || rec.state !== "recording") {
          chunks = []; heard = now; t0 = now;
          rec = new MediaRecorder(live.stream);
          rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
          rec.onstop = async () => {
            if (performance.now() - heard < 350) return;
            try {
              const data = await decodeMono(await new Blob(chunks, { type: rec.mimeType }).arrayBuffer());
              const r = await fetch("/api/voice/listen", { method: "POST", headers: { "X-AICM-Token": TOKEN, "Content-Type": "audio/wav" }, body: wav(data) });
              const j = await r.json().catch(() => ({}));
              if (!r.ok) throw new Error(j.error || "Couldn't understand that");
              if ((j.text || "").trim()) respeak(j.text);
            } catch (e) { accentLog(`<span class="faint">⚠ ${esc(e.message || String(e))}</span>`); }
          };
          rec.start(); accentLog(`<span class="faint">… listening</span>`);
        }
      }
      if (rec && rec.state === "recording" && (now - quiet > 650 || now - t0 > 12000)) rec.stop();
      live.accentTimer = setTimeout(tick, 30);
    };
    tick();
  }
  // Record a few seconds of what goes out (and the plain mic), to hear yourself as others do.
  async function liveCapture(secs = 4) {
    if (!live.on || !live.bus) throw new Error("Go live first");
    const md = live.ctx.createMediaStreamDestination();
    live.bus.connect(md);
    const grab = (stream) => new Promise((res) => {
      const ch = [], r = new MediaRecorder(stream);
      r.ondataavailable = (e) => e.data.size && ch.push(e.data);
      r.onstop = async () => { try { res(await decodeMono(await new Blob(ch, { type: r.mimeType }).arrayBuffer())); } catch { res(new Float32Array(0)); } };
      r.start(); setTimeout(() => r.stop(), secs * 1000);
    });
    const [out, raw] = await Promise.all([grab(md.stream), grab(live.stream)]);
    try { live.bus.disconnect(md); } catch {}
    return { out, raw };
  }
  async function liveHear() {
    const b = el && $("#sfxLiveHear", el);
    if (b) { b.disabled = true; b.textContent = "🔴 Talk now… (4 s)"; }
    try {
      const { out } = await liveCapture(4);
      if (b) b.textContent = "▶ Playing it back…";
      const was = live.micGain ? live.micGain.gain.value : 1;
      if (live.micGain) live.micGain.gain.value = 0;   // don't feed the playback back in
      playData(normalize(trim(out), 0.9), () => { if (live.micGain && !live.hold && !accentOn()) live.micGain.gain.value = was; if (b) { b.disabled = false; b.textContent = "🎧 Hear what they hear"; } }, true);
    } catch (e) { toast(e.message || String(e), true); if (b) { b.disabled = false; b.textContent = "🎧 Hear what they hear"; } }
  }
  let liveTimer = 0;
  function liveRefresh() { if (!live.on) return; clearTimeout(liveTimer); liveTimer = setTimeout(async () => { liveStop(); await liveStart(); }, 250); }
  function liveRecord() {
    if (!live.on) return;
    if (live.rec && live.rec.state === "recording") { live.rec.stop(); return; }
    const chunks = [], r = (live.rec = new MediaRecorder(live.stream));
    r.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    r.onstop = async () => {
      drawLive();
      try {
        const data = await decodeMono(await new Blob(chunks, { type: r.mimeType }).arrayBuffer());
        await addClip("Live " + new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }), data);
        toast("Saved your recording (the clean mic sound) to Your recordings: play it through any effect, re-voice it or save it");
      } catch (e) { toast("Couldn't keep that recording: " + (e.message || e), true); }
    };
    r.start(); drawLive();
  }
  const STEP = (n, t, body) => `<section class="sfx-step"><h4><span>${n}</span>${t}</h4><div>${body}</div></section>`;
  const segHTML = (attr, cur, items) => `<div class="seg">${items.map(([k, t]) => `<button data-${attr}="${k}" aria-pressed="${cur === k}" class="${cur === k ? "on" : ""}">${t}</button>`).join("")}</div>`;
  function liveHTML() {
    const opt = (d, fallback) => `<option value="${esc(d.deviceId)}">${esc(d.label || fallback)}</option>`;
    const ins = real(live.devices.ins).filter((d) => !isCable(d.label)).map((d) => opt(d, "Microphone")).join("");
    const phones = real(live.devices.outs).filter((d) => !isCable(d.label)).map((d) => opt(d, "Speakers")).join("");
    const defIn = defaultIs(live.devices.ins), defOut = defaultIs(live.devices.outs), clean = (t) => t.replace(/^Default - /, "");
    const go = `<button class="btn ${live.on ? "danger" : "primary"}" id="sfxLiveGo">${live.on ? "■ Stop live" : "🎙 Go live"}</button>`;
    const status = !live.on ? "Not live" : live.toApp ? "● Live: apps using the fake mic hear this" : "● Live: only you hear this";
    return `<div class="sfx-live" id="sfxLive">
      ${updHTML()}
      <div class="row wrap" style="gap:8px 12px;align-items:center">
        ${go}<b class="small ${live.on ? "sfx-ok" : "muted"}">${status}</b>
        <button class="btn sm ${live.muted ? "danger" : ""}" id="sfxMute" ${live.on ? "" : "disabled"} title="Mute your voice (pads, hold music and re-spoken lines still go out)">${live.muted ? "🔇 Unmute" : "🔇 Mute"}</button>
        <button class="btn sm" id="sfxLiveHear" ${live.on ? "" : "disabled"} title="Records 4 seconds of exactly what goes out, then plays it back">🎧 Hear what they hear</button>
        <button class="btn sm" id="sfxLiveRec" ${live.on ? "" : "disabled"}>${live.rec && live.rec.state === "recording" ? "■ Stop recording" : "● Record"}</button>
      </div>
      ${SOLO ? `<label class="row small" style="gap:8px;margin-top:10px"><input type="checkbox" id="sfxAuto1" ${live.auto ? "checked" : ""}> Go live by itself when this app opens</label>` : ""}
      ${STEP(1, "Your real microphone", `
        <select id="sfxLiveIn" aria-label="Your real microphone"><option value="">Windows default${defIn ? ` (${esc(clean(defIn))})` : ""}</option>${ins}</select>
        <div class="sfx-meter"><div id="sfxLiveMeter"></div></div>
        ${!live.inId && isCable(defIn) ? `<div class="small sfx-warn">⚠ Windows' default mic is the fake one. Pick the microphone you talk into.</div>` : ""}`)}
      ${STEP(2, "How you sound", `
        ${segHTML("livemode", live.mode, [["fx", "🎚 My voice + effects"], ...(HOST === "mynah" ? [["ai", "🎭 Another voice, live"]] : []), ["accent", "🗣 Re-spoken (accents)"]])}
        <div class="sfx-mode">${aiOn() ? aiHTML() : accentOn() ? accentHTML() : ""}</div>
        ${liveFxHTML()}`)}
      ${STEP(3, "Who hears it", `
        ${segHTML("livedest", live.dest, [["me", "🎧 Just me (try it out)"], ["app", "📞 A call or another app"]])}
        ${live.toApp ? appHTML(phones, defOut) : `
        <label class="small muted">Play it in <select id="sfxLivePhones"><option value="">Windows default${defOut ? ` (${esc(clean(defOut))})` : ""}</option>${phones}</select></label>
        <div class="small muted">Use headphones, or the mic hears the speakers and it echoes.</div>`}
        ${isCable(defOut) ? `<div class="small sfx-warn">⚠ Windows is playing <u>all</u> its sound into the fake mic (its default speaker is ${esc(clean(defOut))}). In Windows Settings → System → Sound → Output, pick your headphones, or callers hear everything, including themselves.</div>` : ""}`)}
      <details class="sfx-more" ${live.hold || live.moreOpen ? "open" : ""}><summary class="small">${SOLO ? "🎵 Hold music" : "🎵 Hold music and pads"}</summary>
      <div class="row wrap" style="gap:8px 12px;align-items:center;margin-top:8px">
        <button class="btn sm ${live.hold ? "danger" : ""}" id="sfxHold" title="Mute the mic and play hold music to whoever's listening">${live.hold ? "■ End hold music" : "🎵 Hold music"}</button>
        <label class="small muted">Music <select id="sfxHoldPick"><option value="">Built-in "please hold" tune</option>${loose().map((c) => `<option value="${esc(c.id)}">🎙 ${esc(c.name)}</option>`).join("")}<option value="__add">Add a music file…</option></select></label>
        <label class="sfx-sl" style="width:220px;margin:0"><span>Volume</span><input type="range" id="sfxHoldVol" min="0" max="1" step="0.05" value="${live.holdVol}"><b>${pc(live.holdVol)}</b></label>
        <label class="row small" ${SOLO ? "hidden" : ""} style="gap:6px" title="Pads you press (and auto-play) go out through the live output too, so the call hears them"><input type="checkbox" id="sfxLivePads" ${live.sendPads ? "checked" : ""}> Pads play into the mic</label>
        <input type="file" id="sfxHoldIn" accept="audio/*,.wav,.mp3,.ogg,.m4a,.flac" hidden>
      </div></details>
      ${SOLO ? `<details class="sfx-more" ${live.hotOpen ? "open" : ""} id="sfxHotMore"><summary class="small">⌨ Keyboard shortcuts in other apps</summary>${hotHTML()}</details>
      <div class="small faint sfx-ver">Mynah ${esc((voice.status || {}).version || "")} · <button class="link small" id="sfxUpdCheck" ${upd.busy ? "disabled" : ""}>${upd.busy ? "Checking…" : "Check for updates"}</button></div>` : ""}
    </div>`;
  }
  // The fake microphone: Mynah talks into one end of a virtual cable; other apps list its other end as a mic.
  function appHTML(phones, defOut) {
    const cs = cables(), c = cable();
    if (!c) return `<div class="sfx-callout warn"><b>You need a fake microphone first (free, one time)</b>
      <ol class="small"><li><button class="link small" id="sfxGetCable">Download VB-CABLE</button> and unzip it (Extract all).</li>
      <li>Right-click <b>VBCABLE_Setup_x64</b> → <b>Run as administrator</b> → Install.</li>
      <li>Restart the PC, then come back here.</li></ol>
      <button class="btn sm" id="sfxCableAgain">↻ I installed it, look again</button></div>`;
    const mic = esc(cableMicName(c));
    return `<div class="sfx-callout"><div>✅ Fake microphone found. In the other app, pick this as the <b>microphone</b>:</div>
        <div class="sfx-micname">🎤 ${mic}</div>
        ${cs.length > 1 ? `<label class="small muted">Use another cable <select id="sfxLiveCable">${cs.map((d) => `<option value="${esc(d.deviceId)}">${esc(d.label)}</option>`).join("")}</select></label>` : ""}
        <div class="row wrap" style="gap:8px;align-items:center"><button class="btn sm" id="sfxCableTest" ${live.testing ? "disabled" : ""}>${live.on ? "Check it's hearing me" : "Test the fake mic"}</button><span class="small" id="sfxCableRes" role="status">${live.test}</span></div></div>
      <details class="sfx-more" ${live.gvOpen === false ? "" : "open"} id="sfxGv"><summary class="small"><b>Google Voice</b>, step by step</summary>
        <ol class="small"><li>Press <b>🎙 Go live</b> above and keep this window open.</li>
        <li>Open <button class="link small" id="sfxOpenGv">voice.google.com</button> in Chrome or Edge and allow the microphone if it asks.</li>
        <li>Click the <b>headset icon</b> at the top right.</li>
        <li><b>Microphone</b>: pick <b>${mic}</b>. Talk: its little volume mark should move.</li>
        <li><b>Speakers</b>: pick your <b>headphones</b>, never the CABLE one, or the caller hears an echo.</li>
        <li>Make your call.</li></ol>
        <div class="small muted">Discord, Zoom, OBS and games work the same: microphone = ${mic}, speakers = your headphones.</div></details>
      <div class="row wrap" style="gap:8px 12px;align-items:center">
        <label class="row small" style="gap:6px"><input type="checkbox" id="sfxLiveMon" ${live.monitor ? "checked" : ""}> Let me hear it too, in</label>
        <select id="sfxLivePhones" aria-label="Your headphones" ${live.monitor ? "" : "disabled"}><option value="">Windows default${defOut ? ` (${esc(defOut.replace(/^Default - /, ""))})` : ""}</option>${phones}</select>
        ${aiOn() || accentOn() ? `<span class="small muted">It comes back late, so on a call it's easier to talk with this off.</span>` : ""}
      </div>`;
  }
  // Does sound put into the cable really come out as a microphone? Not live: beeps. Live: your own voice (no beeps in a call).
  async function testCable() {
    if (live.testing) return;
    const out = cable(), set = (cls, t) => { live.test = `<span class="${cls}">${esc(t)}</span>`; const b = el && $("#sfxCableRes", el); if (b) b.innerHTML = live.test; };
    live.testing = true;
    const btn = el && $("#sfxCableTest", el); if (btn) btn.disabled = true;
    let stream, c, play;
    try {
      const mic = cableMic(out), talk = live.on;
      if (!mic) throw new Error("Its microphone end isn't listed. In Windows Settings → System → Sound → All sound devices, allow CABLE Output, then try again.");
      set("muted", talk ? "Talk now…" : "Testing…");
      stream = await navigator.mediaDevices.getUserMedia({ audio: { deviceId: { exact: mic.deviceId }, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
      c = new AudioContext();
      const an = c.createAnalyser(); an.fftSize = 2048; c.createMediaStreamSource(stream).connect(an);
      if (!talk) {
        play = new AudioContext(); await play.setSinkId(out.deviceId);
        const o = play.createOscillator(), g = play.createGain(); g.gain.value = 0.2; o.frequency.value = 660; o.connect(g); g.connect(play.destination); o.start();
      }
      const b = new Float32Array(an.fftSize);
      let hits = 0;
      for (const end = performance.now() + (talk ? 6000 : 2500); performance.now() < end && hits < 5;) {
        await new Promise((r) => setTimeout(r, 60));
        an.getFloatTimeDomainData(b);
        let e = 0; for (const v of b) e += v * v;
        if (Math.sqrt(e / b.length) > (talk ? 0.008 : 0.02)) hits++;
      }
      if (hits >= 5) set("sfx-ok", talk ? "✅ Your voice is coming out of the fake mic." : "✅ It works. Now go live and pick it in your app.");
      else set("sfx-warn", talk ? "⚠ Nothing came out. Are you muted? Does the bar in step 1 move when you talk?" : "⚠ No sound came through. Restart the PC if you just installed VB-CABLE, and check that CABLE Output isn't muted in Windows sound settings.");
    } catch (e) { set("sfx-warn", "⚠ " + (e.message || e)); }
    finally {
      live.testing = false;
      try { stream && stream.getTracks().forEach((t) => t.stop()); } catch {}
      try { c && c.close(); } catch {}
      try { play && play.close(); } catch {}
      const b2 = el && $("#sfxCableTest", el); if (b2) b2.disabled = false;
    }
  }
  // Effects for the live voice, right in the live panel (they set the live deck's effect).
  const LIVE_PRESETS = ["robot", "demon", "monster", "orc", "goblin", "giant", "chipmunk", "alien", "ghost", "cyborg", "walkie", "radio", "phone", "megaphone", "cave", "retro"];
  function liveFxHTML() {
    const d = st.decks[live.deck], none = !fxActive(d.fx) && d.emotion === "neutral" && Math.abs(d.age || 0) < 0.02;
    return `<div class="sfx-livefx">
      <div class="small ${none && live.mode === "fx" ? "sfx-warn" : "muted"}" style="margin-bottom:6px">${none
        ? live.mode !== "fx" ? "Add an effect on top, if you like:" : `⚠ Voice ${"AB"[live.deck]} has no effect, so you sound just like you. Pick one:`
        : `Live effect: <b>${esc(fxLabel(d) || "custom")}</b> on Voice ${"AB"[live.deck]}. ${SOLO ? "Fine-tune it in Mynah's Sound board." : "Change it here, or with the Effects sliders (the panel on the right)."}`}</div>
      <div class="chips">${LIVE_PRESETS.map((k) => `<button class="chip ${d.preset === k ? "on" : ""}" data-livefx="${k}">${esc(PRESETS[k][0])}</button>`).join("")}<button class="chip" data-livefx="none">None</button></div>
      <label class="small muted">Use the effect from <select id="sfxLiveDeck"><option value="0">Voice A</option><option value="1">Voice B</option></select></label>
    </div>`;
  }
  function accentHTML() {
    const wl = live.winList || [], my = mynahVoices(), a = live.accent;
    const byCul = {};
    for (const v of wl) (byCul[v.culture] = byCul[v.culture] || []).push(v);
    const order = Object.keys(byCul).sort((x, y) => (x === "en-IN" ? -1 : y === "en-IN" ? 1 : x.localeCompare(y)));
    const opts = order.map((cu) => `<optgroup label="${esc(ACCENTS[cu] || cu)}">${byCul[cu].map((v) => `<option value="win:${esc(v.name)}">${esc(v.name.replace(/^Microsoft\s+/, "").replace(/\s+Desktop$/, ""))} (${esc(v.gender.toLowerCase())})</option>`).join("")}</optgroup>`).join("") +
      (my.length ? `<optgroup label="Your voices (Mynah): clone an accent you like">${my.map((n) => `<option value="mynah:${esc(n)}">🐦 ${esc(n)}</option>`).join("")}</optgroup>` : "");
    const noIndian = live.winList && !byCul["en-IN"];
    return `<div class="sfx-accent">
      <div class="row wrap" style="gap:8px 12px;align-items:center">
        <select id="sfxAccVoice" aria-label="Voice to re-speak you in" style="max-width:300px"><option value="">${live.winList ? "Pick a voice…" : "Loading voices…"}</option>${opts}</select>
        <label class="row small" style="gap:6px"><input type="checkbox" id="sfxAccFx" ${a.fx ? "checked" : ""}> with the deck's effect</label>
      </div>
      <div class="row" style="gap:6px;margin-top:6px"><input id="sfxAccText" placeholder="Or type something to say into the mic in that voice…" style="flex:1"><button class="btn sm" id="sfxAccSay">▶ Say</button></div>
      <div class="small sfx-acclog" id="sfxAccLog">${live.log.map((l) => `<div>${l}</div>`).join("")}</div>
      <div class="small faint">What you say is written down and spoken again by the other voice, about 1–2 seconds behind. It's slower and loses your own delivery, but it's the way to change your accent, or to type instead of talk. ${noIndian ? `No Indian English voice here yet: add one in <b>Windows Settings → Time & language → Speech → Add voices → English (India)</b> (Heera, Ravi), then restart this app. ` : ""}Or clone someone with the accent you want in Mynah.</div>
    </div>`;
  }
  function drawLive() {
    const box = el && $("#sfxLive", el);
    if (!box) return;
    box.outerHTML = liveHTML();
    wireLive(); if (SOLO) wireHot();
  }
  function wireLive() {
    if (!el || !$("#sfxLive", el)) return;
    const on = (id, ev, fn) => { const x = $("#" + id, el); if (x) x["on" + ev] = fn; return x; };
    const pick = (id, val, fn) => { const x = on(id, "change", (e) => { fn(e.target.value); keepLive(); live.test = ""; liveRefresh(); drawLive(); }); if (x) x.value = val; };
    $("#sfxLiveDeck", el).value = String(live.deck);
    pick("sfxLiveIn", live.inId, (v) => (live.inId = v));
    pick("sfxLivePhones", live.monId, (v) => (live.monId = v));
    pick("sfxLiveCable", live.cableId, (v) => (live.cableId = v));
    wireQs();
    const fb = $("#sfxAiFallback", el);
    if (fb) {
      fb.value = live.ai.fallback;
      fb.onchange = () => {   // applies at once, no restart
        live.ai.fallback = fb.value; keepLive();
        const run = live.aiRun, conv = live.conv;
        if (conv && run && (run.failed || !run.ready)) conv.port.postMessage({ pass: fb.value !== "silent" });   // only if it isn't converting now
      };
    }
    // While live, picking another voice switches to it (no restart); otherwise it's just remembered.
    const sel = $("#sfxAiVoice", el);
    if (sel) { sel.value = live.ai.voice; sel.onchange = () => { const v = sel.value; if (!v) return; if (live.on && aiOn() && live.aiRun && live.aiRun.session) qsSwitch(v); else { live.ai.voice = v; keepLive(); drawLive(); } }; }
    pick("sfxAiQ", live.ai.quality, (v) => { if (AI_PRESET[v]) Object.assign(live.ai, AI_PRESET[v], { quality: v }); });
    wireTune();
    el.querySelectorAll("[data-livemode]").forEach((b) => (b.onclick = () => { live.mode = b.dataset.livemode; live.aiSay = null; keepLive(); drawLive(); liveRefresh(); }));
    // Switching who hears it stops first, so a try-out never ends up in a call by accident.
    el.querySelectorAll("[data-livedest]").forEach((b) => (b.onclick = () => { if (b.dataset.livedest === live.dest) return; if (live.on) { liveStop(); toast("Stopped. Press 🎙 Go live when you're ready"); } live.dest = b.dataset.livedest; live.test = ""; keepLive(); drawLive(); }));
    on("sfxSamples", "click", async (e) => {
      e.target.disabled = true;
      try {
        const r = await fetch("/api/samples", { method: "POST", body: "{}" }), j = await r.json();
        if (!r.ok) throw new Error(j.error || "Couldn't add the sample voices");
        if (!live.ai.voice && j.added.length) { live.ai.voice = j.added[0]; keepLive(); }
        await refreshStatus(); draw(); toast(`Added ${j.added.length} sample voices`);
      } catch (err) { toast(err.message, true); e.target.disabled = false; }
    });
    on("sfxUpdCheck", "click", () => updCheck(true));
    on("sfxUpdGo", "click", updGo);
    on("sfxUpdNotes", "click", updNotes);
    on("sfxAuto1", "change", (e) => { live.auto = e.target.checked; keepLive(); });
    on("sfxHotMore", "toggle", (e) => (live.hotOpen = e.target.open));
    on("sfxAiInstall", "click", async () => { try { await aiPost("install", {}); toast("The installer opened in its own window. When it says Done, come back here"); } catch (e) { toast(e.message, true); } });
    on("sfxCableAgain", "click", async () => { await listDevices(true); drawLive(); if (!cable()) toast("Still no fake mic. Did you restart the PC after installing?", true); });
    on("sfxCableTest", "click", testCable);
    on("sfxOpenGv", "click", () => act("open-url", { url: "https://voice.google.com/" }));
    on("sfxGv", "toggle", (e) => (live.gvOpen = e.target.open));
    const more = $("#sfxHold", el).closest("details"); more.ontoggle = () => (live.moreOpen = more.open);
    $("#sfxLiveGo", el).onclick = () => (live.on ? liveStop() : liveStart());
    $("#sfxLiveDeck", el).onchange = (e) => { live.deck = +e.target.value; liveRefresh(); drawLive(); };
    on("sfxLiveMon", "change", (e) => { live.monitor = e.target.checked; keepLive(); liveRefresh(); drawLive(); });
    $("#sfxLiveRec", el).onclick = liveRecord;
    $("#sfxLiveHear", el).onclick = liveHear;
    el.querySelectorAll("[data-livefx]").forEach((b) => (b.onclick = () => {
      const keep = st.cur; st.cur = live.deck; setPreset(b.dataset.livefx); st.cur = keep; save(); draw();
      if (live.on) toast(`Live: ${PRESETS[b.dataset.livefx][0]}. Press 🎧 Hear what they hear to check it`);
    }));
    if (!live.winList) loadWinList().then(() => drawLive());
    const av = $("#sfxAccVoice", el);
    if (av) {
      av.value = live.accent.voice; if (av.value !== live.accent.voice && live.winList) { live.accent.voice = ""; av.value = ""; }
      av.onchange = (e) => { live.accent.voice = e.target.value; keepLive(); };
      $("#sfxAccFx", el).onchange = (e) => { live.accent.fx = e.target.checked; keepLive(); };
      const say = () => { const t = $("#sfxAccText", el).value.trim(); if (!t) return; if (!live.accent.voice) return toast("Pick a voice first", true); $("#sfxAccText", el).value = ""; respeak(t); };
      $("#sfxAccSay", el).onclick = say; $("#sfxAccText", el).onkeydown = (e) => { if (e.key === "Enter") say(); };
    }
    $("#sfxHold", el).onclick = holdToggle;
    $("#sfxMute", el).onclick = muteToggle;
    const hp = $("#sfxHoldPick", el); hp.value = live.holdClip; if (hp.value !== live.holdClip) { live.holdClip = ""; hp.value = ""; }
    hp.onchange = (e) => {
      if (e.target.value === "__add") { e.target.value = live.holdClip; $("#sfxHoldIn", el).click(); return; }
      live.holdClip = e.target.value; st.holdClip = live.holdClip; save();
      if (live.hold && live.on) { holdStop(); holdPlay(); }
    };
    $("#sfxHoldIn", el).onchange = async (e) => {
      const file = e.target.files[0]; if (!file) return;
      try {
        const c = await addClip(file.name.replace(/\.[^.]+$/, ""), await decodeMono(await file.arrayBuffer()));
        live.holdClip = c.id; st.holdClip = c.id; save();
        if (live.hold && live.on) { holdStop(); holdPlay(); }
        drawLive();
      } catch { toast("Couldn't read that as music", true); }
    };
    $("#sfxHoldVol", el).oninput = (e) => { live.holdVol = +e.target.value; e.target.nextElementSibling.textContent = pc(live.holdVol); if (live.holdSrc && live.ctx) live.holdSrc.g.gain.setTargetAtTime(live.holdVol, live.ctx.currentTime, 0.05); };
    $("#sfxLivePads", el).onchange = (e) => { live.sendPads = e.target.checked; st.liveSendPads = live.sendPads; save(); };
    const g = $("#sfxGetCable", el); if (g) g.onclick = () => act("open-url", { url: "https://vb-audio.com/Cable/" });
  }

  // Character editor: the effect list.
  function fxOptions(cur) {
    const c = parseFx(cur), name = c ? c.preset || "custom" : "";
    let html = `<option value="">No effect</option>` + Object.entries(PRESETS).filter(([k]) => k !== "none").map(([k, p]) => `<option value="${esc(JSON.stringify({ ...fixFx(p[2]), preset: k }))}">${esc(p[1] + ": " + p[0])}</option>`).join("");
    html += Object.entries(custom).map(([n, f]) => `<option value="${esc(JSON.stringify({ ...fixFx(f), preset: n }))}">★ ${esc(n)}</option>`).join("");
    if (c && !PRESETS[name] && !custom[name]) html += `<option value="${esc(JSON.stringify(c))}">${esc(name === "custom" ? "Custom (from the Sound board)" : name)}</option>`;
    return html;
  }
  function fxSelectValue(sel, cur) {
    const c = parseFx(cur);
    if (!c) { sel.value = ""; return; }
    const name = c.preset || "custom";
    for (const o of sel.options) { const p = parseFx(o.value); if (p && (p.preset || "custom") === name) { sel.value = o.value; return; } }
  }
  async function preview(fxStr, sel) {
    const d = await makeTake("laugh", { deck: DECK0(), src: "synth", synth: synthFor(sel), fx: parseFx(fxStr) || {}, variation: 0.2, intensity: 0.6, length: 1, revoice: "" });
    playData(d);
  }

  // The Mynah Live app: go live by itself, if everything it needs is there.
  async function autoLive() {
    if (!live.auto || live.on) return;
    if (aiOn() && !(voice.status && voice.status.liveInstalled)) return;   // the panel shows the install button
    if (aiOn() && !mynahVoices().includes(live.ai.voice)) { toast("Pick a voice in step 2, then press 🎙 Go live. Next time it starts by itself"); return; }
    if (live.mode === "fx" && !fxActive(st.decks[live.deck].fx)) { toast("No voice or effect is picked, so it didn't go live by itself"); return; }
    if (accentOn() && !live.accent.voice) return;
    await liveStart();
    const c = live.ctx;
    setTimeout(() => {
      if (!c || live.ctx !== c || c.state !== "suspended") return;   // a normal browser tab wants a click before it plays sound
      toast("Click anywhere to start the sound");
      document.addEventListener("pointerdown", () => c.resume().catch(() => {}), { once: true });
    }, 800);
  }
  if (SOLO) window.addEventListener("pagehide", () => live.on && liveStop());
  async function openLive() { live.open = true; if (!live.devices.ins.length) await listDevices(true); draw(); }
  return { liveCapture, openLive, autoLive, updCheck, HOST, denoise, gate, deess, loudness, layerTake, toggle, isOpen, draw, fxForItem, renderVoice, chatClip, playData, TAGS, TURBO, gameSoundsOn, parseFx, fxOptions, fxSelectValue, preview, makeTake,
    synth, RECIPES, VOICES, applyFx, voiceChange, wav, randomFx, PRESETS, jamStart, jamStop, jams, st };
})();
