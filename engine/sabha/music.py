"""Arjuna, the Music agent: beats, drops, the fit under the voice, and the copyright-safe version."""
import numpy as np

from . import audio
from .app_client import Job
from .llm import LLM, NoAI
from .media import SR, ff, probe

END_CARD = 2.8


def analyse(path):
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True, duration=420)
    env = librosa.onset.onset_strength(y=y, sr=sr)
    tempo, beats = librosa.beat.beat_track(onset_envelope=env, sr=sr)
    tempo = float(np.atleast_1d(tempo)[0])
    bt = librosa.frames_to_time(beats, sr=sr)
    dur = len(y) / sr
    if len(bt) < 8 or tempo < 40:  # no clear beat, e.g. a soft pad: use an even grid
        tempo = 100.0
        bt = np.arange(0, dur, 0.6)
        beats = librosa.time_to_frames(bt, sr=sr)
    rms = librosa.feature.rms(y=y)[0]
    e = np.array([rms[a:b].mean() if b > a else 0 for a, b in zip(beats, [*beats[1:], len(rms)])])
    e = e / (e.max() + 1e-9)
    strength = env[np.minimum(beats, len(env) - 1)]
    phase = int(np.argmax([strength[p::4].sum() for p in range(4)]))
    drops = [i for i in range(4, len(e) - 2) if e[i : i + 4].mean() > 1.35 * e[i - 4 : i].mean() + 0.03]
    drops = [i for n, i in enumerate(drops) if n == 0 or i - drops[n - 1] > 4]
    return {"tempo": round(tempo, 1), "beats": [round(float(b), 3) for b in bt], "energy": [round(float(x), 3) for x in e],
            "down": [i for i in range(len(bt)) if i % 4 == phase], "drops": drops, "duration": round(dur, 2)}


def study(job: Job, llm: LLM, compute):
    ids = job.input.get("music") or []
    if not ids:
        job.save("music_raw", {"none": True})
        job.say("music", "voice", "No song today. The voice leads.", "No music file was added, so the reel uses the voice and sound effects only.")
        return
    best = None
    for f in ids[:4]:
        p = job.fetch(f)
        if not probe(p)["audio"]:
            job.log("music", f"“{job.files[f]['name']}” has no sound, so I skipped it.")
            continue
        an = analyse(p)
        listen = {}
        if llm.on:
            small = job.dir / f"m_{f}.mp3"
            ff("-i", p, "-t", 420, "-ac", 1, "-b:a", "48k", small)
            said = " ".join(w["w"] for w in job.doc("voice")["words"])
            try:
                listen = llm.ask("flash", f"""Listen to this song or beat for an Instagram ad.
The voiceover says: {said[:2500]}
Return JSON: {{"vocals": true if anyone sings or raps, "mood": "few words", "fit": 0-10 how well it suits this ad, "line": {{"text":"the sung line that suits the ad best, or empty","start":0.0,"end":0.0}}, "best_start": seconds where the most useful part begins, "why": "one sentence"}}""", [small], lambda o: {**o, "vocals": bool(o["vocals"]), "best_start": float(o["best_start"]), "fit": float(o.get("fit", 5))})
            except NoAI as e:
                job.log("music", f"Could not listen to the song with Gemini ({e}). Using beat analysis only.")
        cand = {"src": f, "name": job.files[f]["name"], "an": an, "listen": listen, "fit": listen.get("fit", 5)}
        if best is None or cand["fit"] > best["fit"]:
            best = cand
    if not best:
        job.save("music_raw", {"none": True})
        return
    an, li = best["an"], best["listen"]
    job.say("music", "voice", f"{round(an['tempo'])} beats a minute, {len(an['drops'])} big moments.", f"I picked “{best['name']}”. {li.get('mood', '')} {li.get('why', '')}".strip())
    stems = None
    if li.get("vocals"):
        job.say("music", "voice", "There is singing. I will split it out.", "The song has vocals, so only the instrumental plays under the voice, and the singing comes back in the gaps.")
        try:
            inst, voc = compute.separate(job.fetch(best["src"]), job.dir)
            stems = {"inst": job.upload(inst, "work"), "vocals": job.upload(voc, "work")}
        except Exception as e:
            job.log("music", f"The song splitter did not work ({type(e).__name__}), so the full song is kept lower under the voice.")
    job.save("music_raw", {**best, "stems": stems, "split_failed": bool(li.get("vocals") and not stems)})


