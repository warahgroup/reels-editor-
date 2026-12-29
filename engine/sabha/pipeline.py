"""The job flow. Each stage saves its result, so a crash or an approval resumes from the last finished one."""
import shutil
import time
import traceback

from . import brain, check, creative, extras, footage, music, render, style, voice
from .app_client import CapReached, Job, StopJob, Superseded
from .llm import LLM

STAGES = ["voice", "music", "audio_check", "approve_audio", "style", "footage", "discuss", "ideas", "approve_ideas",
          "assets", "plan", "approve_plan", "teaser", "approve_teaser", "reels", "checks", "extras"]
PASS = 70


class Waiting(Exception):
    def __init__(self, approval):
        self.approval = approval


class Flow:
    def __init__(self, job: Job, compute, llm=None):
        self.job, self.compute, self.llm = job, compute, llm or LLM(job)
        self.state = job.doc("state") or {"done": [], "handled": {}}

    # ---- helpers ----
    def answer(self, approval):
        """The user's reply to a stop, once."""
        a = self.job.doc(f"answer_{approval}")
        if a and a["at"] != self.state["handled"].get(approval):
            return a
        return None

    def handled(self, approval, a):
        self.state["handled"][approval] = a["at"]
        self.job.save("state", self.state)

    def finish(self, stage):
        if stage not in self.state["done"]:
            self.state["done"].append(stage)
        self.job.save("state", self.state)
        self.job.flush()

    def work(self, who, topic):
        self.job.agent(who, "working", topic)

    def rest(self, *who):
        for w in who:
            self.job.agent(w, "sleeping")

    # ---- run ----
    def run(self):
        j = self.job
        if j.doc("fix_request") and "extras" in self.state["done"]:
            self.stage_fix()
            return
        for s in STAGES:
            if s in self.state["done"]:
                continue
            j.step = s
            j.flush(stage=s)
            getattr(self, "stage_" + s)()
            self.finish(s)

    # 1. Sound
    def stage_voice(self):
        j = self.job
        self.work("brain", "Starting the job")
        if not self.llm.on:
            j.say("brain", "supervisor", "No AI key yet. We work by the rules.", "There is no Gemini key, so this is a demo run: real editing, but simple choices.")
        else:
            j.say("brain", "voice", "New job. Voice first, please.")
        self.work("voice", "Listening to the voiceover")
        if not j.doc("audio_params"):
            j.save("audio_params", dict(check.DEFAULT))
        if not j.doc("voice_raw"):
            voice.transcribe(j, self.llm, self.compute)
        self.work("voice", "Cutting mistakes and noise")
        v = voice.build(j, self.llm, j.doc("audio_params"))
        j.say("voice", "supervisor", f"Clean voiceover: {v['duration']:.0f} seconds.", f"Cut from {v['was']:.0f} to {v['duration']:.1f} seconds, with {len(v['words'])} words timed.")
        self.rest("voice")

    def stage_music(self):
        self.work("music", "Finding the beats")
        music.study(self.job, self.llm, self.compute)
        self.work("music", "Fitting music under the voice")
        m = music.fit(self.job, self.job.doc("audio_params"))
        self.job.say("music", "supervisor", "Music fitted. It swells in the gaps." if m["beats"] else "No music to fit today.")
        self.rest("music")

    def stage_audio_check(self):
        j = self.job
        notes = []
        self.work("supervisor", "Checking voice and music")
        for n in range(5):
            if not (j.dir / "mix.wav").exists():
                music.fit(j, j.doc("audio_params"))
            ok, text, params = check.audio_round(j, self.llm, j.doc("audio_params"))
            notes.append(text)
            if ok:
                j.say("supervisor", "brain", "Voice and music are approved by me.", text)
                break
            j.say("supervisor", "voice" if params["restored"] != j.doc("audio_params")["restored"] or params["extra_cuts"] != j.doc("audio_params")["extra_cuts"] else "music", "One more fix, please.", text)
            self.redo_audio(params)
        else:
            notes.append("We could not fully agree after 5 rounds, so please listen carefully.")
            j.say("supervisor", "brain", "Five rounds done. Let the boss decide.")
        self.rest("supervisor")
        self.show_audio(notes[-1])

    def redo_audio(self, params):
        j = self.job
        old = j.doc("audio_params")
        j.save("audio_params", params)
        if any(params[k] != old[k] for k in ("max_pause", "question_pause", "restored", "extra_cuts")):
            self.work("voice", "Fixing the voiceover")
            voice.build(j, self.llm, params)
            self.rest("voice")
        self.work("music", "Adjusting the music")
        music.fit(j, params)
        self.rest("music")

    def show_audio(self, note, warn=""):
        j = self.job
        out = j.dir / "mix.m4a"
        from .media import ff
        ff("-i", j.dir / "mix.wav", "-c:a", "aac", "-b:a", "160k", out)
        old = j.doc("view_audio") or {}
        j.forget(old.get("file"))
        v, raw = j.doc("voice"), j.doc("voice_raw")
        cuts = [*raw["cuts"], *j.doc("audio_params")["extra_cuts"]]
        gone = set(j.doc("audio_params")["restored"])
        j.save("view_audio", {
            "file": j.upload(out, "mix"), "duration": v["duration"], "was": v["was"], "note": note, "warn": warn, "song": j.doc("music_raw").get("name", ""), "tempo": j.doc("music")["tempo"],
            "cuts": [{"id": f"c{i}", "text": " ".join(w["w"] for w in raw["words"][c["from"] : c["to"] + 1]), "why": c["why"]} for i, c in enumerate(cuts) if i not in gone],
            "lines": [{"s": p["s"], "said": p["said"], "text": p["text"]} for p in v["phrases"]], "round": old.get("round", 0) + 1})

    def stage_approve_audio(self):
        a = self.answer("audio")
        if not a:
            raise Waiting("audio")
        j = self.job
        back = [int(k[1:]) for k, v in a["ticks"].items() if not v and k[1:].isdigit()]
        text = "; ".join([a["comment"], *a["comments"].values()]).strip("; ")
        if a["decision"] == "approve" and not back and not text:
            self.handled("audio", a)
            return
        # Unticked cuts go back in, even when the user pressed approve.
        params = {**j.doc("audio_params")}
        params["restored"] = sorted({*params["restored"], *back})
        warn = ""
        if text:
            j.say("brain", "supervisor", "The boss wants changes in the sound.", text)
            params, warn = check.audio_feedback(j, self.llm, params, text)
        self.redo_audio(params)
        self.show_audio("Changed as you asked." if not warn else "", warn)
        self.handled("audio", a)
        if a["decision"] == "revise":
            raise Waiting("audio")

    # 2. Understanding
    def stage_style(self):
        self.work("style", "Studying the sample reels")
        style.study(self.job, self.llm)
        self.rest("style")
        self.work("colour", "Setting the brand colours")
        self.job.save_brand(grade=self.job.doc("style")["grade"])
        self.job.say("colour", "style", "The colour grade is set.")
        self.rest("colour")

    def stage_footage(self):
        self.work("footage", "Watching the footage")
        footage.read(self.job, self.llm)
        self.rest("footage")

    def stage_discuss(self):
        creative.discuss(self.job, self.llm)

    def stage_ideas(self):
        creative.ideas(self.job, self.llm)

    def stage_approve_ideas(self):
        a = self.answer("ideas")
        if not a:
            raise Waiting("ideas")
        v = self.job.doc("view_ideas")
        if a["decision"] == "revise":
            creative.ideas(self.job, self.llm, a)
            self.handled("ideas", a)
            raise Waiting("ideas")
        for i in v["ideas"]:
            i["pick"] = bool(a["ticks"].get(i["id"], i["pick"]))
        notes = [a["comment"], *(f"{next((i['title'] for i in v['ideas'] if i['id'] == k), k)}: {t}" for k, t in a["comments"].items())]
        notes = [n for n in notes if n]
        if notes:
            self.job.save("brain_notes", [*(self.job.doc("brain_notes") or []), *notes])
        self.job.save("view_ideas", v)
        self.handled("ideas", a)

    # 3. The plan
    def stage_assets(self):
        self.work("brain", "Gathering images")
        extras.gather(self.job, self.llm, self.compute)

    def show_plan(self, plan):
        j = self.job
        self.work("fixer", "Cutting out the subject")
        render.make_masks(j, self.compute, [h["seg"] for h in plan["hooks"]] + plan["segs"])
        self.rest("fixer")
        brain.finish(j, plan)
        view = brain.view(j, plan)
        self.work("brain", "Drawing the preview clips")
        old = j.doc("plan_view") or {}
        render.previews(j, plan, view["items"])
        view["sheet"] = render.sheet(j, plan)
        view["round"] = old.get("round", 0) + 1
        j.save("plan", plan)
        j.save("plan_view", view)
        for f in [old.get("sheet"), *(i.get("preview") for i in old.get("items", []))]:
            j.forget(f)
        self.rest("brain")

    def stage_plan(self):
        self.work("brain", "Making the visual plan")
        self.job.say("brain", "music", "Give me the big beats again.")
        self.job.say("music", "brain", f"{len(self.job.doc('music')['drops'])} big moments, all marked.")
        plan = brain.make(self.job, self.llm)
        self.job.say("brain", "supervisor", "The plan is ready. Look it over.", plan["summary"])
        self.show_plan(plan)
        self.job.say("supervisor", "brain", "Good. Show it to the boss.")

    def stage_approve_plan(self):
        a = self.answer("plan")
        if not a:
            raise Waiting("plan")
        j = self.job
        self.work("brain", "Reading your answer")
        text = a["comment"] or any(a["comments"].values())
        if a["decision"] == "revise" or text:
            plan = brain.make(j, self.llm, a)
            self.show_plan(plan)
            self.handled("plan", a)
            raise Waiting("plan")
        plan = brain.apply_ticks(j, j.doc("plan"), a["ticks"])
        brain.finish(j, plan)
        j.save("plan", plan)
        self.handled("plan", a)

    # 4. Teaser
    def stage_teaser(self):
        j = self.job
        plan = j.doc("plan")
        rng = render.teaser_ranges(j, plan)
        segs = [g for g in brain.reel_segs(plan, 1) if any(g["s"] < b and g["e"] > a for a, b in rng)]
        self.work("fixer", "Fixing shots for the teaser")
        render.fix_shots(j, plan, segs)
        self.rest("fixer")
        self.work("colour", "Grading every shot")
        self.work("sound", "Placing whooshes and hits")
        self.work("brain", "Making the teaser")
        j.say("sound", "brain", f"{len(plan['sfx'])} sounds placed, all under the voice.")
        out, rng = render.teaser(j, plan)
        old = j.doc("view_teaser") or {}
        j.save("view_teaser", {"file": j.upload(out, "teaser"), "parts": [[round(a, 2), round(b, 2)] for a, b in rng], "round": old.get("round", 0) + 1, "note": plan.get("note", "")})
        j.forget(old.get("file"))
        self.rest("fixer", "colour", "sound", "brain")

    def stage_approve_teaser(self):
        a = self.answer("teaser")
        if not a:
            raise Waiting("teaser")
        if a["decision"] == "approve" and not a["comment"]:
            self.handled("teaser", a)
            return
        j = self.job
        self.work("brain", "Changing the teaser")
        plan = brain.make(j, self.llm, a)
        self.work("fixer", "Cutting out the subject")
        render.make_masks(j, self.compute, [h["seg"] for h in plan["hooks"]] + plan["segs"])
        brain.finish(j, plan)
        j.save("plan", plan)
        self.stage_teaser()
        self.handled("teaser", a)
        raise Waiting("teaser")

    # 5. The reels
    def build_reels(self, plan, which):
        j = self.job
        segs = [g for r in which for g in brain.reel_segs(plan, r)]
        self.work("fixer", "Fixing every shot")
        render.fix_shots(j, plan, segs)
        self.rest("fixer")
        self.work("colour", "Grading every shot")
        self.work("sound", "Mixing the final sound")
        self.work("brain", "Making the reels" if len(which) > 1 else "Making the reel")
        j.save("plan", plan)
        j.flush()  # the render workers load the plan from the app
        made = j.doc("made") or {}
        for r, files in self.compute.render_reels(j, which):
            for old in (made.get(str(r)) or {}).values():
                j.forget(old)
            made[str(r)] = files
            j.save("made", made)
            j.say("brain", "tech", f"Reel {r} is rendered.")
            j.flush()
        self.rest("colour", "sound")

    def stage_reels(self):
        made = self.job.doc("made") or {}
        self.build_reels(self.job.doc("plan"), [r for r in (1, 2, 3) if str(r) not in made])

    def judge(self, plan, which):
        j = self.job
        out = j.doc("checks") or {}
        for r in which:
            p = j.fetch(j.doc("made")[str(r)]["reel"])
            self.work("tech", f"Checking reel {r}")
            t = check.tech(j, plan, r, p)
            bad = [x["name"] for x in t if not x["ok"]]
            j.say("tech", "brain", f"Reel {r} passes every check." if not bad else f"Reel {r} has {len(bad)} warnings.", "All good." if not bad else "Look at: " + ", ".join(bad))
            self.work("ad", f"Watching reel {r} as a customer")
            a = check.ad(j, self.llm, plan, r, p)
            if a:
                j.say("ad", "brain", f"Reel {r}: {a['score']} out of 100.", a["verdict"] + " " + "; ".join(x["what"] for x in a["problems"]))
            out[str(r)] = {"tech": t, "ad": a, "tries": (out.get(str(r)) or {}).get("tries", 0) + 1}
            j.save("checks", out)
        self.rest("tech", "ad")
        return out

    def stage_checks(self):
        j = self.job
        plan = j.doc("plan")
        res = self.judge(plan, (1, 2, 3))
        # A weak reel goes back to the Brain once; fixes to the body are shared, so all three are made again.
        weak = [r for r in (1, 2, 3) if (res[str(r)]["ad"] or {}).get("score", 100) < PASS]
        if weak and not self.state.get("reworked"):
            fixes = "; ".join(f"Reel {r} at {x['at']:.0f}s: {x['what']}. {x['fix']}" for r in weak for x in res[str(r)]["ad"]["problems"])
            j.say("ad", "brain", "A weak reel. Please fix it.", fixes)
            self.state["reworked"] = True
            j.save("state", self.state)
            new = brain.make(j, self.llm, {"comment": "The Ad Checker found these problems. Fix them and keep everything the user approved: " + fixes, "comments": {}, "ticks": {}})
            render.make_masks(j, self.compute, [h["seg"] for h in new["hooks"]] + new["segs"])
            brain.finish(j, new)
            self.build_reels(new, [1, 2, 3])
            self.judge(new, (1, 2, 3))
        self.rest("brain")

    def stage_extras(self):
        self.work("writer", "Writing captions and hashtags")
        extras.captions(self.job, self.llm, self.job.doc("plan"))
        self.rest("writer")

    # Later: "fix this in reel 2"
    def stage_fix(self):
        j = self.job
        q = j.doc("fix_request")
        j.step = "fix"
        j.flush(stage="fix")
        r = q["reel"]
        self.work("brain", f"Fixing reel {r}")
        before = {k: (j.doc("plan"))[k] for k in ("segs", "hooks", "overlays")}
        import copy
        before = copy.deepcopy(before)
        plan = brain.make(j, self.llm, {"comment": f"For reel {r}: {q['text']}", "comments": {}, "ticks": {}})
        render.make_masks(j, self.compute, [h["seg"] for h in plan["hooks"]] + plan["segs"])
        brain.finish(j, plan)
        note = plan.get("note", "")
        if any(before[k] != plan[k] for k in before) or not note:
            self.build_reels(plan, [r])
            self.judge(plan, [r])
        fixes = j.doc("fixes") or []
        j.save("fixes", [*fixes, {"reel": r, "text": q["text"], "note": note}])
        x = j.doc("extras") or {}
        j.save("extras", {**x, "fix_note": note or f"Reel {r} was changed as you asked."})
        j.save("fix_request", None)
        self.rest("brain")


def run_job(job: Job, compute, llm=None):
    """Run until the next stop. Every ending is reported to the app, so no job is left hanging."""
    t0 = time.time()
    job.start_heartbeat()
    end = {"status": "done"}
    try:
        Flow(job, compute, llm).run()
    except Waiting as w:
        end = {"status": "waiting", "approval": w.approval}
    except Superseded:
        end = None
    except CapReached:
        end = {"status": "paused_cap", "error": f"The next step could pass the limit of Rs {job.cap_inr:.0f}."}
    except StopJob as e:
        end = {"status": "failed", "error": str(e)}
    except Exception as e:
        traceback.print_exc()
        job.log("brain", f"{type(e).__name__}: {str(e)[:800]}")
        end = {"status": "failed", "error": "Something broke at this step. Your work is saved; press Retry to carry on from here."}
    job.stop_heartbeat()
    if end:
        compute.bill(job, time.time() - t0)
        try:
            job.flush(finish=end)
        except Superseded:
            end = None
    shutil.rmtree(job.dir, ignore_errors=True)
    return end
