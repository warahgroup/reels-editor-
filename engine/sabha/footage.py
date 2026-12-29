"""Sahadeva, the Footage Reader: logs every shot and finds what must stay in frame."""
import functools
import re
from pathlib import Path

import cv2
import numpy as np

from .app_client import Job, StopJob
from .llm import LLM, NoAI
from .media import FPS, ff, ff_text, probe, sdr

IMG = (".jpg", ".jpeg", ".png", ".webp", ".heic")


def make_proxy(src: Path, out: Path, info):
    """A small copy that is quick to upload, watch and preview."""
    ff("-i", src, "-an", "-vf", f"{sdr(info)}fps={FPS},scale='if(gt(iw,ih),-2,480)':'if(gt(iw,ih),480,-2)'", "-c:v", "libx264", "-crf", 26, "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", 30, "-movflags", "+faststart", out)
    return out


def scene_cuts(path, dur, thr=0.32):
    t = ff_text("-i", path, "-vf", f"select='gt(scene,{thr})',showinfo", "-f", "null", "-")
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", t)]
    out = [0.0]
    for c in cuts:
        if c - out[-1] > 0.4 and dur - c > 0.4:
            out.append(c)
    return [*out, dur]


@functools.lru_cache(1)
def _faces():
    return cv2.FaceDetectorYN.create(str(Path(__file__).parent / "models/yunet.onnx"), "", (320, 320), 0.75)


def find_faces(img):
    h, w = img.shape[:2]
    k = 480 / max(h, w)
    s = cv2.resize(img, (int(w * k), int(h * k)))
    d = _faces()
    d.setInputSize((s.shape[1], s.shape[0]))
    _, f = d.detect(s)
    out = []
    for r in f if f is not None else []:
        x, y, fw, fh = r[:4] / np.array([s.shape[1], s.shape[0], s.shape[1], s.shape[0]])
        if fw * fh > 0.0008:
            out.append([round(float(v), 4) for v in (x, y, fw, fh)])
    return sorted(out, key=lambda b: -b[2] * b[3])[:4]


def measure(path) -> list[dict]:
    """Four looks a second: light, sharpness, shake, faces and where the detail is."""
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or FPS
    step = max(1, round(fps / 4))
    out, prev, n = [], None, 0
    while cap.grab():
        if n % step in (0, 1):
            ok, img = cap.retrieve()
            if not ok:
                break
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            sm = cv2.resize(g, (160, max(16, int(160 * g.shape[0] / g.shape[1])))).astype(np.float32)
            if n % step == 0:
                lap = np.abs(cv2.Laplacian(sm, cv2.CV_32F))
                ys, xs = np.mgrid[0 : sm.shape[0], 0 : sm.shape[1]]
                wgt = lap**1.5 + 1e-3
                out.append({"t": round(n / fps, 3), "luma": round(float(g.mean()), 1), "sharp": round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1),
                            "faces": find_faces(img), "cx": round(float((xs * wgt).sum() / wgt.sum() / sm.shape[1]), 3), "cy": round(float((ys * wgt).sum() / wgt.sum() / sm.shape[0]), 3), "dx": 0.0, "dy": 0.0})
                prev = sm
            elif prev is not None:  # movement between neighbouring frames: jitter shows as sign changes
                (dx, dy), _ = cv2.phaseCorrelate(prev, sm)
                out[-1]["dx"], out[-1]["dy"] = round(dx / 1.6, 3), round(dy / 1.6, 3)
        n += 1
    cap.release()
    return out


def stats(m, s, e):
    r = [x for x in m if s - 0.01 <= x["t"] <= e] or m[:1]
    d = np.array([[x["dx"], x["dy"]] for x in r])
    # Shake is movement that keeps changing direction; a smooth pan does not count.
    shake = float(np.abs(np.diff(d, axis=0)).mean()) if len(d) > 2 else 0.0
    return {"luma": round(float(np.mean([x["luma"] for x in r])), 1), "sharp": round(float(np.median([x["sharp"] for x in r])), 1), "shake": round(shake, 3),
            "motion": round(float(np.abs(d).mean()), 3), "track": [[x["t"], *(_centre(x))] for x in r], "faces": [[x["t"], *f] for x in r for f in x["faces"][:2]]}


