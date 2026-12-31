"""Subhadra, the Style Scout: what the sample reels look and move like, saved as the brand's style sheet."""
import re

import cv2
import numpy as np

from .app_client import Job
from .catalog import CAPTIONS, EFFECTS, TRANSITIONS
from .footage import make_proxy, scene_cuts
from .llm import LLM, NoAI
from .media import probe

FONTS = {  # must match overlay/src/fonts.ts
    "poster": "tall heavy condensed poster letters", "modern": "clean bold geometric", "elegant": "high-contrast serif, premium",
    "friendly": "round and warm", "classic": "traditional serif", "hand": "handwritten brush",
}
CAPTION = tuple(CAPTIONS)
TRANS = tuple(k for k in TRANSITIONS if k != "cut")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def default_style(kit):
    c = [x for x in kit.get("colours", []) if HEX.match(str(x))]
    return {"palette": {"primary": c[0] if c else "#F2B632", "accent": c[1] if len(c) > 1 else "#E4572E", "text": "#FFFFFF", "dark": "#14110F"},
            "font": kit.get("font") if kit.get("font") in FONTS else "modern", "caption": "pop", "caps": False, "transitions": ["whip", "zoom", "flash"], "shot_seconds": 1.9,
            "energy": "medium", "grade": {"warmth": 0.08, "contrast": 0.12, "saturation": 0.10, "lift": 0.02, "fade": 0.0}, "look": "Clean and warm with bold captions.", "music": "", "effects": [], "fx": [], "from": "built-in"}


def clean_style(o, base):
    s = {**base, "palette": dict(base["palette"]), "grade": dict(base["grade"])}
    for k, v in (o.get("palette") or {}).items():
        if k in s["palette"] and HEX.match(str(v)):
            s["palette"][k] = v
    if o.get("font") in FONTS:
        s["font"] = o["font"]
    if o.get("caption") in CAPTION:
        s["caption"] = o["caption"]
    s["caps"] = bool(o.get("caps", s["caps"]))
    t = [x for x in o.get("transitions", []) if x in TRANS]
    s["transitions"] = t or s["transitions"]
    s["shot_seconds"] = float(np.clip(float(o.get("shot_seconds") or s["shot_seconds"]), 0.8, 4.0))
    for k, v in (o.get("grade") or {}).items():
        if k in s["grade"]:
            s["grade"][k] = float(np.clip(float(v), -0.5, 0.5))
    for k in ("energy", "look", "music"):
        if o.get(k):
            s[k] = str(o[k])[:600]
    s["fx"] = list(dict.fromkeys(x for x in o.get("fx") or s.get("fx") or [] if x in EFFECTS and x != "none"))[:10]
    s["effects"] = [str(x)[:120] for x in o.get("effects", [])][:12]
    return s


def study(job: Job, llm: LLM):
    kit = job.brand["kit"]
    base = clean_style(job.brand["style"], default_style(kit)) if job.brand.get("style") else default_style(kit)
    clips, pace, cols = [], [], []
    for n, f in enumerate(job.input.get("samples") or []):
        job.agent("style", "working", f"Studying sample reel {n + 1}")
        src = job.fetch(f)
        info = probe(src)
        if not info.get("video"):
            job.log("style", f"“{job.files[f]['name']}” is not a video, so I skipped it.")
            continue
        px = job.dir / f"{f}_s.mp4"
        # Keep the sound: how the cuts sit on the song is part of the style.
        from .media import ff, sdr
        ff("-i", src, "-t", 180, "-vf", f"{sdr(info)}fps=30,scale=-2:640", "-c:v", "libx264", "-crf", 27, "-preset", "veryfast", "-c:a", "aac", "-b:a", "64k", px)
        cuts = scene_cuts(px, probe(px)["duration"], 0.28)
        pace += list(np.diff(cuts))
        clips.append(px)
        cap = cv2.VideoCapture(str(px))
        for t in np.linspace(0.1, 0.9, 6):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * probe(px)["duration"] * 1000)
            ok, im = cap.read()
            if ok:
                hsv = cv2.cvtColor(cv2.resize(im, (64, 114)), cv2.COLOR_BGR2HSV).reshape(-1, 3)
                cols.append(hsv.mean(0))
        cap.release()
    st = dict(base)
    if len(pace) >= 4:  # a single long take says nothing about cutting pace
        st["shot_seconds"] = round(float(np.clip(np.median(pace), 0.9, 3.5)), 2)
    if cols:
        c = np.mean(cols, 0)
        st["grade"] = {**st["grade"], "saturation": round(float(np.clip((c[1] - 95) / 400, -0.15, 0.25)), 3)}
    if clips and llm.on:
        try:
            o = llm.ask("flash", f"""You are a senior reels editor. Study these {len(clips)} sample reels closely, picture and sound, so the style can be rebuilt for a new ad.
Measured median shot length: {st['shot_seconds']} s.
Return JSON:
{{"palette":{{"primary":"#hex main text/highlight colour","accent":"#hex second colour","text":"#hex","dark":"#hex"}},
"font": one of {list(FONTS)} ({FONTS}),
"caption": one of {list(CAPTION)} ({'; '.join(f'{k}: {v}' for k, v in CAPTIONS.items())}),
"caps": true if captions are all capitals,
"transitions": most used first, from {({k: v['help'] for k, v in TRANSITIONS.items() if k != 'cut'})},
"shot_seconds": typical seconds per shot,
"energy":"calm|medium|high",
"grade":{{"warmth":-0.5..0.5,"contrast":-0.5..0.5,"saturation":-0.5..0.5,"lift":-0.5..0.5,"fade":0..0.5}},
"look":"3 sentences: what makes these reels work and what to copy",
"music":"how song and cuts relate, where the voice sits",
"effects":["each effect seen, with when it is used"],
"fx": the closest matches to those effects, most used first, ids from {({k: v['help'] for k, v in EFFECTS.items() if k != 'none'})}}}
Brand colours to respect if the samples do not clash: {kit.get('colours', [])}""", clips, lambda o: clean_style(o, st))
            st = {**o, "from": "samples"}
        except NoAI as e:
            job.log("style", f"Could not watch the samples with Gemini ({e}). I measured their pace and colour only.")
            st["from"] = "measured"
    elif clips:
        st["from"] = "measured"
    if clips or not job.brand.get("style"):
        job.save_brand(style=st)
    job.save("style", st)
    job.say("style", "brain", f"About {st['shot_seconds']} seconds a shot. {st['energy'].capitalize()} energy.", f"{st['look']} Captions: {st['caption']}. Font feel: {st['font']}. Transitions: {', '.join(st['transitions'])}. {st['music']}")
