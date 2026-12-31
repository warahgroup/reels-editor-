"""Bhima, Nakula and Duryodhana's workshop: fixes shots, moves the camera, grades, mixes and exports."""
import base64
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from . import audio, fx
from .app_client import Job
from .catalog import EFFECTS, ENDS, HOOKS, TRANSITIONS, needs_mask
from .media import CPUS, FPS, H, SR, W, ff, ff_text, probe, sdr
from .scene import Seg, extras, fix_key

HERE = Path(__file__).resolve().parent.parent
cv2.setNumThreads(max(1, min(4, CPUS)))
fr = lambda t: int(round(t * FPS))


# ---------- Footage Fixer ----------
def needs(plan, segs):
    out = {}
    for g in segs:
        out[fix_key(g)] = (g["shot"], g["in"], (g["e"] - g["s"]) * g["speed"], g.get("cut", False))
        for x in extras(g):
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
        vf.append(f"fps={60 if info['fps'] > 45 else FPS}")  # extra frames make slow motion truly smooth
        vf.append("scale='if(gt(iw,ih),-2,min(iw,1440))':'if(gt(iw,ih),min(ih,2160),-2)':flags=lanczos")
        tmp = job.dir / f"fix{n}.mp4"
        steady = not s["image"] and not cut and s["shake"] > 0.55
        if s["luma"] < 60:
            # Looks at the frames before and after, so grain goes and detail stays.
            vf.append("fftdnoiz=sigma=5:amount=0.9:block=32:overlap=0.5:prev=1:next=1")
            notes["cleaned"] += 1
        if s["luma"] < 92 or s["luma"] > 190:
            notes["brightened"] += 1  # done area by area while drawing, see fx.relight
        if steady:
            trf = job.dir / f"fix{n}.trf"
            try:
                ff_text("-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", src, "-an", "-vf", ",".join([*vf, f"vidstabdetect=shakiness=8:accuracy=15:result={trf}"]), "-f", "null", "-")
                vf += [f"vidstabtransform=input={trf}:smoothing=24:optzoom=1:zoom=1:interpol=bicubic"]
                notes["steadied"] += 1
            except Exception:
                job.log("fixer", f"Could not steady one shot ({sid}), so it stays as filmed.")
        if s["sharp"] < 900:
            vf.append("cas=0.5")  # sharpens soft areas, leaves edges alone, so no halos
        ff("-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", src, "-an", "-vf", ",".join([*vf, "format=yuv420p"]), "-c:v", "libx264", "-crf", 15, "-preset", "veryfast", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", tmp)
        done[k] = {"file": job.upload(tmp, "work"), "in": round(t_in - a, 3)}
        tmp.unlink()
        job.save("fixed", done)
    if todo:
        job.say("fixer", "brain", f"{len(todo)} shots checked.", (", ".join(f"{v} {k}" for k, v in {"steadied": notes["steadied"], "light corrected": notes["brightened"], "cleaned of grain": notes["cleaned"]}.items() if v) or "Nothing needed repair") + f". {len(todo)} shots checked.")
    return done


def make_masks(job: Job, compute, plan):
    """Cut-out masks for every shot that needs one, made on the small copy and used for both preview and final."""
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    done = dict(job.doc("masks") or {})
    segs = plan["segs"]
    pairs = [(h["seg"], segs[1] if len(segs) > 1 else None) for h in plan["hooks"]] + list(zip(segs[1:], [*segs[2:], None]))
    for g, nxt in pairs:
        if not needs_mask(g, nxt):
            continue
        g["cut"] = True  # a steadied copy would no longer line up with the mask
        if fix_key(g) in done:
            continue
        s = shots[g["shot"]]
        a = max(0.0, g["in"] - 0.5)
        dur = (g["e"] - g["s"]) * g["speed"] + (g["in"] - a) + 0.5
        out = job.dir / f"mask_{len(done)}.mp4"
        try:
            compute.cutout(job.fetch(s["proxy"]), a, dur, out, bool(s.get("person") or s["faces"]))
            cap = cv2.VideoCapture(str(out))
            covers = []
            for n in (4, 14, 28):
                cap.set(cv2.CAP_PROP_POS_FRAMES, n)
                ok, im = cap.read()
                if ok:
                    covers.append(float((im[:, :, 0] > 128).mean()))
            cap.release()
            if not covers or not 0.03 < min(covers) or max(covers) > 0.85:  # nothing clear to cut out
                raise ValueError("no clear subject")
            done[fix_key(g)] = {"file": job.upload(out, "work"), "in": round(g["in"] - a, 3)}
        except Exception as e:
            job.log("fixer", f"The cut-out at {g['s']:.1f}s was not clean ({type(e).__name__}), so that shot gets something simpler.")
            g.pop("cut", None)
            if EFFECTS[g["effect"]].get("mask"):
                g["effect"] = EFFECTS[g["effect"]].get("fallback", "punch_in")
                g["reason"] = "The cut-out edges were not clean enough on this shot, so it gets a simpler effect instead."
            if nxt and TRANSITIONS[nxt["transition"]].get("mask"):
                nxt["transition"] = TRANSITIONS[nxt["transition"]].get("fallback", "zoom")
    job.save("masks", done)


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
        self.beats, self.downs = job.doc("music")["beats"], job.doc("music").get("down") or []
        self.style = job.doc("style")
        self.off = set(plan.get("off", []))
        hook = plan["hooks"][reel - 1]
        self.segs = [{**hook["seg"], "s": 0.0, "e": plan["segs"][0]["e"], "transition": "cut"}, *plan["segs"][1:]]
        # The end card sits on the best finished-looking shot, blurred.
        last = max(self.shots.values(), key=lambda s: (s["ba"] == "after", s["quality"]))
        self.end = {"id": "end", "s": plan["voice"], "e": plan["total"], "shot": last["id"], "in": last["start"], "speed": 0.6, "effect": "slow_zoom_in", "transition": "cut", "reason": ""}
        self.primary, self.accent, self.dark = (tuple(reversed(_rgb(self.style["palette"][k]))) for k in ("primary", "accent", "dark"))
        self.titles, self.looks = {}, {}
        self.cube = job.dir / f"grade_{reel}_{self.w}.cube"
        write_cube(self.style["grade"], self.cube)

    def source(self, g):
        fx = self.fixed.get(fix_key(g)) if self.final else None
        if fx:
            return self.job.fetch(fx["file"]), fx["in"]
        return self.job.fetch(self.shots[g["shot"]]["proxy"]), g["in"]

    # Shot matching
    def dim(self, sid):
        """Too dark or too bright as filmed, so it is relit area by area."""
        return "grade" not in self.off and not 92 <= self.shots[sid].get("luma", 120) <= 190

    def cast(self, sid):
        """How far this shot's greys lean to blue or red."""
        if sid not in self.looks:
            s = self.shots[sid]
            cap = cv2.VideoCapture(str(self.job.fetch(s["proxy"])))
            v = []
            for q in (0.2, 0.5, 0.8):
                cap.set(cv2.CAP_PROP_POS_MSEC, (s["start"] + (s["end"] - s["start"]) * q) * 1000)
                ok, im = cap.read()
                if ok:
                    x = cv2.resize(im, (48, 48), interpolation=cv2.INTER_AREA).reshape(-1, 3).astype(np.float32) + 1
                    lum, sat = x.mean(1), x.max(1) - x.min(1)
                    grey = x[(lum > 40) & (lum < 235) & (sat < np.quantile(sat, 0.4) + 6)]
                    if len(grey) > 60:
                        v.append(np.log(grey / grey[:, 1:2]).mean(0))
            cap.release()
            self.looks[sid] = np.median(v, 0) if v else np.zeros(3)
        return self.looks[sid]

    def match(self, sid):
        """A gentle colour correction that brings every shot to the same white, so cuts do not change colour."""
        if "grade" in self.off or self.shots[sid].get("image"):
            return None
        base = np.median([self.cast(g["shot"]) for g in self.segs], 0) * 0.55  # keep some of the place's own light
        gain = np.exp(np.clip((base - self.cast(sid)) * 0.6, -0.11, 0.11))
        gain = gain / gain.mean()
        if np.abs(gain - 1).max() < 0.012:
            return None
        return (np.arange(256)[:, None] * gain).clip(0, 255).astype(np.uint8)[:, None, :]

    # Words that stand behind people are drawn once as pictures, with the same fonts as the text layer
    def title_jobs(self, workdir):
        out = []
        for g in self.segs:
            t = g.get("text")
            if g["effect"] == "text_behind" and t and t not in self.titles:
                self.titles[t] = workdir / f"title_{self.reel}_{self.w}_{len(self.titles)}.png"
                out.append({"still": True, "props": {"text": t, "font": self.style["font"]}, "scale": self.scale, "out": str(self.titles[t])})
        return out

    def title(self, g):
        p = self.titles.get(g.get("text"))
        if isinstance(p, Path):
            im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED) if p.exists() else None
            if im is not None:
                a = im[..., 3]
                ys = np.where(a.max(1) > 10)[0]
                im = a[max(0, ys[0] - 4) : ys[-1] + 5] if len(ys) else None
            p = self.titles[g["text"]] = im
        return p

    # Text layer
    def follow(self, o):
        """Track the subject under a pointer, frame by frame, in finished-picture pixels."""
        g = next((g for g in self.segs if g["s"] <= o["s"] + 0.05 < g["e"]), None)
        if g is None or g["effect"] in ("burst", "split", "collage", "card_3d", "blur_bg", "cutout_pop"):
            return None
        end = min(o["e"], g["e"])
        seg = Seg(self, g, o["s"])
        try:
            pts = prev = None
            out = []
            for n in range(fr(end - o["s"]) + 1):
                t = o["s"] + n / FPS - g["s"]
                im = seg.main.clip.get(seg.main.source(t)[0])
                k = 540 / max(im.shape[:2])
                small = cv2.cvtColor(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
                sh, sw = small.shape
                if pts is None:
                    sub = seg.main.shot.get("subject")
                    cx, cy = (sub[0] + sub[2] / 2, sub[1] + sub[3] * 0.4) if sub else seg.main.focus(max(0, t) * g["speed"])
                    at = np.array([cx * sw, cy * sh])
                    box = np.zeros_like(small)
                    cv2.circle(box, (int(at[0]), int(at[1])), int(0.16 * min(sw, sh)), 255, -1)
                    pts = cv2.goodFeaturesToTrack(small, 40, 0.01, 5, mask=box)
                elif pts is not None and len(pts) >= 4:
                    q, ok, _ = cv2.calcOpticalFlowPyrLK(prev, small, pts, None, winSize=(21, 21), maxLevel=3)
                    ok = ok.ravel() == 1
                    if ok.sum() >= 4:
                        at = at + np.median((q - pts)[ok].reshape(-1, 2), 0)
                        pts = q[ok]
                prev = small
                if pts is None:
                    pts = np.zeros((0, 1, 2), np.float32)
                M = seg.main.matrix(im.shape[1], im.shape[0], t, *seg.camera(t))
                x, y = M[:2] @ np.array([at[0] / k, at[1] / k, 1])
                out.append([float(np.clip(x / self.w * W, 90, W - 90)), float(np.clip(y / self.h * H, 300, 1500))])
        finally:
            seg.close()
        a = np.array(out)
        ker = np.ones(5) / 5
        if len(a) > 6:
            a = np.stack([np.convolve(np.pad(a[:, i], 2, "edge"), ker, "valid") for i in (0, 1)], 1)
        return [[round(float(x)), round(float(y))] for x, y in a]

    def props(self):
        p, v, k = self.plan, self.job.doc("voice"), self.job.brand["kit"]
        hook = p["hooks"][self.reel - 1]
        assets = {a["id"]: a for a in self.job.doc("assets") or []}
        lines = caption_lines(v, p, hook["e"])
        lang = str(k.get("text_lang", "english")).lower()
        over = []
        for o in p["overlays"]:
            x = {q: o.get(q) or "" for q in ("type", "text", "sub")} | {"s": o["s"], "e": o["e"], "y": o["y"]}
            if o.get("asset") in assets:
                x["img"] = _data_url(self.job.fetch(assets[o["asset"]]["file"]), 700)
            if o["type"] == "kinetic":
                x["words"] = [w for l in caption_lines(v, p, 0) for w in l["words"] if w["s"] > o["s"] - 0.12 and w["s"] < o["e"] - 0.1]
                if not x["words"]:
                    continue
                lines = [l for l in lines if l["e"] <= o["s"] + 0.05 or l["s"] >= o["e"] - 0.25]
            if o["type"] == "callout":
                x["path"] = self.follow(o)
                if not x["path"]:
                    x["type"] = "label"
            over.append(x)
        for g in self.segs:
            if g["effect"] == "before_after" and g.get("second"):
                over.append({"type": "compare", "text": {"tamil": "முன்", "hindi": "पहले"}.get(lang, "Before"), "sub": {"tamil": "பின்", "hindi": "बाद में"}.get(lang, "After"), "s": g["s"], "e": g["e"], "y": 330})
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
                "hook": {"text": hook["text"], "y": hook["y"], "e": hook["e"], "design": hook.get("design") if hook.get("design") in HOOKS else "plate"},
                "captions": {"style": p["captions"]["style"], "lines": lines} if p["captions"]["on"] and "captions" not in self.off else None,
                "overlays": over, "bug": "brand" not in self.off, "end": "end" not in self.off, "endDesign": hook.get("end_design") if hook.get("end_design") in ENDS else "classic",
                "festival": {"name": fest.get("name", ""), "elements": fest.get("elements", "")} if fest.get("on") and "festival" not in self.off else None}

    def frames(self, n0, n1):
        """Finished pictures without text, one per frame, from n0 up to but not including n1."""
        items = [*self.segs, self.end]
        live = {}

        def seg(i, now):
            if i not in live:
                live[i] = Seg(self, items[i], max(now, 0), i)
            return live[i]
        edge = lambda i: (TRANSITIONS[items[i]["transition"]]["pre"], TRANSITIONS[items[i]["transition"]]["post"])
        i = 0
        for n in range(n0, n1):
            t = n / FPS
            while i < len(items) - 1 and t >= items[i]["e"] - 1e-6:
                i += 1
            tr = None
            nx = i + 1 if i + 1 < len(items) else None
            if nx is not None and items[nx]["transition"] != "cut" and t >= items[nx]["s"] - edge(nx)[0]:
                tr = (i, nx)
            elif i and items[i]["transition"] != "cut" and t < items[i]["s"] + edge(i)[1]:
                tr = (i - 1, i)
            if tr:
                a, b = tr
                kind, (pre, post) = items[b]["transition"], edge(b)
                sa, sb = seg(a, t), seg(b, t)
                A = sa.frame(t, bool(TRANSITIONS[kind].get("mask")))
                o = fx.transition(kind, A, sb.frame(t), (t - items[b]["s"] + pre) / (pre + post), dp=1 / FPS / (pre + post), primary=self.primary, accent=self.accent,
                                  n=b, ma=sa.last, at_a=sa.main.at(t - items[a]["s"]), at_b=sb.main.at(t - items[b]["s"]))
            else:
                o = seg(i, t).frame(t)
                s = t - items[i]["s"]
                if 0 < i < len(items) - 1 and s < 0.17 and items[i]["transition"] == "cut" and items[i]["effect"] not in ("punch_in", "shake", "burst", "split", "collage", "card_3d"):
                    o = fx.move(o, 1 + 0.045 * (1 - s / 0.17) ** 3, at=live[i].main.at(s))  # a straight cut settles instead of just appearing
            back = max(edge(i)[1], 0.01)
            for k in [k for k in live if k < i - 1 or (k == i - 1 and t > items[i]["s"] + back)]:
                live.pop(k).close()
            if items[i]["id"] == "end":
                o = cv2.resize(cv2.GaussianBlur(cv2.resize(o, (self.w // 6, self.h // 6)), (0, 0), 5), (self.w, self.h))
            elif "grade" not in self.off:
                o = fx.grain(fx.vignette(o, 0.15), n, 2.6)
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


def write_cube(g, path, n=33):
    """The brand's grade as a standard .cube file: a film curve, tinted shadows, and skin kept natural."""
    x = np.linspace(0, 1, n)
    b, gr, r = np.meshgrid(x, x, x, indexing="ij")
    src = np.stack([r, gr, b], -1).reshape(-1, 3)
    c = src + g["warmth"] * np.array([0.09, 0.015, -0.10]) * (4 * src * (1 - src) * 0.5 + 0.5 * src)
    k = g["contrast"] * 1.2
    c = c + k * (c - 0.5) * 4 * c.clip(0, 1) * (1 - c.clip(0, 1))
    lum = c @ np.array([0.2126, 0.7152, 0.0722])
    # Weak colours gain more than strong ones, so nothing turns to neon.
    sat = (c.max(1) - c.min(1)).clip(0, 1)
    c = lum[:, None] + (c - lum[:, None]) * (1 + g["saturation"] * (1.35 - 0.8 * sat))[:, None]
    # Shadows lean cool and highlights warm by a hair, which separates people from backgrounds.
    lo, hi = (1 - lum.clip(0, 1)) ** 3, lum.clip(0, 1) ** 2
    c = c + 0.35 * (0.05 + abs(g["contrast"])) * (lo[:, None] * np.array([-0.035, 0.004, 0.045]) + hi[:, None] * np.array([0.03, 0.012, -0.03]))
    c = c + g["lift"] * 0.25 * (1 - c) ** 2
    c = c * (1 - 0.12 * max(0, g["fade"])) + 0.07 * max(0, g["fade"])
    # Skin: orange hues of medium strength keep most of their own colour and only take the new brightness.
    mx, mn = src.max(1), src.min(1)
    d = np.maximum(mx - mn, 1e-6)
    hue = np.where(mx == src[:, 0], (src[:, 1] - src[:, 2]) / d * 60, 999)
    s = d / np.maximum(mx, 1e-6)
    skin = np.exp(-(((hue - 23) / 13) ** 2)) * np.clip((s - 0.12) / 0.1, 0, 1) * np.clip((0.75 - s) / 0.15, 0, 1) * np.clip((mx - 0.15) / 0.15, 0, 1)
    want = src * (np.maximum(c @ np.array([0.2126, 0.7152, 0.0722]), 0) / np.maximum(src @ np.array([0.2126, 0.7152, 0.0722]), 1e-4))[:, None]
    c = c + (want - c) * (0.6 * skin)[:, None]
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
    """All sound effects in stereo. The same sound never plays twice in exactly the same way."""
    out = np.zeros((int(total * SR) + 3 * SR, 2), np.float32)
    for n, x in enumerate(plan["sfx"]):
        a = audio.sfx_stereo(x["kind"], n) * audio.db(x["db"])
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
    out += sfx_track(plan, plan["total"])[:n]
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
    overlays([x for r in reels.values() for x in r.title_jobs(job.dir)] + [{"props": props[i["reel"]], "from": rng(i)[0], "to": rng(i)[1] - 1, "scale": sc, "out": str(job.dir / f"pv_{i['id']}.mov")} for i in todo], job.dir)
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
        s = Seg(r, {**g, "effect": "none" if EFFECTS[g["effect"]].get("mask") or EFFECTS[g["effect"]].get("more") else g["effect"], "second": None, "more": None}, t)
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
    overlays(R.title_jobs(job.dir) + [{"props": pr, "from": a, "to": b - 1, "scale": 2 / 3, "out": str(job.dir / f"tz{i}.mov")} for i, (a, b) in enumerate(rg)], job.dir)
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
    overlays(R.title_jobs(job.dir) + [{"props": R.props(), "from": 0, "to": n - 1, "scale": 1, "out": str(job.dir / f"{tag}.mov")}], job.dir)
    v = R.video(0, n, job.dir / f"{tag}_v.mp4", job.dir / f"{tag}.mov", 18, "medium")
    (job.dir / f"{tag}.mov").unlink()
    audio.save(job.dir / f"{tag}.wav", mix(job, plan))
    audio.save(job.dir / f"{tag}_beat.wav", mix(job, plan, "beat_bed"))
    out = mux(v, job.dir / f"{tag}.wav", job.dir / f"{tag}.mp4")
    beat = mux(v, job.dir / f"{tag}_beat.wav", job.dir / f"{tag}_beat.mp4")
    cover = job.dir / f"{tag}_cover.jpg"
    ff("-ss", f"{min(1.2, plan['hooks'][reel - 1]['e'] * 0.6):.2f}", "-i", out, "-frames:v", 1, "-q:v", 2, cover)
    return out, beat, cover
