"""Shared audio maths: loading, loudness, gain curves, and the built-in sounds."""
import re

import numpy as np
import soundfile as sf

from .media import SR, ff_text


def load(path, mono=True) -> np.ndarray:
    """Any audio or video file as float32 at 48 kHz. Shape (n,) or (n, 2)."""
    import subprocess
    ch = 1 if mono else 2
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-nostdin", "-i", str(path), "-vn", "-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    a = np.frombuffer(p.stdout, np.float32).copy()
    if not len(a):
        raise ValueError("no sound in this file")
    return a if mono else a.reshape(-1, 2)


def save(path, a):
    sf.write(str(path), np.clip(a, -1, 1), SR, subtype="PCM_16")
    return path


def lufs(path) -> tuple[float, float]:
    """Integrated loudness and true peak."""
    t = ff_text("-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-")
    i = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", t)
    p = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", t)
    f = lambda x: -70.0 if not x or "inf" in x[-1] else float(x[-1])
    return f(i), f(p)


def db(x):
    return 10 ** (x / 20)


def stereo(a):
    return a if a.ndim == 2 else np.stack([a, a], 1)


def level(a, target, tmp, peak=-1.5):
    """Bring audio to a loudness target, then hold peaks under a ceiling."""
    save(tmp, a * 0.5)
    now, _ = lufs(tmp)
    if now <= -69:
        return a
    return limit(a * db(target - (now + 6.02)), peak)


def limit(a, peak=-1.5):
    """Look-ahead peak limiter: turns loud moments down smoothly instead of clipping them."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    c = db(peak)
    m = np.abs(a).max(1) if a.ndim == 2 else np.abs(a)
    if m.max() <= c:
        return a
    g = np.minimum(1.0, c / np.maximum(m, 1e-9))
    n = int(SR * 0.006) | 1
    g = uniform_filter1d(minimum_filter1d(g, n), n).astype(np.float32)
    return a * (g[:, None] if a.ndim == 2 else g)


def curve(n, points, attack=0.10, release=0.28):
    """Gain curve from [(start, end, gain_db)] over a base of the first point's rules, with soft edges."""
    from scipy.signal import lfilter
    step = 480  # 10 ms
    k = n // step + 2
    g = np.full(k, points[0][2], np.float64)
    for s, e, v in points[1:]:
        g[max(0, int(s * 100)) : max(0, int(e * 100))] = v
    out, y = np.empty(k), g[0]
    a, r = 1 - np.exp(-1 / (attack * 100)), 1 - np.exp(-1 / (release * 100))
    for i in range(k):
        y += (g[i] - y) * (a if g[i] < y else r)  # duck fast, swell slowly
        out[i] = y
    return db(np.interp(np.arange(n) / step, np.arange(k), out)).astype(np.float32)


# ---------- Built-in sounds: made here, so there is nothing to license ----------
_rng = np.random.default_rng(7)
_made = {}


def _t(d):
    return np.arange(int(d * SR)) / SR


def _band(x, lo, hi):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, [lo, min(hi, SR / 2 - 100)], "band", fs=SR, output="sos"), x)


