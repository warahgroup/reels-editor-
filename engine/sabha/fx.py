"""The picture effects themselves. Plain functions on 8-bit BGR frames, all sized to the frame they are given,
so a small preview and the full 1080 x 1920 reel look the same."""
import cv2
import numpy as np

ease = lambda x: x * x * (3 - 2 * x)
clamp = lambda x, a=0.0, b=1.0: float(min(b, max(a, x)))
out_expo = lambda x: 1.0 if x >= 1 else 1 - 2.0 ** (-9 * max(0.0, x))
out_back = lambda x, k=1.4: 1 + (k + 1) * (x - 1) ** 3 + k * (x - 1) ** 2
lerp = lambda a, b, t: a + (b - a) * t


def snap(p):
    """Slow, very fast in the middle, slow: the speed curve editors draw for whips and zooms."""
    return 16 * p**5 if p < 0.5 else 1 - (-2 * p + 2) ** 5 / 2


def u8(x):
    return np.clip(x, 0, 255).astype(np.uint8)


def mix(a, b, m):
    """b over a through m: a number, or a mask from 0 to 1."""
    if np.isscalar(m):
        return cv2.addWeighted(a, 1 - m, b, m, 0)
    m = np.asarray(m, np.float32)
    return cv2.blendLinear(b, a, m, 1 - m)


