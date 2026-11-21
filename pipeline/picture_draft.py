"""Write it for me: a first prompt for a new picture of a figure, for the lecturer to edit.

The text model (the run's own, the one that reads figures for diagrams) sees the figure and the
title of its slide, and returns {"description": ..., "labels": [...]}: two to four sentences on
what the picture shows, and the words written on it. Code writes the prompt from those:

    <description> Keep these labels exactly as written: "Confidentiality", "Integrity".

The labels are only kept when they are printed in the figure on the slide (the PDF text inside the
figure's area, diagrams.figure_texts), spelled as they are there, so a word the model misread never
reaches the image model as a label to copy. A figure with no text in the PDF (a scanned picture) keeps
the labels the model read, and the editor asks the lecturer to check them.

Nothing is made and nothing changes on the page: the prompt only fills the box. A draft is kept per
figure, picture, model and labels in the run's folder, so asking again costs nothing.
"""
from __future__ import annotations

import hashlib
import json
import re

from . import config, diagrams, pipeline, replies

MAX_PROMPT_CHARS = 1000
VERSION = "1"

SYSTEM = """You help a lecturer ask an image model for a new version of a figure from a lecture slide.
The image model will also get the original picture, so describe what a new version must show.

Reply with one JSON object and nothing else:
{"description": "...", "labels": ["...", "..."]}

description: two to four plain sentences. Say what the figure shows: the kind of picture (a diagram,
a chart, a photo, a drawing), its parts and how they are arranged and connected, so a new version keeps
the same meaning. Do not judge it, do not mention the slide or the lecturer, no style words, no colour codes.
labels: every word or number written on the picture, each exactly as written, in reading order. An
empty list when there is no writing."""

# Row 262: an AI picture place (a creative slot, or one the lecturer added) has no picture to describe,
# so the model gets the slide's title and text and says what one picture should show. Code writes the
# prompt from that in the same words as the run's own AI pictures (images.creative_prompt).
SYSTEM_PLACE = """You help a lecturer choose a picture for a lecture slide.
Read the slide's title and text and say in at most 15 words what one picture should show to help
students: a thing, a person, a place or a scene from the slide's subject. A picture shows no text,
numbers, charts or diagrams.

Reply with one JSON object and nothing else:
{"picture": "..."}"""
MAX_SLIDE_TEXT = 900          # characters of slide text sent with the title


def slide_text(slide) -> str:
    """The slide's own text, for the model to read with its title (row 262)."""
    return " ".join(" ".join(slide.source_texts(False)).split())[:MAX_SLIDE_TEXT]


def _about(slide) -> str:
    title = f'The slide is titled "{slide.title.strip()[:160]}".' if slide.title.strip() else "The slide has no title."
    text = slide_text(slide)
    return f"{title}\nThe slide's text: {text}" if text else title


def _labels(found: list, printed: str) -> tuple[list[str], bool]:
    """(labels, from_slide). With text printed in the figure, only labels found in it, as printed."""
    clean: list[str] = []
    for label in found:
        text = " ".join(str(label).split()).strip(" .,;:")
        if text and len(text) <= 80 and text.lower() not in (seen.lower() for seen in clean):
            clean.append(text)
    if not printed.strip():
        return clean[:12], False
    flat = " ".join(printed.split())
    kept = []
    for label in clean:
        match = re.search(re.escape(label).replace(r"\ ", r"\s+"), flat, flags=re.IGNORECASE)
        if match:
            kept.append(match.group(0))
    return kept[:12], True


def write_prompt(description: str, labels: list[str]) -> str:
    """The prompt from the model's description and the checked labels, within the box's limit."""
    tail = ""
    if labels:
        tail = " Keep these labels exactly as written: " + ", ".join(f'"{label}"' for label in labels) + "."
    room = MAX_PROMPT_CHARS - len(tail)
    text = " ".join(description.split())
    if len(text) > room:
        text = text[:room].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return (text + tail).strip()