def _cut(a, an, start_i, total):
    """Take `total` seconds from a beat, looping whole bars when the song is too short. Also maps beats."""
    beats, n = an["beats"], len(an["beats"])
    s = beats[start_i]
    avail = min(an["duration"], len(a) / SR) - s
    seg, times = [], []
    if avail >= total:
        seg = a[int(s * SR) : int((s + total) * SR)]
        times = [(b - s, i) for i, b in enumerate(beats) if s - 1e-6 <= b < s + total]
        return seg, times
    last = start_i + ((n - 1 - start_i) // 4) * 4  # loop back on a bar line
    if last <= start_i:
        s, last, start_i = 0.0, None, 0
    end = beats[last] if last else min(an["duration"], len(a) / SR)
    out = np.zeros((int(total * SR) + SR, 2), np.float32)
    x = int(0.02 * SR)
    pos = 0.0
    L = end - s
    if L < 0.5:
        s, end, L = 0.0, len(a) / SR, len(a) / SR
    while pos < total:
        p = a[int(s * SR) : int(end * SR) + x].copy()
        k = min(x, len(p) // 2)
        p[:k] *= np.linspace(0, 1, k)[:, None]
        p[-k:] *= np.linspace(1, 0, k)[:, None]
        i = int(pos * SR)
        p = p[: len(out) - i]
        out[i : i + len(p)] += p
        times += [(b - s + pos, j) for j, b in enumerate(beats) if s - 1e-6 <= b < end - 1e-3]
        pos += L
    return out[: int(total * SR)], [(t, i) for t, i in times if t < total]


def fit(job: Job, params):
    v = job.doc("voice")
    raw = job.doc("music_raw")
    total = round(v["duration"] + END_CARD, 3)
    old = job.doc("music") or {}
    for k in ("bed", "beat_bed"):
        job.forget(old.get(k))
    n = int(total * SR)
    speech = [(w["s"] - 0.05, w["e"] + 0.08) for w in v["words"]]
    if raw.get("none"):
        beats, drops, down, start = [], [], [], 0
        bed = np.zeros((n, 2), np.float32)
        tempo = 0
    else:
        an = raw["an"]
        want = raw["listen"].get("best_start")
        hook_end = next((p["e"] for p in v["phrases"] if p["e"] >= 2.2), 3.0)
        beats_t = np.array(an["beats"])
        if params.get("music_start") is not None:
            want = params["music_start"]
        if want is not None:
            start = int(min(an["down"] or [0], key=lambda i: abs(beats_t[i] - want)))
        elif an["drops"]:
            # Put the first big moment where the hook ends.
            d = an["drops"][0]
            start = int(np.argmin(np.abs(beats_t - max(0, beats_t[d] - hook_end))))
        else:
            start = (an["down"] or [0])[0]
        src = raw["stems"]["inst"] if raw.get("stems") else raw["src"]
        seg, times = _cut(audio.load(job.fetch(src), mono=False), an, start, total)
        seg = np.pad(seg, ((0, max(0, n - len(seg))), (0, 0)))[:n]
        g = params["music_db"] - (3 if raw.get("split_failed") else 0)
        lift = [(x["s"] + 0.05, x["e"] - 0.05, params["swell_db"]) for x in v["gaps"] if x["e"] - x["s"] >= 0.45]
        lift.append((v["duration"] + 0.05, total, params["swell_db"] + 2))
        seg = audio.level(seg, -14, job.dir / "tmp_level.wav", -1)
        bed = seg * audio.curve(n, [(0, total, g), *lift])[:, None]
        if raw.get("stems"):
            voc, _ = _cut(audio.load(job.fetch(raw["stems"]["vocals"]), mono=False), an, start, total)
            voc = np.pad(voc, ((0, max(0, n - len(voc))), (0, 0)))[:n]
            bed = bed + voc * audio.curve(n, [(0, total, -60), *lift])[:, None]
        beats = [round(t, 3) for t, _ in times]
        drops = [round(t, 3) for t, i in times if i in set(an["drops"])]
        down = [round(t, 3) for t, i in times if i in set(an["down"])]
        tempo = an["tempo"]
    fade = np.ones(n, np.float32)
    k = min(n, int(1.1 * SR))
    fade[-k:] = np.cos(np.linspace(0, np.pi / 2, k)) ** 1.5
    bed = bed * fade[:, None]
    # Copyright-safe bed: the beat the user added, or a plain one made here at the same tempo.
    grid = beats or [round(x, 3) for x in np.arange(0, total, 0.6)]
    own = (job.input.get("beat") or [None])[0]
    if own:
        b = audio.load(job.fetch(own), mono=False)
        safe, _ = _cut(b, analyse(job.fetch(own)), 0, total)
        safe = np.pad(safe, ((0, max(0, n - len(safe))), (0, 0)))[:n]
    else:
        safe = audio.stereo(audio.drum_loop(total, grid))[:n]
        safe = np.pad(safe, ((0, n - len(safe)), (0, 0)))
    safe = audio.level(safe, -14, job.dir / "tmp_level.wav", -1)
    lift = [(x["s"], x["e"], params["swell_db"]) for x in v["gaps"]] + [(v["duration"], total, params["swell_db"] + 2)]
    safe = safe * audio.curve(n, [(0, total, params["music_db"] - 1), *lift])[:, None] * fade[:, None]
    audio.save(job.dir / "bed.wav", bed)
    audio.save(job.dir / "beat_bed.wav", safe)
    d = {"total": total, "tempo": tempo, "beats": beats, "drops": drops, "down": down, "own_beat": bool(own),
         "bed": job.upload(job.dir / "bed.wav", "work"), "beat_bed": job.upload(job.dir / "beat_bed.wav", "work")}
    job.save("music", d)
    # The mix the user hears at the first stop.
    va = audio.load(job.fetch(v["file"]))
    m = bed.copy()
    m[: len(va)] += va[:n, None]
    m = audio.level(m, -14, job.dir / "tmp_level.wav", -1.5)
    audio.save(job.dir / "mix.wav", m)
    under = np.concatenate([bed[int(max(0, s) * SR) : int(e * SR), 0] for s, e in speech]) if speech else bed[:, 0]
    ratio = 20 * np.log10((np.sqrt((va**2).mean()) + 1e-9) / (np.sqrt((under**2).mean()) + 1e-9))
    job.docs["_ratio"] = float(ratio)
    return d