def _sweep(x, f0, f1, width=0.9):
    """Noise through a band that moves, the way air sounds when something passes. f0 to f1 may be an array of Hz."""
    n, hop = 1024, 256
    win = np.hanning(n)
    x = np.pad(x, (n, n))
    out = np.zeros(len(x))
    fr = np.fft.rfftfreq(n, 1 / SR) + 1
    path = f0 if np.ndim(f0) else np.geomspace(f0, f1, len(x))
    for i in range(0, len(x) - n, hop):
        c = path[min(len(path) - 1, max(0, i - n // 2))]
        out[i : i + n] += np.fft.irfft(np.fft.rfft(x[i : i + n] * win) * np.exp(-((np.log2(fr / c) / width) ** 2))) * win
    return out[n:-n]


def _tone(f, t):
    return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(f, t.shape)) / SR)


def _room(a, size=0.35, wet=0.22, r=None):
    """A short natural room around a dry sound, different on each side. Mono in, stereo out."""
    from scipy.signal import fftconvolve
    r = r or np.random.default_rng(11)
    t = _t(size)
    ir = r.standard_normal((len(t), 2)) * np.exp(-t * 6.9 / size)[:, None]
    ir = np.stack([_band(ir[:, i], 250, 7500) for i in (0, 1)], 1)
    ir /= np.sqrt((ir**2).sum(0))
    b = np.concatenate([a, np.zeros(len(t))])
    echo = np.stack([fftconvolve(b, ir[:, i])[: len(b)] for i in (0, 1)], 1)
    return b[:, None] * (1 - wet * 0.4) + echo * wet


def _raw(kind, r):
    """One take of a sound; `r` makes each take a little different. Mono, not yet levelled."""
    v = r.uniform(0.92, 1.09)
    N = lambda t: r.standard_normal(len(t))
    if kind == "whoosh":  # air rising then falling, with a low body as it passes
        t = _t(0.62)
        x = t / 0.62
        env = np.exp(-(((x - 0.52) / 0.19) ** 2))
        path = 420 * v * 2 ** (3.3 * np.exp(-(((x - 0.54) / 0.24) ** 2)))
        a = _sweep(N(t), path, None, 0.75) * env + 0.5 * _band(N(t), 70, 260) * env**1.6
    elif kind == "riser":
        t = _t(1.4)
        x = t / 1.4
        a = _sweep(N(t), 500, 7500 * v, 0.8) * 0.8 * x**2.2
        for k in (1, 1.5, 2.01):
            a += 0.10 * _tone(140 * v * k * 2 ** (2.2 * x), t) * x**2 * (0.6 + 0.4 * np.sin(2 * np.pi * (4 + 14 * x) * t))
        a[-720:] *= np.linspace(1, 0, 720)
    elif kind == "reverse":  # a cymbal played backwards, pulls the ear into a cut
        t = _t(0.62)
        x = t / 0.62
        a = (_band(N(t), 2500, 12000) + 0.5 * _band(N(t), 400, 2500)) * x**3.4 + 0.25 * _tone(180 * v * 2**x, t) * x**4
        a[-300:] *= np.linspace(1, 0, 300)
    elif kind == "pop":
        t = _t(0.16)
        a = _tone(430 * v + 900 * np.exp(-t * 75), t) * np.exp(-t * 34) + 0.35 * _tone(210 * v, t) * np.exp(-t * 45) + 0.25 * _band(N(t), 2000, 8000) * np.exp(-t * 320)
    elif kind == "click":
        t = _t(0.09)
        a = _band(N(t), 1800, 9000) * np.exp(-t * 260) + 0.5 * _tone(1900 * v, t) * np.exp(-t * 170)
        k = int(0.032 * SR)
        a[k:] += 0.45 * a[:-k]
    elif kind == "hit":  # punch, body and a little dirt
        t = _t(1.0)
        a = np.tanh(2.2 * _tone(44 * v + 120 * np.exp(-t * 32), t) * np.exp(-t * 5)) + 0.5 * _band(N(t), 150, 2600) * np.exp(-t * 26) + 0.35 * _band(N(t), 2500, 9000) * np.exp(-t * 110)
    elif kind == "bass":  # long drop, felt more than heard; the upper part survives phone speakers
        t = _t(1.3)
        f = 38 * v + 62 * np.exp(-t * 4.5)
        a = np.tanh(3.0 * _tone(f, t)) * np.exp(-t * 2.9) + 0.3 * _tone(f * 3, t) * np.exp(-t * 5) + 0.3 * _band(N(t), 200, 3000) * np.exp(-t * 60)
    elif kind == "sparkle":
        t = _t(1.1)
        a = np.zeros(len(t))
        for i, f in enumerate((1568, 1976, 2349, 3136, 3951)):
            d = i * 0.052
            on = np.maximum(t - d, 0)
            a += (t >= d) * np.exp(-on * 7) * (np.sin(2 * np.pi * f * v * on) + 0.3 * np.sin(2 * np.pi * f * v * 2.76 * on) * np.exp(-on * 18)) * 0.25
    elif kind == "glitch":
        t = _t(0.32)
        a, i = np.zeros(len(t)), 0
        while i < len(t):
            n = int(r.uniform(0.006, 0.034) * SR)
            s = t[i : i + n]
            a[i : i + n] = r.choice([0, 1, 1]) * np.sign(np.sin(2 * np.pi * r.choice([90, 220, 740, 1700, 3100]) * s)) * 0.45 + (r.random() < 0.4) * r.standard_normal(len(s)) * 0.5
            i += n
        a = np.repeat(a[::6], 6)[: len(t)] * np.linspace(1, 0.4, len(t))
        a = _band(a, 120, 9000)
    elif kind == "shutter":  # mirror up, curtain, mirror down
        t = _t(0.22)
        a = np.zeros(len(t))
        for d, g, lo, hi in ((0, 1, 900, 7000), (0.018, 0.5, 2500, 11000), (0.085, 0.85, 700, 6000), (0.1, 0.4, 2000, 9000)):
            on = np.maximum(t - d, 0)
            a += (t >= d) * _band(N(t), lo, hi) * np.exp(-on * 190) * g
        a += 0.4 * _tone(150 * v, t) * np.exp(-t * 60)
    elif kind == "paper":  # many tiny fibre snaps on a hiss
        t = _t(0.5)
        x = t / 0.5
        snaps = (r.random(len(t)) < 0.012 + 0.02 * x) * r.standard_normal(len(t)) * 5
        a = (_band(snaps, 1200, 9500) + 0.5 * _band(N(t), 900, 6500)) * np.interp(x, [0, 0.06, 0.7, 1], [0, 1, 0.8, 0])
        a *= 0.65 + 0.35 * np.sin(2 * np.pi * 23 * t + 3 * x)
    elif kind == "cash":  # bell and coins
        t = _t(1.0)
        a = _band(N(t), 1500, 8000) * np.exp(-t * 160) * 0.8
        for d, f in ((0.03, 2093), (0.03, 5274), (0.10, 2637), (0.10, 6645)):
            on = np.maximum(t - d, 0)
            a += (t >= d) * np.sin(2 * np.pi * f * v * on) * np.exp(-on * 6.5) * (0.34 if f < 4000 else 0.14)
    elif kind == "tick":  # a counter running, slowing at the end
        t = _t(0.95)
        a, d = np.zeros(len(t)), 0.0
        while d < 0.8:
            on = np.maximum(t - d, 0)
            a += (t >= d) * (np.sin(2 * np.pi * (2400 + 900 * d) * on) * 0.5 + _band(N(t), 3000, 10000) * 0.5) * np.exp(-on * 420)
            d += 0.034 + 0.075 * d**2.2
    elif kind == "type":
        t = _t(0.95)
        a, d = np.zeros(len(t)), 0.0
        while d < 0.85:
            on = np.maximum(t - d, 0)
            a += (t >= d) * _band(N(t), r.uniform(700, 1500), 7000) * np.exp(-on * 230) * r.uniform(0.5, 1)
            d += r.uniform(0.055, 0.1)
    else:
        raise KeyError(kind)
    a = np.asarray(a, np.float64)
    a[:48] *= np.linspace(0, 1, 48)
    a[-240:] *= np.linspace(1, 0, 240)
    return a / (np.abs(a).max() + 1e-9)


def sfx(kind) -> np.ndarray:
    """Dry, mono, for the drum kit."""
    return _raw(kind, np.random.default_rng(7)).astype(np.float32)


WET = {"whoosh": 0.14, "riser": 0.16, "reverse": 0.12, "hit": 0.16, "bass": 0.08, "sparkle": 0.3, "cash": 0.22, "pop": 0.12, "paper": 0.08}


def sfx_stereo(kind, take=0) -> np.ndarray:
    """Four takes of every sound, in stereo; whooshes fly across from one side to the other."""
    take %= 4
    if (kind, take) not in _made:
        a = _room(_raw(kind, np.random.default_rng(100 + take)), 0.5 if kind in ("sparkle", "hit", "cash") else 0.28, WET.get(kind, 0.1))
        if kind in ("whoosh", "paper", "reverse"):
            pan = np.clip(np.linspace(-1, 1, len(a)) * 1.5, -1, 1) * (0.7 if take % 2 else -0.7)
            a = a * np.stack([np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)], 1) * 1.41
        _made[kind, take] = (a / (np.abs(a).max() + 1e-9)).astype(np.float32)
    return _made[kind, take]


