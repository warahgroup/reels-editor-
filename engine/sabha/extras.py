"""Images the Brain asks for, and Kunti's captions, hashtags and covers."""
import re
from pathlib import Path

import cv2
import numpy as np
import requests

from .app_client import Job
from .creative import context
from .footage import log_file
from .llm import LLM, NoAI
from .media import probe


def _get(url, out: Path, **kw):
    r = requests.get(url, timeout=120, **kw)
    r.raise_for_status()
    out.write_bytes(r.content)
    return out


def _stock_photo(job, query, out):
    """Pixabay drawings first (often see-through), then Pexels photos. Returns (path, credit)."""
    k = job.keys
    if k.get("PIXABAY_API_KEY"):
        r = requests.get("https://pixabay.com/api/", timeout=30, params={"key": k["PIXABAY_API_KEY"], "q": query[:100], "image_type": "vector", "safesearch": "true", "per_page": 3})
        if r.ok and r.json().get("hits"):
            h = r.json()["hits"][0]
            return _get(h["largeImageURL"], out.with_suffix(".png")), {"text": f"Image by {h['user']} on Pixabay", "url": h["pageURL"]}
    if k.get("PEXELS_API_KEY"):
        r = requests.get("https://api.pexels.com/v1/search", timeout=30, headers={"Authorization": k["PEXELS_API_KEY"]}, params={"query": query, "per_page": 3})
        if r.ok and r.json().get("photos"):
            h = r.json()["photos"][0]
            return _get(h["src"]["large2x"], out.with_suffix(".jpg")), {"text": f"Photo by {h['photographer']} on Pexels", "url": h["url"]}
    return None, None


def _cut_bg(path: Path, out: Path, compute):
    """Leave see-through images alone; cut the background off the rest."""
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise ValueError("unreadable image")
    k = min(1, 900 / max(im.shape[:2]))
    im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    if im.ndim == 3 and im.shape[2] == 4 and (im[..., 3] < 20).mean() > 0.05:
        cv2.imwrite(str(out), im)
        return out
    im = im[..., :3] if im.ndim == 3 else cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    cv2.imwrite(str(out), im)
    m = compute.mask_image(out)
    rgba = np.dstack([im, m])
    ys, xs = np.where(m > 40)
    if len(xs) < 500:
        raise ValueError("nothing to cut out")
    cv2.imwrite(str(out), rgba[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1])
    return out


def gather(job: Job, llm: LLM, compute):
    """Fetch or make the few images the approved ideas need, and stock clips if footage is very short."""
    assets = []
    ideas = [i for i in (job.doc("view_ideas") or {}).get("ideas", []) if i["pick"]]
    f = job.doc("footage")
    short = f["seconds"] < 0.55 * job.doc("voice")["duration"]
    if llm.on:
        try:
            o = llm.ask("lite", f"""Decide which small images this ad needs as stickers over the footage. Only what the approved ideas or the user's instructions call for; often none. Never the brand's own work, people, logos or anything that could look like a false claim.
{context(job, shots=False)}
APPROVED IDEAS: {[(i['title'], i['detail']) for i in ideas]}
Footage is {'far too short for the voiceover; also give "clips": up to 3 searches for neutral background video (place, mood, tools), never finished work that viewers could think is the brand’s' if short else 'enough; "clips" must be []'}.
Return JSON: {{"images":[{{"what":"short name","search":"2 to 4 English words","draw":"full description of one single object, plain white background, no text"}}], "clips":["english search"]}} with at most 4 images.""", check=lambda o: {"images": o.get("images", [])[:4], "clips": o.get("clips", [])[:3]})
        except NoAI:
            o = {"images": [], "clips": []}
        for n, a in enumerate(o["images"]):
            job.agent("brain", "working", f"Getting image {n + 1} of {len(o['images'])}")
            try:
                path, credit = _stock_photo(job, str(a["search"]), job.dir / f"asset{n}")
                made = False
                if not path:
                    path, made = llm.image(str(a["draw"]) + ". One object, centred, plain pure white background, no text.", job.dir / f"asset{n}.png"), True
                if not path:
                    continue
                out = _cut_bg(path, job.dir / f"asset{n}_cut.png", compute)
                assets.append({"id": f"a{n + 1}", "what": str(a["what"])[:80], "file": job.upload(out, "asset"), "credit": credit, "ai": made})
            except (requests.RequestException, ValueError, KeyError) as e:
                job.log("brain", f"Could not get an image for “{a.get('what')}” ({type(e).__name__}).")
        if short and job.keys.get("PEXELS_API_KEY"):
            stock(job, llm, o["clips"], f)
    job.save("assets", assets)
    if assets:
        job.say("brain", "creative", f"{len(assets)} images are ready.", "Ready: " + ", ".join(a["what"] for a in assets))
    return assets


