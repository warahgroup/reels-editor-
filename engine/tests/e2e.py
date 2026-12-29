"""Drives a whole job through the web app's API, like a user would. Needs `wrangler dev` and local_server.py running.

python tests/e2e.py --media DIR --voice en.wav [--revise] [--stop-at plan]
"""
import argparse
import math
import mimetypes
import sys
import time
from pathlib import Path

import requests

a = argparse.ArgumentParser()
a.add_argument("--base", default="http://127.0.0.1:8787")
a.add_argument("--password", default="test-password")
a.add_argument("--media", required=True)
a.add_argument("--voice", default="en.wav")
a.add_argument("--lang", default="english")
a.add_argument("--prompt", default="")
a.add_argument("--festival", default="")
a.add_argument("--revise", action="store_true")
a.add_argument("--stop-at", default="")
a.add_argument("--footage", default="clip1.mp4,clip2.mp4,clip3.mp4,clip4.mp4")
o = a.parse_args()
s = requests.Session()


def api(m, p, **k):
    r = s.request(m, o.base + "/api" + p, timeout=60, **k)
    assert r.ok, (m, p, r.status_code, r.text[:300])
    return r.json()


def up(name, kind, brand):
    p = Path(o.media) / name
    f = api("POST", "/files", json={"name": name, "mime": mimetypes.guess_type(name)[0], "size": p.stat().st_size, "kind": kind, "brand_id": brand})
    d = p.read_bytes()
    for n in range(math.ceil(len(d) / f["part_size"])):
        api("PUT", f"/files/{f['id']}/parts/{n + 1}", data=d[n * f["part_size"] : (n + 1) * f["part_size"]])
    api("POST", f"/files/{f['id']}/complete")
    return f["id"]


api("POST", "/login", json={"password": o.password})
b = api("POST", "/brands", json={"name": "Meera Bakes", "kit": {"about": "Home baker, custom cakes", "colours": ["#F7B7C5", "#7A2E3A"], "phone": "+91 90000 00000", "whatsapp": "+91 90000 00000", "location": "Anna Nagar, Chennai", "cta": "Order today", "text_lang": o.lang}})["id"]
j = api("POST", "/jobs", json={"brand_id": b, "title": "Birthday cake ad", "input": {
    "footage": [up(x, "footage", b) for x in o.footage.split(",")], "voice": [up(o.voice, "voice", b)], "music": [up("music.wav", "music", b)], "samples": [up("sample.mp4", "sample", b)],
    "prompt": o.prompt, "festival": {"on": bool(o.festival), "name": o.festival, "elements": ""}, "mode": "normal", "captions": True}})["id"]
print("job", j, flush=True)
t0, last, revised = time.time(), "", set()
while True:
    d = api("GET", f"/jobs/{j}")
    k = (d["status"], d["stage"])
    if k != last:
        print(f"{time.time() - t0:6.0f}s {d['status']:9} {d['stage']:15} Rs {d['spent_usd'] * d['rate']:.1f}", d["error"] or "", flush=True)
        last = k
    if d["status"] == "waiting":
        ap = d["approval"]
        if ap == o.stop_at:
            break
        if o.revise and ap not in revised:
            revised.add(ap)
            body = {"audio": {"comment": "music lower please"}, "ideas": {"ticks": {"i2": False}, "comment": "less"}, "plan": {"ticks": {"o1": False}, "comment": "at 0:06 black and white"}, "teaser": {"comment": "at 0:08 slow zoom"}}[ap]
            api("POST", f"/jobs/{j}/answer", json={"approval": ap, "decision": "revise", **body})
        else:
            api("POST", f"/jobs/{j}/answer", json={"approval": ap, "decision": "approve"})
    if d["status"] in ("done", "failed", "paused_cap"):
        break
    time.sleep(1)
out = Path(o.media) / "out" / j
out.mkdir(parents=True, exist_ok=True)
for f in d["files"]:
    if f["kind"] in ("reel", "reel_beat", "teaser", "mix", "preview", "cover"):
        (out / f"{f['kind']}_{f['meta'].get('item', '')}{f['name']}").write_bytes(s.get(f"{o.base}/api/files/{f['id']}/raw").content)
print(out)
sys.exit(d["status"] == "failed")
