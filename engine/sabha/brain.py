"""Krishnan, the Brain: turns voice, beats, shots and ideas into one exact timeline, with a reason for each item.

The clock maths is done here, never by the model. The voice and the beats set fixed slots; the model fills
each slot with a shot, an effect, a transition and a reason. Anything it leaves out or gets wrong is filled
by `auto_plan`, so there is always a complete, valid timeline.
"""
import re

import numpy as np

from . import cast, geometry
from .app_client import Job
from .creative import EFFECTS_HELP, context
from .llm import LLM, NoAI
from .music import END_CARD
from .style import TRANS

EFFECTS = ("none", "slow_zoom_in", "slow_zoom_out", "punch_in", "beat_pulse", "pan_left", "pan_right", "bw", "bw_to_colour", "cutout_pop", "blur_bg", "before_after")
CUTOUT = ("cutout_pop",)
EFFECT_NAME = {"none": "Plain shot", "slow_zoom_in": "Slow zoom in", "slow_zoom_out": "Slow zoom out", "punch_in": "Punch in on the beat", "beat_pulse": "Pulse on the beat", "pan_left": "Pan left", "pan_right": "Pan right",
               "bw": "Black and white", "bw_to_colour": "Black and white to colour", "cutout_pop": "Cut-out pop", "blur_bg": "Whole shot on blur", "before_after": "Before and after wipe"}
TRANS_NAME = {"whip": "Whip pan", "zoom": "Zoom through", "flash": "Flash", "slide": "Slide", "wipe": "Wipe", "fade": "Fade", "cut": "Cut"}
OVER = ("keyword", "badge", "label", "sticker")
SFX = ("whoosh", "riser", "pop", "click", "hit", "sparkle")


# ---------- Slots ----------
def make_slots(v, m, target):
    """Cut points that sit on phrase starts, beats and drops, near the style's pace."""
    end = v["duration"]
    beats, down, drops = np.array(m["beats"]), set(m["down"]), m["drops"]
    starts = [p["s"] for p in v["phrases"][1:]]
    near = lambda arr, x: float(min((abs(a - x) for a in arr), default=9))
    cand = {}
    for s in starts:
        # A cut lands a touch before the word, on the beat if one is close enough.
        t = s - 0.06
        nb = beats[np.argmin(np.abs(beats - t))] if len(beats) else None
        if nb is not None and abs(nb - t) < 0.16:
            cand[round(float(nb), 3)] = 0.75
        else:
            cand[round(t, 3)] = 0.4
    for b in m["beats"]:
        cand.setdefault(b, 0.28 if b in down else 0.1)
    for d in drops:
        cand[d] = cand.get(d, 0) + 0.9
    if not cand:
        cand = {round(x, 3): 0 for x in np.arange(0.5, end, 0.25)}
    pts, t = [0.0], 0.0
    first = True
    while True:
        tgt = 2.6 if first else target
        lo, hi = t + (1.6 if first else max(0.6, target * 0.55)), t + (3.3 if first else target * 1.6)
        if end - t <= hi and end - t <= tgt * 1.5:
            break
        opts = [(abs(c - t - tgt) / tgt - w * 0.6, c) for c, w in cand.items() if lo <= c <= min(hi, end - 0.55)]
        nxt = min(opts)[1] if opts else min(t + tgt, end - 0.6)
        if nxt <= t + 0.3:
            break
        pts.append(round(nxt, 3))
        t, first = nxt, False
    pts.append(end)
    out = []
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        said = " ".join(p["said"] for p in v["phrases"] if a - 0.1 <= p["s"] < b - 0.1)
        out.append({"id": f"v{i + 1}", "s": round(a, 3), "e": round(b, 3), "said": said, "drop": near(drops, a) < 0.05, "beat": near(m["beats"], a) < 0.05})
    return out


