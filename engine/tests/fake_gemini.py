"""A stand-in for Gemini and OpenRouter, for tests. It answers in the shapes the real ones are asked for,
and misbehaves on purpose: a 503, an answer that is not JSON, a plan with an unknown shot, and one weak ad score.

python tests/fake_gemini.py   ->  http://127.0.0.1:8901
"""
import json
import re
from collections import Counter

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
seen = Counter()


def answer(p: str):
    def n(kind):
        seen[kind] += 1
        return seen[kind]
    if "dialogue editor" in p:
        n("voice")
        return {"fixes": [], "cuts": [], "questions": [], "language": "en"}
    if "Listen to this song" in p:
        n("song")
        return {"vocals": False, "mood": "bright and quick", "fit": 8, "line": {"text": "", "start": 0, "end": 0}, "best_start": 2.0, "why": "It has clear beats."}
    if "supervise sound" in p:
        return {"ok": n("sound") > 1, "who": "music", "short": "Music a little lower", "full": "The music hides two words.", "change": {"music_louder_db": -2}}
    if "wants changes" in p:
        n("audio_feedback")
        return {"music_louder_db": -3}
    if "senior reels editor" in p:
        n("style")
        return {"palette": {"primary": "#F7B7C5", "accent": "#7A2E3A", "text": "#FFFFFF", "dark": "#24140f"}, "font": "poster", "caption": "karaoke", "caps": True, "transitions": ["whip", "zoom", "flash"], "shot_seconds": 1.4,
                "energy": "high", "grade": {"warmth": 0.1, "contrast": 0.1, "saturation": 0.1, "lift": 0, "fade": 0}, "look": "Fast cuts and big words.", "music": "Cuts land on beats.", "effects": ["punch in on drops"]}
    if "log raw footage" in p:
        n("footage")
        d = float(re.search(r"The clip is ([\d.]+) seconds", p)[1])
        step = max(1.2, min(3.0, d / 3))
        ms, t = [], 0.0
        while t + 1 < d and len(ms) < 6:
            ms.append({"start": round(t, 1), "end": round(min(d, t + step), 1), "what": f"Hands work in a bowl, part {len(ms) + 1}", "tags": ["hands"], "quality": 8, "hook": 9 - len(ms), "person": False, "box": [200, 150, 850, 850], "show_whole": False, "before_after": ""})
            t += step
        return {"moments": ms, "pitches": ["Start on the pour"]}
    if "Seven editors discuss" in p:
        n("discuss")
        who = re.findall(r"(\w+) = \w+, ", p)
        return {"talk": [{"who": who[i % len(who)], "short": "The opening must be quick", "full": "The first shot should move at once."} for i in range(8)],
                "brief": {"message": "Custom cakes made by hand", "audience": "families", "offer": "20% off before Sunday", "tone": "warm", "strengths": ["close hands"], "risks": [], "facts": ["899 rupees"]}}
    if "You are Karna" in p:
        n("ideas")
        return {"ideas": [{"title": f"Idea {i}", "detail": "Punch in on the bowl on a big beat"} for i in range(10)]}
    if "answers each idea" in p:
        n("judge_ideas")
        return {"ideas": [{"title": f"Idea {i}", "detail": "Punch in on the bowl on a big beat", "possible": i != 3, "why": "The shot is sharp enough.", "by": "fixer", "pick": i < 6} for i in range(10)]}
    if "small images this ad needs" in p:
        n("assets")
        return {"images": [{"what": "wax seal", "search": "red wax seal", "draw": "a red wax seal"}], "clips": []}
    if "Make the exact visual plan" in p:
        k = n("plan")
        shots = list(dict.fromkeys(re.findall(r"\b(f\d+s\d+|\w+s\d+)\b(?=[ :|])", p[: p.index("TIME SLOTS")]))) or ["none"]
        slots = re.findall(r"^(v\d+) ([\d.]+)-([\d.]+)", p, re.M)
        if k == 1:
            shots = ["not_a_shot"]  # the engine must ask again
        fx = ["punch_in", "none", "slow_zoom_in", "cutout_pop", "beat_pulse", "tilt"]
        end = float(slots[-1][2])
        return {"summary": "Quick start, then the work, then the offer.", "segments": [{"slot": s, "shot": shots[i % len(shots)], "offset": None, "effect": fx[i % len(fx)], "second": None, "bw": i == 2, "transition": "whip" if i % 4 == 3 else "cut", "reason": "The hands match the words."} for i, (s, *_) in enumerate(slots)],
                "hooks": [{"reel": r, "type": "Question", "text": t, "shot": shots[r % len(shots)], "effect": "punch_in", "reason": "It stops the scroll."} for r, t in ((1, "A cake to remember"), (2, "Made by hand, not machines"), (3, "20% off before Sunday"))],
                "overlays": [{"type": "badge", "s": end * 0.55, "e": end * 0.55 + 1.8, "text": "₹899", "sub": "one kilo", "asset": None, "reason": "The price is spoken here."}, {"type": "keyword", "s": end * 0.8, "e": end * 0.8 + 1.4, "text": "FRESH", "reason": "One strong word."}, {"type": "sticker", "s": end * 0.3, "e": end * 0.3 + 1.5, "asset": "a1", "reason": "A wax seal."}],
                "sounds": [{"t": end * 0.55, "kind": "pop", "reason": "With the badge."}]}
    if "strict ad judge" in p:
        k = n("ad")
        return {"score": 55 if k == 2 else 84, "good": ["clear"], "problems": [{"at": 1.0, "what": "Slow start", "fix": "Cut earlier"}] if k == 2 else [], "facts_right": True, "verdict": "I would call them."}
    if "Instagram post text" in p:
        n("posts")
        return {"posts": [{"caption": f"Fresh cake, version {i}\nCall today", "hashtags": ["#cake", "#chennai"]} for i in range(3)]}
    if "on-screen caption" in p:
        n("captions")
        rows = re.findall(r"^\d+\. (.*)$", p[p.index("\nLINES") :], re.M)
        return {"lines": [{"text": r, "hl": [0] if i % 3 == 0 else []} for i, r in enumerate(rows)]}
    if "You are Krishnan, the CEO" in p:
        n("chat")
        return {"answer": "The team is on step 5. All is well.", "note": "Make the captions bigger" if "bigger" in p else ""}
    n("UNKNOWN: " + p[:80])
    return {}


