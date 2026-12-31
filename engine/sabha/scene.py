"""Bhima and Nakula's camera desk: reads footage at any speed and draws each shot with its effect."""
import subprocess

import cv2
import numpy as np

from . import fx, geometry
from .catalog import EFFECTS
from .fx import clamp, ease, lerp, out_back, out_expo
from .media import FPS, probe

fr = lambda t: int(round(t * FPS))


def fix_key(g, k="in"):
    dur = (g["e"] - g["s"]) * g["speed"]
    return f"{g['shot']}@{g[k]:.2f}+{dur:.2f}"


def extras(g):
    """The other shots a segment plays with, in the same shape as the segment itself."""
    return [{**g, "effect": "none", "second": None, "more": None, **{k: x[k] for k in ("shot", "in", "speed")}} for x in ([g["second"]] if g.get("second") else []) + (g.get("more") or [])]


# ---------- Reading frames at any speed ----------
class Clip:
    """Frames of a file by source time, in order. Between two frames it draws the missing one from the movement,
    so slow motion stays smooth; when time runs fast it blends the frames that pass, like a real shutter."""
    def __init__(self, path, t0, height=None, gray=False):
        i = probe(path)
        w, h = i["w"], i["h"]
        if height and h > height:
            w, h = int(w * height / h), height
        self.w, self.h, self.gray = w // 2 * 2, h // 2 * 2, gray
        self.n = self.w * self.h * (1 if gray else 3)
        self.rate = 60 if i["fps"] > 45 and not gray else FPS
        self.t0 = max(0.0, t0)
        self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-nostdin", "-ss", f"{self.t0:.3f}", "-i", str(path), "-an", "-vf", f"fps={self.rate},scale={self.w}:{self.h}:flags=bicubic",
                                   "-f", "rawvideo", "-pix_fmt", "gray" if gray else "bgr24", "-"], stdout=subprocess.PIPE)
        self.buf, self.k, self.done = {}, -1, False
        self.pair = None

    def at(self, k):
        k = max(0, k)
        while self.k < k and not self.done:
            b = self.p.stdout.read(self.n)
            if len(b) < self.n:
                self.done = True
                break
            self.k += 1
            self.buf[self.k] = np.frombuffer(b, np.uint8).reshape((self.h, self.w) if self.gray else (self.h, self.w, 3))
            self.buf.pop(self.k - 12, None)
        if not self.buf:
            raise RuntimeError("a clip has no frames")
        return self.buf.get(min(k, self.k), self.buf[min(self.buf)])

    def get(self, t, step=1 / FPS):
        """The picture at source second t; `step` is how much source time one output frame covers."""
        x = max(0.0, (t - self.t0) * self.rate)
        i = int(np.floor(x + 1e-3))
        f = x - i
        span = step * self.rate
        if self.gray:
            return self.at(i if f < 0.5 else i + 1)
        if span > 1.6 * self.rate / FPS:  # fast: open the shutter over what passes by
            n = int(np.clip(round(span), 2, 7))
            s = np.zeros((self.h, self.w, 3), np.float32)
            for j in range(n):
                cv2.accumulate(self.at(i + j), s)
            return fx.u8(s / n + 0.5)
        if step < 0.93 / FPS and 0.06 < f < 0.94:
            return self.between(i, f)
        return self.at(i if f < 0.5 else i + 1)

    def between(self, i, f):
        a, b = self.at(i), self.at(i + 1)
        if a is b:
            return a
        if self.pair is None or self.pair[0] != i:
            k = max(1, round(self.h / 480))
            g = [fx.small(cv2.cvtColor(q, cv2.COLOR_BGR2GRAY), k) for q in (a, b)]
            if cv2.absdiff(*g).mean() > 34:  # a camera cut inside the shot
                self.pair = (i, None, None)
            else:
                d = _flow()
                up = lambda v: cv2.resize(v, (self.w, self.h)) * k
                self.pair = (i, up(d.calc(g[0], g[1], None)), up(d.calc(g[1], g[0], None)))
        _, ab, ba = self.pair
        if ab is None:
            return a if f < 0.5 else b
        yy, xx = fx.grid(self.h, self.w)
        A = cv2.remap(a, xx - ab[..., 0] * f, yy - ab[..., 1] * f, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        B = cv2.remap(b, xx - ba[..., 0] * (1 - f), yy - ba[..., 1] * (1 - f), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return cv2.addWeighted(A, 1 - f, B, f, 0)

    def close(self):
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


_dis = []


def _flow():
    if not _dis:
        _dis.append(cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST))
    return _dis[0]


# ---------- Speed ramp ----------
def _ramp():
    """Rush in, hold the moment in slow motion, rush out. Share of the source used by share of the time."""
    u = np.linspace(0, 1, 401)
    s = lambda a, b: ease(np.clip((u - a) / (b - a), 0, 1))
    v = 0.40 + 2.2 * (1 - s(0.16, 0.40)) + 1.9 * s(0.84, 1.0)
    c = np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2)])
    return u, c / c[-1], v / (c[-1] / 400)