def _centre(x):
    if x["faces"]:
        f = x["faces"][0]
        return round(f[0] + f[2] / 2, 3), round(f[1] + f[3] * 0.8, 3)
    return round(0.5 + (x["cx"] - 0.5) * 0.8, 3), round(0.5 + (x["cy"] - 0.5) * 0.8, 3)


def rule_moments(cuts, meas):
    out = []
    for a, b in zip(cuts, cuts[1:]):
        k = max(1, round((b - a) / 4))
        for i in range(k):
            s, e = a + (b - a) * i / k, a + (b - a) * (i + 1) / k
            st = stats(meas, s, e)
            q = 5 + min(2.0, st["sharp"] / 300) - (2 if st["luma"] < 45 else 0) - min(2, st["shake"] * 2)
            out.append({"start": round(s, 2), "end": round(e, 2), "what": "a shot with people" if st["faces"] else "a shot", "tags": [], "quality": round(q, 1),
                        "hook": round(q + min(2, st["motion"]), 1), "whole": False, "ba": "", "subject": None})
    return out


def read(job: Job, llm: LLM):
    files = list(dict.fromkeys(job.input["footage"]))
    shots, pitches, pairs = [], [], []
    for n, f in enumerate(files):
        job.agent("footage", "working", f"Watching clip {n + 1} of {len(files)}")
        meta = job.files[f].get("meta", {}) if f in job.files else {}
        if not meta.get("shots"):  # clips from past jobs are already logged
            meta = log_file(job, llm, f)
        pitches += meta.get("pitches", [])
        for i, m in enumerate(meta["shots"]):
            shots.append({**m, "id": f"c{n + 1}s{i + 1}", "file": f, "proxy": meta["proxy"], "w": meta["w"], "h": meta["h"], "image": meta.get("image", False), "file_dur": meta["duration"]})
    # The brand's older clips can fill in when this job is short of pictures.
    need = job.doc("voice")["duration"]
    have = sum(s["end"] - s["start"] for s in shots if s["quality"] >= 4)
    library = []
    if have < need:
        for f in job.files.values():
            if f["kind"] == "footage" and f["id"] not in files and f.get("meta", {}).get("shots"):
                m = f["meta"]
                for i, x in enumerate(m["shots"]):
                    if x["quality"] >= 6:
                        library.append({**x, "id": f"lib{len(library) + 1}", "file": f["id"], "proxy": m["proxy"], "w": m["w"], "h": m["h"], "image": m.get("image", False), "file_dur": m["duration"], "library": True})
        library = sorted(library, key=lambda s: -s["quality"])[:20]
    if not shots:
        raise StopJob("I could not read any of the footage files. Please check them and start again.")
    before = [s for s in shots if s["ba"] == "before"]
    after = [s for s in shots if s["ba"] == "after"]
    if before and after:
        pairs = [[before[0]["id"], max(after, key=lambda s: s["quality"])["id"]]]
    job.save("footage", {"shots": shots + library, "pitches": pitches[:12], "before_after": pairs, "seconds": round(have, 1)})
    if have < need:
        job.say("footage", "brain", "We are short of footage.", f"There are about {have:.0f} seconds of usable footage for a {need:.0f} second voiceover. " + (f"I found {len(library)} shots from this brand's older clips. " if library else "") + "Some shots will be reused with a different zoom. More footage would make a better reel.")
    else:
        job.say("footage", "brain", f"{len(shots)} good moments logged.", "Best moments: " + "; ".join(f"{s['id']} {s['what']}" for s in sorted(shots, key=lambda s: -s["hook"])[:6]))