@app.post("/v1beta/models/{call}")
async def gen(call: str, r: Request):
    b = await r.json()
    if r.headers.get("x-goog-api-key") == "bad":
        return JSONResponse({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}, 400)
    seen["calls"] += 1
    if seen["calls"] == 3:
        return JSONResponse({"error": {"code": 503, "message": "The model is overloaded.", "status": "UNAVAILABLE"}}, 503)
    if b.get("generationConfig", {}).get("responseModalities"):
        seen["image"] += 1
        import base64
        import cv2
        import numpy as np
        im = np.full((512, 512, 3), 255, np.uint8)
        cv2.circle(im, (256, 256), 170, (40, 40, 190), -1)
        return {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(cv2.imencode(".png", im)[1]).decode()}}]}}]}
    text = " ".join(x.get("text", "") for c in [b.get("systemInstruction") or {}, *b["contents"]] for x in c.get("parts", []))
    out = json.dumps(answer(text), ensure_ascii=False)
    if seen["calls"] == 5:
        out = "Sure! Here is what I think."
    return {"candidates": [{"content": {"parts": [{"text": out}]}}], "usageMetadata": {"promptTokenCount": len(text) // 4, "candidatesTokenCount": len(out) // 4}}


@app.get("/seen")
def show():
    return seen


@app.get("/v1beta/models")
@app.get("/v1beta/models/{m}")
def models(m: str = ""):
    return {"name": "models/" + m, "models": []}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8901, log_level="warning")