def draft(run_id: str, figure_id: str) -> dict:
    """{"prompt", "labels", "from_slide", "cached", "model", "input_tokens", "output_tokens", "cost"}.

    Raises KeyError for an unknown run or figure, and llm.LLMError when the model fails or its reply
    can not be read."""
    from .llm import LLMError

    from . import edits

    run = pipeline.get_run(run_id)
    if run is None:
        raise KeyError("run not found")
    deck, slides, _, _ = edits._context(run)
    slide = next((s for s in slides if any(f.id == figure_id for f in s.figures)), None)
    place = edits.NEW_PLACE.match(figure_id)
    if slide is None and place:
        # A place the lecturer is adding now: it belongs to the slide its id names.
        slide = next((s for s in slides if s.number == int(place.group(1))), None)
    if slide is None:
        raise KeyError("figure not found")
    figure = next((f for f in slide.figures if f.id == figure_id), None)
    if figure is None or figure.slot:
        return _place_draft(run, slide, figure_id)
    deck_dir = config.DECKS_DIR / deck.id
    path = deck_dir / figure.file
    if not path.exists():
        raise KeyError("the picture file is missing")
    png = path.read_bytes()
    printed = diagrams.figure_texts(diagrams.source_pdf(deck_dir), [slide]).get(figure_id, "")
    provider = config.get_provider(run["provider"])
    model = run["model"]

    about = _about(slide)
    key = hashlib.sha256(b"|".join([png, model.encode(), printed.encode(), about.encode(),
                                    VERSION.encode()])).hexdigest()[:16]
    folder = pipeline._run_dir(run_id) / "picture_prompts"
    cached = folder / f"{figure_id}_{key}.json"
    if cached.exists() and provider["type"] != "mock":
        saved = json.loads(cached.read_text(encoding="utf-8"))
        return {**saved, "cached": True, "input_tokens": 0, "output_tokens": 0, "cost": None}

    # The slide's text too, so the description fits what the slide is about (row 262).
    context = {"mode": "picture_prompt", "figure": figure_id, "figure_text": printed, "title": slide.title}
    result = pipeline.call_llm(provider, model, SYSTEM, about, [png], run["knobs"], context)
    try:
        data, _ = replies.read_object(result.text)
    except ValueError as error:
        raise LLMError("The model's reply had no description of the picture.") from error
    if not isinstance(data, dict) or not str(data.get("description") or "").strip():
        raise LLMError("The model's reply had no description of the picture.")
    found = data.get("labels") if isinstance(data.get("labels"), list) else []
    labels, from_slide = _labels(found, printed)
    out = {"prompt": write_prompt(str(data["description"]), labels), "labels": labels,
           "from_slide": from_slide, "model": model}
    folder.mkdir(exist_ok=True)
    cached.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    cost = pipeline.cost_fields(provider, model, result.input_tokens, result.output_tokens, 0)["cost"]
    return {**out, "cached": False, "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens, "cost": cost}


def _place_draft(run: dict, slide, figure_id: str) -> dict:
    """Write it for me for an AI picture place: what one picture shows, from the slide's title and
    text, written as the run's own AI picture prompts are."""
    from . import images
    from .llm import LLMError

    provider = config.get_provider(run["provider"])
    model = run["model"]
    about = _about(slide)
    knobs = run.get("knobs") or {}
    key = hashlib.sha256(b"|".join([b"place", model.encode(), about.encode(), VERSION.encode()])).hexdigest()[:16]
    folder = pipeline._run_dir(run["id"]) / "picture_prompts"
    cached = folder / f"{figure_id}_{key}.json"
    if cached.exists() and provider["type"] != "mock":
        saved = json.loads(cached.read_text(encoding="utf-8"))
        return {**saved, "cached": True, "input_tokens": 0, "output_tokens": 0, "cost": None}
    context = {"mode": "picture_subject", "title": slide.title, "text": slide_text(slide)}
    result = pipeline.call_llm(provider, model, SYSTEM_PLACE, about, [], knobs, context)
    try:
        data, _ = replies.read_object(result.text)
    except ValueError as error:
        raise LLMError("The model's reply had no picture for this slide.") from error
    subject = " ".join(str((data or {}).get("picture") or "").split())[:200] if isinstance(data, dict) else ""
    if not subject:
        raise LLMError("The model's reply had no picture for this slide.")
    prompt = images.creative_prompt(slide.title, subject, knobs.get("picture_theme") or "match",
                                    knobs.get("picture_theme_text") or "", run.get("theme") or {})
    out = {"prompt": prompt[:MAX_PROMPT_CHARS], "labels": [], "from_slide": False, "model": model}
    folder.mkdir(exist_ok=True)
    cached.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    cost = pipeline.cost_fields(provider, model, result.input_tokens, result.output_tokens, 0)["cost"]
    return {**out, "cached": False, "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens, "cost": cost}


def mock_place_reply(context: dict) -> str:
    """The offline model for a picture place: a scene about the slide's title."""
    return json.dumps({"picture": f"a scene about {str(context.get('title') or 'the lesson').lower()}"})


def mock_reply(context: dict) -> str:
    """The offline model: a plain description and the words printed in the figure."""
    words = [word for word in re.split(r"\s{2,}|(?<=[a-z])\s(?=[A-Z])", context.get("figure_text") or "") if word]
    return json.dumps({"description": "A figure from the lecture slide, drawn as on the original, with its "
                                      "parts in the same places.", "labels": words[:6]})