def log_file(job, llm, f):
    src = job.fetch(f)
    name = job.files[f]["name"]
    if src.suffix.lower() in IMG:
        still = job.dir / f"{f}_still.mp4"
        try:
            ff("-loop", 1, "-i", src, "-t", 6, "-r", FPS, "-vf", "scale='min(2160,iw)':-2,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", 14, still)
        except Exception:
            raise StopJob(f"I could not open the picture “{name}”. Save it as JPG and add it again.")
        big, image = still, True
    else:
        big, image = src, False
    try:
        info = probe(big)
    except Exception:
        info = {}
    if not info.get("video") or info["duration"] < 0.4:
        raise StopJob(f"I could not open “{name}” as a video. Save it as MP4 and start a new job.")
    px = make_proxy(big, job.dir / f"{f}_proxy.mp4", info)
    meas = measure(px)
    cuts = scene_cuts(px, info["duration"])
    moments, pitches = None, []
    if llm.on:
        def check(o):
            ok = []
            for m in o["moments"]:
                s, e = max(0.0, float(m["start"])), min(info["duration"], float(m["end"]))
                if e - s < 0.5:
                    continue
                b = m.get("box")
                sub = None
                if isinstance(b, list) and len(b) == 4 and b[2] > b[0] and b[3] > b[1]:
                    sub = [round(b[1] / 1000, 3), round(b[0] / 1000, 3), round((b[3] - b[1]) / 1000, 3), round((b[2] - b[0]) / 1000, 3)]
                ok.append({"start": round(s, 2), "end": round(e, 2), "what": str(m["what"])[:200], "tags": [str(t)[:30] for t in m.get("tags", [])][:6], "quality": float(m.get("quality", 5)),
                           "hook": float(m.get("hook", 5)), "whole": bool(m.get("show_whole")), "ba": m.get("before_after") if m.get("before_after") in ("before", "after") else "", "subject": sub, "person": bool(m.get("person"))})
            if not ok:
                raise ValueError("no usable moments")
            return {**o, "moments": ok}
        try:
            o = llm.ask("flash", f"""You log raw footage for a reels editor. The clip is {info['duration']:.1f} seconds, {info['w']}x{info['h']}. It will be cropped to 9:16.
List every usable moment (1 to 8 seconds each, may touch, in time order; split long takes where the action changes). For each:
start, end (seconds, one decimal), what (what happens, concrete, max 20 words), tags, quality 0-10 (steady, sharp, well lit), hook 0-10 (would it stop a scroller), person (true if a person is the main subject), box: the thing that must stay in frame as [ymin,xmin,ymax,xmax] 0-1000, show_whole: true only if cropping the sides would ruin it (a wide artwork, a full room), before_after: "before" or "after" only if the clip truly shows the same thing before work or finished after work, else "".
Also "pitches": up to 5 editing ideas this footage makes possible.
The user's note for this job: {job.input.get('prompt', '')[:800]}
Return JSON: {{"moments":[{{"start":0,"end":2,"what":"","tags":[],"quality":7,"hook":5,"person":false,"box":[0,0,1000,1000],"show_whole":false,"before_after":""}}],"pitches":[]}}""", [px], check)
            moments, pitches = o["moments"], [str(p)[:300] for p in o.get("pitches", [])]
        except NoAI as e:
            job.log("footage", f"Could not watch “{name}” with Gemini ({e}). I logged it by light, sharpness and movement only.")
    moments = moments or rule_moments(cuts, meas)
    for m in moments:
        m.update(stats(meas, m["start"], m["end"]))
        m["cuts"] = [c for c in cuts if m["start"] + 0.3 < c < m["end"] - 0.3]
        if m["subject"] and not m["faces"]:
            x, y, w, h = m["subject"]
            m["track"] = [[t, round(x + w / 2, 3), round(y + h / 2, 3)] for t, *_ in m["track"]]
    meta = {"proxy": job.upload(px, "proxy"), "duration": round(info["duration"], 3), "w": info["w"], "h": info["h"], "image": image, "shots": moments, "pitches": pitches}
    if image:
        meta["still"] = job.upload(big, "work")
    job.set_meta(f, meta)
    return meta
