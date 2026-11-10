"""The image model call (app/images.py), with every provider faked: no test makes a real call.

What is under test: each provider gets the prompt and the original picture in the shape its API
wants, the picture is found in each reply shape, and only a fresh PNG drawn again by code is
ever kept. Anything that is not a picture, and every key, stays out.
"""
import base64

import httpx
import pymupdf
import pytest

from pipeline import images
from pipeline.llm import LLMError


def png(width: int = 40, height: int = 20, alpha: bool = False) -> bytes:
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), alpha)
    picture.clear_with(200)
    return picture.tobytes("png")


PICTURE = png()
B64 = base64.b64encode(png(30, 30)).decode("ascii")


def provider(api: str, **extra) -> dict:
    return {"id": api, "image_api": api, "api_key": "SECRET-KEY", "missing": [], "base_url": "",
            "image_models": [{"id": "m1", "price_per_image": 0.05}], **extra}


class Fake:
    """httpx.post stand in: records each request and answers in turn."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url, headers=None, timeout=None, **kwargs):
        self.calls.append({"url": url, "headers": headers, **kwargs})
        status, body = self.answers.pop(0)
        if isinstance(body, bytes):
            return httpx.Response(status, content=body, headers={"content-type": "image/png"})
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)


def test_gemini_sends_the_prompt_and_the_picture_to_the_interactions_api(monkeypatch):
    fake = Fake((200, {"steps": [{"type": "model_output", "content": [{"type": "image", "data": B64}]}]}))
    monkeypatch.setattr(httpx, "post", fake)
    result = images.generate(provider("gemini"), "m1", "Redraw it", PICTURE)
    call = fake.calls[0]
    assert call["url"].endswith("/v1beta/interactions")
    assert call["headers"]["x-goog-api-key"] == "SECRET-KEY"
    assert [part["type"] for part in call["json"]["input"]] == ["text", "image"]
    assert call["json"]["input"][0]["text"] == "Redraw it"
    # A real call refused image/png here: "Supported values: 'image/jpeg'".
    assert call["json"]["response_format"]["mime_type"] == "image/jpeg"
    assert (result.width, result.height, result.cost) == (30, 30, 0.05)
    assert "SECRET-KEY" not in str(result.sent)


def test_gemini_falls_back_to_generate_content_for_an_older_model(monkeypatch):
    reply = {"candidates": [{"content": {"parts": [{"text": "here"}, {"inlineData": {"data": B64}}]}}]}
    fake = Fake((404, "not found"), (200, reply))
    monkeypatch.setattr(httpx, "post", fake)
    images.generate(provider("gemini"), "m1", "Redraw it", PICTURE)
    assert fake.calls[1]["url"].endswith("/models/m1:generateContent")
    assert fake.calls[1]["json"]["generationConfig"]["responseModalities"] == ["IMAGE"]


def test_openai_sends_the_picture_to_the_edits_endpoint(monkeypatch):
    fake = Fake((200, {"data": [{"b64_json": B64}]}))
    monkeypatch.setattr(httpx, "post", fake)
    images.generate(provider("openai", base_url="https://api.openai.com/v1"), "m1", "Redraw it", PICTURE)
    call = fake.calls[0]
    assert call["url"] == "https://api.openai.com/v1/images/edits"
    assert call["data"] == {"model": "m1", "prompt": "Redraw it"} and call["files"][0][0] == "image[]"


def test_cloudflare_sends_a_small_reference_picture_to_the_run_api(monkeypatch):
    fake = Fake((200, {"result": {"image": B64}, "success": True}))
    monkeypatch.setattr(httpx, "post", fake)
    base = "https://api.cloudflare.com/client/v4/accounts/abc/ai/v1"
    images.generate(provider("cloudflare", base_url=base), "@cf/black-forest-labs/flux-2-klein-9b", "Redraw it",
                    png(1200, 600))
    call = fake.calls[0]
    assert call["url"] == ("https://api.cloudflare.com/client/v4/accounts/abc/ai/run/"
                           "@cf/black-forest-labs/flux-2-klein-9b")
    name, (_, sent, _) = call["files"][0]
    sent_picture = pymupdf.Pixmap(sent)
    assert name == "input_image_0" and max(sent_picture.width, sent_picture.height) < 512


def test_a_reply_that_is_a_picture_itself_is_read(monkeypatch):
    monkeypatch.setattr(httpx, "post", Fake((200, png(10, 10))))
    assert images.generate(provider("cloudflare", base_url="https://x/ai/v1"), "m1", "Redraw it", PICTURE).width == 10


def test_a_reply_without_a_picture_or_with_a_fake_one_is_refused(monkeypatch):
    fake_picture = base64.b64encode(b"<script>alert(1)</script>" * 10).decode()
    for answer in ((200, {"steps": [{"type": "text", "text": "I can not draw that"}]}),
                   (200, {"data": [{"b64_json": fake_picture}]})):
        monkeypatch.setattr(httpx, "post", Fake(answer))
        with pytest.raises(LLMError):
            images.generate(provider("openai", base_url="https://x/v1"), "m1", "Redraw it", PICTURE)


def test_the_key_never_appears_in_an_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", Fake((400, "bad request for key SECRET-KEY")))
    with pytest.raises(LLMError) as error:
        images.generate(provider("gemini"), "m1", "Redraw it", PICTURE)
    assert "SECRET-KEY" not in str(error.value)


def test_a_jpeg_reply_is_kept_as_a_fresh_png(monkeypatch):
    jpeg = pymupdf.Pixmap(png(30, 30)).tobytes("jpeg")
    fake = Fake((200, {"steps": [{"type": "model_output", "content": [
        {"type": "image", "mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")}]}]}))
    monkeypatch.setattr(httpx, "post", fake)
    result = images.generate(provider("gemini"), "m1", "Redraw it", PICTURE)
    assert result.png.startswith(b"\x89PNG") and (result.width, result.height) == (30, 30)


def test_only_a_fresh_png_is_kept_scaled_and_without_see_through_parts():
    picture, width, height = images.clean_picture(png(3200, 800, alpha=True))
    kept = pymupdf.Pixmap(picture)
    assert (width, height) == (1600, 400) and not kept.alpha and picture.startswith(b"\x89PNG")


def test_a_call_needs_a_prompt_an_image_provider_a_model_and_a_key():
    with pytest.raises(LLMError, match="prompt"):
        images.generate(provider("mock"), "m1", "   ", PICTURE)
    with pytest.raises(LLMError, match="no image models"):
        images.generate({"id": "groq", "missing": []}, "m1", "Redraw it", PICTURE)
    with pytest.raises(LLMError, match="image model"):
        images.generate(provider("mock"), "", "Redraw it", PICTURE)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        images.generate(provider("gemini", missing=["GEMINI_API_KEY"]), "m1", "Redraw it", PICTURE)


def test_a_long_prompt_is_cut():
    result = images.generate(provider("mock"), "m1", "word " * 500, PICTURE)
    assert len(result.sent["prompt"]) == images.MAX_PROMPT_CHARS
