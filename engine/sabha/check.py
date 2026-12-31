"""Yudhishthira checks the export; Bhishma judges the ad; Shakuni checks the sound."""
import re

import numpy as np

from . import audio, geometry
from .app_client import Job
from .catalog import EFFECTS
from .creative import context
from .llm import LLM, NoAI
from .media import ff, ff_text, probe


# ---------- Voice and music (Shakuni) ----------
DEFAULT = {"music_db": -17.0, "swell_db": -9.0, "max_pause": 0.45, "question_pause": 0.75, "restored": [], "extra_cuts": [], "music_start": None}


def clean_actions(o, params, raw, words):
    """Turn requested changes into safe settings."""
    p = {**params, "restored": list(params["restored"]), "extra_cuts": list(params["extra_cuts"])}
    f = lambda k: float(o.get(k) or 0)
    p["music_db"] = float(np.clip(p["music_db"] + f("music_louder_db"), -30, -8))
    p["swell_db"] = float(np.clip(p["swell_db"] + f("swell_louder_db"), -22, -3))
    p["max_pause"] = float(np.clip(p["max_pause"] + f("longer_pauses_s"), 0.2, 1.2))
    p["question_pause"] = float(np.clip(p["question_pause"] + f("longer_question_gap_s"), 0.2, 2.0))
    if o.get("music_start") is not None:
        p["music_start"] = max(0.0, float(o["music_start"]))
    n = len(raw["cuts"]) + len(p["extra_cuts"])
    for i in o.get("restore_cuts") or []:
        if 0 <= int(i) < n and int(i) not in p["restored"]:
            p["restored"].append(int(i))
    for c in o.get("cut_words") or []:
        a, b = int(c["from"]), int(c["to"])
        # Indexes refer to the clean voiceover the user just heard.
        if 0 <= a <= b < len(words) and b - a < len(words) * 0.5:
            p["extra_cuts"].append({"from": words[a]["src"], "to": words[b]["src"], "why": str(c.get("why", "asked for"))[:120]})
    return p


ACTIONS = """{"music_louder_db": 0 (negative is quieter, change by 2 to 5), "swell_louder_db": 0 (music in gaps and on the end card), "longer_pauses_s": 0 (negative is tighter), "longer_question_gap_s": 0, "music_start": null or second of the song to start from, "restore_cuts": [cut numbers to put back], "cut_words": [{"from":0,"to":0,"why":""}]}"""


def _lists(job):
    raw, v = job.doc("voice_raw"), job.doc("voice")
    cuts = [*raw["cuts"], *job.doc("audio_params")["extra_cuts"]]
    return "CUTS MADE: " + "; ".join(f"{i}: “{' '.join(w['w'] for w in raw['words'][c['from'] : c['to'] + 1])}” ({c['why']})" for i, c in enumerate(cuts)) + "\nCLEAN VOICEOVER WORDS: " + " ".join(f"[{i}]{w['w']}" for i, w in enumerate(v["words"]))


def audio_round(job: Job, llm: LLM, params):
    """One check. Returns (ok, message, new params)."""
    mix = job.dir / "mix.wav"
    i, peak = audio.lufs(mix)
    ratio = job.docs.get("_ratio", 15)
    raw, v = job.doc("voice_raw"), job.doc("voice")
    if job.input.get("music") and not job.doc("music_raw").get("none") and ratio < 9:
        return False, "The music fights the voice. Bring it down.", {**params, "music_db": params["music_db"] - 3}
    if not llm.on:
        return True, f"Voice is clear, {ratio:.0f} dB above the music.", params
    mp3 = job.dir / "mix_small.mp3"
    ff("-i", mix, "-ac", 1, "-b:a", "80k", mp3)
    try:
        o = llm.ask("flash", f"""You supervise sound for an Instagram ad. Listen to this mix. It is {i:.0f} LUFS and the voice sits {ratio:.0f} dB over the music.
{_lists(job)}
Check only real problems: words cut off or missing, a mistake or repeat still in, a cut that broke the meaning, music that hides words, music gaps that feel empty, an abrupt ending. Small taste points are fine.
Return JSON: {{"ok": true or false, "who": "voice" or "music", "short": "max 8 words, no client details", "full": "one or two sentences", "change": {ACTIONS}}}""", [mp3])
        if o.get("ok"):
            return True, str(o.get("full") or "Voice and music sit well together."), params
        new = clean_actions(o.get("change") or {}, params, raw, v["words"])
        return new == params, str(o.get("full", ""))[:500], new
    except (NoAI, ValueError, TypeError, KeyError, AttributeError) as e:
        job.log("supervisor", f"I checked the levels but could not listen with Gemini ({e}).")
        return True, f"Voice is clear, {ratio:.0f} dB above the music.", params


