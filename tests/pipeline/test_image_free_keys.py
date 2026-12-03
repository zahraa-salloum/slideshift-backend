"""Pictures use the free Gemini keys first and the paid key only when their quota is used (Razan, 3 December 2026)."""
from __future__ import annotations

import io

from PIL import Image

from pipeline import images
from pipeline.llm import LLMError


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(out, "JPEG")
    return out.getvalue()


def _provider() -> dict:
    return {"id": "gemini", "image_api": "gemini", "api_key": "paid", "free_keys": ["free1", "free2"], "missing": [],
            "image_models": [{"id": "img", "price_per_image": 0.034}]}


def test_a_free_key_draws_the_picture_at_no_cost(monkeypatch):
    used = []
    monkeypatch.setattr(images, "_SPENT_KEYS", set())

    def call(key, model, prompt, png):
        used.append(key)
        return _jpeg()

    monkeypatch.setattr(images, "_gemini_call", call)
    monkeypatch.setitem(images.CALLS, "gemini", images._gemini)
    result = images.generate(_provider(), "img", "a picture", None)
    assert used == ["free1"] and result.cost == 0.0


def test_a_used_quota_moves_to_the_next_key_then_the_paid_one(monkeypatch):
    used = []
    monkeypatch.setattr(images, "_SPENT_KEYS", set())

    def call(key, model, prompt, png):
        used.append(key)
        if key.startswith("free"):
            raise LLMError("The image model answered 429: RESOURCE_EXHAUSTED", "rate_limit")
        return _jpeg()

    monkeypatch.setattr(images, "_gemini_call", call)
    monkeypatch.setitem(images.CALLS, "gemini", images._gemini)
    first = images.generate(_provider(), "img", "a picture", None)
    second = images.generate(_provider(), "img", "another", None)
    assert used == ["free1", "free2", "paid", "paid"]          # a spent key is not tried again
    assert first.cost == second.cost == 0.034


def test_a_refused_prompt_is_not_a_used_quota(monkeypatch):
    monkeypatch.setattr(images, "_SPENT_KEYS", set())
    monkeypatch.setattr(images, "_gemini_call",
                        lambda *a: (_ for _ in ()).throw(LLMError("answered without a picture", "refused")))
    monkeypatch.setitem(images.CALLS, "gemini", images._gemini)
    try:
        images.generate(_provider(), "img", "a picture", None)
    except LLMError as error:
        assert error.error_type == "refused"
    assert images._SPENT_KEYS == set()
