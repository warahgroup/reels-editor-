"""Gemini (sees video, hears audio) and OpenRouter (text only). Every call is priced and capped."""
import base64
import json
import os
import mimetypes
import re
import time
from pathlib import Path

import requests

from .app_client import Job, StopJob

GEM = os.environ.get("GEMINI_BASE", "https://generativelanguage.googleapis.com")  # changed only by tests
INLINE_LIMIT = 14 * 1024 * 1024


class NoAI(Exception):
    """No answer worth using. The caller falls back to its built-in rules."""


def parse_json(text: str):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except ValueError:
        a = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        b = max(text.rfind("}"), text.rfind("]"))
        if a < 0 or b <= a:
            raise
        return json.loads(text[a : b + 1])


class LLM:
    def __init__(self, job: Job, gem_base=GEM, or_base="https://openrouter.ai/api/v1"):
        self.job, self.gem, self.orb = job, gem_base, or_base
        self.key = job.keys.get("GEMINI_API_KEY")
        self.or_key = job.keys.get("OPENROUTER_API_KEY")
        self._uploads: dict[str, str] = {}

    @property
    def on(self):
        return bool(self.key)

    def model(self, tier):
        s = self.job.settings
        if tier == "image":
            return s["model_image"]
        if tier == "lite" or self.job.cheap:
            return s["model_lite"]
        return s["model_brain"] if tier == "pro" else s["model_watch"]

    # ---- public ----
    def ask(self, tier, prompt, media=(), check=None):
        """Return parsed JSON. `check` may raise ValueError to ask for one corrected answer.

        tier: pro (Brain), flash (watching), lite, or text (OpenRouter when there is a key).
        """
        if not self.on:
            raise NoAI("no key")
        fix = ""
        for _ in range(2):
            text = None
            if tier == "text" and self.or_key and not media:
                text = self._openrouter(prompt + fix)
            if text is None:
                text = self._gemini(self.model("lite" if tier == "text" else tier), prompt + fix, media)
            try:
                out = parse_json(text)
                return check(out) if check else out
            except (ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
                fix = f"\n\nYour last answer could not be used: {type(e).__name__}: {str(e)[:300]}. Return only valid JSON in the asked shape."
        raise NoAI("the answer was not in the right shape twice")

    def image(self, prompt, out: Path):
        """Make one picture. Returns the path or None."""
        if not self.on or not self.job.settings.get("ai_images"):
            return None
        model = self.model("image")
        p = self._price(model)
        self.job.guard(p.get("image", 0.12))
        r = self._post(f"/v1beta/models/{model}:generateContent", {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["IMAGE"]}})
        self.job.cost("gemini", model, p.get("image", 0.12))
        for part in (r.get("candidates") or [{}])[0].get("content", {}).get("parts", []):
            d = part.get("inlineData")
            if d:
                out.write_bytes(base64.b64decode(d["data"]))
                return out
        return None

    # ---- Gemini ----
    def _price(self, model):
        t = self.job.prices["llm"]
        return t.get(model, t["default"])

    def _post(self, path, body, tries=5):
        err = ""
        for n in range(tries):
            self.job.check()
            try:
                r = requests.post(self.gem + path, json=body, headers={"x-goog-api-key": self.key}, timeout=600)
            except requests.RequestException as e:
                err = type(e).__name__
                time.sleep(3 * 2**n)
                continue
            if r.ok:
                return r.json()
            try:
                e = r.json()["error"]
                msg, status = e.get("message", ""), e.get("status", "")
            except (ValueError, KeyError):
                e, msg, status = {}, r.text[:200], ""
            if "API key" in msg or r.status_code in (401, 403):
                raise StopJob("Gemini refused the key. Check it in Settings, then press Retry. " + msg[:160])
            if r.status_code == 404:
                raise StopJob(f"Gemini does not know this model name: {path.split('/')[-1].split(':')[0]}. Change it in Settings, then press Retry.")
            if r.status_code == 429 and re.search(r"free_tier|free tier|limit: 0\b", json.dumps(e) if isinstance(e, dict) else msg, re.I):
                raise StopJob(f"This Gemini key is on the free plan, which does not allow enough use of {path.split('/')[-1].split(':')[0]}. Turn on billing at aistudio.google.com, then press Retry.")
            if r.status_code == 429 and re.search(r"billing|credit|prepay|spend", msg, re.I):
                raise StopJob("Gemini says the account has a billing or credit problem. " + msg[:200])
            if r.status_code < 500 and r.status_code != 429:
                raise NoAI(f"Gemini {r.status_code} {status}: {msg[:200]}")
            err = f"{r.status_code} {msg[:120]}"
            if n < tries - 1:
                time.sleep(min(60, 4 * 2**n))
        raise StopJob(f"Gemini is not answering right now ({err}). Your work is saved. Press Retry in a few minutes.")

    def _part(self, m):
        if isinstance(m, str) and not Path(m).exists():
            return {"text": m}
        p = Path(m)
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if p.stat().st_size <= INLINE_LIMIT:
            return {"inlineData": {"mimeType": mime, "data": base64.b64encode(p.read_bytes()).decode()}}
        if str(p) not in self._uploads:
            self._uploads[str(p)] = self._upload(p, mime)
        return {"fileData": {"mimeType": mime, "fileUri": self._uploads[str(p)]}}

    def _upload(self, p: Path, mime):
        h = {"x-goog-api-key": self.key, "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
             "X-Goog-Upload-Header-Content-Length": str(p.stat().st_size), "X-Goog-Upload-Header-Content-Type": mime}
        r = requests.post(self.gem + "/upload/v1beta/files", headers=h, json={"file": {"display_name": "clip"}}, timeout=60)
        r.raise_for_status()
        with open(p, "rb") as f:
            r = requests.post(r.headers["X-Goog-Upload-URL"], data=f, timeout=900,
                              headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"})
        r.raise_for_status()
        info = r.json()["file"]
        for _ in range(90):
            if info.get("state") != "PROCESSING":
                break
            time.sleep(3)
            info = requests.get(f"{self.gem}/v1beta/{info['name']}", headers={"x-goog-api-key": self.key}, timeout=60).json()
        if info.get("state") == "FAILED":
            raise NoAI("Gemini could not read this file")
        return info["uri"]

    def _gemini(self, model, prompt, media):
        # A rough upper guess before the call; the true count is billed after it.
        size = sum(Path(m).stat().st_size for m in media if Path(m).exists()) if media else 0
        p = self._price(model)
        self.job.guard((len(prompt) / 3 + min(size / 60, 150_000)) * p["in"] / 1e6 + 3000 * p["out"] / 1e6)
        parts = []
        for m in media:
            parts.append(self._part(m))
        parts.append({"text": prompt})
        r = self._post(f"/v1beta/models/{model}:generateContent", {
            "contents": [{"role": "user", "parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
        u = r.get("usageMetadata", {})
        n_out = u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)
        self.job.cost("gemini", model, (u.get("promptTokenCount", 0) * p["in"] + n_out * p["out"]) / 1e6)
        cand = (r.get("candidates") or [{}])[0]
        text = "".join(x.get("text", "") for x in cand.get("content", {}).get("parts", []) if not x.get("thought"))
        if not text:
            raise NoAI(f"Gemini gave no answer ({cand.get('finishReason') or r.get('promptFeedback', {}).get('blockReason', 'empty')})")
        return text

    # ---- OpenRouter ----
    def _openrouter(self, prompt):
        """Returns None on any trouble, so the caller uses Gemini Flash-Lite instead."""
        models = [m.strip() for m in self.job.settings["model_text"].split(",") if m.strip()][:3]
        self.job.guard()
        try:
            r = requests.post(self.orb + "/chat/completions", timeout=180, headers={"Authorization": "Bearer " + self.or_key}, json={
                "models": models, "messages": [{"role": "user", "content": prompt}], "usage": {"include": True}})
            if not r.ok:
                self.job.log("brain", f"OpenRouter answered {r.status_code}, so Gemini Flash-Lite took this step.")
                return None
            j = r.json()
            self.job.cost("openrouter", j.get("model", models[0]), float(j.get("usage", {}).get("cost") or 0))
            return j["choices"][0]["message"]["content"] or None
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            return None
