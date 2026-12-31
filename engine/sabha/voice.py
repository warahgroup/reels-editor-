"""Draupadi, the Voice agent: transcript, cuts, clean audio and a word-by-word timing map."""
import re

import numpy as np

from . import audio
from .app_client import Job, StopJob
from .llm import LLM, NoAI
from .media import SR, ff, probe

FILLERS = {"um", "umm", "uh", "uhh", "uhm", "ah", "aah", "aa", "aaa", "er", "erm", "hmm", "hm", "mm", "mmm", "eh",
           "ஆ", "ஆஆ", "அ", "அஅ", "ம்", "ம்ம்", "ம்ம்ம்", "உம்", "அம்", "अ", "आ", "उम", "हम्म", "हूँ"}
norm = lambda w: re.sub(r"[^\w\u0900-\u097F\u0B80-\u0BFF]", "", w).lower()
LANG_NAME = {"tamil": "Tamil, in Tamil script", "english": "English", "tanglish": "Tanglish: Tamil words written in English letters, mixed with common English words", "hindi": "Hindi, in Devanagari script"}


def rule_cuts(words):
    """Fillers, and phrases said twice in a row (the first try goes, the second stays)."""
    k = [norm(w["w"]) for w in words]
    cuts = [{"from": i, "to": i, "why": "filler sound"} for i, x in enumerate(k) if x in FILLERS]
    # Compare without the fillers, so “at the shop, um, at the shop” is still caught.
    at = [i for i, x in enumerate(k) if x not in FILLERS]
    k = [k[i] for i in at]
    i, n = 0, len(k)
    while i < n:
        for size in range(min(8, (n - i) // 2), 0, -1):
            a, b = k[i : i + size], k[i + size : i + 2 * size]
            # One repeated word is often on purpose ("very very"), so it needs a pause too.
            if a == b and all(a) and (size >= 2 or words[at[i + 1]]["s"] - words[at[i]]["e"] > 0.25):
                cuts.append({"from": at[i], "to": at[i + size - 1], "why": "said twice"})
                i += size
                break
        else:
            i += 1
    return sorted(cuts, key=lambda c: c["from"])


def studio(a):
    """A voice chain set by the recording itself: how loud its background is, how boomy and how sharp the voice is."""
    hop = SR // 50
    n = len(a) // hop
    fr = a[: n * hop].reshape(n, hop)
    rms = np.sqrt((fr**2).mean(1)) + 1e-7
    live = rms[rms > 1e-5]
    floor = 20 * np.log10(np.quantile(live, 0.08)) if len(live) else -70
    speech = 20 * np.log10(np.quantile(live, 0.85)) if len(live) else -20
    loud = fr[rms > np.quantile(rms, 0.6)][:1500]
    S = (np.abs(np.fft.rfft(loud * np.hanning(hop), axis=1)) ** 2).mean(0) if len(loud) else np.ones(hop // 2 + 1)
    f = np.fft.rfftfreq(hop, 1 / SR)
    band = lambda lo, hi: 10 * np.log10(S[(f >= lo) & (f < hi)].mean() + 1e-12)
    body = band(300, 2000)
    mud = float(np.clip((band(150, 350) - body - 6) * -0.35, -4, 0))
    bright = float(np.clip((-14 - (band(3000, 5500) - body)) * 0.35, 0, 4))
    air = float(np.clip((-26 - (band(8000, 13000) - body)) * 0.2, 0, 3))
    # Never more than 18 dB of noise removal: beyond that a voice sounds under water.
    nr = float(np.clip(24 - (speech - floor) * 0.35, 6, 18))
    return ",".join([
        "highpass=f=78", "adeclick=w=40:o=60:t=4", f"afftdn=nr={nr:.0f}:nf={np.clip(floor, -75, -25):.0f}:tn=1",
        f"equalizer=f=240:t=q:w=1:g={mud:.1f}", f"equalizer=f=4000:t=q:w=0.9:g={bright + 0.8:.1f}", f"highshelf=f=9500:g={air:.1f}",
        "deesser=i=0.35:m=0.5:f=0.5:s=o",
        f"acompressor=threshold={np.clip(speech - 1, -34, -10):.0f}dB:ratio=2.2:attack=12:release=160:knee=5",
        f"acompressor=threshold={np.clip(speech + 5, -26, -5):.0f}dB:ratio=4:attack=2:release=60:knee=3"])


def transcribe(job: Job, llm: LLM, compute):
    """One-time work: join files, transcribe, find what to cut. Saved, so a redo is free."""
    parts = []
    for f in job.input["voice"]:
        p = job.fetch(f)
        if not probe(p)["audio"]:
            raise StopJob(f"The voiceover file “{job.files[f]['name']}” has no sound in it.")
        parts.append(audio.load(p))
        parts.append(np.zeros(int(0.4 * SR), np.float32))
    raw = job.dir / "voice_raw.wav"
    audio.save(raw, np.concatenate(parts))
    clean = job.dir / "voice_denoised.wav"
    ff("-i", raw, "-af", studio(audio.load(raw)), "-ar", SR, clean)
    job.say("voice", "music", "Got the voiceover. Listening now.")
    r = compute.transcribe(clean, ", ".join(x for x in (job.brand["name"], job.brand["kit"].get("must_words"), job.brand["kit"].get("location")) if x))
    words = [w for w in r["words"] if w["w"].strip()]
    if not words:
        raise StopJob("I could not hear any words in the voiceover. Check that the right file was added.")
    cuts, questions, lang = rule_cuts(words), [], r["lang"]
    if llm.on:
        small = job.dir / "voice_small.mp3"
        ff("-i", clean, "-ac", 1, "-b:a", "64k", small)
        listing = " ".join(f"[{i}]{w['w']}" for i, w in enumerate(words))

        def check(o):
            n, cut = len(words), []
            for c in o.get("cuts", []):
                a, b = int(c["from"]), int(c["to"])
                if 0 <= a <= b < n:
                    cut.append({"from": a, "to": b, "why": str(c.get("why", ""))[:120]})
            if sum(c["to"] - c["from"] + 1 for c in cut) > 0.6 * n:
                raise ValueError("cuts remove most of the voiceover")
            return {**o, "cuts": cut}
        try:
            o = llm.ask("flash", f"""You are a careful {r['lang']} dialogue editor. Listen to this voiceover for an ad (one speaker). A machine transcript follows, each word with its index in brackets.
1. "fixes": words the machine got wrong. Keep one entry per index, same number of words, written in the language's own script. Fix only words you clearly hear differently. Brand name to spell exactly: {job.brand['name']}.
2. "cuts": index ranges to remove: false starts, mistakes the speaker then corrected, sentences said twice (keep the best take, usually the last), and filler sounds. Never cut a price, phone number, place or offer unless it is repeated by mistake. If unsure, do not cut.
3. "questions": index of the last word of each question.
4. "language": ISO code spoken.
Return JSON: {{"fixes":[{{"i":0,"w":""}}],"cuts":[{{"from":0,"to":0,"why":""}}],"questions":[],"language":"ta"}}

TRANSCRIPT
{listing}""", [small], check)
            for f in o.get("fixes", []):
                if 0 <= int(f["i"]) < len(words) and str(f["w"]).strip():
                    words[int(f["i"])]["w"] = str(f["w"]).strip()
            # Plain filler sounds always go, even if the model missed one.
            covered = {i for c in o["cuts"] for i in range(c["from"], c["to"] + 1)}
            o["cuts"] = sorted([*o["cuts"], *(c for c in cuts if c["why"] == "filler sound" and c["from"] not in covered)], key=lambda c: c["from"])
            cuts, questions, lang = o["cuts"], [int(q) for q in o.get("questions", []) if 0 <= int(q) < len(words)], o.get("language", lang)
            job.say("voice", "supervisor", f"Checked every word. {len(cuts)} bits to cut.", "Cuts: " + ("; ".join(f"“{' '.join(w['w'] for w in words[c['from']:c['to']+1])}” ({c['why']})" for c in cuts) or "none"))
        except NoAI as e:
            job.log("voice", f"The Gemini word check did not work ({e}), so I used my own rules for cuts.")
    questions = sorted(set(questions) | {i for i, w in enumerate(words) if w["w"].rstrip().endswith("?")})
    doc = {"lang": lang, "words": words, "cuts": cuts, "questions": questions, "clean": job.upload(clean, "work")}
    job.save("voice_raw", doc)
    return doc


def build(job: Job, llm: LLM, params):
    """Apply the cuts, tighten pauses and rebuild the timing map."""
    raw = job.doc("voice_raw")
    words = raw["words"]
    a = audio.load(job.fetch(raw["clean"]))
    gone = set()
    for n, c in enumerate(raw["cuts"] + params.get("extra_cuts", [])):
        if n not in params.get("restored", []):
            gone |= set(range(c["from"], c["to"] + 1))
    keep = [i for i in range(len(words)) if i not in gone]
    if not keep:
        raise StopJob("Every word in the voiceover was marked as a mistake. Please check the file.")
    hop = SR // 100
    rms = np.sqrt(np.convolve(a**2, np.ones(hop) / hop, "same"))[::hop]

    def quiet(lo, hi):
        """The quietest moment between two times, so a cut never clips a sound."""
        i, j = int(lo * 100), max(int(lo * 100) + 1, int(hi * 100))
        seg = rms[i:j]
        return (i + int(np.argmin(seg))) / 100 if len(seg) else lo

    total = len(a) / SR
    runs, cur = [], [keep[0]]
    for i in keep[1:]:
        gap = words[i]["s"] - words[cur[-1]]["e"]
        if i != cur[-1] + 1 or gap > params["max_pause"]:
            runs.append(cur)
            cur = [i]
        else:
            cur.append(i)
    runs.append(cur)
    out, new, t = [], [], 0.0
    for n, r in enumerate(runs):
        f, l = r[0], r[-1]
        prev_end = words[f - 1]["e"] if f else 0.0
        next_start = words[l + 1]["s"] if l + 1 < len(words) else total
        s = quiet(max(prev_end, words[f]["s"] - 0.16), words[f]["s"]) if words[f]["s"] - prev_end > 0.02 else words[f]["s"]
        e = quiet(words[l]["e"], min(next_start, words[l]["e"] + 0.22)) if next_start - words[l]["e"] > 0.02 else words[l]["e"]
        e = max(e, words[l]["s"] + 0.05)
        piece = a[int(s * SR) : int(e * SR)].copy()
        k = min(len(piece) // 2, int(0.008 * SR))
        if k:
            piece[:k] *= np.linspace(0, 1, k)
            piece[-k:] *= np.linspace(1, 0, k)
        for i in r:
            new.append({"w": words[i]["w"], "s": round(t + words[i]["s"] - s, 3), "e": round(t + min(words[i]["e"], e) - s, 3), "src": i})
        out.append(piece)
        t += len(piece) / SR
        if n < len(runs) - 1:
            real = words[runs[n + 1][0]]["s"] - words[l]["e"]
            end = words[l]["w"].rstrip()[-1:] in ".?!।"
            # A question gets room for the music to answer it.
            pause = params["question_pause"] if l in raw["questions"] else 0.32 if end else 0.16
            pause = min(pause, max(real, 0.1)) if l not in raw["questions"] else pause
            pause = max(0.0, pause - (e - words[l]["e"]) - 0.05)
            out.append(np.zeros(int(pause * SR), np.float32))
            t += int(pause * SR) / SR
    v = np.concatenate(out)
    v = audio.level(v, -16, job.dir / "tmp_level.wav", -2)
    path = audio.save(job.dir / "voice_final.wav", v)
    phrases = phrase_up(new, raw["questions"])
    old = job.doc("voice") or {}
    job.forget(old.get("file"))
    # Caption wording is paid work, so reuse it when the phrases did not change.
    if [p["said"] for p in old.get("phrases", [])] == [p["said"] for p in phrases]:
        for p, q in zip(phrases, old["phrases"]):
            p["text"], p["hl"] = q["text"], q["hl"]
    else:
        caption_text(job, llm, phrases, raw["lang"])
    gaps = [{"s": x["e"], "e": y["s"], "q": x["src"] in raw["questions"]} for x, y in zip(new, new[1:]) if y["s"] - x["e"] >= 0.4]
    d = {"file": job.upload(path, "work"), "duration": round(len(v) / SR, 3), "was": round(total, 1), "words": new, "phrases": phrases, "gaps": gaps, "lang": raw["lang"]}
    job.save("voice", d)
    return d


def phrase_up(words, questions):
    """Group words into caption lines of 2 to 5 words that break at pauses and punctuation."""
    out, cur = [], []

    def close():
        if cur:
            out.append({"i0": cur[0], "i1": cur[-1], "s": words[cur[0]]["s"], "e": words[cur[-1]]["e"], "said": " ".join(words[i]["w"].strip() for i in cur), "q": words[cur[-1]]["src"] in questions})
            cur.clear()
    for i, w in enumerate(words):
        if cur:
            chars = sum(len(words[j]["w"]) + 1 for j in cur) + len(w["w"])
            if w["s"] - words[cur[-1]]["e"] > 0.3 or len(cur) >= 5 or chars > 24 or re.search(r"[.?!,।]$", words[cur[-1]]["w"].strip()):
                close()
        cur.append(i)
    close()
    for p in out:
        p["text"], p["hl"] = p["said"], []
    return out


NUM = re.compile(r"\d|₹|%|rs\.?$", re.I)


def caption_text(job, llm, phrases, lang):
    """Write each caption line in the brand's language and mark the key words."""
    want = job.brand["kit"].get("text_lang", "english")
    for p in phrases:
        p["hl"] = [i for i, w in enumerate(p["text"].split()) if NUM.search(w)][:1]
    if not llm.on:
        return
    must = job.brand["kit"].get("must_words", "")

    def check(o):
        L = o["lines"]
        if len(L) != len(phrases):
            raise ValueError(f"need exactly {len(phrases)} lines, got {len(L)}")
        return L
    try:
        L = llm.ask("lite", f"""These are the lines of an Instagram ad voiceover, in speaking order. Write each one as an on-screen caption in: {LANG_NAME.get(want, want)}.
Keep the meaning, the order and exactly one caption per line. If the line is already in that language and script, keep the same words. Keep prices, numbers and names exact. Brand: {job.brand['name']}. {('Words that must be spelled like this: ' + must) if must else ''}
For each caption give "hl": indexes (from 0) of at most 1 word that carries the message (result, offer, number, feeling). Many lines need none.
Return JSON: {{"lines":[{{"text":"","hl":[]}}]}}

LINES
""" + "\n".join(f"{i}. {p['said']}" for i, p in enumerate(phrases)), check=check)
        for p, x in zip(phrases, L):
            t = str(x["text"]).strip()
            if t:
                p["text"], p["hl"] = t, [int(i) for i in x.get("hl", []) if 0 <= int(i) < len(t.split())][:1]
    except NoAI as e:
        job.log("voice", f"Could not rewrite captions in the brand's language ({e}). They show the spoken words.")
