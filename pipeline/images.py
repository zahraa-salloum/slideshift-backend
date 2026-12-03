"""Making a new picture of a figure with an image model (Generate a new image).

One function, generate(), for every image provider. The model gets the lecturer's prompt and the
original picture as a reference, and returns a picture. It never returns text, HTML, colors or
positions: code checks that the reply is a picture, draws it again as a new PNG and places it
where the original was (edits.py). Nothing can check what the new picture shows, so the page
labels it as AI generated and the diagrams check warns about it.
"""
from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field

import httpx
import pymupdf

from .llm import LLMError
from .errors import status_type

TIMEOUT_SECONDS = 180
MAX_PROMPT_CHARS = 1000
MAX_REPLY_BYTES = 25_000_000        # a reply larger than this is not a lecture figure
MAX_SIDE_PX = 1600                  # a bigger picture is scaled down before it is kept
FLUX_INPUT_PX = 511                 # Cloudflare FLUX.2 takes reference pictures smaller than 512 by 512
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
OPENAI_URL = "https://api.openai.com/v1"


@dataclass
class ImageResult:
    png: bytes
    width: int
    height: int
    latency: float
    cost: float | None
    sent: dict = field(default_factory=dict)      # what was sent, without the picture or the key


def default_prompt(title: str) -> str:
    about = f' from the lecture slide "{title}"' if title.strip() else " from a lecture slide"
    return (f"Redraw this figure{about} as a clean, modern illustration for students. Keep what it shows, "
            "and keep every label and number exactly as in the original. No extra text.")


# AI pictures (pipeline._make_pictures): how each picture style is asked for.
STYLES = {"match": "a clean illustration in the spirit of the original",
          "flat": "a flat illustration made of simple shapes",
          "photo": "a realistic photo"}


