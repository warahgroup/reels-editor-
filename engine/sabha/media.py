"""Small ffmpeg helpers used by every agent."""
import json
import os
import subprocess
from pathlib import Path

FPS = 30
W, H = 1080, 1920
SR = 48000
CPUS = int(os.environ.get("SABHA_CPUS") or os.cpu_count() or 2)  # a cloud container sees the whole host, so it is told its share


class MediaError(Exception):
    pass


def run(args, **kw):
    p = subprocess.run([str(a) for a in args], capture_output=True, **kw)
    if p.returncode:
        raise MediaError(f"{args[0]} failed: {p.stderr.decode(errors='replace')[-600:]}")
    return p


def ff(*args, threads=None):
    return run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args])


def ff_text(*args) -> str:
    """Run an ffmpeg analysis pass and return its log."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", *[str(a) for a in args]], capture_output=True)
    if p.returncode:
        raise MediaError(p.stderr.decode(errors="replace")[-600:])
    return p.stderr.decode(errors="replace")


def probe(path) -> dict:
    p = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    j = json.loads(p.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    out = {"duration": float(j["format"].get("duration") or 0), "audio": bool(a), "video": bool(v)}
    if v:
        w, h = int(v["width"]), int(v["height"])
        rot = 0
        for sd in v.get("side_data_list", []):
            rot = sd.get("rotation", rot)
        if abs(int(rot)) % 180 == 90:
            w, h = h, w
        n, d = (v.get("avg_frame_rate") or "30/1").split("/")
        out.update(w=w, h=h, fps=float(n) / float(d) if float(d) else 30.0, transfer=v.get("color_transfer", ""))
    return out


def sdr(info) -> str:
    """iPhone and some Android footage is HDR; without this it looks grey and washed out."""
    if info.get("transfer") in ("arib-std-b67", "smpte2084"):
        return "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,"
    return ""


def duration(path) -> float:
    return probe(path)["duration"]


def frame(path, t, out: Path, height=640):
    ff("-ss", f"{max(0, t):.3f}", "-i", path, "-frames:v", "1", "-vf", f"scale=-2:{height}", "-q:v", "4", out)
    return out
