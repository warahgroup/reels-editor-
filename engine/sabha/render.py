"""Bhima, Nakula and Duryodhana's workshop: fixes shots, moves the camera, grades, mixes and exports."""
import base64
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from . import audio, geometry
from .app_client import Job
from .media import CPUS, FPS, H, SR, W, ff, ff_text, probe, run, sdr

HERE = Path(__file__).resolve().parent.parent
PRE, POST = 0.12, 0.20  # a transition starts a little before the cut and ends a little after
cv2.setNumThreads(max(1, min(4, CPUS)))
fr = lambda t: int(round(t * FPS))
ease = lambda x: x * x * (3 - 2 * x)
out_back = lambda x: 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2


# ---------- Footage Fixer ----------
def fix_key(g, k="in"):
    dur = (g["e"] - g["s"]) * g["speed"]
    return f"{g['shot']}@{g[k]:.2f}+{dur:.2f}"


def needs(plan, segs):
    out = {}
    for g in segs:
        out[fix_key(g)] = (g["shot"], g["in"], (g["e"] - g["s"]) * g["speed"], g["effect"] == "cutout_pop")
        if g.get("second"):
            x = {**g, "in": g["second"]["in"], "speed": g["second"]["speed"], "shot": g["second"]["shot"]}
            out[fix_key(x)] = (x["shot"], x["in"], (g["e"] - g["s"]) * x["speed"], False)
    return out


