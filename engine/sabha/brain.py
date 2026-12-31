"""Krishnan, the Brain: turns voice, beats, shots and ideas into one exact timeline, with a reason for each item.

The clock maths is done here, never by the model. The voice and the beats set fixed slots; the model fills
each slot with a shot, an effect, a transition and a reason. Anything it leaves out or gets wrong is filled
by `auto_plan`, so there is always a complete, valid timeline.
"""
import re

import numpy as np

from . import cast, geometry
from .app_client import Job
from .catalog import CALM, EFFECTS, ENDS, HOOKS, OVERLAYS, SOUNDS, TRANSITIONS, fits
from .creative import EFFECTS_HELP, context
from .llm import LLM, NoAI
from .music import END_CARD

GENTLE = ("none", "slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right")
EFFECT_NAME = {k: v["name"] for k, v in EFFECTS.items()}
TRANS_NAME = {k: v["name"] for k, v in TRANSITIONS.items()}
EXTRA = ("second", "more", "text", "cut", "design", "bw", "user")  # what an effect may leave on a segment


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

    def window(self, s, need, offset=None, rush=1.0):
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
        else:  # a speed ramp plays through more of the shot in the same time
            speed = min(rush, L / need)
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


def seg_for(pick, slot, shot, effect="none", transition="cut", reason="", offset=None, user=False, second=None, more=(), text=""):
    need = slot["e"] - slot["s"]
    a, sp = pick.window(shot, need, offset, 1.7 if effect == "speed_ramp" else 1.0)
    g = {"id": "s_" + slot["id"], "slot": slot["id"], "s": slot["s"], "e": slot["e"], "shot": shot["id"], "in": a, "speed": sp, "effect": effect, "transition": transition, "reason": reason}
    if user:
        g["user"] = True
    if text:
        g["text"] = text
    if second:
        b, bs = pick.window(pick.shots[second], need)
        g["second"] = {"shot": second, "in": b, "speed": bs}
    if more:
        g["more"] = play_with(pick, more, need, effect)
    return g


def play_with(pick, ids, need, effect):
    out = []
    for x in ids:
        b, bs = pick.window(pick.shots[x], need / (1 + len(ids)) if effect == "burst" else need)
        out.append({"shot": x, "in": b, "speed": bs})
    return out


def simpler(fx, need):
    """Follow the fallbacks until the effect fits the length of the slot."""
    for _ in range(4):
        e = EFFECTS[fx]
        if e.get("min", 0) - 0.02 <= need <= e.get("max", 99) + 0.02:
            return fx
        fx = e.get("fallback", "slow_zoom_in")
    return "slow_zoom_in"


def key_word(v, s, e):
    """The word worth standing in huge letters: a price first, else the longest one said there."""
    ph = [p for p in v["phrases"] if p["s"] < e - 0.05 and p["e"] > s + 0.05]
    for p in ph:
        x = PRICE.search(p["said"])
        if x and len(x[0].strip()) <= 10:
            return x[0].strip()
    ws = [re.sub(r"[^\w₹%’'\-]+", "", w) if w.isascii() else w.strip(".,!?:;।“”\"") for p in ph for w in p["text"].split()]
    ws = [w for w in ws if 3 <= len(w) <= 11]
    return max(ws, key=len) if ws else ""