RAMP = _ramp()


class Layer:
    """One shot placed on the timeline."""
    def __init__(self, r, g, start, ramp=False, freeze=None):
        self.r, self.g, self.ramp, self.freeze = r, g, ramp, freeze
        self.shot = r.shots[g["shot"]]
        self.d = g["e"] - g["s"]
        path, self.t_in = r.source(g)
        self.clip = Clip(path, self.source(start - g["s"])[0], r.src_h)
        self.focus = geometry.focus_path(self.shot, g["in"], self.d * g["speed"])
        self.fix = r.match(g["shot"])

    def source(self, t):
        """Second in the file, and the speed, at t seconds into the segment."""
        s = self.g["speed"]
        if self.freeze is not None:
            return self.t_in + min(t, self.freeze) * s, s if t < self.freeze else 1.0
        if self.ramp and 0 <= t <= self.d:
            u = t / self.d
            return self.t_in + s * self.d * float(np.interp(u, RAMP[0], RAMP[1])), s * float(np.interp(u, RAMP[0], RAMP[2]))
        return self.t_in + t * s, s

    def image(self, t):
        x, v = self.source(t)
        o = self.clip.get(x, v / FPS)
        o = cv2.LUT(o, self.fix) if self.fix is not None else o
        return fx.relight(o) if self.r.dim(self.g["shot"]) else o

    def matrix(self, w, h, t, z=1.0, dx=0.0, dy=0.0, rot=0.0, W=None, H=None):
        """From source pixels to a W x H picture that follows the subject."""
        W, H = W or self.r.w, H or self.r.h
        x, y, cw, _ = geometry.crop(w, h, *self.focus(max(0, t) * self.g["speed"]), 1.0, W / H)
        k = W / (cw * w)
        # Zoom about the subject, kept a little towards the middle so that it stays in frame.
        ax, ay = self.point(w, h, t, W, H)
        T = fx.turn((H, W), max(1.0, z), dx, dy, rot, (ax, ay))
        return T @ np.float64([[k, 0, -x * w * k], [0, k, -y * h * k], [0, 0, 1]])

    def point(self, w, h, t, W=None, H=None):
        W, H = W or self.r.w, H or self.r.h
        cx, cy = self.focus(max(0, t) * self.g["speed"])
        x, y, cw, ch = geometry.crop(w, h, cx, cy, 1.0, W / H)
        return lerp(0.5, clamp((cx - x) / cw), 0.7), lerp(0.5, clamp((cy - y) / ch), 0.7)

    def at(self, t):
        return self.point(self.clip.w, self.clip.h, t)

    def view(self, img, t, z=1.0, dx=0.0, dy=0.0, rot=0.0, W=None, H=None, border=cv2.BORDER_REFLECT_101):
        W, H = W or self.r.w, H or self.r.h
        M = self.matrix(img.shape[1], img.shape[0], t, z, dx, dy, rot, W, H)
        k = float(np.hypot(M[0, 0], M[1, 0]))
        if k < 0.6:  # shrink first, or fine detail would sparkle
            q = max(k, 0.05) * 1.15
            img = cv2.resize(img, None, fx=q, fy=q, interpolation=cv2.INTER_AREA)
            M = M @ np.diag([1 / q, 1 / q, 1])
        return cv2.warpAffine(img, M[:2], (W, H), flags=cv2.INTER_LINEAR if k < 1.02 else cv2.INTER_CUBIC, borderMode=border)

    def close(self):
        self.clip.close()