# ---------- Shots ----------
class Picker:
    """Hands out shot windows, spreading use so the same picture does not come back too soon."""
    def __init__(self, shots):
        self.shots = {s["id"]: s for s in shots}
        self.used, self.last, self.n = {}, {}, 0

    def score(self, s, need, hook=False, avoid=()):
        L = s["end"] - s["start"]
        x = s["hook"] if hook else s["quality"]
        x -= 3.2 * self.used.get(s["id"], 0) + (4 if self.n - self.last.get(s["id"], -9) < 3 else 0)
        x -= 3 * max(0, need - L) + (0.8 if s.get("library") or s.get("stock") else 0)
        return x - (50 if s["id"] in avoid else 0)

    def best(self, need, hook=False, avoid=()):
        return max(self.shots.values(), key=lambda s: self.score(s, need, hook, avoid))

    def window(self, s, need, offset=None):
        """Where to start inside the shot, and how fast to play it."""
        L = s["end"] - s["start"]
        k = self.used.get(s["id"], 0)
        self.used[s["id"]] = k + 1
        self.last[s["id"]] = self.n
        self.n += 1
        speed = 1.0
        if L < need:  # borrow footage around the moment, then slow down, but never below 60%
            room = s["file_dur"] - s["start"]
            L = min(need, room) if not s.get("cuts") else L
            if L < need:
                speed = max(0.6, L / need)
        want = need * speed
        free = max(0.0, L - want)
        if offset is not None:
            at = float(np.clip(offset, 0, free))
        else:
            at = [free * 0.35, free * 0.9, 0.0, free * 0.6][k % 4]
            for c in s.get("cuts", []):  # do not run across a camera cut inside the shot
                c -= s["start"]
                if at < c < at + want:
                    at = c if c + want <= L + 0.05 else max(0, c - want)
        return round(s["start"] + at, 3), round(speed, 3)


def seg_for(pick, slot, shot, effect="none", transition="cut", reason="", offset=None, user=False, second=None):
    need = slot["e"] - slot["s"]
    a, sp = pick.window(shot, need, offset)
    g = {"id": "s_" + slot["id"], "slot": slot["id"], "s": slot["s"], "e": slot["e"], "shot": shot["id"], "in": a, "speed": sp, "effect": effect, "transition": transition, "reason": reason}
    if user:
        g["user"] = True
    if second:
        b, bs = pick.window(pick.shots[second], need)
        g["second"] = {"shot": second, "in": b, "speed": bs}
    return g


# ---------- The user's timed instructions ----------
WORDS = [("cutout_pop", r"cut ?(?:her|him|it|them|the \w+)? ?out|crop (?:her|him|just)|pop\b|remove (?:the )?background"), ("bw_to_colour", r"(?:black and white|b&w|bw) to colou?r"), ("bw", r"black (?:and|&) white|b&w|\bbw\b|monochrome"),
         ("punch_in", r"punch|quick zoom|zoom"), ("slow_zoom_in", r"slow(?:ly)? zoom"), ("before_after", r"before.{0,6}after"), ("beat_pulse", r"pulse"), ("blur_bg", r"blur(?:red)? background")]


def timed(prompt):
    """“at 0:12 cut her out, black and white” -> [{t, effects, text}]"""
    out = []
    marks = list(re.finditer(r"(?:\bat\s+)?(\d{1,2}):([0-5]\d)(?:\.\d+)?|\bat\s+(\d{1,3}(?:\.\d+)?)\s*(?:s|sec|secs|seconds?|வினாடி)\b", prompt or "", re.I))
    for n, m in enumerate(marks):
        t = int(m[1]) * 60 + int(m[2]) if m[1] else float(m[3])
        text = prompt[m.end() : marks[n + 1].start() if n + 1 < len(marks) else len(prompt)].strip(" ,.:;-\n").split("\n")[0]
        fx = [e for e, r in WORDS if re.search(r, text, re.I)]
        if "slow_zoom_in" in fx and "punch_in" in fx:
            fx.remove("punch_in")
        out.append({"t": t, "effects": fx, "text": text[:300]})
    return out


def enforce(plan, prompt):
    """The user's exact-time requests win over everything the model or the rules chose."""
    for r in timed(prompt):
        g = next((x for x in plan["segs"] if x["s"] <= r["t"] < x["e"]), None)
        if not g or not r["effects"]:
            continue
        fx = r["effects"]
        main = "cutout_pop" if "cutout_pop" in fx else fx[0]
        if g.get("user") and g["effect"] == main:
            continue
        g.update(effect=main, user=True, reason=f"You asked for this at {int(r['t'] // 60)}:{int(r['t'] % 60):02d}: “{r['text']}”")
        if main == "cutout_pop":
            g["bw"] = "bw" in fx
        if main == "before_after" and not g.get("second"):
            g["effect"] = "slow_zoom_in"
        # A hook that covers this moment would hide it, so the hook keeps its own shot but takes the effect.
        for h in plan["hooks"]:
            if r["t"] < h["e"]:
                h["seg"].update(effect=g["effect"], bw=g.get("bw", False), user=True)


