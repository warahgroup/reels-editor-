"""The engine in the cloud.  modal deploy modal_app.py

One small web address starts a job. The job runs on normal processors, borrows a graphics card for
listening and song splitting, and makes the 3 reels side by side. Nothing runs between jobs.
"""
import resource
import tempfile
import time
from pathlib import Path

import modal
import modal.exception

HERE = Path(__file__).parent
APP = "reel-sabha-engine"
NODE = "v24.24.0"
CORES, RAM = 4, 8  # reserved for the main run and for each reel; they may use more for short bursts
BURST = 12

base = modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg", "curl", "xz-utils", "ca-certificates")


# The model files go inside the images, so a job never waits for a download.
def _bake_sound():
    from faster_whisper import download_model
    from demucs.pretrained import get_model
    download_model("large-v3")
    get_model("htdemucs")


def _bake_cutout():
    from rembg import new_session
    for n in ("u2net_human_seg", "isnet-general-use"):
        new_session(n)


app = modal.App(APP)
secret = modal.Secret.from_name("reels-engine", required_keys=["ENGINE_SECRET"])

if modal.is_local():
    cpu_image = (
        base.apt_install("fonts-noto-color-emoji", "libnss3", "libdbus-1-3", "libatk1.0-0", "libatk-bridge2.0-0", "libgbm1", "libasound2", "libxrandr2",
                         "libxkbcommon0", "libxfixes3", "libxcomposite1", "libxdamage1", "libpango-1.0-0", "libcairo2", "libcups2")
        .run_commands(f"curl -fsSL https://nodejs.org/dist/{NODE}/node-{NODE}-linux-x64.tar.xz | tar -xJ -C /usr/local --strip-components=1")
        .pip_install_from_requirements(str(HERE / "requirements.txt"))
        .add_local_dir(HERE / "overlay", "/root/overlay", copy=True, ignore=["node_modules", "build"])
        .run_commands("cd /root/overlay && npm ci --no-audit --no-fund && npm run bundle && npm run browser")
        .run_function(_bake_cutout)
        .env({"SABHA_CPUS": "8", "PYTHONPATH": "/root"})
        .add_local_dir(HERE / "sabha", "/root/sabha", ignore=["**/__pycache__"])
    )
    nv = "/usr/local/lib/python3.12/site-packages/nvidia"
    gpu_image = (
        base.pip_install_from_requirements(str(HERE / "requirements-gpu.txt"))
        .run_function(_bake_sound)
        .env({"LD_LIBRARY_PATH": f"{nv}/cublas/lib:{nv}/cudnn/lib", "PYTHONPATH": "/root"})
        .add_local_dir(HERE / "sabha", "/root/sabha", ignore=["**/__pycache__"])
    )
    web_image = modal.Image.debian_slim(python_version="3.12").pip_install("fastapi[standard]==0.170.3")
else:
    import sys
    cpu_image = gpu_image = web_image = None
    sys.path.insert(0, "/root")


def _tmp(data: bytes, name: str) -> Path:
    p = Path(tempfile.mkdtemp()) / Path(name).name
    p.write_bytes(data)
    return p


gpu = dict(image=gpu_image, gpu="T4", cpu=2.0, memory=8192, timeout=1800, scaledown_window=20, retries=1)


@app.function(**gpu)
def transcribe(data: bytes, name: str, names: str):
    import torch  # noqa: F401  loads the CUDA libraries the speech model needs
    from sabha import heavy
    t = time.time()
    return heavy.transcribe(_tmp(data, name), names), time.time() - t


@app.function(**gpu)
def separate(data: bytes, name: str):
    from sabha import heavy
    t = time.time()
    p = _tmp(data, name)
    a, b = heavy.separate(p, p.parent)
    return (a.read_bytes(), b.read_bytes()), time.time() - t



def _cpu_used() -> float:
    return sum(getattr(resource.getrusage(w), k) for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN) for k in ("ru_utime", "ru_stime"))