def drum_loop(total, beats) -> np.ndarray:
    """A royalty-free track that follows the song's beats, for the copyright-safe version: drums with swing and
    fills, a bass line, warm chords that breathe with the kick, and lighter bars so it does not tire the ear."""
    out = np.zeros((int(total * SR) + 2 * SR, 2), np.float32)
    r = np.random.default_rng(5)
    t = _t(0.34)
    kick = np.tanh(2.4 * _tone(47 + 125 * np.exp(-t * 34), t) * np.exp(-t * 9.5)) + 0.25 * _band(r.standard_normal(len(t)), 2000, 7000) * np.exp(-t * 280)
    t = _t(0.26)
    clap = sum((t >= d) * _band(r.standard_normal(len(t)), 900, 6500) * np.exp(-np.maximum(t - d, 0) * k) for d, k in ((0, 220), (0.011, 220), (0.023, 26)))
    t = _t(0.05)
    hat = _band(r.standard_normal(len(t)), 7000, 15000) * np.exp(-t * 95)
    t = _t(0.22)
    open_hat = _band(r.standard_normal(len(t)), 6000, 14000) * np.exp(-t * 17)
    kick, clap, hat, open_hat = (x / np.abs(x).max() for x in (kick, clap, hat, open_hat))
    clap2 = _room(clap, 0.3, 0.25)

    def put(x, s, g, pan=0.0):
        i = int(s * SR)
        if 0 <= i < len(out) - len(x):
            x = x if x.ndim == 2 else np.stack([x * min(1, 1 - pan), x * min(1, 1 + pan)], 1)
            out[i : i + len(x)] += (x * g).astype(np.float32)
    chords = ((57, 60, 64, 67), (53, 57, 60, 64), (48, 55, 60, 64), (55, 59, 62, 67))  # Am7, Fmaj7, C, G
    hz = lambda n: 440 * 2 ** ((n - 69) / 12)
    duck = np.ones(len(out), np.float32)
    pads = np.zeros_like(out)
    for i, b in enumerate(beats):
        gap = (beats[i + 1] if i + 1 < len(beats) else b + 0.5) - b
        bar, q = i // 4, i % 4
        light = bar % 8 == 7
        if q in (0, 2) and not (light and q == 2):
            put(kick, b, 0.95)
            k = int(b * SR)
            n = min(int(0.24 * SR), len(duck) - k)
            if n > 0:
                duck[k : k + n] = np.minimum(duck[k : k + n], np.linspace(0.25, 1, n))
        if q == 2 and bar % 2 and not light:
            put(kick, b + gap * 0.75, 0.6)
        if q in (1, 3):
            put(clap2, b, 0.42)
        for k in range(4):
            at = b + gap * (k / 4 + (0.035 if k % 2 else 0))
            put(hat, at, (0.20, 0.07, 0.15, 0.08)[k] * r.uniform(0.8, 1.1), 0.25 * (-1) ** k)
        if q == 3 and bar % 2:
            put(open_hat, b + gap / 2, 0.16)
        if light and q == 3:  # a short fill into the next part
            for k in range(1, 4):
                put(clap, b + gap * k / 4, 0.16 + 0.07 * k)
        c = chords[bar % 4]
        x = _t(gap * (0.95 if q % 2 else 0.6))
        f = hz(c[0] - 24 + (12 if q == 3 and bar % 2 else 0))
        put(np.tanh(1.8 * (_tone(f, x) + 0.35 * _tone(f * 2, x))) * np.minimum(1, x * 200) * np.exp(-x * 2.2) * np.minimum(1, (x[-1] - x) * 80), b, 0.34)
        if q == 0:
            L = (beats[i + 4] if i + 4 < len(beats) else b + gap * 4) - b
            x = _t(min(L, 6))
            env = np.minimum(1, x * 9) * np.minimum(1, (x[-1] - x) * 9 + 1e-3)
            k0 = int(b * SR)
            for side in (0, 1):
                s = sum(_tone(hz(m) * (1 + (0.0018 if side else -0.0018)), x) + 0.3 * _tone(hz(m) * 2.003, x) for m in c)
                n = min(len(s), len(pads) - k0)
                if n > 0:
                    pads[k0 : k0 + n, side] += (s * env * 0.045)[:n].astype(np.float32)
    return (out + pads * duck[:, None])[: int(total * SR)]