# ---------- Automatic plan ----------
PRICE = re.compile(r"(?:₹|rs\.?\s*|inr\s*)\s?[\d,]+|\b[\d,]{2,}\s*(?:rupees|rs|ரூபாய்|रुपये|/-)|\b\d{1,2}\s?(?:%|percent|சதவீதம்|प्रतिशत)(?:\s*(?:off|discount|தள்ளுபடி|छूट))?|\bfree\b", re.I)


def hook_lines(job):
    """Three opening lines from what is really said and known. Nothing is invented."""
    v, k = job.doc("voice"), job.brand["kit"]
    clean = lambda s: re.sub(r"[.,;:।]+$", "", s.strip())
    # Whole sentences only: half a sentence makes no sense as an opening.
    sents, cur = [], []
    for p in v["phrases"]:
        cur.append(p)
        if re.search(r"[.?!।]$", p["said"].strip()):
            sents.append(cur)
            cur = []
    sents += [cur] if cur else []
    rows = [{"text": clean(" ".join(p["text"] for p in x)), "q": any(p["q"] for p in x), "offer": any(PRICE.search(p["said"]) for p in x)} for x in sents]
    n = lambda r: len(r["text"].split())
    short = [r for r in rows if 2 <= n(r) <= 10] or [{"text": clean(p["text"]), "q": p["q"], "offer": bool(PRICE.search(p["said"]))} for p in v["phrases"]]
    ranked = [*(r for r in short if r["q"]), *(r for r in short if r["offer"]), clean(k.get("tagline") or ""), *sorted(short, key=lambda r: abs(n(r) - 6)), job.brand["name"]]
    out = []
    for r in ranked:
        t = r if isinstance(r, str) else r["text"]
        if t and t not in out:
            out.append(t)
    return (out * 3)[:3]


def auto_plan(job: Job):
    v, m, st, f = job.doc("voice"), job.doc("music"), job.doc("style"), job.doc("footage")
    slots = make_slots(v, m, st["shot_seconds"])
    pick = Picker(f["shots"])
    chosen = [i.get("effect") for i in (job.doc("view_ideas") or {}).get("ideas", []) if i["pick"]]
    allow = lambda e: not chosen or not any(chosen) or e in chosen
    hook_end = slots[0]["e"]
    best = sorted(f["shots"], key=lambda s: -s["hook"])
    # The three openings take the best shots first; the body then avoids repeating them early on.
    hooks = []
    for n, line in enumerate(hook_lines(job)):
        sh = best[n % len(best)]
        fx = ("punch_in", "slow_zoom_in", "beat_pulse")[n]
        g = seg_for(pick, {"id": f"h{n + 1}", "s": 0.0, "e": hook_end}, sh, fx, "cut", "")
        hooks.append({"id": f"h{n + 1}", "reel": n + 1, "s": 0.0, "e": hook_end, "text": line, "type": ("Strongest shot", "Question or problem", "Offer or result")[n], "seg": g,
                      "reason": f"Opens on “{sh['what']}”, one of the strongest pictures, with a line taken from the voiceover."})
    segs, ti, since, used_cut, used_bw = [], 0, 9.0, False, False
    pairs = f["before_after"]
    mid = v["duration"] * 0.55
    for i, sl in enumerate(slots):
        need = sl["e"] - sl["s"]
        since += need
        if i == 0:
            segs.append({**hooks[0]["seg"], "id": "s_v1", "slot": "v1"})
            continue
        fx, tr, why = "slow_zoom_in" if i % 2 else "slow_zoom_out", "cut", "Keeps the picture moving gently under the voice."
        second = None
        sh = pick.best(need)
        if pairs and allow("before_after") and sl["s"] >= mid and need >= 1.2 and not any(g["effect"] == "before_after" for g in segs):
            sh, second, fx, why = pick.shots[pairs[0][1]], pairs[0][0], "before_after", "The footage shows the start and the finished work, so a wipe reveals the change."
        elif sl["drop"] and allow("punch_in"):
            fx, why = "punch_in", "A big moment in the music lands here, so the picture jumps in on it."
        elif not used_cut and allow("cutout_pop") and sl["s"] > v["duration"] * 0.3 and 0.9 <= need <= 3.2 and (sh["faces"] or sh.get("person")):
            fx, used_cut, why = "cutout_pop", True, "The main subject pops forward once, to wake the viewer up in the middle."
        elif not used_bw and "bw_to_colour" in chosen and sl["s"] > v["duration"] * 0.6 and need >= 1.2:
            fx, used_bw, why = "bw_to_colour", True, "Colour comes in as the result is named."
        if sh["w"] / sh["h"] > 1.2 and sh.get("whole") and fx.startswith("slow"):
            fx, why = "blur_bg", "Cropping would cut this picture, so the whole shot shows on a soft background."
        if (sl["drop"] or (sl["beat"] and since > 4.5)) and since > 2.5:
            tr = st["transitions"][ti % len(st["transitions"])]
            ti, since = ti + 1, 0.0
        segs.append(seg_for(pick, sl, sh, fx, tr, why, second=second))
    over = []
    for p in v["phrases"]:
        x = PRICE.search(p["said"])
        if x and p["s"] >= hook_end - 0.3 and allow("badge") and not any(abs(o["s"] - p["s"]) < 3 for o in over):
            over.append({"id": f"o{len(over) + 1}", "type": "badge", "s": round(p["s"], 3), "e": round(min(v["duration"], p["s"] + 2.4), 3), "text": x[0].strip(), "sub": "", "reason": f"The voice says “{p['said']}”, so the number shows as a badge."})
    plan = {"slots": slots, "segs": segs, "hooks": hooks, "overlays": over[:5], "sounds": [], "captions": {"on": job.input.get("captions", True), "style": st["caption"]},
            "summary": "Fast opening, pictures cut to the voice and the beat, and a clear end card.", "off": []}
    return plan