@app.function(image=cpu_image, secrets=[secret], cpu=(CORES, BURST), memory=(RAM * 1024, 24576), timeout=2 * 3600, scaledown_window=10, single_use_containers=True)
def render_reel(base_url: str, job_id: str, run_id: str, reel: int):
    import os
    from sabha.compute import render_one
    t, c = time.time(), _cpu_used()
    r, files = render_one(base_url, os.environ["ENGINE_SECRET"], job_id, run_id, reel)
    secs = time.time() - t
    return r, files, secs, max(secs * CORES, _cpu_used() - c)


class Cloud:
    """The same calls as compute.Local. Speech and song splitting go to a graphics card; cut-outs are short enough to run here."""

    def __init__(self, job):
        self.job, self.c0 = job, _cpu_used()

    def _gpu(self, fn, detail, *args):
        self.job.check()
        out, secs = fn.remote(*args)
        p = self.job.prices["modal"]
        self.job.cost("Modal", detail, (secs + 20) * (p["T4"] + 2 * p["core"] + 8 * p["gib"]))  # 20 s for start and idle time
        return out

    def transcribe(self, path, names=""):
        return self._gpu(transcribe, "Listening to the voice", Path(path).read_bytes(), Path(path).name, names)

    def separate(self, path, outdir):
        a, b = self._gpu(separate, "Splitting the song", Path(path).read_bytes(), Path(path).name)
        x, y = Path(outdir) / "inst.flac", Path(outdir) / "voc.flac"
        x.write_bytes(a)
        y.write_bytes(b)
        return x, y

    def cutout(self, *args):
        from sabha import heavy
        return heavy.cutout(*args)

    def mask_image(self, path):
        from sabha import heavy
        return heavy.mask_image(path)

    def render_reels(self, job, which):
        """All reels at once. If the job is cancelled, the workers stop too."""
        calls = {r: render_reel.spawn(job.base_url, job.id, job.run_id, r) for r in which}
        p = job.prices["modal"]
        try:
            while calls:
                job.check()
                for r, c in list(calls.items()):
                    try:
                        _, files, secs, cores = c.get(timeout=2)
                    except (TimeoutError, modal.exception.TimeoutError):
                        continue
                    del calls[r]
                    job.cost("Modal", f"Making reel {r}", cores * p["core"] + (secs + 10) * RAM * p["gib"])
                    yield r, files
        finally:
            for c in calls.values():
                c.cancel()

    def bill(self, job, seconds):
        p = job.prices["modal"]
        job.cost("Modal", "Editing machine", max((seconds + 10) * CORES, _cpu_used() - self.c0) * p["core"] + (seconds + 10) * RAM * p["gib"])


@app.function(image=cpu_image, secrets=[secret], cpu=(CORES, BURST), memory=(RAM * 1024, 24576), timeout=4 * 3600, scaledown_window=10, single_use_containers=True)
def run(base_url: str, job_id: str, run_id: str):
    import os
    from sabha.app_client import Job
    from sabha.pipeline import run_job
    job = Job(base_url, os.environ["ENGINE_SECRET"], job_id, run_id)
    print(run_job(job, Cloud(job)))


@app.function(image=web_image, secrets=[secret], cpu=0.125, memory=256, scaledown_window=30)
@modal.asgi_app()
def start():
    """POST / with the shared secret starts one job."""
    import hmac
    import os
    from fastapi import FastAPI, Header, HTTPException
    api = FastAPI(docs_url=None, openapi_url=None)

    @api.post("/")
    async def go(body: dict, x_engine_secret: str = Header("")):
        if not hmac.compare_digest(x_engine_secret.encode(), os.environ["ENGINE_SECRET"].encode()):
            raise HTTPException(401)
        await run.spawn.aio(body["base_url"], body["job_id"], body["run_id"])
        return {"ok": True}

    return api