def audio_feedback(job: Job, llm: LLM, params, text):
    """The user's words at the first stop, turned into changes."""
    raw, v = job.doc("voice_raw"), job.doc("voice")
    try:
        o = llm.ask("lite", f"""The user listened to the cleaned voiceover with music and wants changes: “{text}”
{_lists(job)}
Now: music {params['music_db']} dB under the voice, gaps {params['swell_db']} dB, song {job.doc('music_raw').get('an', {}).get('duration', 0)} s long.
Turn the request into this JSON, using 0, null or [] for anything not asked: {ACTIONS}""")
        return clean_actions(o, params, raw, v["words"]), ""
    except (NoAI, ValueError, TypeError, KeyError, AttributeError):
        p, t = dict(params), text.lower()
        hit = False
        if re.search(r"music|song|beat|பாட்டு|இசை", t):
            if re.search(r"low|quiet|soft|less|down|reduce|குறை", t):
                p["music_db"], p["swell_db"], hit = p["music_db"] - 4, p["swell_db"] - 3, True
            elif re.search(r"loud|more|up|increase|high|அதிக", t):
                p["music_db"], p["swell_db"], hit = p["music_db"] + 4, p["swell_db"] + 2, True
        if re.search(r"gap|pause|slow", t):
            p["max_pause"], hit = min(1.2, p["max_pause"] + 0.25), True
        if re.search(r"tight|fast", t):
            p["max_pause"], hit = max(0.2, p["max_pause"] - 0.2), True
        return p, "" if hit else "Without the Gemini key I only understand simple requests here, such as “music lower”, “music louder”, “longer pauses” or “tighter”."


# ---------- Finished reels ----------
def tech(job: Job, plan, reel, path):
    i = probe(path)
    out = []
    ok = lambda name, good, detail: out.append({"name": name, "ok": bool(good), "detail": detail})
    ok("Size", (i["w"], i["h"]) == (1080, 1920), f"{i['w']} x {i['h']}")
    ok("Length", abs(i["duration"] - plan["total"]) < 0.25, f"{i['duration']:.1f} s")
    l, peak = audio.lufs(path)
    ok("Loudness", -16 <= l <= -12 and peak <= -0.5, f"{l:.1f} LUFS, peak {peak:.1f} dB")
    t = ff_text("-i", path, "-vf", "blackdetect=d=0.2:pix_th=0.06,freezedetect=n=-58dB:d=1.2", "-an", "-f", "null", "-")
    black = [float(x) for x in re.findall(r"black_start:([\d.]+)", t)]
    freeze = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", t) if float(x) < plan["voice"] - 0.2]
    ok("No black frames", not black, "none" if not black else "at " + ", ".join(f"{x:.1f}s" for x in black))
    ok("No frozen picture", not freeze, "none" if not freeze else "at " + ", ".join(f"{x:.1f}s" for x in freeze))
    cap = 200 if plan["captions"]["style"] == "stack" else 95
    ys = [(y - cap, y + cap) for y in plan["caption_y"]] + [(x["y"] - x["h"] / 2, x["y"] + x["h"] / 2) for x in [*plan["overlays"], *plan["hooks"]]]
    ok("Text in the safe area", all(a >= geometry.SAFE["top"] - 1 and b <= geometry.SAFE["bottom"] + 1 for a, b in ys), "clear of Instagram's buttons and caption")
    quick = [o for o in plan["overlays"] if o["type"] not in ("kinetic", "sticker") and o["e"] - o["s"] < 0.45 + len(f"{o.get('text') or ''} {o.get('sub') or ''}".split()) / 4.5]
    ok("Text stays long enough to read", not quick, "yes" if not quick else "short at " + ", ".join(f"{o['s']:.1f}s" for o in quick))
    looks = [plan["hooks"][reel - 1]["seg"]["effect"], *(g["effect"] for g in plan["segs"][1:])]
    twice = [a for a, b in zip(looks, looks[1:]) if a == b and EFFECTS[a].get("big")]
    ok("Looks vary", not twice, f"{len(set(looks))} different looks" if not twice else "the same showpiece plays twice in a row")
    clash = [o for o in [*plan["overlays"], plan["hooks"][reel - 1]] if o.get("clash", 0) > 1.2]
    ok("Text off faces", not clash, "clear" if not clash else f"tight at {', '.join(str(round(o['s'], 1)) + 's' for o in clash)}")
    return out


def ad(job: Job, llm: LLM, plan, reel, path):
    """Bhishma watches as a customer would. Returns a score, or None without AI."""
    small = job.dir / f"ad{reel}.mp4"
    ff("-i", path, "-vf", "scale=-2:640", "-c:v", "libx264", "-crf", 28, "-preset", "veryfast", "-c:a", "aac", "-b:a", "64k", small)
    k = job.brand["kit"]
    try:
        o = llm.ask("flash", f"""You are a customer scrolling Instagram who sees this ad, and also a strict ad judge. Watch it with sound.
{context(job, shots=False)}
Correct facts: phone {k.get('phone') or 'none'}, WhatsApp {k.get('whatsapp') or 'none'}, place {k.get('location') or 'none'}, offers exactly as in the voiceover.
Judge: is the message clear in the first 3 seconds; does the hook stop you; are phone, price and offer exactly right on screen; is there a reason to call; does any text cover a face or the work, have broken letters or go by too fast; do pictures match the words.
Score 0 to 100; 70 means you would post it.
Return JSON: {{"score": 0, "good": ["short points"], "problems": [{{"at": seconds, "what": "", "fix": "what to change in the edit"}}], "facts_right": true, "verdict": "one sentence"}}""", [small], lambda o: {"score": int(np.clip(float(o["score"]), 0, 100)), "good": [str(x)[:200] for x in o.get("good", [])][:5], "problems": [{"at": float(x.get("at") or 0), "what": str(x.get("what", ""))[:300], "fix": str(x.get("fix", ""))[:300]} for x in o.get("problems", [])][:6], "facts_right": bool(o.get("facts_right", True)), "verdict": str(o.get("verdict", ""))[:300]})
        return o
    except NoAI as e:
        if llm.on:
            job.log("ad", f"I could not judge reel {reel} this time ({e}).")
        return None