def color_name(hex_color: str) -> str:
    """A plain colour word for a theme colour ("#2878C8" is "blue"). The image model is never sent a
    colour code: given "#2878C8" it wrote the code into the picture as text (failure matrix row 146)."""
    try:
        red, green, blue = (int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return ""
    high, low = max(red, green, blue), min(red, green, blue)
    light = (high + low) / 2
    if high - low < 0.12:
        return "white" if light > 0.85 else "black" if light < 0.15 else "grey"
    if high == red:
        hue = (60 * (green - blue) / (high - low)) % 360
    elif high == green:
        hue = 60 * (blue - red) / (high - low) + 120
    else:
        hue = 60 * (red - green) / (high - low) + 240
    names = ((15, "red"), (45, "orange"), (65, "yellow"), (160, "green"), (195, "teal"), (255, "blue"),
             (290, "purple"), (330, "pink"), (360, "red"))
    name = next(word for limit, word in names if hue < limit)
    return f"dark {name}" if light < 0.25 else f"light {name}" if light > 0.8 else name


# Asked for when the lecturer has the background of AI pictures removed (background.py takes it off).
PLAIN_BACKGROUND = (" Put the subject on a plain, flat, pure white background with nothing else behind it: "
                    "no scenery, no shadow on the ground, no frame.")


def plain_background(prompt: str, on: bool) -> str:
    """`prompt` asking for a plain white background when `on`, said once."""
    return prompt + PLAIN_BACKGROUND if on and PLAIN_BACKGROUND not in prompt else prompt


def picture_prompt(title: str, style: str, colors: dict[str, str], picture: str) -> str:
    """The prompt for a new picture made by the AI pictures step. Never anything the lecturer typed,
    and never a colour code or anything else the model could copy into the picture as text."""
    about = f' on a lecture slide about "{title.strip()[:120]}"' if title.strip() else " on a lecture slide"
    kind = "photo" if picture == "photo" else "drawing"
    words = [name for name in dict.fromkeys(color_name(value) for value in colors.values())
             if name and name not in ("white", "black", "grey")]
    palette = f" Use mostly {' and '.join(words[:2])} colours." if style != "photo" and words else ""
    return (f"Make a new picture of what this {kind}{about} shows, as {STYLES.get(style, STYLES['match'])}. "
            "Show the same subject as the original and add nothing new, so it teaches the same thing."
            f"{palette} The picture must contain no writing at all: no words, letters, numbers, "
            "colour codes, labels, logos or watermark.")


# Creative slides (creative.py): the picture theme the lecturer picks for the whole deck.
THEMES = {"match": "an illustration in whatever style suits the subject best",
          "photo": "a realistic photo",
          "flat": "a flat illustration made of simple shapes",
          "watercolour": "a soft watercolour painting",
          "line": "a simple line drawing"}
THEME_TEXT_CHARS = 120
_UNSAFE = re.compile(r"[^\w\s,.'()&/-]", re.UNICODE)


def clean_theme_text(text: str) -> str:
    """The theme in the lecturer's words, as the image model may see it: one line of at most
    THEME_TEXT_CHARS characters, letters, numbers and plain punctuation only. It is the one free
    text a lecturer can send to a model, and only the image model gets it, which can only answer
    with a picture."""
    line = _UNSAFE.sub(" ", " ".join(str(text or "").split()))
    return " ".join(line.split())[:THEME_TEXT_CHARS].strip()


def creative_prompt(title: str, subject: str, theme: str, theme_text: str, colors: dict[str, str]) -> str:
    """The prompt for an AI picture on a creative slide. `subject` is what the planning call said the
    picture shows. Never a colour code, and no writing in the picture (row 146)."""
    about = f' for a lecture slide titled "{title.strip()[:120]}"' if title.strip() else " for a lecture slide"
    shows = " ".join(str(subject or "").split())[:200] or title.strip()[:120]
    words = [name for name in dict.fromkeys(color_name(value) for value in colors.values())
             if name and name not in ("white", "black", "grey")]
    palette = f" Use mostly {' and '.join(words[:2])} colours." if theme != "photo" and words else ""
    own = clean_theme_text(theme_text)
    wished = f" The lecturer describes the look as: {own}." if own else ""
    return (f"Make a picture{about}. It shows: {shows}. Make it {THEMES.get(theme, THEMES['match'])}."
            f"{palette}{wished} The picture must contain no writing at all: no words, letters, numbers, "
            "colour codes, labels, logos or watermark.")


def model_entry(provider: dict, model: str) -> dict:
    return next((entry for entry in provider.get("image_models") or [] if entry.get("id") == model), {})


def clean_picture(data: bytes) -> tuple[bytes, int, int]:
    """(png, width, height) of a picture drawn again by PyMuPDF, scaled to at most MAX_SIDE_PX.
    Anything that is not a picture raises LLMError, so only a fresh PNG is ever kept."""
    if not data or len(data) > MAX_REPLY_BYTES:
        raise LLMError("The image model returned no picture, or one far too large.", "empty_reply")
    try:
        picture = pymupdf.Pixmap(data)
        if picture.alpha:
            picture = pymupdf.Pixmap(picture, 0)          # flatten, a figure has no see through parts
        if picture.n > 3:
            picture = pymupdf.Pixmap(pymupdf.csRGB, picture)
        side = max(picture.width, picture.height)
        if side > MAX_SIDE_PX:
            scale = MAX_SIDE_PX / side
            picture = pymupdf.Pixmap(picture, round(picture.width * scale), round(picture.height * scale), None)
        return picture.tobytes("png"), picture.width, picture.height
    except LLMError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever PyMuPDF can not read is not a picture
        raise LLMError(f"The image model returned something that is not a picture ({error}).", "bad_schema") from error


def _small(png: bytes, side: int) -> bytes:
    picture = pymupdf.Pixmap(png)
    if max(picture.width, picture.height) <= side:
        return png
    scale = side / max(picture.width, picture.height)
    return pymupdf.Pixmap(picture, max(1, int(picture.width * scale)), max(1, int(picture.height * scale)),
                          None).tobytes("png")


def find_image(value: object) -> bytes | None:
    """The first base64 picture in a JSON reply, wherever the provider put it: Gemini image blocks
    ({"type": "image", "data"}) or inline data, OpenAI b64_json, Cloudflare result.image."""
    if isinstance(value, dict):
        inline = value.get("inlineData") or value.get("inline_data")
        if isinstance(inline, dict) and isinstance(inline.get("data"), str):
            return base64.b64decode(inline["data"])
        if value.get("type") == "image" and isinstance(value.get("data"), str):
            return base64.b64decode(value["data"])
        for key in ("b64_json", "image"):
            if isinstance(value.get(key), str) and len(value[key]) > 100:
                return base64.b64decode(value[key])
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return None
    for child in children:
        found = find_image(child)
        if found:
            return found
    return None


def _post(url: str, headers: dict, **kwargs) -> httpx.Response:
    try:
        response = httpx.post(url, headers=headers, timeout=TIMEOUT_SECONDS, **kwargs)
    except httpx.HTTPError as error:
        raise LLMError(f"The image model could not be reached: {error}", "connection") from error
    if response.status_code >= 400:
        detail = response.text[:300].replace(headers.get("x-goog-api-key", "\0"), "***")
        raise LLMError(f"The image model answered {response.status_code}: {detail}", status_type(response.status_code))
    return response


def _reply_picture(response: httpx.Response) -> bytes:
    if response.headers.get("content-type", "").startswith("image/"):
        return response.content
    try:
        found = find_image(response.json())
    except (ValueError, json.JSONDecodeError):
        found = None
    if not found:
        raise LLMError("The image model answered without a picture. It may have refused the prompt.", "refused")
    return found


# Free tier keys whose quota ran out in this process: not tried again until the app restarts.
_SPENT_KEYS: set[str] = set()


def _gemini(provider: dict, model: str, prompt: str, png: bytes | None) -> bytes:
    """The free tier keys first (providers.json free_key_envs), each until its quota is used, then the paid key.
    Sets provider["_free"] when a free key drew the picture, so its cost is 0 (Razan, 3 December 2026)."""
    for key in [k for k in provider.get("free_keys") or [] if k not in _SPENT_KEYS]:
        try:
            picture = _gemini_call(key, model, prompt, png)
        except LLMError as error:
            # A used quota is 429; a free key without this model answers 403 or names its quota or billing.
            if error.error_type not in ("rate_limit", "auth") and not any(
                    word in str(error).lower() for word in ("quota", "billing", "free tier")):
                raise
            _SPENT_KEYS.add(key)
            continue
        provider["_free"] = True
        return picture
    provider["_free"] = False
    return _gemini_call(provider["api_key"], model, prompt, png)


def _gemini_call(key: str, model: str, prompt: str, png: bytes | None) -> bytes:
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
    picture = base64.b64encode(png).decode("ascii") if png else None
    body = {"model": model,
            "input": [{"type": "text", "text": prompt}]
            + ([{"type": "image", "mime_type": "image/png", "data": picture}] if picture else []),
            # The Interactions API answers only in JPEG (a PNG request is refused with 400). Every
            # reply is drawn again as a PNG by clean_picture(), so the page still gets a fresh PNG.
            "response_format": {"type": "image", "mime_type": "image/jpeg"}}
    try:
        return _reply_picture(_post(f"{GEMINI_URL}/interactions", headers, json=body))
    except LLMError as error:
        if "answered 404" not in str(error):
            raise
    # Older image models are only on generateContent.
    parts = [{"text": prompt}] + ([{"inline_data": {"mime_type": "image/png", "data": picture}}] if picture else [])
    body = {"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["IMAGE"]}}
    return _reply_picture(_post(f"{GEMINI_URL}/models/{model}:generateContent", headers, json=body))


def _openai(provider: dict, model: str, prompt: str, png: bytes | None) -> bytes:
    headers = {"Authorization": f"Bearer {provider['api_key']}"}
    base = provider.get("base_url") or OPENAI_URL
    if png is None:                     # a new picture with nothing to start from
        return _reply_picture(_post(f"{base}/images/generations", headers, json={"model": model, "prompt": prompt}))
    response = _post(f"{base}/images/edits", headers, data={"model": model, "prompt": prompt},
                     files=[("image[]", ("figure.png", png, "image/png"))])
    return _reply_picture(response)


def _cloudflare(provider: dict, model: str, prompt: str, png: bytes | None) -> bytes:
    headers = {"Authorization": f"Bearer {provider['api_key']}"}
    # base_url ends in /ai/v1 (the chat API). Image models are on /ai/run/<model>.
    base = provider["base_url"].rsplit("/v1", 1)[0]
    files = [("input_image_0", ("figure.png", _small(png, FLUX_INPUT_PX), "image/png"))] if png else None
    response = _post(f"{base}/run/{model}", headers, data={"prompt": prompt}, files=files)
    return _reply_picture(response)


def _mock(prompt: str, png: bytes | None) -> bytes:
    """The original picture with its colors inverted, so an offline run shows a change. With no
    original, a plain picture in two colours."""
    if png is None:
        picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 640, 480), False)
        picture.clear_with(200)
        picture.set_rect(pymupdf.IRect(160, 120, 480, 360), (90, 140, 160))
        return picture.tobytes("png")
    picture = pymupdf.Pixmap(png)
    if picture.alpha:
        picture = pymupdf.Pixmap(picture, 0)
    if picture.n > 3:
        picture = pymupdf.Pixmap(pymupdf.csRGB, picture)
    picture.invert_irect(picture.irect)
    return picture.tobytes("png")


