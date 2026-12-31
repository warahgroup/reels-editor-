"""The discussion room and the idea list: Karna pushes ideas, everyone answers honestly, Shakuni picks."""
from . import cast
from .app_client import Job
from .catalog import help_text
from .llm import LLM, NoAI

EFFECTS_HELP = help_text()


def context(job: Job, shots=True):
    v, st, f, k = job.doc("voice"), job.doc("style"), job.doc("footage"), job.brand["kit"]
    i = job.input
    fest = i.get("festival") or {}
    out = [
        f"BRAND: {job.brand['name']}. {k.get('about', '')} Text language: {k.get('text_lang', 'english')}. Must appear: {k.get('must_words', '') or 'nothing special'}. Phone: {k.get('phone', '')}. WhatsApp: {k.get('whatsapp', '')}. Place: {k.get('location', '')}. Call to action: {k.get('cta', '')}.",
        f"USER'S INSTRUCTIONS (follow exactly): {i.get('prompt') or 'none'}",
        f"FESTIVAL REEL: {fest.get('name')}, with {fest.get('elements')}" if fest.get("on") else "FESTIVAL REEL: no",
        f"VOICEOVER ({v['duration']:.1f} s): " + " ".join(f"[{p['s']:.1f}]{p['said']}" for p in v["phrases"]),
        f"STYLE: {st['look']} Shots about {st['shot_seconds']} s. Energy {st['energy']}. Effects seen in samples: {'; '.join(st['effects']) or 'not studied'}",
    ]
    if shots:
        out.append("FOOTAGE: " + "; ".join(f"{s['id']} ({s['end'] - s['start']:.1f}s, quality {s['quality']:.0f}, hook {s['hook']:.0f}{', before' if s['ba'] == 'before' else ', after' if s['ba'] == 'after' else ''}{', from older clips' if s.get('library') else ''}) {s['what']}" for s in f["shots"]))
        if f["pitches"]:
            out.append("FOOTAGE READER'S IDEAS: " + "; ".join(f["pitches"]))
    if job.taste:
        out.append("THIS BRAND'S TASTE, newest first (respect it): " + "; ".join(f"[{t['kind']}] {t['text']}" for t in job.taste[:40]))
    if job.doc("brain_notes"):
        out.append("THE USER TOLD THE BRAIN IN CHAT: " + "; ".join(job.doc("brain_notes")))
    return "\n".join(out)


def discuss(job: Job, llm: LLM):
    members = ["supervisor", "voice", "music", "style", "footage", "creative", "brain"]
    job.meeting("What should this reel say?", members)
    v, st, f, m = job.doc("voice"), job.doc("style"), job.doc("footage"), job.doc("music")
    brief = None
    try:
        def check(o):
            talk = [t for t in o["talk"] if t["who"] in members and t["full"]]
            if len(talk) < 4 or not o["brief"]["message"]:
                raise ValueError("talk or brief missing")
            return {"talk": talk, "brief": o["brief"]}
        o = llm.ask("text", f"""Seven editors discuss a new Instagram ad reel. Each speaks from what they really found below; nobody invents facts. Nothing is decided yet.
{', '.join(f'{x} = {cast.NAMES[x]}, {cast.ROLES[x]}' for x in members)}
{context(job)}
MUSIC: {m['tempo']} bpm, big moments at {m['drops'][:8]} seconds.
PLAYBOOK:
{job.playbook[:5000]}

Return JSON: {{"talk":[8 to 11 items {{"who":"id","short":"max 8 words, general, with no names, prices, phone numbers or client details","full":"1 or 2 plain sentences"}}],
"brief":{{"message":"the one thing a viewer must remember","audience":"","offer":"exact offer words from the voiceover or empty","tone":"","strengths":[],"risks":[],"facts":["prices, numbers, names and places exactly as spoken"]}}}}""", check=check)
        for t in o["talk"]:
            job.say(t["who"], "room", str(t.get("short", ""))[:80], str(t["full"]))
        brief = o["brief"]
    except NoAI as e:
        if llm.on:
            job.log("supervisor", f"The discussion used my own notes ({e}).")
        job.say("voice", "room", f"The voice runs {v['duration']:.0f} seconds.", f"The clean voiceover is {v['duration']:.1f} seconds, cut from {v['was']:.0f}.")
        job.say("music", "room", "Beats are marked and ready." if m["beats"] else "No song. Voice leads.")
        job.say("style", "room", f"Keep shots near {st['shot_seconds']} seconds.")
        job.say("footage", "room", f"We have {len(f['shots'])} moments to use.")
        job.say("creative", "room", "Three different openings, please.")
        job.say("supervisor", "room", "Noted. Ideas next.")
        brief = {"message": v["phrases"][0]["said"], "audience": "", "offer": "", "tone": st["energy"], "strengths": [], "risks": [], "facts": []}
    job.save("brief", brief)
    job.flush()
    job.end_meeting(members)