def fix_shots(job: Job, plan, segs):
    """Trim, steady, clean and brighten each used shot once. All reels share the result."""
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    done = dict(job.doc("fixed") or {})
    todo = {k: v for k, v in needs(plan, segs).items() if k not in done}
    notes = {"steadied": 0, "brightened": 0, "cleaned": 0}
    for n, (k, (sid, t_in, dur, cut)) in enumerate(todo.items()):
        job.agent("fixer", "working", f"Fixing shot {n + 1} of {len(todo)}")
        s = shots[sid]
        meta = job.files[s["file"]]["meta"]
        src = job.fetch(meta["still"] if s["image"] else s["file"])
        info = probe(src)
        a = max(0.0, t_in - 0.5)
        L = min(info["duration"] - a, dur + (t_in - a) + 0.5)
        vf = [sdr(info).rstrip(",")] if sdr(info) else []
        vf.append(f"fps={FPS}")
        vf.append("scale='if(gt(iw,ih),-2,min(iw,1440))':'if(gt(iw,ih),min(ih,2160),-2)':flags=lanczos")
        tmp = job.dir / f"fix{n}.mp4"
        steady = not s["image"] and not cut and s["shake"] > 0.55
        if s["luma"] < 60:
            vf.append("hqdn3d=3:2:5:4")
            notes["cleaned"] += 1
        if s["luma"] < 82 or s["luma"] > 200:
            goal = 98 if s["luma"] < 82 else 178
            g = float(np.clip(np.log(s["luma"] / 255) / np.log(goal / 255), 0.7, 1.7))
            vf.append(f"eq=gamma={g:.3f}:saturation=1.04")
            notes["brightened"] += 1
        if steady:
            trf = job.dir / f"fix{n}.trf"
            try:
                ff_text("-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", src, "-an", "-vf", ",".join([*vf, f"vidstabdetect=shakiness=6:accuracy=12:result={trf}"]), "-f", "null", "-")
                vf += [f"vidstabtransform=input={trf}:smoothing=14:zoom=3:interpol=bicubic"]
                notes["steadied"] += 1
            except Exception:
                job.log("fixer", f"Could not steady one shot ({sid}), so it stays as filmed.")
        if s["sharp"] < 900:
            vf.append("unsharp=5:5:0.45:5:5:0")
        ff("-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", src, "-an", "-vf", ",".join([*vf, "format=yuv420p"]), "-c:v", "libx264", "-crf", 15, "-preset", "veryfast", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", tmp)
        done[k] = {"file": job.upload(tmp, "work"), "in": round(t_in - a, 3)}
        tmp.unlink()
        job.save("fixed", done)
    if todo:
        job.say("fixer", "brain", f"{len(todo)} shots checked.", (", ".join(f"{v} {k}" for k, v in {"steadied": notes["steadied"], "light corrected": notes["brightened"], "cleaned of grain": notes["cleaned"]}.items() if v) or "Nothing needed repair") + f". {len(todo)} shots checked.")
    return done


def make_masks(job: Job, compute, segs):
    """Cut-out masks, made on the small copy and used for both preview and final."""
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    done = dict(job.doc("masks") or {})
    for g in segs:
        if g["effect"] != "cutout_pop" or fix_key(g) in done:
            continue
        s = shots[g["shot"]]
        a = max(0.0, g["in"] - 0.5)
        dur = (g["e"] - g["s"]) * g["speed"] + (g["in"] - a) + 0.5
        out = job.dir / f"mask_{len(done)}.mp4"
        try:
            compute.cutout(job.fetch(s["proxy"]), a, dur, out, bool(s.get("person") or s["faces"]))
            cap = cv2.VideoCapture(str(out))
            cap.set(cv2.CAP_PROP_POS_FRAMES, 10)
            ok, im = cap.read()
            cover = float((im[:, :, 0] > 128).mean()) if ok else 0
            cap.release()
            if not 0.03 < cover < 0.85:  # nothing clear to cut out
                raise ValueError("no clear subject")
            done[fix_key(g)] = {"file": job.upload(out, "work"), "in": round(g["in"] - a, 3)}
        except Exception as e:
            job.log("fixer", f"The cut-out at {g['s']:.1f}s was not clean ({type(e).__name__}), so that shot gets a punch-in instead.")
            g["effect"] = "punch_in"
            g["reason"] = "The cut-out edges were not clean enough on this shot, so it gets a quick zoom instead."
    job.save("masks", done)


# ---------- Reading frames ----------
class Clip:
    """Frames of a file at a given speed, in order. Holds the last frame if the file runs out."""
    def __init__(self, path, t_in, speed, height=None, gray=False):
        i = probe(path)
        w, h = i["w"], i["h"]
        if height and h > height:
            w, h = int(w * height / h), height
        self.w, self.h, self.gray = w // 2 * 2, h // 2 * 2, gray
        self.n = self.w * self.h * (1 if gray else 3)
        # Frames before the clip starts simply repeat the first one.
        self.skip = fr(max(0.0, -t_in) / speed)
        vf = f"setpts=(PTS-STARTPTS)/{speed},fps={FPS},scale={self.w}:{self.h}:flags=bicubic"
        self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-nostdin", "-ss", f"{max(0, t_in):.3f}", "-i", str(path), "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray" if gray else "bgr24", "-"], stdout=subprocess.PIPE)
        self.last, self.k = None, -1

    def get(self, k):
        while self.k < k:
            self.k += 1
            if self.k <= self.skip and self.last is not None:
                continue
            b = self.p.stdout.read(self.n)
            if len(b) == self.n:
                self.last = np.frombuffer(b, np.uint8).reshape((self.h, self.w) if self.gray else (self.h, self.w, 3))
        if self.last is None:
            raise RuntimeError("a clip has no frames")
        return self.last

    def close(self):
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


class Seg:
    """One segment of the timeline: camera move, effect and cut-out."""
    def __init__(self, r, g, start):
        self.r, self.g = r, g
        self.start = start  # timeline second of this reader's first frame
        s = self.shot = r.shots[g["shot"]]
        lead = (g["s"] - start) * g["speed"]
        path, t_in = r.source(g)
        self.clip = Clip(path, t_in - lead, g["speed"], r.src_h)
        self.focus = geometry.focus_path(s, g["in"], (g["e"] - g["s"]) * g["speed"])
        self.second = self.mask = None
        if g.get("second"):
            x = {**g, **{k: g["second"][k] for k in ("shot", "in", "speed")}}
            p2, i2 = r.source(x)
            self.shot2 = r.shots[x["shot"]]
            self.second = Clip(p2, i2 - (g["s"] - start) * x["speed"], x["speed"], r.src_h)
            self.focus2 = geometry.focus_path(self.shot2, x["in"], (g["e"] - g["s"]) * x["speed"])
        if g["effect"] == "cutout_pop":
            m = r.masks.get(fix_key(g))
            if m:
                self.mask = Clip(r.job.fetch(m["file"]), m["in"] - lead, g["speed"], None, True)

    def close(self):
        for c in (self.clip, self.second, self.mask):
            if c:
                c.close()

    def warp(self, img, shot, focus, t, zoom, border=cv2.BORDER_REPLICATE, dx=0.0, scale_about=None):
        x, y, w, h = geometry.crop(img.shape[1], img.shape[0], *focus(max(0, t) * self.g["speed"]), max(1.0, zoom))
        k = self.r.w / (w * img.shape[1])
        M = np.float32([[k, 0, -x * img.shape[1] * k + dx], [0, k, -y * img.shape[0] * k]])
        return cv2.warpAffine(img, M, (self.r.w, self.r.h), flags=cv2.INTER_AREA if k < 0.6 else cv2.INTER_LINEAR if k < 1.02 else cv2.INTER_CUBIC, borderMode=border)

    def frame(self, now):
        g, r = self.g, self.r
        k = fr(now) - fr(self.start)
        img = self.clip.get(k)
        t = now - g["s"]
        d = g["e"] - g["s"]
        p = float(np.clip(t / d, 0, 1))
        fx, z, dx = g["effect"], 1.03, 0.0
        if fx == "slow_zoom_in":
            z = 1.02 + 0.10 * p
        elif fx == "slow_zoom_out":
            z = 1.12 - 0.10 * p
        elif fx == "punch_in":
            z = 1.02 + 0.17 * out_back(min(1, max(0, t) / 0.26)) + 0.03 * p
        elif fx == "beat_pulse":
            b = [x for x in r.beats if x <= now + 0.01]
            z = 1.03 + 0.06 * float(np.exp(-(now - b[-1]) * 7)) if b else 1.04
        elif fx in ("pan_left", "pan_right"):
            z, dx = 1.16, (0.5 - p) * (1 if fx == "pan_left" else -1) * 0.13 * r.w
        elif fx in ("bw", "bw_to_colour"):
            z = 1.02 + 0.08 * p
        if fx == "blur_bg":
            bg = cv2.resize(cv2.GaussianBlur(cv2.resize(self.warp(img, self.shot, self.focus, t, 1.15), (r.w // 8, r.h // 8)), (0, 0), 6), (r.w, r.h)) * 0.55
            hh = int(r.w * img.shape[0] / img.shape[1])
            zz = 1 + 0.05 * p
            top = cv2.warpAffine(img, np.float32([[r.w / img.shape[1] * zz, 0, r.w * (1 - zz) / 2], [0, r.w / img.shape[1] * zz, hh * (1 - zz) / 2]]), (r.w, hh), flags=cv2.INTER_AREA)
            o = bg.astype(np.uint8)
            y = int((r.h - hh) * 0.42)
            o[y : y + hh] = top
            return o
        if fx == "pan_left" or fx == "pan_right":
            lim = 0.065 * r.w
            dx = float(np.clip(dx, -lim, lim))
            o = self.warp(img, self.shot, lambda _: (self.focus(0)[0] - dx / r.w * 0.5, self.focus(0)[1]), t, z)
        else:
            o = self.warp(img, self.shot, self.focus, t, z)
        if self.second is not None:  # the wipe goes from the older picture to the newer one
            old = self.warp(self.second.get(k), self.shot2, self.focus2, t, z)
            x = int(r.w * ease(float(np.clip((p - 0.25) / 0.5, 0, 1))))
            o = o.copy()
            o[:, x:] = old[:, x:]
            if 0 < x < r.w:
                b = max(2, r.w // 135)
                o[:, max(0, x - b) : x + b] = 255
        if self.mask is not None:
            o = self.pop(img, o, t, d, k)
        if fx == "bw" or (g.get("bw") and self.mask is None):
            o = _bw(o, 1)
        elif fx == "bw_to_colour":
            o = _bw(o, 1 - ease(float(np.clip((p - 0.35) / 0.35, 0, 1))))
        return o

    def pop(self, img, plain, t, d, k):
        r = self.r
        m = cv2.resize(self.mask.get(k), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
        a = float(np.clip((t - 0.12) / 0.18, 0, 1)) * float(np.clip((d - t) / 0.12, 0, 1))
        if a <= 0:
            return plain
        z = 1.04 + 0.13 * out_back(min(1.0, max(0.0, t - 0.12) / 0.3))
        fg = self.warp(img, self.shot, self.focus, t, z)
        mk = self.warp(m, self.shot, self.focus, t, z, cv2.BORDER_CONSTANT)
        mk = cv2.GaussianBlur(cv2.erode(mk, np.ones((3, 3), np.uint8)), (0, 0), 1.6 * r.w / 1080)
        ring = max(3, int(9 * r.w / 1080)) | 1
        line = cv2.GaussianBlur(cv2.dilate(mk, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring + 1,) * 2)), (0, 0), 1.0)
        sh = cv2.GaussianBlur(np.roll(cv2.resize(line, (r.w // 4, r.h // 4)), (int(r.h / 4 * 0.012), int(r.w / 4 * 0.012)), (0, 1)), (0, 0), 7 * r.w / 1080)
        sh = cv2.resize(sh, (r.w, r.h)).astype(np.float32)[..., None] / 255
        if self.g.get("bw"):
            fg = _bw(fg, 1)
        bg = r.panel.astype(np.float32) * (1 - 0.45 * sh)
        L = line.astype(np.float32)[..., None] / 255
        M = mk.astype(np.float32)[..., None] / 255
        o = bg * (1 - L) + 255 * L
        o = o * (1 - M) + fg * M
        if a < 1:
            o = o * a + plain * (1 - a)
        return o.clip(0, 255).astype(np.uint8)


def _bw(o, amount):
    if amount <= 0:
        return o
    g = cv2.convertScaleAbs(cv2.cvtColor(o, cv2.COLOR_BGR2GRAY), alpha=1.12, beta=-10)
    g = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    return g if amount >= 1 else cv2.addWeighted(g, amount, o, 1 - amount, 0)


def _shift(o, dx=0.0, dy=0.0, z=1.0):
    h, w = o.shape[:2]
    return cv2.warpAffine(o, np.float32([[z, 0, dx + w * (1 - z) / 2], [0, z, dy + h * (1 - z) / 2]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def transition(kind, a, b, p, accent):
    """Blend outgoing frame a and incoming frame b at progress p (0 to 1)."""
    h, w = a.shape[:2]
    e = ease(p)
    if kind == "whip":
        k = int(w * 0.16 * np.sin(np.pi * p)) | 1
        o = np.where((np.arange(w) < w * (1 - e))[None, :, None], _shift(a, -w * e), _shift(b, w * (1 - e)))
        return cv2.blur(o, (max(1, k), 1))
    if kind == "slide":
        y = int(h * (1 - e))
        o = _shift(a, 0, -h * 0.25 * e)
        o[y:] = b[: h - y]
        return o
    if kind == "zoom":
        if p < 0.5:
            q = p * 2
            o = _shift(a, z=1 + 0.9 * q * q)
        else:
            q = (1 - p) * 2
            o = _shift(b, z=1 + 0.45 * q * q)
        s = 5 * np.sin(np.pi * p) * w / 1080
        return cv2.GaussianBlur(o, (0, 0), s) if s > 0.4 else o
    if kind == "flash":
        o = a if p < 0.35 else b
        g = max(0.0, 1 - abs(p - 0.38) / 0.42) ** 1.4
        return cv2.addWeighted(o, 1 - 0.85 * g, np.full_like(o, 255), 0.85 * g, 0)
    if kind == "wipe":
        o = a.copy()
        lead, tail = int(w * 1.35 * e), int(w * 1.35 * e - w * 0.35)
        if tail > 0:
            o[:, :tail] = b[:, :tail]
        o[:, max(0, tail) : min(w, lead)] = accent
        return o
    return cv2.addWeighted(a, 1 - e, b, e, 0)


# ---------- One reel ----------
def _rgb(hexa):
    n = int(hexa[1:], 16)
    return n >> 16, (n >> 8) & 255, n & 255


def _data_url(path, size):
    """A small PNG for the text layer. SVG logos pass through."""
    p = Path(path)
    if p.suffix.lower() == ".svg":
        return "data:image/svg+xml;base64," + base64.b64encode(p.read_bytes()).decode()
    im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    k = min(1, size / max(im.shape[:2]))
    im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", im)[1].tobytes()).decode()


def caption_lines(v, plan, hook_end):
    """Spread each caption's words over the real spoken word times."""
    out = []
    for p, y in zip(v["phrases"], plan["caption_y"]):
        if p["s"] < hook_end - 0.3:
            continue
        toks, ws = p["text"].split(), v["words"][p["i0"] : p["i1"] + 1]
        if not toks:
            continue
        if len(toks) == len(ws):
            times = [(w["s"], w["e"]) for w in ws]
        else:
            total, x, times = sum(len(t) for t in toks), 0, []
            for t in toks:
                times.append((p["s"] + (p["e"] - p["s"]) * x / total, p["s"] + (p["e"] - p["s"]) * (x + len(t)) / total))
                x += len(t)
        out.append({"s": p["s"], "e": p["e"], "y": y, "words": [{"w": t, "s": round(a, 3), "e": round(b, 3), "hl": i in p["hl"]} for i, (t, (a, b)) in enumerate(zip(toks, times))]})
    return out


class Reel:
    def __init__(self, job: Job, plan, reel, scale=1.0, final=True):
        self.job, self.plan, self.reel, self.scale, self.final = job, plan, reel, scale, final
        self.w, self.h = int(W * scale) // 2 * 2, int(H * scale) // 2 * 2
        self.src_h = None if final else 960
        self.shots = {s["id"]: s for s in job.doc("footage")["shots"]}
        self.fixed, self.masks = job.doc("fixed") or {}, job.doc("masks") or {}
        self.beats = job.doc("music")["beats"]
        self.style = job.doc("style")
        self.off = set(plan.get("off", []))
        hook = plan["hooks"][reel - 1]
        self.segs = [{**hook["seg"], "s": 0.0, "e": plan["segs"][0]["e"], "transition": "cut"}, *plan["segs"][1:]]
        # The end card sits on the best finished-looking shot, blurred.
        last = max(self.shots.values(), key=lambda s: (s["ba"] == "after", s["quality"]))
        self.end = {"id": "end", "s": plan["voice"], "e": plan["total"], "shot": last["id"], "in": last["start"], "speed": 0.6, "effect": "slow_zoom_in", "transition": "cut"}
        r, g, b = _rgb(self.style["palette"]["primary"])
        yy, xx = np.mgrid[0 : self.h, 0 : self.w].astype(np.float32)
        f = 1.12 - 0.5 * np.hypot((xx / self.w - 0.5) * 0.8, yy / self.h - 0.42)
        self.panel = (np.array([b, g, r], np.float32) * f[..., None]).clip(0, 255).astype(np.uint8)
        a = _rgb(self.style["palette"]["accent"])
        self.accent = (a[2], a[1], a[0])
        self.cube = job.dir / f"grade_{reel}_{self.w}.cube"
        write_cube(self.style["grade"], self.cube)

    def source(self, g):
        fx = self.fixed.get(fix_key(g)) if self.final else None
        if fx:
            return self.job.fetch(fx["file"]), fx["in"]
        return self.job.fetch(self.shots[g["shot"]]["proxy"]), g["in"]

    # Text layer
    def props(self):
        p, v, k = self.plan, self.job.doc("voice"), self.job.brand["kit"]
        hook = p["hooks"][self.reel - 1]
        assets = {a["id"]: a for a in self.job.doc("assets") or []}
        over = []
        for o in p["overlays"]:
            x = {q: o.get(q) or "" for q in ("type", "text", "sub")} | {"s": o["s"], "e": o["e"], "y": o["y"]}
            if o.get("asset") in assets:
                x["img"] = _data_url(self.job.fetch(assets[o["asset"]]["file"]), 700)
            over.append(x)
        logo = None
        if k.get("logo"):
            try:
                logo = _data_url(self.job.fetch(k["logo"]), 600)
            except Exception:
                logo = None
        fest = self.job.input.get("festival") or {}
        st = self.style
        return {"total": p["total"], "voice": p["voice"], "style": {"palette": st["palette"], "font": st["font"], "caps": st["caps"]},
                "brand": {"name": self.job.brand["name"], "logo": logo or "", "phone": k.get("phone", ""), "whatsapp": k.get("whatsapp", ""), "location": k.get("location", ""), "cta": k.get("cta", "")},
                "hook": {"text": hook["text"], "y": hook["y"], "e": hook["e"]},
                "captions": {"style": p["captions"]["style"], "lines": caption_lines(v, p, hook["e"])} if p["captions"]["on"] and "captions" not in self.off else None,
                "overlays": over, "bug": "brand" not in self.off, "end": "end" not in self.off,
                "festival": {"name": fest.get("name", ""), "elements": fest.get("elements", "")} if fest.get("on") and "festival" not in self.off else None}

    def frames(self, n0, n1):
        """Finished pictures without text, one per frame, from n0 up to but not including n1."""
        items = [*self.segs, self.end]
        live = {}

        def seg(i, now):
            if i not in live:
                g = items[i]
                live[i] = Seg(self, g, max(now, 0) if now > g["s"] - PRE - 0.01 else g["s"])
            return live[i]
        i = 0
        for n in range(n0, n1):
            t = n / FPS
            while i < len(items) - 1 and t >= items[i]["e"] - 1e-6:
                i += 1
            tr = None
            nx = i + 1 if i + 1 < len(items) else None
            if nx is not None and items[nx]["transition"] != "cut" and t >= items[nx]["s"] - PRE:
                tr = (i, nx)
            elif i and items[i]["transition"] != "cut" and t < items[i]["s"] + POST:
                tr = (i - 1, i)
            if tr:
                a, b = tr
                o = transition(items[b]["transition"], seg(a, t).frame(t), seg(b, t).frame(t), (t - items[b]["s"] + PRE) / (PRE + POST), self.accent)
            else:
                o = seg(i, t).frame(t)
            for k in [k for k in live if k < i - 1 or (k == i - 1 and t > items[i]["s"] + POST)]:
                live.pop(k).close()
            if items[i]["id"] == "end":
                o = cv2.resize(cv2.GaussianBlur(cv2.resize(o, (self.w // 6, self.h // 6)), (0, 0), 5), (self.w, self.h))
            yield o
        for s in live.values():
            s.close()

    def video(self, n0, n1, out: Path, overlay: Path | None, crf=18, preset="medium"):
        g = "null" if "grade" in self.off else f"lut3d='{self.cube}'"
        args = ["ffmpeg", "-loglevel", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{self.w}x{self.h}", "-r", str(FPS), "-i", "-"]
        if overlay:
            args += ["-i", str(overlay), "-filter_complex", f"[0]{g}[b];[b][1]overlay=format=auto:eof_action=pass,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[o]", "-map", "[o]"]
        else:
            args += ["-vf", f"{g},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"]
        args += ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-profile:v", "high", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-r", str(FPS), "-movflags", "+faststart", str(out)]
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for f in self.frames(n0, n1):
                p.stdin.write(f.tobytes())
        except BrokenPipeError:
            pass
        p.stdin.close()
        err = p.stderr.read().decode(errors="replace")
        if p.wait():
            raise RuntimeError("export failed: " + err[-400:])
        return out


def write_cube(g, path, n=17):
    """The brand's grade as a standard .cube file."""
    x = np.linspace(0, 1, n)
    b, gr, r = np.meshgrid(x, x, x, indexing="ij")
    c = np.stack([r, gr, b], -1).reshape(-1, 3)
    c = c + g["warmth"] * np.array([0.09, 0.015, -0.10]) * (4 * c * (1 - c) * 0.5 + 0.5 * c)
    k = g["contrast"] * 1.2
    c = c + k * (c - 0.5) * 4 * c.clip(0, 1) * (1 - c.clip(0, 1))
    lum = c @ np.array([0.2126, 0.7152, 0.0722])
    c = lum[:, None] + (c - lum[:, None]) * (1 + g["saturation"])
    c = c + g["lift"] * 0.25 * (1 - c) ** 2
    c = c * (1 - 0.12 * max(0, g["fade"])) + 0.07 * max(0, g["fade"])
    Path(path).write_text(f"LUT_3D_SIZE {n}\n" + "\n".join("%.5f %.5f %.5f" % tuple(v) for v in c.clip(0, 1)))


# ---------- Text layer and sound ----------
def overlays(jobs, workdir: Path):
    """Draw text layers with Remotion. Many short clips are split over two browsers."""
    if not jobs:
        return
    if len(jobs) > 3 and CPUS >= 4:
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda k: _overlays(jobs[k::2], workdir, 2), range(2)))
    else:
        _overlays(jobs, workdir)


def _overlays(jobs, workdir, share=1):
    f = workdir / f"overlay_{os.getpid()}_{id(jobs)}.json"
    f.write_text(json.dumps({"jobs": jobs, "concurrency": int(os.environ.get("SABHA_OVERLAY_THREADS") or max(1, CPUS // share - (share == 1)))}))
    p = subprocess.run(["node", str(HERE / "overlay/render.mjs"), str(f)], capture_output=True)
    if p.returncode:
        raise RuntimeError("text layer failed: " + p.stderr.decode(errors="replace")[-800:])


def sfx_track(plan, total):
    out = np.zeros(int(total * SR) + 2 * SR, np.float32)
    for x in plan["sfx"]:
        a = audio.sfx(x["kind"]) * audio.db(x["db"])
        i = int(x["t"] * SR)
        out[i : i + len(a)] += a[: len(out) - i]
    return out[: int(total * SR)]


def mix(job: Job, plan, bed="bed"):
    v, m = job.doc("voice"), job.doc("music")
    n = int(plan["total"] * SR)
    out = np.zeros((n, 2), np.float32)
    b = audio.load(job.fetch(m[bed]), mono=False)[:n]
    out[: len(b)] += b
    a = audio.load(job.fetch(v["file"]))[:n]
    out[: len(a)] += a[:, None]
    out += sfx_track(plan, plan["total"])[:n, None]
    return audio.level(out, -14, job.dir / f"lvl_{os.getpid()}.wav", -1.5)


def mux(video, wav, out):
    ff("-i", video, "-i", wav, "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", SR, "-shortest", "-movflags", "+faststart", out)
    return out


# ---------- What the pipeline calls ----------
def previews(job: Job, plan, items):
    """A short, small clip for each plan item, with its sound."""
    todo = [i for i in items if i["e"] - i["s"] > 0.2]
    sc = 0.4
    reels = {n: Reel(job, plan, n, sc, final=False) for n in {i["reel"] for i in todo}}
    props = {n: r.props() for n, r in reels.items()}
    rng = lambda i: (fr(i["s"]), min(fr(i["e"]), fr(plan["total"])))
    overlays([{"props": props[i["reel"]], "from": rng(i)[0], "to": rng(i)[1] - 1, "scale": sc, "out": str(job.dir / f"pv_{i['id']}.mov")} for i in todo], job.dir)
    snd = mix(job, plan)

    def one(i):
        a, b = rng(i)
        v = reels[i["reel"]].video(a, b, job.dir / f"pv_{i['id']}_v.mp4", job.dir / f"pv_{i['id']}.mov", 25, "veryfast")
        w = audio.save(job.dir / f"pv_{i['id']}.wav", snd[int(a / FPS * SR) : int(b / FPS * SR)])
        i["preview"] = job.upload(mux(v, w, job.dir / f"pv_{i['id']}.mp4"), "preview", meta={"item": i["id"]})
    with ThreadPoolExecutor(max(1, min(4, CPUS - 1))) as ex:
        list(ex.map(one, todo))


def sheet(job: Job, plan):
    """One picture holding a small frame of every shot, for the shot list."""
    r = Reel(job, plan, 1, 0.2, final=False)
    cells = []
    for g in r.segs:
        t = g["s"] + (g["e"] - g["s"]) * 0.5
        s = Seg(r, {**g, "effect": "none" if g["effect"] in ("cutout_pop", "before_after") else g["effect"], "second": None}, t)
        cells.append(s.frame(t))
        s.close()
    cells += [np.zeros_like(cells[0])] * (-len(cells) % 10)
    rows = [np.hstack(cells[i : i + 10]) for i in range(0, len(cells), 10)]
    out = job.dir / "sheet.jpg"
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return job.upload(out, "preview")


def teaser_ranges(job: Job, plan, limit=14.5):
    """The hook, then one or two seconds of each kind of element, on whole phrases, then the end card."""
    v = job.doc("voice")
    total, voice = plan["total"], plan["voice"]
    if total <= limit + 1.5:
        return [(0.0, total)]
    whole = lambda t: next(((p["s"], p["e"]) for p in v["phrases"] if p["s"] - 0.05 <= t < p["e"] + 0.05), (t, t + 1.5))
    want, seen = [], set()
    for g in plan["segs"][1:]:
        for k in (g["effect"], g["transition"]):
            if k not in ("none", "cut", "slow_zoom_in", "slow_zoom_out") and k not in seen:
                seen.add(k)
                want.append((g["s"] + 0.3, 0 if g.get("user") else 1 if k == g["effect"] else 3))
    for o in plan["overlays"]:
        if o["type"] not in seen:
            seen.add(o["type"])
            want.append((o["s"] + 0.2, 1))
    for d in job.doc("music")["drops"][:1]:
        want.append((d + 0.1, 0))
    hook = plan["hooks"][0]["e"]
    hook = next((p["e"] for p in v["phrases"] if p["e"] >= hook - 0.4), hook)
    out, left = [(0.0, hook)], limit - hook - 2.2
    for t, _ in sorted(want, key=lambda x: x[1]):
        if t < hook or t > voice - 0.5:
            continue
        a, b = whole(t)
        a, b = min(a, t - 0.5) if a > t - 0.4 else a, min(max(b, t + 1.0), voice)
        a = max(hook, a - 0.1)
        if b - a > 3 or b - a > left or any(a < y and b > x for x, y in out):
            continue
        out.append((a, b))
        left -= b - a
    return [*sorted(out), (voice - 0.15, min(total, voice + 2.1))]


def teaser(job: Job, plan):
    R = Reel(job, plan, 1, 2 / 3)
    rg = [(fr(a), fr(b)) for a, b in teaser_ranges(job, plan)]
    pr = R.props()
    overlays([{"props": pr, "from": a, "to": b - 1, "scale": 2 / 3, "out": str(job.dir / f"tz{i}.mov")} for i, (a, b) in enumerate(rg)], job.dir)
    lst = job.dir / "tz.txt"
    parts = []
    for i, (a, b) in enumerate(rg):
        parts.append(R.video(a, b, job.dir / f"tz{i}.mp4", job.dir / f"tz{i}.mov", 20, "fast"))
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    ff("-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", job.dir / "tz_v.mp4")
    snd = mix(job, plan)
    seg = []
    for a, b in rg:
        x = snd[int(a / FPS * SR) : int(b / FPS * SR)].copy()
        k = min(len(x) // 2, int(0.02 * SR))
        x[:k] *= np.linspace(0, 1, k)[:, None]
        x[-k:] *= np.linspace(1, 0, k)[:, None]
        seg.append(x)
    audio.save(job.dir / "tz.wav", np.concatenate(seg))
    return mux(job.dir / "tz_v.mp4", job.dir / "tz.wav", job.dir / "teaser.mp4"), [(a / FPS, b / FPS) for a, b in rg]


def full(job: Job, plan, reel):
    """One finished reel, the same pictures with the copyright-safe beat, and a cover."""
    R = Reel(job, plan, reel)
    n = fr(plan["total"])
    tag = f"reel{reel}"
    overlays([{"props": R.props(), "from": 0, "to": n - 1, "scale": 1, "out": str(job.dir / f"{tag}.mov")}], job.dir)
    v = R.video(0, n, job.dir / f"{tag}_v.mp4", job.dir / f"{tag}.mov", 18, "medium")
    (job.dir / f"{tag}.mov").unlink()
    audio.save(job.dir / f"{tag}.wav", mix(job, plan))
    audio.save(job.dir / f"{tag}_beat.wav", mix(job, plan, "beat_bed"))
    out = mux(v, job.dir / f"{tag}.wav", job.dir / f"{tag}.mp4")
    beat = mux(v, job.dir / f"{tag}_beat.wav", job.dir / f"{tag}_beat.mp4")
    cover = job.dir / f"{tag}_cover.jpg"
    ff("-ss", f"{min(1.2, plan['hooks'][reel - 1]['e'] * 0.6):.2f}", "-i", out, "-frames:v", 1, "-q:v", 2, cover)
    return out, beat, cover