def stock(job, llm, queries, f):
    for q in queries:
        try:
            r = requests.get("https://api.pexels.com/videos/search", timeout=30, headers={"Authorization": job.keys["PEXELS_API_KEY"]}, params={"query": str(q), "orientation": "portrait", "per_page": 2})
            r.raise_for_status()
            for v in r.json().get("videos", [])[:1]:
                files = sorted((x for x in v["video_files"] if (x.get("height") or 0) >= 1200 and x["file_type"] == "video/mp4"), key=lambda x: x["height"])
                if not files:
                    continue
                p = _get(files[0]["link"], job.dir / f"stock_{v['id']}.mp4")
                fid = job.upload(p, "stock", name=f"Pexels: {q}.mp4")
                m = log_file(job, llm, fid)
                job.set_meta(fid, {"credit": {"text": f"Video by {v['user']['name']} on Pexels", "url": v["url"]}})
                for i, x in enumerate(m["shots"]):
                    f["shots"].append({**x, "id": f"st{v['id']}s{i + 1}", "file": fid, "proxy": m["proxy"], "w": m["w"], "h": m["h"], "image": False, "file_dur": m["duration"], "stock": True, "what": "Stock clip: " + x["what"]})
        except (requests.RequestException, KeyError, ValueError) as e:
            job.log("footage", f"Could not get a stock clip for “{q}” ({type(e).__name__}).")
    job.save("footage", f)


def captions(job: Job, llm: LLM, plan):
    """Kunti writes the post text for each reel."""
    k = job.brand["kit"]
    contact = " ".join(x for x in (f"📞 {k['phone']}" if k.get("phone") else "", f"📍 {k['location']}" if k.get("location") else "") if x)
    credits = [a["credit"] for a in job.doc("assets") or [] if a.get("credit")]
    credits += [x["meta"]["credit"] for x in job.files.values() if x["kind"] == "stock" and x["job_id"] == job.id and x["meta"].get("credit")]
    used_ai = any(a.get("ai") for a in job.doc("assets") or [])

    def rule(h):
        tags = [re.sub(r"\W", "", x).lower() for x in [job.brand["name"], (k.get("location") or "").split(",")[-1], *(k.get("about") or "").split(",")[:3]]]
        return {"caption": f"{h['text']}\n\n{k.get('cta') or 'Message us to know more.'}\n{contact}".strip(), "hashtags": ["#" + t for t in dict.fromkeys(tags) if t][:6]}
    out = [rule(h) for h in plan["hooks"]]
    try:
        o = llm.ask("text", f"""Write the Instagram post text for 3 versions of one ad reel. Hooks: {[h['text'] for h in plan['hooks']]}
{context(job, shots=False)}
Each: 2 to 4 short lines in the brand's text language, first line strong on its own, true to the voiceover, ends with how to contact. Then 5 to 8 specific hashtags (place, service, local language), no banned or spammy ones.
Return JSON: {{"posts":[{{"caption":"","hashtags":["#"]}}]}} with exactly 3 posts.""", check=lambda o: o["posts"] if len(o["posts"]) == 3 else (_ for _ in ()).throw(ValueError("need 3 posts")))
        out = [{"caption": str(x["caption"])[:2000], "hashtags": ["#" + re.sub(r"[#\s]", "", str(t)) for t in x["hashtags"]][:10]} for x in o]
    except NoAI:
        pass
    job.save("extras", {"posts": out, "credits": credits, "ai_images": used_ai})
    job.say("writer", "brain", "Captions, hashtags and covers are ready.")
