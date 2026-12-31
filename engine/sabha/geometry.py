"""Framing maths shared by the renderer and the text placement guard, so both see the same crop."""
import numpy as np

W, H = 1080, 1920
# Where Instagram draws nothing over the reel. Sources: app/shared/playbook.ts
SAFE = {"top": 270, "bottom": 1920 - 672, "side": 65, "rail_x": 1080 - 227, "rail_y": 1152}


def focus_path(shot, t_in, dur):
    """Smooth centre of interest over a segment, as a function of seconds from its start."""
    tr = np.array([p for p in shot.get("track", []) if t_in - 0.3 <= p[0] <= t_in + dur + 0.3] or shot.get("track") or [[0, 0.5, 0.5]], float)
    if len(tr) < 3:
        x, y = tr[:, 1].mean(), tr[:, 2].mean()
        return lambda t: (x, y)
    ts, xs, ys = tr[:, 0] - t_in, tr[:, 1], tr[:, 2]
    med = lambda a: np.array([np.median(a[max(0, i - 2) : i + 3]) for i in range(len(a))])
    xs, ys = med(xs), med(ys)
    # Small wobbles would make the frame swim, so hold still unless the subject really travels.
    if np.ptp(xs) < 0.12 and np.ptp(ys) < 0.12:
        x, y = float(np.median(xs)), float(np.median(ys))
        return lambda t: (x, y)
    px, py = np.polyfit(ts, xs, 1 if len(ts) < 6 else 2), np.polyfit(ts, ys, 1 if len(ts) < 6 else 2)
    lo, hi = ts.min(), ts.max()
    return lambda t: (float(np.polyval(px, np.clip(t, lo, hi))), float(np.polyval(py, np.clip(t, lo, hi))))


def crop(shot_w, shot_h, cx, cy, zoom=1.0, target=W / H):
    """A window of the wanted shape (9:16 unless told otherwise) in source fractions: x, y, w, h."""
    a = shot_w / shot_h
    w, h = (target / a, 1.0) if a > target else (1.0, a / target)
    w, h = w / zoom, h / zoom
    return float(np.clip(cx - w / 2, 0, 1 - w)), float(np.clip(cy - h / 2, 0, 1 - h)), w, h


def to_frame(box, c):
    """A box in source fractions to output pixels."""
    x, y, w, h = box
    return (x - c[0]) / c[2] * W, (y - c[1]) / c[3] * H, w / c[2] * W, h / c[3] * H


def blocked(shot, t_in, dur, zoom=1.05):
    """Rectangles text should avoid during a segment: faces count most, then the subject."""
    f = focus_path(shot, t_in, dur)
    out = []
    faces = [p for p in shot.get("faces", []) if t_in - 0.2 <= p[0] <= t_in + dur + 0.2]
    for t, x, y, w, h in faces:
        c = crop(shot["w"], shot["h"], *f(t - t_in), zoom)
        out.append((*to_frame((x - w * 0.1, y - h * 0.25, w * 1.2, h * 1.4), c), 3.0 / max(1, len(faces))))
    s = shot.get("subject")
    if s and s[2] * s[3] < 0.55:
        out.append((*to_frame(s, crop(shot["w"], shot["h"], *f(dur / 2), zoom)), 0.8))
    return out


def overlap(rect, blocks):
    x, y, w, h = rect
    tot = 0.0
    for bx, by, bw, bh, k in blocks:
        ix, iy = min(x + w, bx + bw) - max(x, bx), min(y + h, by + bh) - max(y, by)
        if ix > 0 and iy > 0:
            tot += k * ix * iy / min(w * h, max(1.0, bw * bh))
    return tot


def place(height, wants, blocks, width=W - 2 * SAFE["side"]):
    """First wanted centre-height whose text box is clear; otherwise the clearest one in the safe area."""
    lo, hi = SAFE["top"] + height / 2, SAFE["bottom"] - height / 2
    x = (W - width) / 2
    best = None
    for n, c in enumerate([*wants, *np.linspace(lo, hi, 8)]):
        c = float(np.clip(c, lo, hi))
        o = overlap((x, c - height / 2, width, height), blocks) + n * 0.01
        if best is None or o < best[0]:
            best = (o, c)
        if o - n * 0.01 < 0.04:
            break
    return round(best[1]), round(best[0], 2)
