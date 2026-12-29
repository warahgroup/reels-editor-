"""Quick checks of the rules that need no network, no models and no video.  python -m pytest tests -q"""
import types

import pytest

from sabha import brain, geometry, llm, voice
from sabha.app_client import StopJob


def words(text, gap=0.05):
    t, out = 0.0, []
    for i, w in enumerate(text.split()):
        out.append({"w": w, "s": round(t, 2), "e": round(t + 0.3, 2), "src": i, "p": 0.9})
        t += 0.3 + gap
    return out


def job(text, **kit):
    ph = voice.phrase_up(words(text), {i for i, w in enumerate(text.split()) if w.endswith("?")})
    return types.SimpleNamespace(doc=lambda k: {"phrases": ph}, brand={"name": "Meera Bakes", "kit": kit})


def test_captions_are_short_and_keep_every_word():
    t = "Every cake is baked fresh by hand. We start with real butter and farm eggs, no machines at all."
    ph = voice.phrase_up(words(t), set())
    assert " ".join(p["said"] for p in ph) == t
    assert all(p["i1"] - p["i0"] < 5 for p in ph)


def test_openings_are_whole_sentences():
    lines = brain.hook_lines(job("Looking for a cake that people will remember? This week it is only 899 rupees. Call us now and taste the difference."))
    assert lines[0].startswith("Looking for a cake") and "899" in lines[1]
    assert len(set(lines)) == 3


def test_openings_exist_for_a_one_word_voiceover():
    assert len(brain.hook_lines(job("Hello"))) == 3


@pytest.mark.parametrize("said", ["only 899 rupees", "₹1,499 only", "Rs. 500", "20% off", "899 ரூபாய்", "50 percent"])
def test_prices_are_found(said):
    assert brain.PRICE.search(said)


def test_json_is_found_inside_chatter():
    assert llm.parse_json('Sure!\n```json\n{"a": [1]}\n```') == {"a": [1]}
    with pytest.raises(ValueError):
        llm.parse_json("I cannot do that")


def test_text_stays_clear_of_instagram_buttons():
    assert 0 < geometry.SAFE["top"] < geometry.SAFE["bottom"] < 1920


def _answers(monkeypatch, code, body):
    r = types.SimpleNamespace(ok=False, status_code=code, text="", json=lambda: {"error": body})
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: r)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    j = types.SimpleNamespace(keys={"GEMINI_API_KEY": "x"}, check=lambda: None)
    with pytest.raises(StopJob) as e:
        llm.LLM(j)._post("/v1beta/models/gemini-x:generateContent", {})
    return str(e.value)


def test_gemini_trouble_is_explained(monkeypatch):
    assert "free plan" in _answers(monkeypatch, 429, {"message": "Quota exceeded for metric: generate_content_free_tier_requests, limit: 0", "status": "RESOURCE_EXHAUSTED"})
    assert "refused the key" in _answers(monkeypatch, 400, {"message": "API key not valid.", "status": "INVALID_ARGUMENT"})
    assert "model name" in _answers(monkeypatch, 404, {"message": "not found", "status": "NOT_FOUND"})


def test_a_refused_effect_does_not_come_back():
    seg = {"id": "s_v2", "slot": "v2", "s": 4.0, "e": 6.0, "effect": "none", "reason": ""}
    plan = {"segs": [seg], "hooks": [], "overlays": [{"id": "o1", "type": "badge", "text": "₹899"}], "refused": [["s_v2", "cutout_pop"], ["o", "badge::₹899"]]}
    brain.enforce(plan, "At 0:05 cut him out, black and white\nsomething else")
    assert seg["effect"] == "cutout_pop" and "something else" not in seg["reason"]
    brain.keep_refusals(plan)
    assert seg["effect"] == "slow_zoom_in" and not plan["overlays"] and "bw" not in seg