# ---------- One segment ----------
class Seg:
    def __init__(self, r, g, start, n=0):
        self.r, self.g, self.n = r, g, n
        self.d = g["e"] - g["s"]
        self.fx = g["effect"] if g["effect"] in EFFECTS else "none"
        self.hold = 0.36 * self.d if self.fx == "freeze" else None
        self.main = Layer(r, g, start, self.fx == "speed_ramp", self.hold)
        self.more = [Layer(r, {**x, "s": g["s"] + self.cue(i + 1)}, max(start, g["s"] + self.cue(i + 1)) if self.fx == "burst" else start) for i, x in enumerate(extras(g))]
        self.mask = None
        m = r.masks.get(fix_key(g))
        if m:
            path = r.job.fetch(m["file"])
            self.mask, self.mask_in = Clip(path, m["in"] + self.main.source(start - g["s"])[0] - self.main.t_in, None, True), m["in"]
        self.old = []
        self.seed = sum(map(ord, g["id"]))
        self.last = None
        ts = [b - g["s"] for b in r.beats if -0.03 <= b - g["s"] < self.d - 0.1]
        self.hits = [(t, 1.0 if any(abs(t + g["s"] - x) < 0.03 for x in r.downs) else 0.65) for t in ts] or [(0.0, 1.0), (self.d * 0.55, 0.7)]

    def close(self):
        for c in (self.main, *self.more, self.mask):
            if c:
                c.close()

    def cue(self, i):
        """When the i-th extra shot starts, for effects that show shots one after another."""
        n = 1 + len(extras(self.g))
        return self.d * i / n if self.fx == "burst" else 0.0

    def beat(self, t, decay=6.5):
        x = [(t - a, k) for a, k in self.hits if a <= t + 0.01]
        return x[-1][1] * float(np.exp(-x[-1][0] * decay)) if x else 0.0

    # ---- camera ----
    def camera(self, t):
        """Zoom, slide and lean of the main shot at t."""
        p, f = clamp(t / self.d), self.fx
        soft = 0.72 * p + 0.28 * ease(p)
        sway = (0.0035 * np.sin(t * 1.25 + self.seed), 0.0028 * np.sin(t * 0.9 + self.seed * 2), 0.16 * np.sin(t * 0.7 + self.seed))
        if f == "slow_zoom_in":
            return (1.02 * 1.13**soft, 0, 0, 0.0)
        if f == "slow_zoom_out":
            return (1.15 * 1.13**-soft, 0, 0, 0.0)
        if f == "punch_in":
            k = out_back(clamp(t / 0.2))
            q = np.exp(-max(0, t - 0.06) * 10) * (t > 0)
            return (1.02 + 0.2 * k + 0.05 * p, 0.011 * q * np.sin(t * 78), 0.008 * q * np.cos(t * 63), 0.7 * q * np.sin(t * 55))
        if f == "beat_pulse":
            return (1.035 + 0.075 * self.beat(t) + 0.03 * p, 0, 0, 0)
        if f in ("pan_left", "pan_right"):
            k = (ease(p) * 0.5 + p * 0.5 - 0.5) * (-1 if f == "pan_left" else 1)
            return (1.18, -k * 0.145, 0, k * 1.1)
        if f == "shake":
            k = self.beat(t, 7.5)
            return (1.05 + 0.07 * k, 0.03 * k * np.sin(t * 71), 0.022 * k * np.cos(t * 83), 1.6 * k * np.sin(t * 59))
        if f == "speed_ramp":
            v = float(np.interp(p, RAMP[0], RAMP[2]))
            return (1.03 + 0.09 * clamp(1.3 - v) + 0.02 * p, 0, 0, 0)
        if f == "film":
            j = int(t * 18)
            r = np.random.default_rng(self.seed + j)
            return (1.05, r.normal(0, 0.0011), r.normal(0, 0.0016), 0)
        if f in ("bw", "bw_to_colour", "glow", "echo", "focus", "splash", "neon", "glitch"):
            return (1.025 + 0.075 * soft, sway[0], sway[1], sway[2])
        if f in ("freeze", "text_behind", "cutout_pop", "poster", "loupe"):
            return (1.03 + 0.035 * soft, 0, 0, 0)
        if f in ("parallax", "dolly_zoom"):
            return (1.03, 0, 0, 0)
        return (1.035, *sway)

    def shot(self, t):
        """The main shot through the camera, with motion blur when the camera itself moves fast."""
        img = self.main.image(t)
        c = self.camera(t)
        o = self.main.view(img, t, *c)
        if self.fx in ("punch_in", "shake") and t > 0:
            b = self.camera(t - 0.6 / FPS)
            o = fx.smear(o, (b[0] / c[0], b[1] - c[1], b[2] - c[2], b[3] - c[3]), (1, 0, 0, 0), self.main.at(t), 5)
        return img, o

    def cut(self, img, o, t, c=None):
        """The subject's cut-out in the finished frame, or None."""
        if self.mask is None:
            return None
        s, v = self.main.source(t)
        m = self.mask.get(self.mask_in + s - self.main.t_in)
        m = self.main.view(m, t, *(c or self.camera(t)), border=cv2.BORDER_REPLICATE)
        return fx.matte(o, m)

    def subject(self, now):
        """For the shape transition: the cut-out as it looks right now."""
        return self.last

    # ---- drawing ----
    def frame(self, now, want_mask=False):
        t = now - self.g["s"]
        p = clamp(t / self.d)
        img, o = self.shot(t)
        m = self.cut(img, o, t) if self.mask is not None and (want_mask or EFFECTS[self.fx].get("mask")) else None
        self.last = m
        name = self.fx if m is not None or not EFFECTS[self.fx].get("mask") else EFFECTS[self.fx].get("fallback", "none")
        o = getattr(self, "do_" + name, lambda o, *_: o)(o, t, p, m, img)
        if self.g.get("bw") and self.fx not in ("cutout_pop", "bw", "bw_to_colour", "splash"):
            o = fx.film_bw(o, fr(now))
        return o

    def do_punch_in(self, o, t, p, m, img):
        return fx.fringe(o, 0.013 * float(np.exp(-max(0, t) * 9)) * (t >= 0), self.main.at(t))

    def do_beat_pulse(self, o, t, p, m, img):
        k = self.beat(t)
        return fx.fringe(cv2.convertScaleAbs(o, alpha=1 + 0.09 * k), 0.008 * k, self.main.at(t))

    def do_shake(self, o, t, p, m, img):
        return fx.fringe(o, 0.011 * self.beat(t, 7.5))

    def do_speed_ramp(self, o, t, p, m, img):
        v = float(np.interp(p, RAMP[0], RAMP[2]))
        return fx.fringe(o, 0.006 * clamp((v - 1.2) / 1.2), self.main.at(t))

    def do_bw(self, o, t, p, m, img):
        return fx.film_bw(o, fr(t))

    def do_bw_to_colour(self, o, t, p, m, img):
        h, w = o.shape[:2]
        k = ease(clamp((p - 0.28) / 0.42))
        g = fx.film_bw(o, fr(t))
        if k <= 0 or k >= 1:
            return o if k else g
        yy, xx = fx.grid(h, w)
        ax, ay = self.main.at(t)
        d = np.hypot(xx / w - ax, (yy / h - ay) * h / w) + 0.35 * (fx.noise(h, w, 5, 8) - 0.5)
        r = k * 2.3 - 0.2
        edge = np.clip((r - d) / 0.13, 0, 1)
        o = fx.mix(g, o, ease(edge))
        lit = np.exp(-(((d - r + 0.06) / 0.07) ** 2)) * 70 * np.sin(np.pi * k)
        return fx.screen(o, lit[..., None] * np.array([0.45, 0.8, 1.0], np.float32))

    def do_blur_bg(self, o, t, p, m, img):
        r, ly = self.r, self.main
        w, h = r.w, r.h
        bg = fx.backdrop("blur", w, h, t, r.primary, r.accent, fx.move(o, 1.25, rot=2 * np.sin(t * 0.5)))
        cw = int(w * 0.93)
        ch = min(int(cw * img.shape[0] / img.shape[1]), int(h * 0.6))
        z = 1.02 + 0.07 * (0.7 * p + 0.3 * ease(p))
        pic = ly.view(img, t, z, W=cw, H=ch)
        y = h * 0.42 + h * 0.006 * np.sin(t * 1.6)
        lift = 1 - out_expo(clamp(t / 0.35))
        y += lift * h * 0.06
        x0, y0 = (w - cw) / 2, y - ch / 2
        return fx.paste(bg, pic, [(x0, y0), (x0 + cw, y0), (x0 + cw, y0 + ch), (x0, y0 + ch)], fx.rounded(ch, cw, 0.035 * w), 0.6, 0.02)

    def do_before_after(self, o, t, p, m, img):
        if not self.more:
            return o
        h, w = o.shape[:2]
        ly = self.more[0]
        old = ly.view(ly.image(t), t, *self.camera(t))
        # Teases first, comes back, then goes all the way.
        x = np.interp(p, [0, 0.16, 0.36, 0.48, 0.80, 1], [-0.02, -0.02, 0.62, 0.36, 1.03, 1.03])
        x0 = np.interp(p - 0.02, [0, 0.16, 0.36, 0.48, 0.80, 1], [-0.02, -0.02, 0.62, 0.36, 1.03, 1.03])
        x = 0.6 * x + 0.4 * x0
        c = int(np.clip(x, 0, 1) * w)
        o = o.copy()
        o[:, c:] = old[:, c:]
        if 0 < x < 1.02:
            b = max(2, w // 200)
            xx = fx.grid(h, w)[1]
            o = fx.dark(o, np.clip(1 - np.abs(xx - c) / (0.05 * w), 0, 1), 0.35)
            o[:, max(0, c - b) : c + b] = 255
            y, R = int(h * 0.5), int(w * 0.055)
            cv2.circle(o, (c, y), R, (255, 255, 255), -1, cv2.LINE_AA)
            for s in (-1, 1):
                q = np.array([[c + s * R * 0.62, y], [c + s * R * 0.22, y - R * 0.34], [c + s * R * 0.22, y + R * 0.34]], np.int32)
                cv2.fillPoly(o, [q], self.r.dark, cv2.LINE_AA)
        return o

    # -- cut-out effects --
    def sticker(self, bg, fgpic, m, z, at, px=0.011, shade=0.5):
        """The cut-out with a clean white edge and a shadow, over any background."""
        w = self.r.w
        if abs(z - 1) > 1e-3:
            fgpic, m = fx.move(fgpic, z, at=at), fx.move(m, z, at=at, border=cv2.BORDER_REPLICATE)
        body = fx.grow(m, px * w) if px else m
        bg = fx.dark(bg, fx.shadow(body), shade)
        return fx.mix(fx.tint(bg, body, (255, 255, 255)) if px else bg, fgpic, m)

    def inout(self, t, a=0.1, b=0.16, c=0.1):
        return clamp((t - a) / b) * clamp((self.d - t) / c)

    def do_cutout_pop(self, o, t, p, m, img):
        k = self.inout(t)
        if k <= 0:
            return o
        r = self.r
        bg = fx.backdrop(self.g.get("design") or fx.BACKDROPS[self.seed % len(fx.BACKDROPS)], r.w, r.h, t, r.primary, r.accent, o)
        z = 0.9 + 0.17 * out_back(clamp((t - 0.1) / 0.28), 2.2) + 0.03 * p
        o2 = self.sticker(bg, fx.film_bw(o, fr(t)) if self.g.get("bw") else o, m, z, (0.5, 1.0))
        return o2 if k >= 1 else fx.mix(o, o2, k)

    def do_poster(self, o, t, p, m, img):
        k = self.inout(t, 0.05, 0.12)
        if k <= 0:
            return o
        h, w = o.shape[:2]
        d = max(4.0, w / 72)
        g = fx.soft(cv2.cvtColor(o, cv2.COLOR_BGR2GRAY), d * 0.5).astype(np.float32) / 255
        yy, xx = fx.grid(h, w)
        u, v = (xx + yy) * 0.7071, (xx - yy) * 0.7071
        dot = np.hypot(u % d - d / 2, v % d - d / 2)
        ink = np.clip(np.sqrt(np.clip(1.06 - g, 0, 1)) * d * 0.66 - dot + 0.5, 0, 1)
        paper = fx.u8(np.array(self.r.primary, np.float32) * (0.94 + 0.08 * fx.noise(h, w, 60, 4))[..., None])
        bg = fx.tint(paper, ink * 0.92, self.r.dark)
        o2 = self.sticker(bg, cv2.convertScaleAbs(o, alpha=1.06, beta=-4), m, 1.0 + 0.05 * out_back(clamp(t / 0.25)), (0.5, 1.0), 0.009)
        return o2 if k >= 1 else fx.mix(o, o2, k)

    def do_text_behind(self, o, t, p, m, img):
        title = self.r.title(self.g)
        if title is None:
            return o
        h, w = o.shape[:2]
        a = title
        if not hasattr(self, "spot"):
            self.spot = self.find_spot(a, m, o)
        y, colour = self.spot
        e = out_expo(clamp((t - 0.06) / 0.5))
        z = lerp(1.3, 1.0, e) + 0.05 * p
        x = -0.012 + 0.024 * p
        T = np.float32([[z, 0, w * (0.5 + x) - a.shape[1] * z / 2], [0, z, y + (1 - e) * a.shape[0] * 0.7 - a.shape[0] * z / 2]])
        mask = cv2.warpAffine(a, T, (w, h)).astype(np.float32) / 255 * clamp(t / 0.12) * clamp((self.d - t) / 0.1)
        bg = fx.dark(o, np.ones((h, w), np.float32), 0.16 * e)
        bg = fx.dark(bg, fx.shadow(mask, 0, 0.004, 0.012), 0.35)
        bg = fx.tint(bg, mask, colour)
        soft = np.clip(m, 0, 1)
        bg = fx.dark(bg, fx.shadow(soft, 0, 0.004, 0.016) * mask, 0.45)  # the person's shadow falls on the letters
        return fx.mix(bg, o, soft)

    def find_spot(self, a, m, o):
        """Height where the subject covers part of the word but the word can still be read, and a colour that stands out."""
        h, w = m.shape
        ah, aw = a.shape
        x0, best = (w - aw) // 2, None
        xs, xe = max(0, x0), min(w, x0 + aw)
        al = a[:, xs - x0 : xe - x0].astype(np.float32) / 255
        lo, hi = h * 0.145 + ah / 2, h * 0.60 - ah / 2
        for c in np.linspace(lo, max(lo, hi), 18):
            y0 = int(c - ah / 2)
            q = m[y0 : y0 + ah, xs:xe]
            hid = float((q * al[: q.shape[0]]).sum() / (al.sum() + 1e-6))
            cost = abs(hid - 0.17) + max(0, hid - 0.27) * 4
            if best is None or cost < best[0]:
                best = (cost, c, y0)
        _, c, y0 = best
        back = fx.small(o[y0 : y0 + ah], 8).reshape(-1, 3).mean(0) @ np.array([0.114, 0.587, 0.299])
        lum = lambda k: float(np.dot(k, (0.114, 0.587, 0.299)))
        pick = [(255, 255, 255), self.r.primary, self.r.accent, self.r.dark]
        gap = [abs(lum(k) * 1.0 - back * 0.86) for k in pick]
        colour = self.r.primary if gap[1] > 85 else self.r.accent if gap[2] > 85 else pick[0] if gap[0] > gap[3] else pick[3]
        return c, colour

    def do_freeze(self, o, t, p, m, img):
        s = t - self.hold
        if s < 0:
            return o
        if s < 0.001 + 2 / FPS:
            return cv2.convertScaleAbs(o, alpha=1.0, beta=70 if s < 1 / FPS else 30)
        k = ease(clamp(s / 0.3))
        w = self.r.w
        bg = fx.mix(o, fx.film_bw(o, 0), k)
        bg = fx.dark(fx.soft(bg, 0.006 * w * k), np.ones(m.shape, np.float32), 0.42 * k)
        z = 1 + 0.07 * out_back(clamp(s / 0.3)) + 0.05 * clamp(s / max(0.1, self.d - self.hold))
        f, mm = fx.move(o, z, at=(0.5, 1.0)), fx.move(m, z, at=(0.5, 1.0), border=cv2.BORDER_REPLICATE)
        bg = fx.dark(bg, fx.shadow(mm), 0.5 * k)
        gap = fx.grow(mm, 0.014 * w)
        line = fx.outline(gap, None, 0.0065 * w, clamp((s - 0.08) / 0.45))
        out = fx.tint(bg, line, self.r.primary)
        return fx.mix(out, f, mm)

    def do_parallax(self, o, t, p, m, img):
        k = 0.6 * p + 0.4 * ease(p)
        side = 1 if self.seed % 2 else -1
        bg = fx.move(fx.fill(o, m), 1.06 + 0.02 * k, dx=side * lerp(0.022, -0.022, k))
        bg = fx.soft(bg, 0.0022 * self.r.w)
        z, T = 1.03 + 0.09 * k, dict(dx=side * lerp(-0.018, 0.018, k), at=(0.5, 1.0))
        return fx.mix(fx.dark(bg, fx.shadow(fx.move(m, z, border=cv2.BORDER_REPLICATE, **T), 0, 0.006, 0.03), 0.3), fx.move(o, z, **T), fx.move(m, z, border=cv2.BORDER_REPLICATE, **T))

    def do_dolly_zoom(self, o, t, p, m, img):
        k, k0 = ease(p), ease(clamp(p - 0.7 / FPS / self.d))
        at = self.main.at(t)
        bg = fx.fill(o, m)
        bg = fx.smear(bg, (1 + 0.95 * k0, 0, 0, 0), (1 + 0.95 * k, 0, 0, 0), at, 5)
        bg = fx.fringe(bg, 0.006 * np.sin(np.pi * p), at)
        return fx.mix(bg, o, m)

    def do_focus(self, o, t, p, m, img):
        k = ease(clamp(t / 0.5))
        bg = fx._lens(fx.fill(o, m), 0.024 * self.r.w * k)
        bg = fx.dark(bg, np.ones(m.shape, np.float32), 0.14 * k)
        return fx.vignette(fx.mix(bg, cv2.convertScaleAbs(o, alpha=1 + 0.03 * k, beta=2 * k), m), 0.22)

    def do_splash(self, o, t, p, m, img):
        k = ease(clamp(t / 0.35))
        g = cv2.cvtColor(o, cv2.COLOR_BGR2GRAY)
        rich = cv2.addWeighted(o, 1 + 0.22 * k, cv2.merge([g, g, g]), -0.22 * k, 0)
        return fx.mix(fx.mix(o, fx.film_bw(o, fr(t)), k), rich, m)

    def do_neon(self, o, t, p, m, img):
        k = self.inout(t, 0.05, 0.2)
        h, w = m.shape
        c = np.array(self.r.primary, np.float32)
        c = c / max(1.0, c.max()) * 255
        core = fx.outline(fx.grow(m, 0.012 * w), None, 0.0075 * w)
        yy, xx = fx.grid(h, w)
        a = np.arctan2(yy - h * 0.5, xx - w * 0.5)
        run = 0.35 + 0.65 * np.clip(np.cos(a - t * 4.2) * 1.4 + 0.35, 0, 1)
        flick = 1.0 if t > 0.42 else (0.25, 1.0, 0.4, 1.0)[int(t * 20) % 4]
        line = core * run
        bg = fx.dark(o, np.ones((h, w), np.float32), 0.52 * k)
        glow = fx.soft(line, 0.012 * w, 4) * 1.6 + fx.soft(line, 0.05 * w, 8) * 2.4
        light = (glow[..., None] * c + line[..., None] * (c * 0.5 + 150)) * k * flick
        rim = fx.soft(line, 0.03 * w, 8)[..., None] * c * 0.5 * k * flick
        return fx.mix(fx.screen(bg, light), fx.screen(o, rim), m)

    # -- whole-picture effects --
    def do_echo(self, o, t, p, m, img):
        self.old = [*self.old, o][-13:]
        s = o
        for back, k in ((4, 0.55), (8, 0.36), (12, 0.2)):
            if len(self.old) > back:
                g = self.old[-1 - back]
                s = fx.mix(s, cv2.max(s, g), k)
                s = fx.mix(s, cv2.min(s, g), k * 0.55)
        return s

    def do_glitch(self, o, t, p, m, img):
        hits = [self.hits[0][0], next((a for a, _ in self.hits if a > self.hits[0][0] + 0.5), 9)]
        k = max((clamp(1 - (t - a) / 0.22) for a in hits if 0 <= t - a + 0.01), default=0)
        return fx.tear_split(fx.move(o, 1 + 0.05 * k), k**0.7, self.seed + int(t * 24))

    def do_film(self, o, t, p, m, img):
        h, w = o.shape[:2]
        x = np.arange(256) / 255
        lut = np.stack([0.09 + 0.74 * x**1.05, 0.045 + 0.89 * x**1.03, 0.055 + 0.94 * x**0.93], -1)
        o = cv2.LUT(o, fx.u8(255 * lut)[None])
        j = int(t * 15)
        r = np.random.default_rng(self.seed * 7 + j)
        o = cv2.convertScaleAbs(o, alpha=1 + 0.035 * np.sin(j * 2.3))
        o = fx.grain(fx.vignette(fx.bloom(o, 0.25, 185), 0.42), fr(t), 13)
        for _ in range(int(r.integers(1, 6))):
            c = (235, 240, 245) if r.random() < 0.6 else (25, 28, 32)
            x0, y0 = int(r.integers(0, w)), int(r.integers(0, h))
            cv2.ellipse(o, (x0, y0), (max(1, int(r.uniform(0.001, 0.004) * w)), max(1, int(r.uniform(0.001, 0.007) * w))), r.uniform(0, 180), 0, 360, c, -1, cv2.LINE_AA)
        if r.random() < 0.35:
            x0 = int((0.2 + 0.6 * ((self.seed * 13 + j // 6) % 17) / 17) * w)
            cv2.line(o, (x0, 0), (x0 + int(r.normal(0, 2)), h), (210, 220, 225), max(1, w // 900), cv2.LINE_AA)
        gate = fx.rounded(h, w, 0.05 * w, 0.022 * w)
        out = fx.mix(np.full_like(o, (14, 16, 18)), o, cv2.GaussianBlur(gate, (0, 0), 0.0025 * w))
        return fx.screen(out, fx.leak(h, w, 0.1 + 0.25 * np.sin(t * 0.8) ** 2, self.seed) * 0.33)

    def do_glow(self, o, t, p, m, img):
        k = ease(clamp(t / 0.4))
        s = fx.mix(o, fx.soft(o, 0.012 * self.r.w), 0.26 * k)
        s = cv2.addWeighted(s, 1.05, s, 0, -4 * k)
        return fx.dust(fx.bloom(s, 0.75 * k * clamp((185 - s[::16, ::16].mean()) / 75, 0.15), 150, 0.035), t, self.seed, 0.85 * k)

    # -- several shots --
    def do_burst(self, o, t, p, m, img):
        i = max((i for i in range(len(self.more) + 1) if t >= self.cue(i) - 1e-6), default=0)
        ly = self.main if i == 0 else self.more[i - 1]
        s = t - self.cue(i)
        zz = lambda x: 1.03 + 0.16 * (1 - out_expo(clamp(x / 0.3))) + 0.03 * x
        rot = lambda x: (1 - out_expo(clamp(x / 0.3))) * (2.5 if i % 2 else -2.5)
        o = ly.view(ly.image(s), s, zz(s), rot=rot(s))
        o = fx.smear(o, (zz(s - 0.02) / zz(s), 0, 0, rot(s - 0.02) - rot(s)), (1, 0, 0, 0), n=5) if s < 0.2 else o
        return cv2.convertScaleAbs(o, alpha=1 + 0.18 * clamp(1 - s / 0.08))

    def do_split(self, o, t, p, m, img):
        L = [self.main, *self.more][:3]
        r, n = self.r, len(L)
        w, h, gap = r.w, r.h, max(3, r.w // 80)
        out = np.empty((h, w, 3), np.uint8)
        out[:] = r.primary
        lean = 0.045 * h if n == 3 else 0.06 * h
        for i, ly in enumerate(L):
            y0, y1 = h * i // n, h * (i + 1) // n
            pad = int(lean) if n > 1 else 0
            H = y1 - y0 + 2 * pad
            k = out_expo(clamp((t + 0.02 - 0.11 * i) / 0.42))
            pic = ly.view(ly.image(t), t, 1.03 + 0.10 * (p if i % 2 else 1 - p), W=w, H=H)
            side = lean if i % 2 else -lean
            a, b = (y0 + (side * -0.5 if i else -pad), y0 + (side * 0.5 if i else -pad)), (y1 + (side * 0.5 if i < n - 1 else pad), y1 + (side * -0.5 if i < n - 1 else pad))
            poly = np.float32([[0, a[0] + gap / 2], [w, a[1] + gap / 2], [w, b[1] - gap / 2], [0, b[0] - gap / 2]])
            mk = np.zeros((h, w), np.uint8)
            cv2.fillPoly(mk, [np.int32(poly * 16)], 255, cv2.LINE_AA, 4)
            full = np.zeros_like(out)
            t0, t1 = max(0, y0 - pad), min(h, y1 + pad)
            full[t0:t1] = pic[t0 - (y0 - pad) : t1 - (y0 - pad)]
            dx = (1 - k) * (1.05 if i % 2 else -1.05)
            if k < 1:
                full, mk = fx.move(full, dx=dx, border=cv2.BORDER_CONSTANT), fx.move(mk, dx=dx, border=cv2.BORDER_CONSTANT)
                bg = o if i == 0 else out
                out = bg.copy() if i == 0 else out
            out = fx.mix(out, full, mk.astype(np.float32) / 255)
        return out

    def do_collage(self, o, t, p, m, img):
        r = self.r
        w, h = r.w, r.h
        o = fx.backdrop("blur", w, h, t, r.primary, r.accent, o)
        L = [self.main, *self.more][:4]
        spots = ((0.31, 0.27, -6), (0.70, 0.36, 5), (0.32, 0.56, 4), (0.69, 0.66, -5))
        cw, ch = int(w * 0.50), int(w * 0.58)
        for i, ly in enumerate(L):
            t0 = 0.0 if i == 0 else min(self.d * 0.62, self.hits[i][0] if i < len(self.hits) and self.hits[i][0] < self.d * 0.62 else self.d * 0.18 * i)
            s = t - t0
            if s < 0:
                break
            k = out_back(clamp(s / 0.28), 1.6)
            x, y, rot = spots[i]
            z = lerp(1.7, 1.0, min(1.0, k)) + 0.02 * np.sin(t * 1.3 + i)
            ang = np.radians(rot + (1 - k) * 14 + 0.8 * np.sin(t + i * 2))
            card = np.full((ch, cw, 3), 250, np.uint8)
            b = int(cw * 0.05)
            pic = ly.view(ly.image(t), t, 1.03 + 0.05 * p, W=cw - 2 * b, H=int(ch * 0.80))
            card[b : b + pic.shape[0], b : cw - b] = pic
            c, q = np.cos(ang) * z, np.sin(ang) * z
            pts = [(w * x + u * cw / 2 * c - v * ch / 2 * q, h * y + u * cw / 2 * q + v * ch / 2 * c) for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            o = fx.paste(o, card, pts, None, 0.55 * clamp(s / 0.1), 0.012 + 0.03 * (1 - min(1, k)))
        return o

    def do_card_3d(self, o, t, p, m, img):
        r, ly = self.r, self.main
        w, h = r.w, r.h
        bg = fx.backdrop("blur", w, h, t, r.primary, r.accent, o)
        cw, ch = int(w * 0.80), int(h * 0.66)
        pic = ly.view(img, t, 1.03 + 0.06 * p, W=cw, H=ch)
        # A band of light crosses the glass once.
        yy, xx = fx.grid(ch, cw)
        band = np.exp(-(((xx / cw + 0.35 * yy / ch) - lerp(-0.4, 1.9, ease(p))) / 0.10) ** 2)
        pic = fx.screen(pic, (band * 80)[..., None] * np.ones(3, np.float32))
        e = out_expo(clamp((t + 0.05) / 0.55))
        yaw = np.radians(lerp(-46, 0, e) + lerp(-13, 13, ease(p)))
        pitch = np.radians(lerp(16, 0, e) + 4 * np.sin(t * 1.4))
        pts = []
        for ux, uy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y, z = ux * cw / 2, uy * ch / 2, 0.0
            x, z = x * np.cos(yaw), -x * np.sin(yaw)
            y, z = y * np.cos(pitch) - z * np.sin(pitch), y * np.sin(pitch) + z * np.cos(pitch)
            f = 2.1 * w / (2.1 * w + z)
            pts.append((w / 2 + x * f, h * 0.455 + h * 0.008 * np.sin(t * 1.8) + y * f))
        return fx.paste(bg, pic, pts, fx.rounded(ch, cw, 0.05 * w), 0.6, 0.03)

    def do_loupe(self, o, t, p, m, img):
        h, w = o.shape[:2]
        k = out_back(clamp((t - 0.18) / 0.35), 1.1) * clamp((self.d - t) / 0.14)
        if t < 0.18 or k <= 0.01:
            return o
        ax, ay = self.main.at(t)
        s = ease(clamp((t - 0.25) / max(0.4, self.d * 0.55)))
        x, y = lerp(ax - 0.17, ax + 0.03, s) + 0.01 * np.sin(t * 2), lerp(ay + 0.10, ay, s)
        x, y = clamp(x, 0.3, 0.7), clamp(y, 0.27, 0.6)
        R = 0.29 * w * k
        z = 2.0
        c = self.camera(t)
        big = self.main.view(img, t, c[0] * z, c[1], c[2], c[3])
        # The lens must show what is under its own centre.
        fx0, fy0 = self.main.at(t)
        big = fx.move(big, dx=(x - fx0) * (1 - z), dy=(y - fy0) * (1 - z), border=cv2.BORDER_REPLICATE)
        yy, xx = fx.grid(h, w)
        d = np.hypot(xx - x * w, yy - y * h)
        disc = np.clip(R - d + 0.5, 0, 1)
        o = fx.dark(o, np.ones((h, w), np.float32), 0.22 * min(1, k))
        o = fx.dark(o, fx.shadow(disc, 0, 0.02, 0.03), 0.55)
        o = fx.tint(o, np.clip(R + 0.013 * w - d + 0.5, 0, 1), (255, 255, 255))
        o = fx.mix(o, big, disc)
        shine = np.clip(1 - np.hypot(xx - (x * w - R * 0.4), yy - (y * h - R * 0.5)) / (R * 0.75), 0, 1) ** 2 * disc * 46
        return fx.screen(o, shine[..., None] * np.ones(3, np.float32))