# ---------- The model's plan ----------
def llm_plan(job: Job, llm: LLM, base, feedback="", current=None):
    v, m, st = job.doc("voice"), job.doc("music"), job.doc("style")
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    slots = base["slots"]
    picked = [i for i in (job.doc("view_ideas") or {}).get("ideas", []) if i["pick"]]
    assets = job.doc("assets") or []
    now = ""
    if current:
        now = "\nCURRENT PLAN (change only what the comments ask, keep the rest the same):\n" + str({
            "segments": [{k: g.get(k) for k in ("slot", "shot", "effect", "transition", "reason")} for g in current["segs"]],
            "hooks": [{"reel": h["reel"], "text": h["text"], "shot": h["seg"]["shot"], "effect": h["seg"]["effect"]} for h in current["hooks"]],
            "overlays": [{k: o.get(k) for k in ("type", "s", "e", "text", "asset")} for o in current["overlays"]], "sounds": current["sounds"]}) + f"\nTHE USER'S COMMENTS (do all of them): {feedback}"

    def check(o):
        if len(o["segments"]) < len(slots) * 0.6:
            raise ValueError(f"fill all {len(slots)} slots")
        bad = [g["shot"] for g in o["segments"] if g["shot"] not in shots]
        if len(bad) > len(slots) * 0.2:
            raise ValueError(f"unknown shot ids {bad[:5]}; use only {list(shots)}")
        if len(o["hooks"]) < 3:
            raise ValueError("need 3 hooks")
        return o
    o = llm.ask("pro", f"""You are Krishnan, an editor with 25 years of After Effects work who only makes Instagram ad reels. Make the exact visual plan.
{context(job)}
BRIEF: {job.doc('brief')}
IDEAS THE USER APPROVED (use every one of them that fits): {[(i['title'], i['detail']) for i in picked]}
IMAGES READY: {[(a['id'], a['what']) for a in assets] or 'none'}
{EFFECTS_HELP}
PLAYBOOK: {job.playbook[:4500]}

TIME SLOTS (fixed; "drop" is a big music moment, "beat" starts on a beat):
{chr(10).join(f"{s['id']} {s['s']:.2f}-{s['e']:.2f}{' DROP' if s['drop'] else ' beat' if s['beat'] else ''}: {s['said'] or '(music)'}" for s in slots)}
{now}

Rules:
- One segment for every slot. "offset" is how many seconds into the shot to start, or null to let the editor choose. The picture must fit what is said in that slot. Do not repeat a shot within 3 slots if others exist. Keep work steps in a true order.
- effect from {EFFECTS}. Most slots get a slow zoom or none. cutout_pop at most 3 times and only on slots of 0.9 to 3.2 s with a clear person or object. before_after needs "second" (the before shot) and both must be real.
- transition is how the slot begins, from {('cut', *TRANS)}. Mostly cut. A strong one about every 4 to 6 seconds, on a drop, a new sentence or a turn in the voice. Prefer {st['transitions']}.
- hooks: exactly 3, one per reel, each with a different idea, line and shot. They replace slot v1. Line: 3 to 7 words in the brand's text language, true to the voiceover.
- overlays: "badge" for each spoken price, discount or deadline (exact words), "keyword" for one strong word, "label" for a small fact, "sticker" with an asset id. At most one at a time, 1.2 to 2.6 s each, 3 to 8 in total. Text in the brand's text language.
- sounds: extra ones only where they help, kind from {SFX}. Transitions already get theirs.
- reason: one plain sentence for the user: what is said or heard there and why this fits.
Return JSON:
{{"summary":"2 sentences","segments":[{{"slot":"v1","shot":"id","offset":0.0,"effect":"none","second":null,"bw":false,"transition":"cut","reason":""}}],
"hooks":[{{"reel":1,"type":"","text":"","shot":"id","effect":"punch_in","reason":""}}],
"overlays":[{{"type":"badge","s":0.0,"e":2.0,"text":"","sub":"","asset":null,"reason":""}}],
"sounds":[{{"t":0.0,"kind":"pop","reason":""}}]}}""", check=check)
    return merge(job, base, o)


