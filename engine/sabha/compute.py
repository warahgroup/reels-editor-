"""Where heavy work runs. `Local` is this machine; `modal_app.py` has the cloud version."""
from . import heavy, render
from .app_client import Job


def render_one(base_url, secret, job_id, run_id, reel, workdir=None):
    """Make one reel on any machine: loads the job, renders, saves the files."""
    j = Job(base_url, secret, job_id, run_id, workdir, child=True)
    reel_f, beat, cover = render.full(j, j.doc("plan"), reel)
    n = {1: "one", 2: "two", 3: "three"}[reel]
    return reel, {"reel": j.upload(reel_f, "reel", f"reel-{n}.mp4", {"reel": reel}), "beat": j.upload(beat, "reel_beat", f"reel-{n}-beat-only.mp4", {"reel": reel}),
                  "cover": j.upload(cover, "cover", f"reel-{n}-cover.jpg", {"reel": reel})}


class Local:
    transcribe = staticmethod(heavy.transcribe)
    separate = staticmethod(heavy.separate)
    cutout = staticmethod(heavy.cutout)
    mask_image = staticmethod(heavy.mask_image)

    def render_reels(self, job, which):
        for r in which:
            job.check()
            yield render_one(job.base_url, job.secret, job.id, job.run_id, r, str(job.dir))

    def bill(self, job, seconds):
        pass