def complete(job, plan):
    """Give every effect what it needs to work: more shots, a word, the before picture. What cannot work becomes simpler."""
    f, v = job.doc("footage"), job.doc("voice")
    pick = Picker(f["shots"])
    for g in plan["segs"]:
        pick.used[g["shot"]] = pick.used.get(g["shot"], 0) + 1
    segs = plan["segs"]
    for i, g in [*enumerate(segs), *((0, h["seg"]) for h in plan["hooks"])]:
        need = g["e"] - g["s"]
        if not g.get("user"):
            g["effect"] = simpler(g["effect"], need)
        e = EFFECTS[g["effect"]]
        if g["effect"] == "before_after" and not g.get("second"):
            pair = next((p for p in f["before_after"] if p[1] == g["shot"]), next(iter(f["before_after"]), None))
            if pair:
                b, bs = pick.window(pick.shots[pair[0]], need)
                g["second"] = {"shot": pair[0], "in": b, "speed": bs}
                if g["shot"] != pair[1]:
                    g["shot"] = pair[1]
                    g["in"], g["speed"] = pick.window(pick.shots[pair[1]], need)
            else:
                g["effect"] = "slow_zoom_in"
        elif e.get("more") and g["effect"] != "before_after" and not g.get("more"):
            lo, hi = e["more"]
            near = {g["shot"]}
            ids = []
            while len(ids) < (hi if need > 1.9 or g["effect"] != "burst" else lo) and len(near) < len(pick.shots):
                x = pick.best(0.8, avoid=near)["id"]
                near.add(x)
                ids.append(x)
            if len(ids) >= lo:
                g["more"] = play_with(pick, ids, need, g["effect"])
            else:
                g["effect"] = "punch_in"
        if g["effect"] == "text_behind" and not str(g.get("text") or "").strip():
            g["text"] = key_word(v, g["s"], g["e"])
            if not g["text"]:
                g["effect"] = "focus"
        for k, keep in (("second", "before_after"), ("text", "text_behind")):
            if g["effect"] != keep:
                g.pop(k, None)
        if not EFFECTS[g["effect"]].get("more") or g["effect"] == "before_after":
            g.pop("more", None)
    # An outline that grows out of a person needs a person in the shot before it.
    shots = pick.shots
    for a, b in zip(segs, segs[1:]):
        if TRANSITIONS[b["transition"]].get("mask") and not (shots[a["shot"]]["faces"] or shots[a["shot"]].get("person") or shots[a["shot"]].get("subject")):
            b["transition"] = TRANSITIONS[b["transition"]].get("fallback", "zoom")
    calm = str(job.doc("style")["energy"]).lower() in CALM
    order = ("mixed", "outline", "plate", "stack", "tape") if calm else ("stack", "tape", "plate", "outline", "mixed")
    ends = ("classic", "split", "ticket") if calm else ("bold", "split", "ticket")
    for n, h in enumerate(plan["hooks"]):
        used = {x.get("design") for x in plan["hooks"][:n]}
        if h.get("design") not in HOOKS or h["design"] in used:
            h["design"] = next(d for d in order if d not in used)
        if h.get("end_design") not in ENDS:
            h["end_design"] = ends[n % 3]
    return plan


# ---------- The user's timed instructions ----------
_BASE = (*GENTLE, "bw", "punch_in", "beat_pulse")
WORDS = [(k, v["words"]) for k, v in sorted(EFFECTS.items(), key=lambda x: x[0] in _BASE) if v.get("words")]
SWITCH = re.compile(r"\b(" + "|".join([*(k for k in TRANSITIONS if k != "cut"), "light leak", "paper tear", "circle", "shape", "shake"]) + r")\w*\b[ \w]{0,8}\btransition|\btransition\b[ \w:]{0,8}?\b(" + "|".join(k for k in TRANSITIONS if k != "cut") + r")", re.I)
ALIAS = {"light leak": "leak", "paper tear": "tear", "circle": "iris", "shape": "mask", "shake": "jolt"}


def timed(prompt):
    """“at 0:12 cut her out, black and white” -> [{t, effects, transition, text}]"""
    out = []
    marks = list(re.finditer(r"(?:\bat\s+)?(\d{1,2}):([0-5]\d)(?:\.\d+)?|\bat\s+(\d{1,3}(?:\.\d+)?)\s*(?:s|sec|secs|seconds?|வினாடி)\b", prompt or "", re.I))
    for n, m in enumerate(marks):
        t = int(m[1]) * 60 + int(m[2]) if m[1] else float(m[3])
        text = prompt[m.end() : marks[n + 1].start() if n + 1 < len(marks) else len(prompt)].strip(" ,.:;-\n").split("\n")[0]
        sw = SWITCH.search(text)
        tr = (sw[1] or sw[2]).lower() if sw else None
        rest = SWITCH.sub(" ", text)
        fx = [e for e, r in WORDS if re.search(r, rest, re.I)]
        for a, b in (("slow_zoom_in", "punch_in"), ("bw_to_colour", "bw"), ("splash", "cutout_pop")):
            if a in fx and b in fx:
                fx.remove(b)
        out.append({"t": t, "effects": fx, "transition": ALIAS.get(tr, tr), "text": text[:300]})
    return out