CALLS = {"gemini": _gemini, "openai": _openai, "cloudflare": _cloudflare}


def generate(provider: dict, model: str, prompt: str, png: bytes | None) -> ImageResult:
    """One new picture from `prompt` and the original picture `png`, or from the prompt alone when
    `png` is None (an AI picture on a creative slide has no original). Raises LLMError."""
    prompt = " ".join((prompt or "").split())[:MAX_PROMPT_CHARS]
    if not prompt:
        raise LLMError("Write a prompt for the new picture.", "provider_error")
    api = provider.get("image_api") or ""
    if api not in (*CALLS, "mock"):
        raise LLMError(f"Provider '{provider['id']}' has no image models in providers.json.", "provider_error")
    if not model.strip():
        raise LLMError("Choose an image model first.", "provider_error")
    if provider.get("missing"):
        raise LLMError(f"Provider '{provider['id']}' is not set up. Add {', '.join(provider['missing'])} "
                       "to the .env file, then press Reload providers.", "auth")
    started = time.perf_counter()
    reply = _mock(prompt, png) if api == "mock" else CALLS[api](provider, model, prompt, png)
    clean, width, height = clean_picture(reply)
    free = bool(provider.pop("_free", False))
    return ImageResult(png=clean, width=width, height=height, latency=round(time.perf_counter() - started, 3),
                       cost=0.0 if free else model_entry(provider, model).get("price_per_image"),
                       sent={"provider": provider["id"], "model": model, "prompt": prompt,
                             "reference_picture": png is not None})
