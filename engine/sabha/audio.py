"""Shared audio maths: loading, loudness, gain curves, and the built-in sounds."""
import re

import numpy as np
import soundfile as sf

from .media import SR, ff, ff_text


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


def _t(d):
    return np.arange(int(d * SR)) / SR


def _band(x, lo, hi):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, [lo, min(hi, SR / 2 - 100)], "band", fs=SR, output="sos"), x)


def sfx(kind) -> np.ndarray:
    if kind == "whoosh":
        t = _t(0.55)
        n = _rng.standard_normal(len(t))
        env = np.sin(np.pi * np.clip(t / 0.55, 0, 1)) ** 2.2
        mix = np.linspace(0, 1, len(t))
        a = _band(n, 250, 1400) * (1 - mix) + _band(n, 900, 6500) * mix * 0.8
        a = a * env
    elif kind == "riser":
        t = _t(1.4)
        x = t / 1.4
        ph = 2 * np.pi * np.cumsum(180 + 900 * x**2) / SR
        a = (_band(_rng.standard_normal(len(t)), 700, 7000) * 0.7 + 0.18 * np.sin(ph)) * x**2.4
        a[-480:] *= np.linspace(1, 0, 480)
    elif kind == "pop":
        t = _t(0.12)
        a = np.sin(2 * np.pi * np.cumsum(520 + 700 * np.exp(-t * 60)) / SR) * np.exp(-t * 42)
    elif kind == "click":
        t = _t(0.05)
        a = _band(_rng.standard_normal(len(t)), 1800, 7000) * np.exp(-t * 150)
    elif kind == "hit":
        t = _t(0.9)
        a = np.sin(2 * np.pi * np.cumsum(46 + 95 * np.exp(-t * 26)) / SR) * np.exp(-t * 5.5) + 0.25 * _band(_rng.standard_normal(len(t)), 200, 3000) * np.exp(-t * 28)
    elif kind == "sparkle":
        t = _t(0.9)
        a = sum(np.sin(2 * np.pi * f * t) * np.exp(-np.maximum(t - d, 0) * 9) * (t >= d) for f, d in ((1760, 0), (2217, 0.06), (2637, 0.12), (3520, 0.18))) * 0.3
    else:
        raise KeyError(kind)
    a = np.asarray(a, np.float64)
    a[:48] *= np.linspace(0, 1, 48)
    return (a / (np.abs(a).max() + 1e-9)).astype(np.float32)


def drum_loop(total, beats) -> np.ndarray:
    """A plain royalty-free beat that follows the song's beats, for the copyright-safe version."""
    out = np.zeros(int(total * SR) + SR, np.float32)
    kick = sfx("hit")[: int(0.32 * SR)] * np.linspace(1, 0, int(0.32 * SR), dtype=np.float32)
    t = _t(0.16)
    clap = (_band(_rng.standard_normal(len(t)), 900, 5000) * np.exp(-t * 30)).astype(np.float32)
    clap /= np.abs(clap).max()
    hat = sfx("click")

    def put(x, s, g):
        i = int(s * SR)
        if 0 <= i < len(out) - len(x):
            out[i : i + len(x)] += x * g
    for i, b in enumerate(beats):
        nxt = beats[i + 1] if i + 1 < len(beats) else b + 0.5
        put(kick, b, 0.9 if i % 4 in (0, 2) else 0)
        put(clap, b, 0.5 if i % 4 in (1, 3) else 0)
        put(hat, b, 0.22)
        put(hat, (b + nxt) / 2, 0.16)
    return out[: int(total * SR)]