def rule_ideas(job):
    f, v = job.doc("footage"), job.doc("voice")
    best = sorted(f["shots"], key=lambda s: -s["hook"])
    people = any(s["faces"] or s.get("person") for s in f["shots"])
    out = [
        {"title": "Open on the strongest shot", "detail": "The first picture is the best moment in the footage, with one big line of text. Each reel gets its own text design.", "effect": "hook"},
        {"title": "Speed ramp into the big beat", "detail": "The picture rushes, then falls into slow motion exactly when the music hits.", "effect": "speed_ramp"},
        {"title": "Hits on the big beats", "detail": "Impact zooms, shakes and light pulses land only on the strong moments, not on every beat.", "effect": "punch_in", "also": ["shake", "beat_pulse", "glitch", "echo"]},
        {"title": "Make the subject stand out", "detail": "The main subject is cut out for a pop, a freeze with a drawn line, a poster or neon look, or a lens-blur background.", "effect": "cutout_pop", "also": ["freeze", "poster", "neon", "focus", "splash"]},
        {"title": "Camera moves with real depth", "detail": "Still-looking shots get depth, a floating card or a film look, so nothing feels flat.", "effect": "parallax", "also": ["dolly_zoom", "card_3d", "glow", "film", "loupe"]},
        {"title": "Moving words across the screen", "detail": "Once in the reel the spoken words fill the screen in time with the voice.", "effect": "kinetic", "also": ["search"]},
        {"title": "Word-by-word captions", "detail": "Short captions follow the voice, with the key word highlighted.", "effect": "captions"},
        {"title": "End card with contact", "detail": "Logo, phone, WhatsApp and place, with a clear call to action. Each reel gets its own card design.", "effect": "end_card"},
    ]
    if people:
        out.insert(3, {"title": "Big word behind the person", "detail": "The most important spoken word stands behind the person, as if it were in the room.", "effect": "text_behind"})
    if len(f["shots"]) >= 4:
        out.insert(3, {"title": "Several shots at once", "detail": "A split screen, a photo wall or a fast burst shows the range of the work in two seconds.", "effect": "burst", "also": ["split", "collage"]})
    if f["before_after"]:
        out.insert(1, {"title": "Before and after reveal", "detail": "A slider moves from the start of the work to the finished result.", "effect": "before_after"})
    if any(any(c.isdigit() for c in p["said"]) for p in v["phrases"]):
        out.append({"title": "Badge on the number", "detail": "When a number or price is spoken, it counts up on a seal or as huge figures.", "effect": "badge", "also": ["counter"]})
    if (job.input.get("festival") or {}).get("on"):
        out.append({"title": f"{job.input['festival'].get('name') or 'Festival'} decorations", "detail": f"Drawn elements around the frame: {job.input['festival'].get('elements') or 'lamps and kolam'}.", "effect": "festival"})
    if len(best) > 3 and best[0]["file_dur"]:
        out.append({"title": "Colour spreads from the subject", "detail": "One shot starts in black and white and colour spreads out as the result is named.", "effect": "bw_to_colour"})
    return [{**x, "ok": True, "why": "The footage and tools allow it.", "pick": True} for x in out]


def ideas(job: Job, llm: LLM, answer=None):
    members = ["creative", "supervisor", "style", "footage", "fixer", "sound", "brain"]
    prev = job.doc("view_ideas")
    redo = ""
    if answer and prev:
        redo = f"\nEARLIER LIST: {[(i['title'], answer['ticks'].get(i['id'], True)) for i in prev['ideas']]}\nTHE USER SAID: {answer.get('comment', '')} {answer.get('comments', {})}\nKeep the ideas they ticked, drop the ones they refused, and do what they asked."
    job.meeting("Which ideas will work?", members)
    try:
        job.agent("creative", "working", "Pushing every idea")
        first = llm.ask("text", f"""You are Karna, a fearless creative director for Instagram ads. Give 10 to 14 strong, specific ideas for this reel: hooks, effects on named shots, text moments, transitions, sound moments. Name the effects from the list below, spread them (no effect twice) and match them to the brand's energy. Use the shot ids. Better than the sample reels, not a copy.
{EFFECTS_HELP}
{context(job)}
BRIEF: {job.doc('brief')}{redo}
Return JSON: {{"ideas":[{{"title":"max 7 words","detail":"what exactly happens, where, on which shot"}}]}}""", check=lambda o: o if len(o["ideas"]) >= 5 else (_ for _ in ()).throw(ValueError("need at least 5 ideas")))

        def check(o):
            r = [{"title": str(i["title"])[:80], "detail": str(i["detail"])[:400], "ok": bool(i["possible"]), "why": str(i["why"])[:300], "by": i["by"] if i.get("by") in cast.NAMES else "supervisor", "pick": bool(i.get("pick")) and bool(i["possible"])} for i in o["ideas"]]
            if sum(i["pick"] for i in r) < 3:
                raise ValueError("pick at least 3 ideas")
            return r
        listed = llm.ask("text", f"""The team answers each idea honestly. {EFFECTS_HELP}
{context(job)}
IDEAS: {first['ideas']}{redo}
For each idea: possible true or false; why (one plain sentence; if not possible as written but a small change makes it work, change "detail" and say so); by: the agent id best placed to answer, from {list(cast.NAMES)}. Then Shakuni, the Supervisor, sets pick true on the best 5 to 8 that work together and follow the user's instructions and taste.
Return JSON: {{"ideas":[{{"title":"","detail":"","possible":true,"why":"","by":"fixer","pick":true}}]}}""", check=check)
        for i in listed[:8]:
            job.say("creative" if i["pick"] else i["by"], "room", "Yes, that works." if i["ok"] else "Not possible with this footage.", f"{i['title']}: {i['why']}")
    except NoAI as e:
        if llm.on:
            job.log("creative", f"I used my standard idea list ({e}).")
        listed = rule_ideas(job)
        if answer and prev:
            no = {i["title"] for i in prev["ideas"] if not answer["ticks"].get(i["id"], True)}
            listed = [i for i in listed if i["title"] not in no]
        for i in listed[:5]:
            job.say("creative", "room", i["title"], i["detail"])
        job.say("supervisor", "room", "These work together. Good.")
    listed.sort(key=lambda i: (not i["pick"], not i["ok"]))
    for n, i in enumerate(listed):
        i["id"] = f"i{n + 1}"
    job.save("view_ideas", {"ideas": listed, "round": (prev or {}).get("round", 0) + 1})
    job.flush()
    job.end_meeting(members)