def merge(job, base, o):
    """Fold the model's choices into a valid plan."""
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    v = job.doc("voice")
    pick = Picker(shots.values())
    by_slot = {g.get("slot"): g for g in o["segments"] if isinstance(g, dict)}
    assets = {a["id"] for a in job.doc("assets") or []}
    segs, pops = [], 0

    def tidy(g, sl):
        nonlocal pops
        fx = g.get("effect") if g.get("effect") in EFFECTS else "none"
        need = sl["e"] - sl["s"]
        second = g.get("second") if g.get("second") in shots and g.get("second") != g["shot"] else None
        if fx == "before_after" and not second:
            fx = "slow_zoom_in"
        if fx == "cutout_pop":
            pops += 1
            if need > 4 or pops > 4:
                fx = "punch_in"
        off = g.get("offset")
        seg = seg_for(pick, sl, shots[g["shot"]], fx, g.get("transition") if g.get("transition") in TRANS else "cut", str(g.get("reason", ""))[:400], float(off) if isinstance(off, (int, float)) else None, second=second if fx == "before_after" else None)
        if g.get("bw"):
            seg["bw"] = True
        return seg
    for n, (sl, old) in enumerate(zip(base["slots"], base["segs"])):
        g = by_slot.get(sl["id"])
        segs.append(tidy(g, sl) if g and g.get("shot") in shots else old)
    segs[0]["transition"] = "cut"
    hooks = []
    e = base["slots"][0]["e"]
    for n, old in enumerate(base["hooks"]):
        h = next((x for x in o["hooks"] if x.get("reel") == n + 1), o["hooks"][n] if n < len(o["hooks"]) else None)
        text = str((h or {}).get("text", "")).strip()
        if not h or not text or h.get("shot") not in shots:
            hooks.append(old)
            continue
        g = tidy({**h, "transition": "cut"}, {"id": f"h{n + 1}", "s": 0.0, "e": e})
        hooks.append({"id": f"h{n + 1}", "reel": n + 1, "s": 0.0, "e": e, "text": text[:70], "type": str(h.get("type", ""))[:60], "seg": g, "reason": str(h.get("reason", ""))[:400]})
    over, t_free = [], 0.0
    for x in sorted((x for x in o.get("overlays", []) if x.get("type") in OVER), key=lambda x: float(x.get("s", 0))):
        s = max(e if x["type"] != "sticker" else 0.0, float(x["s"]), t_free)
        d = float(np.clip(float(x.get("e", s + 2)) - float(x["s"]), 1.0, 3.0))
        if s + 0.8 > v["duration"] or (x["type"] == "sticker" and x.get("asset") not in assets) or (x["type"] != "sticker" and not str(x.get("text", "")).strip()):
            continue
        over.append({"id": f"o{len(over) + 1}", "type": x["type"], "s": round(s, 3), "e": round(min(s + d, v["duration"]), 3), "text": str(x.get("text") or "")[:60], "sub": str(x.get("sub") or "")[:60], "asset": x.get("asset") if x["type"] == "sticker" else None, "reason": str(x.get("reason", ""))[:400]})
        t_free = over[-1]["e"]
    sounds = [{"t": round(float(x["t"]), 3), "kind": x["kind"], "reason": str(x.get("reason", ""))[:200]} for x in o.get("sounds", []) if x.get("kind") in SFX and 0 <= float(x.get("t", -1)) < v["duration"]][:12]
    return {**base, "segs": segs, "hooks": hooks, "overlays": over[:10], "sounds": sounds, "summary": str(o.get("summary", base["summary"]))[:600]}


# ---------- Changes from ticks ----------
_sign = lambda o: f"{o['type']}:{o.get('asset') or ''}:{str(o.get('text') or '').strip().lower()}"