def small(o, k=4, interp=cv2.INTER_AREA):
    h, w = o.shape[:2]
    return cv2.resize(o, (max(2, w // k), max(2, h // k)), interpolation=interp)


def soft(o, s, k=None):
    """Large blurs, made on a small copy."""
    h, w = o.shape[:2]
    if s < 0.35:
        return o
    k = k or max(1, int(min(8, s / 2.5)))
    if k <= 1:
        return cv2.GaussianBlur(o, (0, 0), s)
    return cv2.resize(cv2.GaussianBlur(small(o, k), (0, 0), s / k), (w, h), interpolation=cv2.INTER_LINEAR)


# ---------- Moving the frame ----------
def turn(shape, z=1.0, dx=0.0, dy=0.0, rot=0.0, at=(0.5, 0.5)):
    h, w = shape[:2]
    M = cv2.getRotationMatrix2D((w * at[0], h * at[1]), rot, z)
    M[0, 2] += dx * w
    M[1, 2] += dy * h
    return M


def move(o, z=1.0, dx=0.0, dy=0.0, rot=0.0, at=(0.5, 0.5), border=cv2.BORDER_REFLECT_101):
    if abs(z - 1) < 1e-4 and abs(dx) < 1e-4 and abs(dy) < 1e-4 and abs(rot) < 1e-3:
        return o
    return cv2.warpAffine(o, turn(o.shape, z, dx, dy, rot, at), (o.shape[1], o.shape[0]), flags=cv2.INTER_LINEAR, borderMode=border)


def smear(o, a, b, at=(0.5, 0.5), n=7):
    """Motion blur: what a real shutter records while the frame moves from a to b. Each is (zoom, dx, dy, rotation).
    Two passes of n samples act like n x n samples."""
    a, b = np.array(a, float), np.array(b, float)
    d = b - a
    h, w = o.shape[:2]
    far = max(abs(d[0]) * h * 0.5, np.hypot(d[1] * w, d[2] * h), abs(np.radians(d[3])) * h * 0.5)
    if far < 1.5:
        return move(o, *b, at=at)
    n = int(np.clip(far / 3, 3, n))

    def avg(img, p, q, last):
        s = np.zeros(img.shape, np.float32)
        for i in range(n):
            cv2.accumulate(move(img, *(p + (q - p) * i / (n if last else n - 1)), at=at), s)
        return u8(s / n + 0.5)
    first = avg(o, a, b, True)
    if far / n < 2:
        return first
    zero = np.array([1.0, 0, 0, 0])
    return avg(first, zero, zero + d / n, False)


# ---------- Light and colour ----------
_cache = {}


def _keep(key, make):
    if key not in _cache:
        if len(_cache) > 60:
            _cache.pop(next(iter(_cache)))
        _cache[key] = make()
    return _cache[key]


def grid(h, w):
    return _keep(("grid", h, w), lambda: tuple(x.astype(np.float32) for x in np.mgrid[0:h, 0:w]))


def noise(h, w, scale, seed=0):
    """Soft cloud noise from 0 to 1, spread evenly."""
    def make():
        r = np.random.default_rng(seed)
        o = np.zeros((h, w), np.float32)
        for k in range(4):
            s = max(2, int(scale * 2**k))
            o += cv2.resize(r.random((s * h // w + 2, s + 2), np.float32), (w, h), interpolation=cv2.INTER_CUBIC) / 2**k
        rank = np.interp(o, np.quantile(o, np.linspace(0, 1, 65)), np.linspace(0, 1, 65))
        return rank.astype(np.float32)
    return _keep(("noise", h, w, scale, seed), make)


def grain(o, k, amount=6.0):
    """Film grain: strongest in the mid tones, new on every frame."""
    h, w = o.shape[:2]

    def make():
        g = np.random.default_rng(3).normal(0, 1, (h + 64, w + 64)).astype(np.float32)
        g = cv2.GaussianBlur(g, (0, 0), max(0.5, 0.8 * w / 1080))
        return g / g.std()
    g = _keep(("grain", h, w), make)
    y, x = (k * 37) % 64, (k * 53) % 64
    luma = cv2.cvtColor(o, cv2.COLOR_BGR2GRAY)
    amt = cv2.LUT(luma, (amount * (1 - (np.abs(np.arange(256) - 110) / 160) ** 2).clip(0.25, 1)).astype(np.float32))
    n = cv2.merge([cv2.multiply(g[y : y + h, x : x + w], amt)] * 3)
    return cv2.add(o, n, dtype=cv2.CV_8U)


def vignette(o, k=0.25, at=(0.5, 0.45)):
    h, w = o.shape[:2]

    def make():
        yy, xx = grid(h, w)
        d = np.hypot((xx / w - at[0]) * 0.9, (yy / h - at[1]) * 1.05)
        return cv2.merge([(1 - k * np.clip((d - 0.28) / 0.45, 0, 1) ** 1.7).astype(np.float32)] * 3)
    return cv2.multiply(o, _keep(("vig", h, w, round(k, 2), at), make), dtype=cv2.CV_8U)


def bloom(o, amount=0.5, thr=170, size=0.03, tint=(0.86, 0.95, 1.0)):
    """Bright parts spill soft light, the way a mist filter does it."""
    s = small(o, 6).astype(np.float32)
    lum = s.max(2, keepdims=True)
    s *= np.clip((lum - thr) / (255 - thr), 0, 1) * np.array(tint, np.float32)
    w = s.shape[1]
    g = cv2.GaussianBlur(s, (0, 0), size * w) + 0.7 * cv2.GaussianBlur(s, (0, 0), size * 3 * w)
    return screen(o, cv2.resize(g * amount, (o.shape[1], o.shape[0])))


def screen(o, light):
    """Add light without clipping it flat."""
    a = o.astype(np.float32)
    return u8(a + light - a * np.clip(light, 0, 255) / 255)


def fringe(o, amount, at=(0.5, 0.5)):
    """Red and blue drift apart towards the edges, like a fast lens."""
    if amount < 0.0006:
        return o
    b, g, r = cv2.split(o)
    f = lambda c, z: cv2.warpAffine(c, turn(o.shape, z, at=at), (o.shape[1], o.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    return cv2.merge([f(b, 1 + amount), f(g, 1 + amount * 0.5), r])


def film_bw(o, k=0, amount=1.0):
    """Black and white the way film sees it: red light counts more, so skin glows and skies go deep."""
    if amount <= 0:
        return o
    g = cv2.transform(o, np.float32([[0.10, 0.46, 0.44]]))
    x = np.arange(256) / 255
    c = 0.5 + (x - 0.5) * 1.28
    c = c + 0.10 * np.sin(np.pi * 2 * (x - 0.5)) * 0.4
    g = cv2.LUT(g, u8(255 * np.clip(c * 0.985 + 0.012, 0, 1)))
    m = cv2.merge([g, g, g])
    m = grain(vignette(m, 0.3), k, 7)
    return m if amount >= 1 else cv2.addWeighted(m, amount, o, 1 - amount, 0)


def relight(o, curve_cache=None):
    """Lifts dark areas and holds bright ones, area by area, instead of one change over the whole picture."""
    s = small(cv2.cvtColor(o, cv2.COLOR_BGR2GRAY), 12)
    base = cv2.GaussianBlur(s, (0, 0), s.shape[1] * 0.09).astype(np.float32) / 255
    mid = float(np.mean(base))
    want = np.clip(mid, 0.36, 0.60)
    gain = np.clip(((want + 0.12) / (base + 0.12)) ** 0.5, 0.82, 1.65)
    if abs(gain - 1).max() < 0.05:
        return o
    g = cv2.resize(gain, (o.shape[1], o.shape[0]), interpolation=cv2.INTER_LINEAR)
    x = o.astype(np.float32)
    g = cv2.merge([g] * 3)
    y = x * g
    return u8(np.where(g > 1, 255 - (255 - x) * np.exp(-(y - x) / (255.5 - x)), y))  # a soft shoulder, so highlights never clip


# ---------- Cut-outs ----------
def matte(img, m, r=None, tight=0.08):
    """Snap a rough mask onto the real edges in the picture (guided filter), then pull it in a touch."""
    h, w = m.shape[:2]
    k = 2 if w > 700 else 1
    g = small(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), k).astype(np.float32) / 255
    p = small(m, k).astype(np.float32) / 255
    r = r or max(3, int(0.012 * w / k))
    box = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1))
    mg, mp = box(g), box(p)
    a = (box(g * p) - mg * mp) / (box(g * g) - mg * mg + 4e-4)
    b = mp - a * mg
    full = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    q = cv2.resize(box(a), (w, h)) * full + cv2.resize(box(b), (w, h))
    # Trust the first mask deep inside and far outside; only the border is redrawn.
    core = cv2.GaussianBlur(m, (0, 0), max(1.0, 0.004 * w)).astype(np.float32) / 255
    q = np.where(core > 0.97, 1.0, np.where(core < 0.03, 0.0, q))
    return np.clip((q - 0.35 - tight) / 0.42, 0, 1).astype(np.float32)


def grow(m, px):
    """Widen (or shrink, if negative) a 0 to 1 mask. Done small, since the shape is soft anyway."""
    if abs(px) < 1:
        return m
    h, w = m.shape
    k = 2 if w > 700 else 1
    s = small(m, k)
    n = int(abs(px) / k) * 2 + 1
    e = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    return cv2.resize(cv2.dilate(s, e) if px > 0 else cv2.erode(s, e), (w, h), interpolation=cv2.INTER_LINEAR)


def fill(img, m):
    """The background with the subject painted out from its surroundings."""
    h, w = img.shape[:2]
    s = small(img, 6).astype(np.float32)
    keep = 1 - small(grow(m, 0.022 * w), 6)
    keep = np.where(keep > 0.98, 1.0, 0.0).astype(np.float32)
    out, seen = s * keep[..., None], keep.copy()
    for sig in (3, 8, 20, 60):
        wgt = cv2.GaussianBlur(keep, (0, 0), sig * s.shape[1] / 180)
        c = cv2.GaussianBlur(s * keep[..., None], (0, 0), sig * s.shape[1] / 180) / (wgt[..., None] + 1e-4)
        new = np.clip(wgt * 12, 0, 1) * (1 - seen)
        out += c * new[..., None]
        seen += new
    out += s.mean((0, 1)) * (1 - seen)[..., None]
    big = cv2.resize(u8(out), (w, h), interpolation=cv2.INTER_CUBIC)
    a = cv2.GaussianBlur(cv2.resize(1 - keep, (w, h)), (0, 0), 0.006 * w)
    return mix(img, big, a)


def shadow(m, dx=0.012, dy=0.016, blur=0.02):
    h, w = m.shape
    s = small(m, 4)
    s = cv2.warpAffine(s, np.float32([[1, 0, dx * w / 4], [0, 1, dy * w / 4]]), (s.shape[1], s.shape[0]))
    return cv2.resize(cv2.GaussianBlur(s, (0, 0), blur * w / 4), (w, h))


def dark(o, m, k):
    return mix(o, np.zeros_like(o), m * k)


def tint(o, m, colour):
    return mix(o, np.full_like(o, colour), m)


def outline(m, t, px, run=1.0):
    """A line around a cut-out. `run` below 1 draws it part of the way, starting at the top."""
    h, w = m.shape
    line = np.clip(grow(m, px) - m, 0, 1)
    if run < 1:
        ys, xs = np.where(small(m, 8) > 0.5)
        if len(xs):
            yy, xx = grid(h, w)
            cy, cx = ys.mean() * 8, xs.mean() * 8
            a = np.abs(np.arctan2(xx - cx, -(yy - cy))) / np.pi
            line = line * np.clip((run * 1.08 - a) * 24, 0, 1)
    return line


# ---------- Brand backdrops for cut-outs ----------
def backdrop(kind, w, h, t, primary, accent, plain):
    """Moving designs behind a cut-out. `plain` is the shot itself, for the blurred one."""
    if kind == "blur":
        b = soft(move(plain, 1.15), 0.022 * w, 8)
        return cv2.addWeighted(b, 0.62, np.full_like(b, primary), 0.24, 0)
    yy, xx = grid(h, w)

    def base():
        f = 1.14 - 0.55 * np.hypot((xx / w - 0.5) * 0.8, yy / h - 0.42)
        return u8(np.array(primary, np.float32) * f[..., None])
    o = _keep(("base", w, h, primary), base)
    if kind == "rays":
        def polar():
            return np.arctan2(yy - h * 0.45, xx - w * 0.5).astype(np.float32), np.hypot(yy - h * 0.45, xx - w * 0.5).astype(np.float32) / w
        a, r = _keep(("polar", w, h), polar)
        s = np.clip(np.sin(a * 11 + t * 0.9) * 0.018 * w * np.maximum(r, 0.02) * 3 + 0.5, 0, 1)
        return mix(o, np.full_like(o, accent), s * np.clip(r * 1.3, 0, 1) * 0.55)
    if kind == "dots":
        d = w / 22
        y, x = (yy + t * 0.05 * w) % d - d / 2, (xx + (np.floor((yy + t * 0.05 * w) / d) % 2) * d / 2) % d - d / 2
        size = d * 0.46 * np.clip(1.25 * yy / h - 0.15, 0, 1)
        return mix(o, np.full_like(o, accent), np.clip(size - np.hypot(x, y) + 0.5, 0, 1) * 0.8)
    # "rings": wide soft rings that travel outwards
    r = np.hypot(yy - h * 0.42, xx - w * 0.5) / w
    s = np.clip((np.sin(r * 26 - t * 5) - 0.72) * 9, 0, 1) * np.clip(1.25 - r, 0, 1)
    return mix(o, np.full_like(o, accent), s * 0.5)


BACKDROPS = ("rays", "blur", "dots", "rings")


def rounded(h, w, r, inset=0):
    def make():
        yy, xx = grid(h, w)
        qx, qy = np.abs(xx - (w - 1) / 2) - (w / 2 - inset - r), np.abs(yy - (h - 1) / 2) - (h / 2 - inset - r)
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        return np.clip(0.5 - d, 0, 1).astype(np.float32)
    return _keep(("round", h, w, int(r), int(inset)), make)


def paste(bg, img, quad, m=None, shade=0.45, depth=0.03):
    """Set a picture into any four corners, with a soft shadow under it."""
    h, w = bg.shape[:2]
    ih, iw = img.shape[:2]
    P = cv2.getPerspectiveTransform(np.float32([[0, 0], [iw, 0], [iw, ih], [0, ih]]), np.float32(quad))
    m = np.ones((ih, iw), np.float32) if m is None else m
    wm = cv2.warpPerspective(m, P, (w, h), flags=cv2.INTER_LINEAR)
    wi = cv2.warpPerspective(img, P, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if shade:
        bg = dark(bg, shadow(wm, 0, depth, depth * 1.1), shade)
    return mix(bg, wi, wm)


def tear_split(o, t, seed=1):
    """RGB split and torn blocks. t is the strength from 0 to 1."""
    if t <= 0.02:
        return o
    h, w = o.shape[:2]
    r = np.random.default_rng(seed)
    s = int(w * 0.022 * t) + 1
    out = cv2.merge([np.roll(o[..., 0], s, 1), o[..., 1], np.roll(o[..., 2], -s, 1)])
    for _ in range(int(4 + 9 * t)):
        y, bh = int(r.integers(0, h)), int(r.integers(max(2, h // 160), h // 12))
        out[y : y + bh] = np.roll(out[y : y + bh], int(r.normal(0, 0.09) * w * t), 1)
    for _ in range(int(5 * t)):
        y, x, bh, bw = int(r.integers(0, h)), int(r.integers(0, w)), int(r.integers(h // 90, h // 22)), int(r.integers(w // 12, w // 2))
        blk = out[y : y + bh, x : x + bw]
        if blk.size:
            out[y : y + bh, x : x + bw] = blk[..., ::-1] if r.random() < 0.5 else 255 - blk // 2
    k = max(2, h // 480)
    out[:: k * 2] = (out[:: k * 2] * (1 - 0.22 * t)).astype(np.uint8)
    return out


def leak(h, w, t, seed=0):
    """Warm film light, drifting across a small canvas. t from 0 to 1."""
    sh, sw = 60, 34
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    yy, xx = yy / sh, xx / sw
    r = np.random.default_rng(seed)
    o = np.zeros((sh, sw, 3), np.float32)
    for c, big in (((30, 110, 255), 1.0), ((20, 60, 235), 0.8), ((110, 190, 255), 0.55), ((150, 60, 230), 0.5)):
        x0, y0, vx = r.uniform(-0.5, 0.2), r.uniform(0.05, 0.95), r.uniform(0.9, 1.6)
        x, y = x0 + vx * t, y0 + r.uniform(-0.25, 0.25) * t
        o += np.array(c, np.float32) * np.exp(-(((xx - x) / (0.42 * big)) ** 2 + ((yy - y) / (0.6 * big)) ** 2))[..., None] * 1.25
    return cv2.resize(o, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 400)


def dust(o, t, seed=0, amount=1.0, tone=(120, 205, 255)):
    """Out-of-focus gold dust drifting upwards."""
    h, w = o.shape[:2]
    k = 3
    c = np.zeros((h // k, w // k), np.float32)
    r = np.random.default_rng(seed)
    for _ in range(46):
        x, y, z, sp, ph = r.random(), r.random(), r.random(), r.uniform(0.02, 0.08), r.uniform(0, 6.3)
        px, py = (x + 0.03 * np.sin(t * 0.9 + ph)) * w / k, ((y - sp * t) % 1.1 - 0.05) * h / k
        lit = (0.35 + 0.65 * np.sin(t * 2.6 + ph) ** 2) * amount
        cv2.circle(c, (int(px * 8), int(py * 8)), int((0.0016 + 0.011 * z**4) * w / k * 8), float(lit * (1 - 0.75 * z)), -1, cv2.LINE_AA, 3)
    c = cv2.GaussianBlur(c, (0, 0), max(0.6, 0.0016 * w / k))
    return screen(o, cv2.resize(c, (w, h))[..., None] * np.array(tone, np.float32))


# ---------- Transitions ----------
def _lens(o, r):
    """Round lens blur with bright highlights, not a grey smudge."""
    if r < 1:
        return o
    h, w = o.shape[:2]
    k = max(1, int(r // 7) + 1)
    s = (small(o, k).astype(np.float32) / 255) ** 2.6
    rr = max(1, int(r / k))
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rr + 1,) * 2).astype(np.float32)
    s = cv2.filter2D(s, -1, disc / disc.sum(), borderType=cv2.BORDER_REFLECT_101)
    return cv2.resize(u8(255 * np.clip(s, 0, 1) ** (1 / 2.6)), (w, h), interpolation=cv2.INTER_LINEAR)


DIRS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def transition(kind, a, b, p, *, dp=0.08, primary=(50, 180, 240), accent=(46, 87, 228), n=0, ma=None, at_a=(0.5, 0.5), at_b=(0.5, 0.5)):
    """Outgoing frame a, incoming frame b, progress p from 0 to 1. `dp` is how much p moves in one frame (the shutter),
    `n` counts transitions so directions and shapes vary, `ma` is the outgoing subject's cut-out."""
    h, w = a.shape[:2]
    p = clamp(p)
    q = clamp(p - dp * 0.6)
    e = ease(p)
    s1, s0 = snap(p), snap(q)
    if kind == "whip":
        x, y = DIRS[(0, 2, 1, 3)[n % 4]]
        lean = 2.5 * np.sin(np.pi * p) * (1 if n % 2 else -1)
        if p < 0.5:
            return smear(a, (1, x * s0, y * s0, 0), (1, x * s1, y * s1, lean))
        return smear(b, (1, -x * (1 - s0), -y * (1 - s0), 0), (1 + 0.03 * np.sin(np.pi * (p - 0.5) * 2), -x * (1 - s1), -y * (1 - s1), lean))
    if kind == "zoom":
        if p < 0.5:
            o = smear(a, (1 + 2.4 * s0, 0, 0, 0), (1 + 2.4 * s1, 0, 0, 5 * s1), at_a)
        else:
            o = smear(b, (0.42 + 0.58 * s0, 0, 0, 0), (0.42 + 0.58 * s1, 0, 0, -5 * (1 - s1)), at_b)
        return fringe(o, 0.012 * np.sin(np.pi * p) ** 2)
    if kind == "spin":
        d = 1 if n % 2 else -1
        if p < 0.5:
            o = smear(a, (1 + 0.8 * s0, 0, 0, d * 130 * s0), (1 + 0.8 * s1, 0, 0, d * 130 * s1))
        else:
            o = smear(b, (1 + 0.8 * (1 - s0), 0, 0, -d * 130 * (1 - s0)), (1 + 0.8 * (1 - s1), 0, 0, -d * 130 * (1 - s1)))
        return fringe(o, 0.01 * np.sin(np.pi * p) ** 2)
    if kind == "slide":
        x, y = DIRS[(2, 0, 3, 1)[n % 4]]
        f = lambda v: out_expo(v) if v > 0.25 else out_expo(0.25) * (v / 0.25) ** 2
        t1, t0 = f(p), f(q)
        A = smear(a, (1, x * t0, y * t0, 0), (1, x * t1, y * t1, 0))
        B = smear(b, (1, -x * (1 - t0), -y * (1 - t0), 0), (1, -x * (1 - t1), -y * (1 - t1), 0))
        yy, xx = grid(h, w)
        pos = (xx / w if x else yy / h)
        edge = 1 - t1 if (x or y) < 0 else t1
        side = np.clip((pos - edge) * w * (1 if (x or y) < 0 else -1) + 0.5, 0, 1)
        gap = np.clip((pos - edge) * (1 if (x or y) < 0 else -1) / 0.10 + 1, 0, 1) * (1 - side)
        return mix(dark(A, gap, 0.55 * (1 - t1) ** 0.3), B, side)
    if kind == "flash":
        g = clamp(1 - abs(p - 0.3) / (0.3 if p < 0.3 else 0.7)) ** (1.6 if p < 0.3 else 2.6)
        o = (a if p < 0.3 else b).astype(np.float32)
        lin = (o / 255) ** 2.0 * (1 + 4.5 * g)
        glow = cv2.resize(cv2.GaussianBlur(small(lin, 12), (0, 0), 0.05 * w / 12), (w, h))
        lin = lin + glow * np.array([0.55, 0.85, 1.1], np.float32) * g + g**3 * np.array([0.5, 0.72, 0.85], np.float32)
        return u8(255 * np.clip(lin / (1 + 0.18 * g * lin), 0, 1) ** 0.5)
    if kind == "wipe":
        yy, xx = grid(h, w)
        flip = n % 2
        u = (xx / w if not flip else 1 - xx / w) + 0.28 * (yy / h - 0.5)
        head = lerp(-0.2, 1.62, 0.55 * snap(p) + 0.45 * p)
        px = lambda edge: np.clip((edge - u) * w * 0.9 + 0.5, 0, 1).astype(np.float32)
        o = dark(a, np.clip(1 - np.abs(u - head) / 0.12, 0, 1), 0.4)
        o = tint(o, px(head), accent)
        o = tint(o, px(head - 0.10), (255, 255, 255))
        o = tint(o, px(head - 0.125), primary)
        o = mix(o, b, px(head - 0.36))
        sh = np.clip((u - (head - 0.36)) / 0.07, 0, 1)
        return dark(o, np.where(u < head - 0.36, 0, (1 - sh)).astype(np.float32), 0.22)
    if kind == "dive":
        far = 1 + 7 * s1 ** 0.8 if p < 0.999 else 8
        prev = 1 + 7 * s0 ** 0.8
        A = smear(a, (prev, 0, 0, 0), (far, 0, 0, 0), at_a)
        r = s1 ** 0.75
        if r < 0.02:
            return A
        z1, z0 = lerp(0.16, 1, r), lerp(0.16, 1, s0 ** 0.75)
        cx, cy = lerp(at_a[0], 0.5, r), lerp(at_a[1], 0.5, r)
        B = smear(b, (z0, cx - 0.5, cy - 0.5, 0), (z1, cx - 0.5, cy - 0.5, 0))
        yy, xx = grid(h, w)
        d = np.hypot((xx / w - cx), (yy / h - cy) * h / w)
        return mix(A, B, np.clip((r * 1.35 - d) / (0.05 + 0.16 * r) + 0.4, 0, 1) * clamp(r * 9))
    if kind == "mask" and ma is not None:
        ys, xs = np.where(small(ma, 8) > 0.5)
        if len(xs) < 20:
            return transition("dive", a, b, p, dp=dp, at_a=at_a, at_b=at_b)
        at = (xs.mean() * 8 / w, ys.mean() * 8 / h)
        z = 1 + 11 * e**3.2
        m = cv2.warpAffine(ma, turn(ma.shape, z, at=at), (w, h), flags=cv2.INTER_LINEAR)
        show = clamp(p / 0.22)
        rim = np.clip(grow(m, 0.011 * w) - m, 0, 1)
        o = dark(move(a, 1 + 0.12 * e, at=at), np.ones((h, w), np.float32), 0.45 * show)
        o = tint(o, rim * show, (255, 255, 255))
        B = move(b, lerp(1.25, 1, e))
        cover = clamp((p - 0.86) / 0.14)
        return mix(o, B, np.maximum(m * show, cover))
    if kind == "tear":
        yy, xx = grid(h, w)
        rough = _keep(("rough", w, n % 3), lambda: _edge(w, n % 3))
        slope = (0.16, -0.14, 0.07)[n % 3]
        line = h * (0.5 + slope * (xx[0] / w - 0.5)) + rough * h * 0.03
        o = move(b, 1.12 - 0.12 * e)
        go = p**2.1 * 1.15 if p < 0.5 else lerp(0.5**2.1 * 1.15, 1.15, ease((p - 0.5) * 2) ** 0.8)
        open_ = clamp((p - 0.05) / 0.12)
        paper = u8(np.array([232, 240, 244], np.float32) * (0.93 + 0.09 * noise(h, w, 40, 5))[..., None])
        for side in (1, -1):
            d = (line[None, :] - yy) * side  # inside this half when above 0
            torn = h * 0.013 * (0.6 + 0.9 * _keep(("rough2", w, n % 3), lambda: _edge(w, 9 + n % 3)))[None, :] * open_
            pic, sheet = np.clip(d - torn + 0.5, 0, 1).astype(np.float32), np.clip(d + 0.5, 0, 1).astype(np.float32)
            T = dict(dy=-side * go * 0.62, rot=side * go * 7, dx=side * go * 0.05)
            body = mix(paper, a, pic)
            m = move(sheet, **T, border=cv2.BORDER_CONSTANT)
            o = dark(o, shadow(m, 0.004, side * 0.014, 0.018), 0.55 * open_)
            o = mix(o, move(body, **T), m)
        return o
    if kind == "leak":
        g = np.sin(np.pi * clamp(p * 1.02)) ** 0.8
        o = mix(a, b, ease(clamp((p - 0.28) / 0.4)))
        return screen(o, leak(h, w, p, 11 + n % 4) * g)
    if kind == "glitch":
        k = int(p / max(dp, 1e-3))
        o = b if (p > 0.5) != (k % 4 == 1 and 0.2 < p < 0.8) else a
        return tear_split(move(o, 1 + 0.06 * (k % 2)), np.sin(np.pi * clamp(p, 0.08, 0.94)) ** 0.6, 100 + n * 31 + k)
    if kind == "iris":
        yy, xx = grid(h, w)
        d = np.hypot(xx - w * at_b[0], yy - h * at_b[1])
        R = np.hypot(max(at_b[0], 1 - at_b[0]) * w, max(at_b[1], 1 - at_b[1]) * h) * 1.02
        disc = lambda v: np.clip(R * (out_expo(v * 0.8) * 1.004 if v > 0 else 0) - d + 0.5, 0, 1).astype(np.float32)
        o = a
        for lag, c in ((0, accent), (0.05, (255, 255, 255)), (0.075, primary)):
            o = tint(o, disc(p - lag), c)
        return mix(o, move(b, lerp(1.22, 1, out_expo(p)), at=at_b), disc((p - 0.17) / 0.83 * 1.25))
    if kind == "blur":
        r = 0.05 * w * np.sin(np.pi * p) ** 1.3
        return _lens(mix(move(a, 1 + 0.08 * e), move(b, 1.08 - 0.08 * e), ease(clamp((p - 0.32) / 0.36))), r)
    if kind == "jolt":
        cut = 0.27
        f = clamp(p / cut) ** 2 if p < cut else (1 - (p - cut) / (1 - cut)) ** 2.2
        k = p / max(dp, 1e-3)
        off = lambda j: (1 + 0.16 * f, 0.075 * f * np.sin(j * 2.4 + n), 0.05 * f * np.cos(j * 3.1 + n), 3.2 * f * np.sin(j * 1.9))
        return fringe(smear(a if p < cut else b, off(k - 0.7), off(k)), 0.012 * f)
    if kind == "blinds":
        o, m = a.copy(), 6
        for i in range(m):
            j = i if n % 2 else m - 1 - i
            t1, t0 = snap(clamp((p - 0.06 * j) / 0.68)), snap(clamp((q - 0.06 * j) / 0.68))
            x0, x1 = w * i // m, w * (i + 1) // m
            y = int(h * t1) * (1 if i % 2 else -1)
            col = np.vstack([b[:, x0:x1], a[:, x0:x1], b[:, x0:x1]])
            seg = col[h - y : 2 * h - y].copy()
            v = int(h * (t1 - t0) * 0.7)
            o[:, x0:x1] = cv2.blur(seg, (1, v | 1)) if v > 3 else seg
            if 0 < t1 < 1:
                o[:, x0 : x0 + max(2, w // 220)] = o[:, x0 : x0 + max(2, w // 220)] // 2
        return o
    if kind == "liquid":
        yy, xx = grid(h, w)
        f = cv2.GaussianBlur(small(0.3 * noise(h, w, 3, 20 + n % 3) + 0.7 * (xx / w if n % 2 else 1 - yy / h), 4), (0, 0), 0.02 * w / 4)
        f = cv2.resize(f, (w, h), interpolation=cv2.INTER_CUBIC)
        f = (f - f.min()) / (np.ptp(f) + 1e-6)
        k = lerp(-0.06, 1.06, e)
        d = (k - f) * w * 1.1
        o = dark(a, np.clip(1 + d / (0.06 * w), 0, 1), 0.35)
        o = tint(o, np.clip(d + 0.5, 0, 1), accent)
        o = tint(o, np.clip(d - 0.014 * w, 0, 1), primary)
        return mix(o, move(b, 1.1 - 0.1 * e), np.clip(d - 0.032 * w, 0, 1))
    if kind == "cube":
        t = ease(snap(p) * 0.6 + p * 0.4) * np.pi / 2
        d = 1 if n % 2 else -1
        o = np.zeros_like(a)
        o[:] = tuple(int(c * 0.16) for c in primary)
        back = 1 + 0.42 * np.sin(2 * t)
        faces = []
        for img, ang in ((a, -t), (b, np.pi / 2 - t)):
            if np.cos(ang) < 0.02:
                continue
            pts = []
            for ux, uy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                x, z = ux * np.cos(ang) + np.sin(ang), -ux * np.sin(ang) + np.cos(ang)
                f = 2.6 / (2.6 + (back - z))
                pts.append((w / 2 + d * x * w / 2 * f, h / 2 + uy * h / 2 * f))
            if d < 0:
                pts = [pts[1], pts[0], pts[3], pts[2]]
            faces.append((np.cos(ang), img, pts))
        for c, img, pts in sorted(faces, key=lambda x: x[0]):
            o = paste(o, u8(img * (0.35 + 0.65 * c)) if c < 0.995 else img, pts, shade=0)
        return o
    if kind == "stretch":
        o = a if p < 0.5 else b
        f = np.sin(np.pi * p) ** 1.4
        side = (p < 0.5) == bool(n % 2)
        xs = np.linspace(0, 1, w, dtype=np.float32)
        x = xs if side else 1 - xs
        keep = max(0.015, 1 - 1.02 * f)
        src = np.where(x < 1 - keep, (x / max(1e-3, 1 - keep)) ** 3 * 0.02, (x - (1 - keep)) / keep * 0.98 + 0.02)
        src = src if side else 1 - src
        mx = np.repeat((src * (w - 1)).astype(np.float32)[None], h, 0)
        return cv2.remap(o, mx, grid(h, w)[0], cv2.INTER_LINEAR)
    # Film dissolve in linear light: the bright parts of the new shot arrive first.
    A, B = (a.astype(np.float32) / 255) ** 2.2, (b.astype(np.float32) / 255) ** 2.2
    lum = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    m = ease(np.clip(p * 1.5 - 0.5 * (1 - cv2.blur(lum, (9, 9))), 0, 1))[..., None]
    return u8(255 * (A * (1 - m) + B * m) ** (1 / 2.2))


def _edge(w, seed):
    r = np.random.default_rng(40 + seed)
    o = np.zeros(w, np.float32)
    for k, amp in ((5, 1.0), (14, 0.5), (45, 0.22), (160, 0.13)):
        o += np.interp(np.arange(w), np.linspace(0, w, k + 1), r.uniform(-1, 1, k + 1)).astype(np.float32) * amp
    return o / np.abs(o).max()
