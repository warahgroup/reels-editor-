"""Proves that the parts of modal_app.py's two machines install and work on Debian.  python cloud_check.py cpu|sound
Runs in GitHub Actions, on processors only. The graphics card itself is used only on Modal."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sabha import heavy  # noqa: E402
from sabha.media import ff, probe, run  # noqa: E402

d = Path("/tmp/check")
d.mkdir(exist_ok=True)
if sys.argv[1] == "cpu":
    here = Path(__file__).parent
    subprocess.run(["node", here.parent / "overlay" / "render.mjs", here / "overlay_sample.json"], check=True)
    i = probe(d / "overlay.mov")
    assert (i["w"], i["h"]) == (1080, 1920), i
    ff("-i", d / "overlay.mov", "-vf", "select=eq(n\\,18)", "-frames:v", 1, d / "overlay.png")
    ff("-f", "lavfi", "-i", "color=c=gray:s=360x640:r=30:d=0.4", "-vf", "drawbox=x=120:y=200:w=120:h=300:color=red:t=fill", d / "v.mp4")
    assert probe(heavy.cutout(d / "v.mp4", 0, 0.3, d / "m.mp4"))["w"] == 360
    for f in ("zscale", "vidstabdetect", "lut3d", "hqdn3d", "afftdn", "ebur128", "freezedetect"):
        assert f" {f} " in run(["ffmpeg", "-hide_banner", "-filters"]).stdout.decode(), f
    import sabha.pipeline  # noqa: F401
else:
    ff("-f", "lavfi", "-i", "sine=f=220:d=8", "-f", "lavfi", "-i", "anoisesrc=d=8:a=0.05", "-filter_complex", "amix=2", d / "song.wav")
    a, b = heavy.separate(d / "song.wav", d)
    assert probe(a)["audio"] and probe(b)["audio"]
    r = heavy.transcribe(d / "song.wav", "Meera Bakes")
    print("speech model answered:", r)
print("ok", sys.argv[1])