def keep_refusals(plan):
    no = [tuple(x) for x in plan.get("refused", [])]
    plan["overlays"] = [o for o in plan["overlays"] if ("o", _sign(o)) not in no]
    for g in plan["segs"]:
        if (g["id"], g["effect"]) in no:
            g.update(effect="slow_zoom_in", reason="You turned the effect off here, so it is a plain slow zoom.")
            for k in ("second", "mask", "bw", "user"):
                g.pop(k, None)


def apply_ticks(job, plan, ticks):
    """An unticked item is removed or swapped, and nothing else moves."""
    no = {k for k, v in ticks.items() if not v}
    if not no:
        return plan
    # Remembered, so neither the model nor an old instruction can bring a refused thing back.
    plan["refused"] = [*plan.get("refused", []), *([g["id"], g["effect"]] for g in plan["segs"] if "fx_" + g["id"] in no), *(["o", _sign(o)] for o in plan["overlays"] if o["id"] in no)]
    pick = Picker(job.doc("footage")["shots"])
    for g in plan["segs"]:
        pick.used[g["shot"]] = pick.used.get(g["shot"], 0) + 1
    spare = [x for x in hook_lines(job) if x not in [h["text"] for h in plan["hooks"]]]
    for i, g in enumerate(plan["segs"]):
        sl = plan["slots"][i]
        if "fx_" + g["id"] in no:
            g.update(effect="slow_zoom_in", reason="You turned the effect off here, so it is a plain slow zoom.")
            g.pop("second", None); g.pop("mask", None); g.pop("bw", None)
        if "tr_" + g["id"] in no:
            g["transition"] = "cut"
        if "shot_" + g["id"] in no:
            near = {x["shot"] for x in plan["segs"][max(0, i - 2) : i + 3]} | {g["shot"]}
            sh = pick.best(sl["e"] - sl["s"], avoid=near)
            if sh["id"] != g["shot"]:
                plan["segs"][i] = {**seg_for(pick, sl, sh, "slow_zoom_in", g["transition"], "You said no to the first shot here, so this is another one."), "id": g["id"]}
    for h in plan["hooks"]:
        if h["id"] in no:
            sh = pick.best(h["e"], hook=True, avoid={h["seg"]["shot"]})
            h["seg"] = seg_for(pick, {"id": h["id"], "s": 0.0, "e": h["e"]}, sh, "punch_in", "cut", "")
            h.update(text=spare.pop(0) if spare else h["text"], reason="You said no to the first opening, so this one uses another shot" + (" and line." if spare else "."))
    plan["overlays"] = [o for o in plan["overlays"] if o["id"] not in no]
    plan["off"] = sorted(set(plan.get("off", [])) | (no & {"captions", "brand", "end", "sfx", "festival", "grade"}))
    return plan


