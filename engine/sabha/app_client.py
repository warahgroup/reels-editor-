"""Talks to the web app: loads a job, saves checkpoints, streams what the agents say."""
import json
import math
import mimetypes
import os
import threading
import time
from pathlib import Path

import requests


class Superseded(Exception):
    """The job was cancelled or another run took over. Stop quietly."""


class CapReached(Exception):
    """The next paid step could pass the job's cost limit."""


class StopJob(Exception):
    """A problem the user must act on. The message is shown to them as written."""


class Job:
    def __init__(self, base_url: str, secret: str, job_id: str, run_id: str, workdir: str | None = None, child=False):
        self.base = base_url.rstrip("/") + "/engine"
        self.http = requests.Session()
        self.http.headers["x-engine-secret"] = secret
        self.secret, self.base_url, self.id, self.run_id = secret, base_url, job_id, run_id
        self.dir = Path(workdir or f"/tmp/sabha/{job_id}")
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._out = {"events": [], "agents": {}, "costs": [], "docs": {}}
        self._stop = threading.Event()
        self._dead: Exception | None = None
        self.child = child  # child runs (parallel renders) report costs through their parent
        self.step = ""
        self.load()

    # ---- loading ----
    def _req(self, method, path, tries=5, **kw):
        kw.setdefault("timeout", 120)
        for n in range(tries):
            try:
                r = self.http.request(method, self.base + path, **kw)
                if r.status_code < 500 and r.status_code != 429:
                    return r
                err = f"{r.status_code} {r.text[:200]}"
            except requests.RequestException as e:
                err = type(e).__name__
            if n < tries - 1:
                time.sleep(min(20, 1.5 * 2**n))
        raise RuntimeError(f"The web app did not answer ({method} {path.split('?')[0]}): {err}")

    def load(self):
        r = self._req("GET", f"/jobs/{self.id}")
        if r.status_code != 200:
            raise RuntimeError(f"Could not load the job ({r.status_code}).")
        b = r.json()
        self.row, self.brand, self.docs = b["job"], b["brand"], b["docs"]
        self.files = {f["id"]: f for f in b["files"]}
        self.taste, self.settings, self.keys = b["taste"], b["settings"], b["keys"]
        self.prices, self.playbook = b["prices"], b["playbook"]
        self.input = self.row["input"]
        self.spent, self.cap_inr = self.row["spent_usd"], self.row["cap_inr"]
        self.cheap = (self.input.get("mode") or self.settings["mode"]) == "cheap"

    @property
    def cap_usd(self):
        return self.cap_inr / self.settings["usd_inr"]

    # ---- live updates ----
    def start_heartbeat(self):
        def beat():
            while not self._stop.wait(4):
                try:
                    self.flush(beat=True)
                except Superseded as e:
                    self._dead = e
                    return
                except Exception:
                    pass  # the next flush retries; nothing is lost
        self._last_beat = 0.0
        threading.Thread(target=beat, daemon=True).start()

    def stop_heartbeat(self):
        self._stop.set()

    def check(self):
        if self._dead:
            raise self._dead

    def flush(self, beat=False, **extra):
        if self.child:
            return
        with self._lock:
            o = self._out
            busy = o["events"] or o["agents"] or o["costs"] or o["docs"] or extra
            if beat and not busy and time.time() - self._last_beat < 30:
                return
            body = {"run_id": self.run_id, "events": o["events"], "costs": o["costs"], "docs": o["docs"],
                    "agents": [{"agent": k, **v} for k, v in o["agents"].items()], **extra}
            r = self._req("POST", f"/jobs/{self.id}/sync", json=body)
            if r.status_code != 200:
                raise RuntimeError(f"Saving progress failed ({r.status_code}).")
            j = r.json()
            if not j.get("ok"):
                self._dead = Superseded(j.get("reason"))
                raise self._dead
            self._out = {"events": [], "agents": {}, "costs": [], "docs": {}}
            self.spent, self.cap_inr = j["spent_usd"], j["cap_inr"]
            self._last_beat = time.time()

    def agent(self, who, state, topic=""):
        """state: working, thinking, waiting, sleeping. `topic` is public: no client details."""
        with self._lock:
            self._out["agents"][who] = {"state": state, "topic": topic}

    def say(self, who, to, short, full=None):
        """`short` is the bubble, also seen through the watch-only link. `full` is for the owner."""
        with self._lock:
            self._out["events"].append({"ts": int(time.time() * 1000), "kind": "say", "agent": who, "to": to, "short": short, "full": full or short})

    def log(self, who, text):
        with self._lock:
            self._out["events"].append({"ts": int(time.time() * 1000), "kind": "log", "agent": who, "full": text, "short": ""})

    def meeting(self, topic, members):
        with self._lock:
            self._out["events"].append({"ts": int(time.time() * 1000), "kind": "meeting_start", "short": topic, "full": ",".join(members)})
            for m in members:
                self._out["agents"][m] = {"state": "meeting", "topic": topic}
        self.flush()

    def end_meeting(self, members):
        with self._lock:
            self._out["events"].append({"ts": int(time.time() * 1000), "kind": "meeting_end", "short": "", "full": ""})
            for m in members:
                self._out["agents"][m] = {"state": "sleeping", "topic": ""}

    # ---- money ----
    def cost(self, provider, detail, usd):
        with self._lock:
            self.spent += usd
            self._out["costs"].append({"step": self.step, "provider": provider, "detail": detail, "usd": round(usd, 6)})

    def guard(self, about_to_spend=0.0):
        self.check()
        pending = sum(c["usd"] for c in self._out["costs"]) if self.child else 0
        if self.spent + pending + about_to_spend > self.cap_usd:
            raise CapReached()

    # ---- checkpoints ----
    def doc(self, key, default=None):
        return self.docs.get(key, default)

    def save(self, key, value):
        with self._lock:
            self.docs[key] = value
            self._out["docs"][key] = value

    # ---- files ----
    def fetch(self, file_id) -> Path:
        f = self.files.get(file_id)
        if not f:
            r = self._req("GET", f"/files/{file_id}")
            if r.status_code != 200:
                raise StopJob("A file this job needs was deleted. Start a new job with the files added again.")
            f = self.files[file_id] = r.json()
        ext = os.path.splitext(f["name"])[1].lower() or mimetypes.guess_extension(f["mime"]) or ".bin"
        if not ext[1:].isalnum():
            ext = ".bin"
        p = self.dir / "files" / (file_id + ext)
        if p.exists() and p.stat().st_size == f["size"]:
            return p
        p.parent.mkdir(exist_ok=True)
        tmp = p.with_suffix(p.suffix + f".{threading.get_ident()}.part")
        for n in range(4):
            try:
                with self._req("GET", f"/files/{file_id}/raw", stream=True, timeout=300) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as o:
                        for c in r.iter_content(1 << 20):
                            o.write(c)
                if tmp.stat().st_size == f["size"]:
                    tmp.replace(p)
                    return p
            except requests.RequestException:
                pass
            time.sleep(2 * (n + 1))
        raise RuntimeError(f"Could not download {f['name']}.")

    def upload(self, path, kind, name=None, meta=None) -> str:
        path = Path(path)
        size = path.stat().st_size
        mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        r = self._req("POST", "/files", json={"name": name or path.name, "mime": mime, "size": size, "kind": kind,
                                              "brand_id": self.brand["id"], "job_id": self.id, "meta": meta or {}})
        if r.status_code != 200:
            raise RuntimeError(f"Could not save {path.name} ({r.status_code}).")
        fid, part = r.json()["id"], r.json()["part_size"]
        with open(path, "rb") as f:
            for n in range(math.ceil(size / part)):
                r = self._req("PUT", f"/files/{fid}/parts/{n + 1}", data=f.read(part), headers={"content-type": "application/octet-stream"})
                if r.status_code != 200:
                    raise RuntimeError(f"Could not save {path.name} ({r.status_code}).")
        r = self._req("POST", f"/files/{fid}/complete")
        if r.status_code != 200:
            raise RuntimeError(f"Could not save {path.name} ({r.status_code}).")
        self.files[fid] = r.json()
        return fid

    def forget(self, file_id):
        """Delete a file this job made and no longer needs."""
        if file_id and self.files.pop(file_id, None):
            try:
                self._req("DELETE", f"/files/{file_id}", tries=2)
            except RuntimeError:
                pass

    def set_meta(self, file_id, meta):
        self._req("PUT", f"/files/{file_id}/meta", json=meta)
        if file_id in self.files:
            self.files[file_id]["meta"] = {**self.files[file_id].get("meta", {}), **meta}

    def save_brand(self, **kw):
        self._req("PUT", f"/brands/{self.brand['id']}", json=kw)
        self.brand.update(kw)