def enforce(plan, prompt):
    """The user's exact-time requests win over everything the model or the rules chose."""
    for r in timed(prompt):
        g = next((x for x in plan["segs"] if x["s"] <= r["t"] < x["e"]), None)
        if g and r["transition"]:
            # The switch between shots that is nearest to the asked time.
            c = min(plan["segs"][1:] or [g], key=lambda x: abs(x["s"] - r["t"]))
            c.update(transition=r["transition"], reason=f"You asked for this at {int(r['t'] // 60)}:{int(r['t'] % 60):02d}: “{r['text']}”")
        if not g or not r["effects"]:
            continue
        fx = r["effects"]
        main = next((e for e in fx if e != "bw"), "bw")
        if g.get("user") and g["effect"] == main:
            continue
        for k in EXTRA:
            g.pop(k, None)
        g.update(effect=main, user=True, reason=f"You asked for this at {int(r['t'] // 60)}:{int(r['t'] % 60):02d}: “{r['text']}”")
        if "bw" in fx and main != "bw":
            g["bw"] = True
        q = re.search(r"[“\"']([^”\"']{1,24})[”\"']", r["text"])
        if main == "text_behind" and q:
            g["text"] = q[1]
        # A hook that covers this moment would hide it, so the hook keeps its own shot but takes the effect.
        for h in plan["hooks"]:
            if r["t"] < h["e"]:
                for k in EXTRA:
                    h["seg"].pop(k, None)
                h["seg"].update({k: g[k] for k in ("effect", "bw", "text") if k in g}, user=True)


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
    picked = [i for i in (job.doc("view_ideas") or {}).get("ideas", []) if i["pick"]]
    chosen = {e for i in picked for e in [i.get("effect"), *(i.get("also") or [])] if e}
    energy = st["energy"]
    allow = lambda e: (not chosen or e in chosen or e in GENTLE) and fits(EFFECTS.get(e, {}), energy)
    human = lambda s: bool(s["faces"] or s.get("person"))
    clear = lambda s: human(s) or bool(s.get("subject") and 0.06 < s["subject"][2] * s["subject"][3] < 0.5)
    hook_end = slots[0]["e"]
    best = sorted(f["shots"], key=lambda s: -s["hook"])
    # The three openings take the best shots first; the body then avoids repeating them early on.
    hooks = []
    for n, line in enumerate(hook_lines(job)):
        sh = best[n % len(best)]
        fx = next(e for e in (("punch_in",), ("speed_ramp", "slow_zoom_in"), ("focus", "shake", "beat_pulse", "slow_zoom_in"))[n] if (allow(e) or e in GENTLE or n == 0) and (e != "focus" or human(sh)))
        g = seg_for(pick, {"id": f"h{n + 1}", "s": 0.0, "e": hook_end}, sh, fx, "cut", "")
        hooks.append({"id": f"h{n + 1}", "reel": n + 1, "s": 0.0, "e": hook_end, "text": line, "type": ("Strongest shot", "Question or problem", "Offer or result")[n], "seg": g,
                      "reason": f"Opens on “{sh['what']}”, one of the strongest pictures, with a line taken from the voiceover."})
    segs, ti, since, big_at, masks = [], 0, 9.0, hook_end, 0
    pairs, seen = f["before_after"], {h["seg"]["effect"] for h in hooks}
    # What the samples use comes first, then everything else that suits this brand, each one once.
    rank = {e: n for n, e in enumerate(st.get("fx") or [])}
    ways = [*st["transitions"], *(k for k in ("dive", "tear", "iris", "mask", "leak", "spin", "liquid", "glitch", "blinds", "cube", "wipe", "stretch", "jolt", "blur", "slide", "flash", "whip", "zoom", "fade"))]
    ways = [k for k in dict.fromkeys(ways) if fits(TRANSITIONS[k], energy)]
    if len(st["transitions"]) > 1:  # the style's own ones lead, new ones sit between them
        own, new = st["transitions"], [k for k in ways if k not in st["transitions"]]
        ways = [x for n in range(max(len(own), len(new))) for x in (own[n % len(own)], *new[n : n + 1])]
    mid = v["duration"] * 0.55
    for i, sl in enumerate(slots):
        need = sl["e"] - sl["s"]
        since += need
        if i == 0:
            segs.append({**hooks[0]["seg"], "id": "s_v1", "slot": "v1"})
            continue
        fx, tr, why = ("slow_zoom_in", "pan_right", "slow_zoom_out", "none", "pan_left")[i % 5], "cut", "Keeps the picture moving gently under the voice."
        second, sh, word = None, pick.best(need), ""
        moves = sh.get("motion", 0) > 0.5 and not sh.get("image")
        loose = sl["s"] - big_at >= 2.4  # showpieces need air around them
        options = []
        if pairs and sl["s"] >= mid:
            options.append(("before_after", "The footage shows the start and the finished work, so a slider reveals the change.", -5))
        if sl["drop"]:
            options += [("speed_ramp", "The picture rushes in and falls into slow motion right on the big moment in the music.", 0), ("burst", "Quick shots ride the big moment in the music.", 1), ("glitch", "A short digital tear hits with the music.", 3),
                        ("punch_in", "A big moment in the music lands here, so the picture jumps in on it.", 2), ("shake", "The camera jolts with the big beat.", 3)]
        if clear(sh) and masks < 6:
            word = key_word(v, sl["s"], sl["e"])
            options += [("cutout_pop", "The main subject pops forward to wake the viewer up.", 1), ("freeze", "The picture stops for a moment and a line draws around the subject, so the eye goes there.", 3), ("poster", "The subject stands out against a printed look in the brand colours.", 4),
                        ("neon", "A glowing line in the brand colour runs around the subject.", 5), ("focus", "The background melts away, so only the subject counts.", 3), ("splash", "Only the subject keeps its colour.", 5), ("dolly_zoom", "The background rushes while the subject holds still, like in a film.", 5)]
            options += [("text_behind", f"“{word}” is the word that matters here, so it stands behind the subject.", 0)] if word and human(sh) else []
        if sh.get("image") or (clear(sh) and not moves and masks < 6):
            options.append(("parallax", "This picture hardly moves, so real depth brings it to life.", 2))
        if len(f["shots"]) >= 4:
            options += [("split", "Several sides of the work show at once.", 3), ("collage", "The work lands on the screen like a wall of photos.", 4)]
        options += [("loupe", "A lens enlarges the detail that proves the quality.", 5), ("card_3d", "The shot turns in space like a glossy card, a rest from full-screen pictures.", 4), ("glow", "Soft light makes this moment feel special.", 4), ("film", "An old-film look adds warmth here.", 6), ("beat_pulse", "Light pulses with the beat.", 6), ("echo", "Soft trails follow the movement.", 6)]
        if sl["s"] > v["duration"] * 0.6:
            options.append(("bw_to_colour", "Colour spreads out from the subject as the result is named.", 2))
        ok = [o for o in options if o[0] not in seen and allow(o[0]) and (loose or not EFFECTS[o[0]].get("big")) and simpler(o[0], need) == o[0] and not (o[0] == "echo" and not moves)]
        # A special look, then a calm shot, or nothing would feel special.
        if ok and (sl["drop"] or segs[-1]["effect"] in GENTLE or ok[0][2] < 0):
            fx, why, _ = min(ok, key=lambda o: (min(o[2], rank.get(o[0], 9) - 4), o[2]))
            seen.add(fx)
            masks += bool(EFFECTS[fx].get("mask"))
            if EFFECTS[fx].get("big"):
                big_at = sl["e"]
            if fx == "before_after":
                sh, second = pick.shots[pairs[0][1]], pairs[0][0]
        if sh["w"] / sh["h"] > 1.2 and sh.get("whole") and fx in GENTLE:
            fx, why = "blur_bg", "Cropping would cut this picture, so the whole shot floats on a soft background."
        if (sl["drop"] or (sl["beat"] and since > 4.5)) and since > 2.5:
            tr = ways[ti % len(ways)]
            ti, since = ti + 1, 0.0
            if TRANSITIONS[tr].get("mask") and not clear(pick.shots[segs[-1]["shot"]]):
                tr = TRANSITIONS[tr]["fallback"]
        segs.append(seg_for(pick, sl, sh, fx, tr, why, second=second, text=word if fx == "text_behind" else ""))
    wants = lambda e: not chosen or e in chosen
    over = []
    for p in v["phrases"]:
        x = PRICE.search(p["said"])
        if x and p["s"] >= hook_end - 0.3 and wants("badge") and not any(abs(o["s"] - p["s"]) < 3 for o in over):
            kind = "counter" if any(o["type"] == "badge" for o in over) else "badge"
            over.append({"id": f"o{len(over) + 1}", "type": kind, "s": round(p["s"], 3), "e": round(min(v["duration"], p["s"] + 2.4), 3), "text": x[0].strip(), "sub": "", "reason": f"The voice says “{p['said']}”, so the number shows big and counts up."})
        elif p["q"] and wants("search") and not any(o["type"] == "search" for o in over):
            # The whole question, back to where its sentence starts.
            n = v["phrases"].index(p)
            while n and not re.search(r"[.?!।]$", v["phrases"][n - 1]["said"].strip()):
                n -= 1
            a, line = v["phrases"][n]["s"], " ".join(x["text"] for x in v["phrases"][n : v["phrases"].index(p) + 1])
            if a < hook_end - 0.1 or len(line) > 44 or any(o["e"] > a for o in over):
                continue
            over.append({"id": f"o{len(over) + 1}", "type": "search", "s": round(a, 3), "e": round(min(v["duration"], a + 2.6), 3), "text": line, "sub": "", "reason": "The voice asks what the customer asks, so it is typed into a search box."})
    # Once in the reel the spoken words take the whole screen, over a quiet shot.
    if wants("kinetic") and str(energy).lower() not in CALM:
        for g in segs[2:]:
            a, z = g["s"], min(g["e"], g["s"] + 2.6)
            n = sum(len(p["text"].split()) for p in v["phrases"] if a - 0.1 <= p["s"] < z - 0.4)
            if g["effect"] in GENTLE and g["s"] > v["duration"] * 0.35 and z - a >= 1.3 and n >= 4 and not any(o["s"] < z + 0.3 and o["e"] > a - 0.3 for o in over):
                over.append({"id": f"o{len(over) + 1}", "type": "kinetic", "s": round(a, 3), "e": round(z, 3), "text": "", "sub": "", "reason": "This line carries the message, so its words fill the screen as they are spoken."})
                break
    plan = {"slots": slots, "segs": segs, "hooks": hooks, "overlays": over[:6], "sounds": [], "captions": {"on": job.input.get("captions", True), "style": st["caption"]},
            "summary": "Fast opening, pictures cut to the voice and the beat, a few strong looks with calm shots between them, and a clear end card.", "off": []}
    return complete(job, plan)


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
            "segments": [{k: g.get(k) for k in ("slot", "shot", "effect", "transition", "text", "reason") if g.get(k)} for g in current["segs"]],
            "hooks": [{"reel": h["reel"], "text": h["text"], "shot": h["seg"]["shot"], "effect": h["seg"]["effect"], "design": h.get("design")} for h in current["hooks"]],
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
- effect: an id from the list above. Build contrast: a showpiece every 3 to 5 s, on a drop or an important word, with calm shots (slow_zoom_in, slow_zoom_out, pan_left, pan_right, none) between. Do not use the same showpiece twice. First choose what the samples use{f" ({', '.join(st['fx'])})" if st.get('fx') else ''}, then what fits the words. Skip [loud] ones for a calm brand.
- Limits in seconds: {', '.join(f"{k} {v['min']}{'-' + str(v['max']) if v.get('max') else '+'}" for k, v in EFFECTS.items() if v.get('min'))}. At most 6 that need a clear person or object, and only on shots that have one.
- before_after needs "second" (the before shot) and both must be real. burst, split and collage take other shot ids in "more". text_behind needs "text": one or two strong words from the voice, at most 11 letters.
- transition is how the slot begins, an id from the list above. Mostly cut. A strong one about every 4 to 6 seconds, on a drop, a new sentence or a turn in the voice. Prefer {st['transitions']}, and vary them.
- hooks: exactly 3, one per reel, each with a different idea, line and shot. They replace slot v1. "design" is a different one each time from {list(HOOKS)}, "end_design" from {list(ENDS)}. Line: 3 to 7 words in the brand's text language, true to the voiceover.
- overlays: "badge" or "counter" for each spoken price, discount or deadline (exact words); "kinetic" once for the line that carries the message (needs no text, covers the picture, so over a calm shot); "callout" to point at a visible detail while its shot is on; "glass" for a real list of 2 to 4 points (text "a|b|c", heading in sub); "search" for a customer's question; "stamp" only for a promise the voice makes; "ribbon", "keyword", "label" for a strong word or a small fact; "sticker" with an asset id. At most one at a time, 1.2 to 2.8 s each, 3 to 8 in total, at least 4 different kinds if the words allow it. Text in the brand's text language, never an invented fact.
- sounds: extra ones only where they help, kind from {SOUNDS}. Transitions already get theirs.
- reason: one plain sentence for the user: what is said or heard there and why this fits.
Return JSON:
{{"summary":"2 sentences","segments":[{{"slot":"v1","shot":"id","offset":0.0,"effect":"none","second":null,"more":[],"text":"","bw":false,"transition":"cut","reason":""}}],
"hooks":[{{"reel":1,"type":"","text":"","shot":"id","effect":"punch_in","design":"stack","end_design":"bold","reason":""}}],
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
    segs, used = [], {}
    calm = job.doc("style")["energy"]

    def tidy(g, sl):
        fx = g.get("effect") if g.get("effect") in EFFECTS else "none"
        need = sl["e"] - sl["s"]
        fx = simpler(fx if fits(EFFECTS[fx], calm) else "slow_zoom_in", need)
        e = EFFECTS[fx]
        used[fx] = used.get(fx, 0) + 1
        if e.get("mask"):
            used["mask"] = used.get("mask", 0) + 1
        if (e.get("big") and used[fx] > 2) or (e.get("mask") and used["mask"] > 9):
            fx = "punch_in" if sl.get("drop") else "slow_zoom_in"
        second = g.get("second") if g.get("second") in shots and g.get("second") != g["shot"] else None
        if fx == "before_after" and not second:
            fx = "slow_zoom_in"
        ids = [x for x in dict.fromkeys(g.get("more") or []) if x in shots and x != g["shot"]] if isinstance(g.get("more"), list) else []
        lo, hi = EFFECTS[fx].get("more", (0, 0))
        tr = g.get("transition") if g.get("transition") in TRANSITIONS and fits(TRANSITIONS[g["transition"]], calm) else "cut"
        off = g.get("offset")
        seg = seg_for(pick, sl, shots[g["shot"]], fx, tr, str(g.get("reason", ""))[:400], float(off) if isinstance(off, (int, float)) else None, second=second if fx == "before_after" else None,
                      more=ids[:hi] if fx != "before_after" and len(ids) >= lo else (), text=str(g.get("text") or "").strip()[:16] if fx == "text_behind" else "")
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
        hooks.append({"id": f"h{n + 1}", "reel": n + 1, "s": 0.0, "e": e, "text": text[:70], "type": str(h.get("type", ""))[:60], "seg": g, "design": h.get("design"), "end_design": h.get("end_design"), "reason": str(h.get("reason", ""))[:400]})
    over, t_free = [], 0.0
    for x in sorted((x for x in o.get("overlays", []) if x.get("type") in OVERLAYS), key=lambda x: float(x.get("s", 0))):
        s = max(e if x["type"] != "sticker" else 0.0, float(x["s"]), t_free)
        d = float(np.clip(float(x.get("e", s + 2)) - float(x["s"]), 1.0, 3.2))
        if s + 0.8 > v["duration"] or (x["type"] == "sticker" and x.get("asset") not in assets) or (x["type"] not in ("sticker", "kinetic") and not str(x.get("text") or "").strip()):
            continue
        over.append({"id": f"o{len(over) + 1}", "type": x["type"], "s": round(s, 3), "e": round(min(s + d, v["duration"]), 3), "text": str(x.get("text") or "")[:120 if x["type"] == "glass" else 60], "sub": str(x.get("sub") or "")[:60], "asset": x.get("asset") if x["type"] == "sticker" else None, "reason": str(x.get("reason", ""))[:400]})
        t_free = over[-1]["e"]
    sounds = [{"t": round(float(x["t"]), 3), "kind": x["kind"], "reason": str(x.get("reason", ""))[:200]} for x in o.get("sounds", []) if x.get("kind") in SOUNDS and 0 <= float(x.get("t", -1)) < v["duration"]][:12]
    return complete(job, {**base, "segs": segs, "hooks": hooks, "overlays": over[:10], "sounds": sounds, "summary": str(o.get("summary", base["summary"]))[:600]})


# ---------- Changes from ticks ----------
_sign = lambda o: f"{o['type']}:{o.get('asset') or ''}:{str(o.get('text') or '').strip().lower()}"


def keep_refusals(plan):
    no = [tuple(x) for x in plan.get("refused", [])]
    plan["overlays"] = [o for o in plan["overlays"] if ("o", _sign(o)) not in no]
    for g in plan["segs"]:
        if (g["id"], g["effect"]) in no:
            g.update(effect="slow_zoom_in", reason="You turned the effect off here, so it is a plain slow zoom.")
            for k in EXTRA:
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
            for k in EXTRA:
                g.pop(k, None)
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
        if TRANSITIONS[g["transition"]].get("sfx"):
            kind, dt, db = TRANSITIONS[g["transition"]]["sfx"]
            add(g["s"] + dt, kind, db)
        if EFFECTS[g["effect"]].get("sfx"):
            kind, dt, db = EFFECTS[g["effect"]]["sfx"]
            d = g["e"] - g["s"]
            if g["effect"] in ("burst", "collage"):  # one sound for each picture that lands
                for x in range(1 + len(g.get("more") or [])):
                    add(g["s"] + d * x / (1 + len(g.get("more") or [])) if g["effect"] == "burst" else g["s"] + dt + 0.28 * x, kind, db)
            else:
                add(g["s"] + (0.36 * d if g["effect"] == "freeze" else dt), kind, db)
    for o in plan["overlays"]:
        add(o["s"], OVERLAYS[o["type"]]["sfx"], -19)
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
            if z - a > 0.05 and g["effect"] == "text_behind":
                b.append((65, 285, 950, 440, 1.5))  # keep other text off the big word
            if z - a > 0.05 and g["effect"] not in ("blur_bg", "split", "collage", "card_3d"):
                b += geometry.blocked(shots[g["shot"]], g["in"] + (a - g["s"]) * g["speed"], (z - a) * g["speed"])
        return b
    e0 = plan["hooks"][0]["e"]
    lines, prev = [], 1130
    ch = 400 if plan["captions"]["style"] == "stack" else 190
    for p in v["phrases"]:
        # Hold captions at the same height as long as the space is clear, so they do not jump.
        y, _ = geometry.place(ch, [prev, 1130, 980, 420], blocks(p["s"], p["e"]))
        prev = y
        lines.append(y)
    plan["caption_y"] = lines
    for o in plan["overlays"]:
        h = OVERLAYS[o["type"]]["h"]
        # Long enough to read: about three words a second, plus a moment to notice it.
        words = len(f"{o.get('text') or ''} {o.get('sub') or ''}".replace("|", " ").split())
        later = min([v["duration"], *(x["s"] for x in plan["overlays"] if x["s"] > o["s"])])
        if o["type"] not in ("kinetic", "sticker"):
            o["e"] = round(min(later, max(o["e"], o["s"] + 0.7 + words / 3.2)), 3)
        o["h"] = h
        if o["type"] == "kinetic":  # fills the screen on purpose; the captions step aside
            o["y"], o["clash"] = 760, 0
            continue
        cap = [(65, y - ch / 2 - 10, 950, ch + 20, 5.0) for p, y in zip(v["phrases"], lines) if p["s"] < o["e"] and p["e"] > o["s"]]
        o["y"], o["clash"] = geometry.place(h, [450, 700, 900], blocks(o["s"], o["e"]) + cap)
    for h in plan["hooks"]:
        # Captions stay off while the hook line is up, so only the picture matters here.
        rows = int(np.clip(np.ceil(len(h["text"]) * 80 / 900), 1, 3))
        tall = h.get("design") in ("stack", "tape")
        h["h"] = 560 if tall else rows * 168 + 20
        h["y"], h["clash"] = geometry.place(h["h"], [560 if tall else 360 + rows * 84, 660, 860, 1000], blocks(0, e0, h["reel"]))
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
        complete(job, plan)
    else:
        try:
            plan = llm_plan(job, llm, base)
        except NoAI as e:
            if llm.on:
                job.log("brain", f"My plan did not come out right ({e}), so this one follows my editing rules.")
            plan = base
        enforce(plan, job.input.get("prompt"))
        complete(job, plan)
    return finish(job, plan)


def view(job: Job, plan):
    """What the user ticks: special moments first, then every shot."""
    v, st = job.doc("voice"), job.doc("style")
    shots = {s["id"]: s for s in job.doc("footage")["shots"]}
    off = set(plan.get("off", []))
    said = lambda s, e: " ".join(p["said"] for p in v["phrases"] if p["s"] < e - 0.05 and p["e"] > s + 0.05)
    items = [{"id": h["id"], "kind": "Opening", "title": f"Reel {h['reel']}: “{h['text']}”", "s": 0.0, "e": h["e"], "reel": h["reel"], "reason": h["reason"], "said": said(0, h["e"])} for h in plan["hooks"]]
    for g in plan["segs"][1:]:
        if g["effect"] not in GENTLE or g.get("user"):
            items.append({"id": "fx_" + g["id"], "kind": "Effect", "title": EFFECT_NAME[g["effect"]] + (f": “{g['text']}”" if g.get("text") else "") + (", black and white" if g.get("bw") else ""), "s": g["s"], "e": min(g["e"], g["s"] + 3), "reel": 1, "reason": g["reason"], "said": said(g["s"], g["e"]), "user": g.get("user", False)})
        elif g["transition"] != "cut":
            items.append({"id": "tr_" + g["id"], "kind": "Transition", "title": TRANS_NAME[g["transition"]], "s": max(0, g["s"] - 0.8), "e": min(g["e"], g["s"] + 1.2), "reel": 1, "reason": "Marks a turn in the voice or a strong beat, so the change feels planned.", "said": said(g["s"] - 0.8, g["s"] + 1.2)})
    for o in plan["overlays"]:
        items.append({"id": o["id"], "kind": OVERLAYS[o["type"]]["name"], "title": (o.get("text") or "").replace("|", ", ") or (said(o["s"], o["e"]) if o["type"] == "kinetic" else "Image"), "s": o["s"], "e": o["e"], "reel": 1, "reason": o["reason"], "said": said(o["s"], o["e"])})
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
    kinds = {"Opening": 0, "Effect": 1, "Transition": 3, **{x["name"]: 1 for x in OVERLAYS.values()}}
    trans = [x for x in items if x["kind"] == "Transition"]
    for x in trans[4:]:
        items.remove(x)
    items.sort(key=lambda x: (kinds.get(x["kind"], 4), x["s"]))
    rows = [{"id": "shot_" + g["id"], "s": g["s"], "e": g["e"], "what": shots[g["shot"]]["what"], "shot": g["shot"], "effect": EFFECT_NAME[g["effect"]], "transition": TRANS_NAME[g["transition"]], "said": said(g["s"], g["e"]), "reason": g["reason"],
             "from": "older clips" if shots[g["shot"]].get("library") else "stock" if shots[g["shot"]].get("stock") else "", "speed": g["speed"]} for g in plan["segs"]]
    return {"summary": plan["summary"], "note": plan.get("note", ""), "items": items, "shots": rows, "hooks": [{"reel": h["reel"], "text": h["text"], "type": h["type"]} for h in plan["hooks"]],
            "total": plan["total"], "style": {"font": st["font"], "palette": st["palette"], "from": st["from"]}}