# ---------- Finishing the timeline ----------
def finish(job: Job, plan):
    """Work out sounds and text positions. Runs after every change to a plan."""
    v, m = job.doc("voice"), job.doc("music")
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    off = set(plan.get("off", []))
    plan["total"], plan["voice"] = m["total"], v["duration"]
    sx = []
    add = lambda t, kind, g: sx.append({"t": round(max(0.0, t), 3), "kind": kind, "db": g})
    for g in plan["segs"][1:]:
        tr = g["transition"]
        if tr in ("whip", "slide", "wipe"):
            add(g["s"] - 0.3, "whoosh", -15)
        elif tr == "zoom":
            add(g["s"] - 0.28, "whoosh", -17)
        elif tr == "flash":
            add(g["s"], "hit", -15)
        if g["effect"] == "punch_in":
            add(g["s"], "hit", -18)
        elif g["effect"] == "cutout_pop":
            add(g["s"] + 0.12, "pop", -15)
    for o in plan["overlays"]:
        add(o["s"], {"badge": "sparkle", "sticker": "pop", "keyword": "pop", "label": "click"}[o["type"]], -19)
    if m["drops"] and 2.0 < m["drops"][0] < v["duration"]:
        add(m["drops"][0] - 1.4, "riser", -20)
    add(v["duration"] - 0.25, "whoosh", -17)
    add(v["duration"] + 0.35, "sparkle", -20)
    for x in plan["sounds"]:
        add(x["t"], x["kind"], -18)
    # Two sounds on top of each other turn to mud; keep the first.
    out = []
    for x in sorted(sx, key=lambda x: x["t"]):
        if not any(abs(x["t"] - y["t"]) < 0.12 for y in out):
            out.append(x)
    plan["sfx"] = [] if "sfx" in off else out

    def blocks(s, e, reel=None):
        b = []
        segs = plan["segs"] if reel is None else [plan["hooks"][reel - 1]["seg"], *plan["segs"][1:]]
        for g in segs:
            a, z = max(s, g["s"]), min(e, g["e"])
            if z - a > 0.05 and g["effect"] != "blur_bg":
                b += geometry.blocked(shots[g["shot"]], g["in"] + (a - g["s"]) * g["speed"], (z - a) * g["speed"])
        return b
    e0 = plan["hooks"][0]["e"]
    lines, prev = [], 1130
    for p in v["phrases"]:
        # Hold captions at the same height as long as the space is clear, so they do not jump.
        y, _ = geometry.place(190, [prev, 1130, 980, 420], blocks(p["s"], p["e"]))
        prev = y
        lines.append(y)
    plan["caption_y"] = lines
    for o in plan["overlays"]:
        h = {"badge": 300, "keyword": 260, "label": 130, "sticker": 380}[o["type"]]
        cap = [(65, y - 105, 950, 210, 5.0) for p, y in zip(v["phrases"], lines) if p["s"] < o["e"] and p["e"] > o["s"]]
        o["h"] = h
        o["y"], o["clash"] = geometry.place(h, [450, 700, 900], blocks(o["s"], o["e"]) + cap)
    for h in plan["hooks"]:
        # Captions stay off while the hook line is up, so only the picture matters here.
        rows = int(np.clip(np.ceil(len(h["text"]) * 80 / 900), 1, 3))
        h["h"] = rows * 168 + 20
        h["y"], h["clash"] = geometry.place(h["h"], [360 + rows * 84, 660, 860, 1000], blocks(0, e0, h["reel"]))
    return plan


def reel_segs(plan, reel):
    return [{**plan["hooks"][reel - 1]["seg"], "transition": "cut"}, *plan["segs"][1:]]


def make(job: Job, llm: LLM, answer=None):
    """First plan, or a revised one after comments."""
    cur = job.doc("plan")
    base = auto_plan(job)
    if answer and cur:
        labels = {i["id"]: i["title"] for i in (job.doc("plan_view") or {}).get("items", [])}
        fb = [answer.get("comment", "")] + [f"On “{labels.get(k, k)}”: {t}" for k, t in answer.get("comments", {}).items()]
        fb = "\n".join(x for x in fb if x)
        members = ["brain", "supervisor", "footage", "music", "style", "creative"]
        job.meeting("Changes from the boss", members)
        cur = apply_ticks(job, cur, answer.get("ticks", {}))
        plan = cur
        if fb:
            try:
                plan = llm_plan(job, llm, cur, fb, cur)
                plan["off"], plan["refused"] = cur.get("off", []), cur.get("refused", [])
            except NoAI as e:
                # Without AI only simple timed requests can be understood, so say so plainly.
                if timed(fb):
                    enforce(plan, fb)
                else:
                    job.log("brain", f"I could not act on “{fb[:200]}” because this step needs the Gemini key." if not llm.on else f"I could not rework the plan this time ({e}). Please try the comment again in other words.")
                    plan["note"] = "Your written comments could not be applied without the Gemini key. Ticks and timed requests like “at 0:12 black and white” were applied." if not llm.on else "The Brain could not apply your comment this time. Please word it another way."
            else:
                plan.pop("note", None)
            job.say("brain", "room", "We have changes. Let us fix them.", fb)
        for x, s in (("footage", "New shots checked."), ("music", "Still on the beat."), ("supervisor", "Agreed. Update the plan.")):
            job.say(x, "room", s)
        job.flush()
        job.end_meeting(members)
        enforce(plan, job.input.get("prompt"))
        keep_refusals(plan)
        enforce(plan, fb)  # today's words win over an earlier no
    else:
        try:
            plan = llm_plan(job, llm, base)
        except NoAI as e:
            if llm.on:
                job.log("brain", f"My plan did not come out right ({e}), so this one follows my editing rules.")
            plan = base
        enforce(plan, job.input.get("prompt"))
    return finish(job, plan)


def view(job: Job, plan):
    """What the user ticks: special moments first, then every shot."""
    v, st = job.doc("voice"), job.doc("style")
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    off = set(plan.get("off", []))
    said = lambda s, e: " ".join(p["said"] for p in v["phrases"] if p["s"] < e - 0.05 and p["e"] > s + 0.05)
    items = [{"id": h["id"], "kind": "Opening", "title": f"Reel {h['reel']}: “{h['text']}”", "s": 0.0, "e": h["e"], "reel": h["reel"], "reason": h["reason"], "said": said(0, h["e"])} for h in plan["hooks"]]
    for g in plan["segs"][1:]:
        if g["effect"] not in ("none", "slow_zoom_in", "slow_zoom_out") or g.get("user"):
            items.append({"id": "fx_" + g["id"], "kind": "Effect", "title": EFFECT_NAME[g["effect"]] + (", black and white" if g.get("bw") else ""), "s": g["s"], "e": min(g["e"], g["s"] + 3), "reel": 1, "reason": g["reason"], "said": said(g["s"], g["e"]), "user": g.get("user", False)})
        elif g["transition"] != "cut":
            items.append({"id": "tr_" + g["id"], "kind": "Transition", "title": TRANS_NAME[g["transition"]], "s": max(0, g["s"] - 0.8), "e": min(g["e"], g["s"] + 1.2), "reel": 1, "reason": "Marks a turn in the voice or a strong beat, so the change feels planned.", "said": said(g["s"] - 0.8, g["s"] + 1.2)})
    for o in plan["overlays"]:
        items.append({"id": o["id"], "kind": {"badge": "Offer badge", "keyword": "Key word", "label": "Label", "sticker": "Image"}[o["type"]], "title": o["text"] or "Image", "s": o["s"], "e": o["e"], "reel": 1, "reason": o["reason"], "said": said(o["s"], o["e"])})
    i = max(0, len(v["phrases"]) // 2)
    p = v["phrases"][i]
    if plan["captions"]["on"] and "captions" not in off:
        items.append({"id": "captions", "kind": "Captions", "title": f"Word captions, {plan['captions']['style']} style", "s": p["s"], "e": min(p["s"] + 2.5, plan["voice"]), "reel": 1, "reason": "Many people watch with the sound low, so every line shows on screen with its key word marked.", "said": p["said"]})
    if "brand" not in off:
        items.append({"id": "brand", "kind": "Brand", "title": "Brand name in the first 3 seconds", "s": 0.2, "e": 2.2, "reel": 1, "reason": "People who scroll away still see who the ad is from.", "said": ""})
    if "sfx" not in off:
        items.append({"id": "sfx", "kind": "Sound", "title": f"{len(plan['sfx'])} sound effects", "s": 0, "e": 0, "reason": "Soft whooshes and pops sit under transitions and text, quieter than the voice.", "said": ""})
    if (job.input.get("festival") or {}).get("on") and "festival" not in off:
        items.append({"id": "festival", "kind": "Festival", "title": f"{job.input['festival'].get('name') or 'Festival'} decorations", "s": 0.2, "e": 2.4, "reel": 1, "reason": f"You asked for a festival reel with {job.input['festival'].get('elements') or 'festive elements'}.", "said": ""})
    if "grade" not in off:
        items.append({"id": "grade", "kind": "Colour", "title": "One colour grade for every shot", "s": 0, "e": 0, "reason": "Makes shots from different places look like one film. It is saved for this brand.", "said": ""})
    if "end" not in off:
        items.append({"id": "end", "kind": "End card", "title": "Contact and call to action", "s": plan["voice"] - 0.3, "e": plan["total"], "reel": 1, "reason": "An ad must end by telling people how to reach you.", "said": ""})
    kinds = {"Opening": 0, "Effect": 1, "Transition": 3, "Offer badge": 1, "Key word": 1, "Label": 1, "Image": 1}
    trans = [x for x in items if x["kind"] == "Transition"]
    for x in trans[4:]:
        items.remove(x)
    items.sort(key=lambda x: (kinds.get(x["kind"], 4), x["s"]))
    rows = [{"id": "shot_" + g["id"], "s": g["s"], "e": g["e"], "what": shots[g["shot"]]["what"], "shot": g["shot"], "effect": EFFECT_NAME[g["effect"]], "transition": TRANS_NAME[g["transition"]], "said": said(g["s"], g["e"]), "reason": g["reason"],
             "from": "older clips" if shots[g["shot"]].get("library") else "stock" if shots[g["shot"]].get("stock") else "", "speed": g["speed"]} for g in plan["segs"]]
    return {"summary": plan["summary"], "note": plan.get("note", ""), "items": items, "shots": rows, "hooks": [{"reel": h["reel"], "text": h["text"], "type": h["type"]} for h in plan["hooks"]],
            "total": plan["total"], "style": {"font": st["font"], "palette": st["palette"], "from": st["from"]}}
