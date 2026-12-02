"""Which beats of an illustrated chapter show a picture, and the AI images that fill the gap (row R43).

A video of text cards is dull (powers rerun, 25 November 2026), so a chapter aims for a share of beats
with a visual (the video_visuals setting). Each beat takes the first visual that fits, in this order:

1. the book's own figure for its section (always right),
2. a diagram drawn by code from the slide (powers as blocks, steps and comparisons as labelled rows),
3. a library illustration the narration names (video_art.py),
4. an AI image, while the chapter is under its share and its AI image limit.

An AI image is drawn from a short description: the model's "picture" field for the beat, else the
beat's own narration. The prompt asks for no writing in the picture, so it can not misspell a label,
and the stage captions it "AI generated image". It waits for the lecturer's approval like an AI
explanation. Images are cached by prompt, so a rerun of the same chapter does not pay again.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from pathlib import Path

from . import config, images, replies
from .checks.narration import spoken
from .llm import LLMError

TARGETS = {"few": 0.3, "balanced": 0.6, "many": 0.9}
MAX_PICTURE_CHARS = 200
AI_CAPTION = "AI generated image"
_UNSAFE = re.compile(r"[^\w\s,.'()&/-]", re.UNICODE)

SYSTEM_ANCHORS = """Match the supplied book figures to the teaching sections of a short explainer.
A figure must directly show the section's main idea, not merely be on the same page. Look at the
actual pixels. Skip decorative art, blanks, and charts that are unreadable at this size. Do not
use a general diagram to explain details that are not visible in it. Pick an offered figure or
describe a clearly relevant illustration for that section in 25 words or fewer. Describe physical
objects, a comparison, or an observable process. Do not ask for words, letters, numbers or labels
inside generated pictures. Reply only with JSON: {"sections":{"1":{"figure":"s1f1"},
"2":{"picture":"a short description"}}}."""


def match_figures(reply: str, candidates: dict[int, list[dict]]) -> tuple[dict, dict]:
    """Accept only source figures actually offered for that section and short image briefs."""
    try:
        data, _ = replies.read_object(reply)
    except (ValueError, json.JSONDecodeError):
        return {}, {}
    sections = data.get("sections") if isinstance(data, dict) else None
    chosen, briefs = {}, {}
    if not isinstance(sections, dict):
        return chosen, briefs
    for n, offered in candidates.items():
        answer = sections.get(str(n))
        if not isinstance(answer, dict):
            continue
        figure = next((f for f in offered if f["id"] == answer.get("figure")), None)
        if figure:
            chosen[n] = [figure]
        elif brief := picture_text(answer.get("picture")):
            briefs[n] = brief
    return chosen, briefs


def picture_text(value: object) -> str:
    """The model's description of a picture for a beat: one plain line, letters and simple punctuation."""
    if not isinstance(value, str):
        return ""
    line = " ".join(_UNSAFE.sub(" ", value).split())
    return line[:MAX_PICTURE_CHARS].strip()


def visual_of(beat: dict, assets: list[dict]) -> str:
    """The visual code already gives this beat, or "" when it would show only text."""
    if any("figure" in asset for asset in assets):
        return "book figure"
    if beat.get("power"):
        return "drawn diagram"
    library = beat.get("library_asset") or {}
    if library:
        return "web image" if str(library.get("key", "")).startswith("web:") else "library illustration"
    if len((beat.get("visual") or {}).get("nodes") or []) >= 2:
        return "drawn diagram"
    return ""


def wanted(beats: list[dict], have: dict[int, str], level: str, limit: int, on: bool) -> list[int]:
    """The beats (1 based) that get an AI image: those with no visual, until the chapter reaches its
    share or its limit. Beats the model described a picture for come first, then the longest ones."""
    if not on or limit <= 0 or not beats:
        return []
    need = math.ceil(TARGETS.get(level, TARGETS["balanced"]) * len(beats)) - sum(1 for v in have.values() if v)
    if need <= 0:
        return []
    empty = [n for n in range(1, len(beats) + 1) if not have.get(n)]
    empty.sort(key=lambda n: (not beats[n - 1].get("picture"), -len(spoken(beats[n - 1]["say"]))))
    return sorted(empty[:min(need, limit)])


def prompt_for(beat: dict, heading: str, colors: dict[str, str]) -> str:
    """The image prompt: what the picture shows, from the model's description or the beat's narration.
    Never a colour code, and no writing in the picture (images.creative_prompt)."""
    subject = beat.get("picture") or " ".join(spoken(beat["say"]).split())[:MAX_PICTURE_CHARS]
    return images.creative_prompt(heading, subject, "flat", "", colors)


def anchor_requests(spec: dict, beats: list[dict], figures: dict[int, list[dict]],
                    limit: int, briefs: dict[int, str] | None = None,
                    skip_sections: set[int] = frozenset()) -> list[tuple[int, dict]]:
    """Choose one anchor per narrated section and reserve paid slots across the chapter."""
    sections = spec.get("sections") or []
    by_section: dict[int, list[tuple[int, dict]]] = {}
    for n, beat in enumerate(beats, 1):
        section = beat["section"]
        if (0 < section <= len(sections) and section not in skip_sections
                and sections[section - 1].get("component") != "quiz"):
            by_section.setdefault(section, []).append((n, beat))
    chosen = {}
    missing = []
    for section, entries in sorted(by_section.items()):
        anchor = next(iter(figures.get(section, [])), None)
        if anchor:
            chosen[section] = {"kind": "figure", "figure": anchor["id"], "about": anchor.get("about", "")}
        else:
            missing.append(section)
    count = min(max(0, limit), len(missing))
    if count == 1:
        slots = [len(missing) // 2]
    else:
        slots = [round(i * (len(missing) - 1) / (count - 1)) for i in range(count)]
    for index in slots:
        section = missing[index]
        entries = by_section[section]
        n, beat = next(((n, b) for n, b in entries if picture_text(b.get("picture"))), entries[0])
        heading = sections[section - 1].get("heading") or ""
        subject = ((briefs or {}).get(section) or picture_text(beat.get("picture")) or picture_text(heading)
                   or picture_text(" ".join(spoken(beat["say"]).split()[:20])) or "the main concept")
        chosen[section] = {"kind": "image", "subject": subject, "heading": heading, "beat": n}
    return sorted(chosen.items())


def _cache(prompt: str, model: str) -> Path:
    return config.DATA_DIR / "video_images" / (hashlib.sha1(f"{model}\n{prompt}".encode()).hexdigest() + ".png")


def make(prompt: str, provider: dict, model: str) -> tuple[str, float]:
    """(data URI, cost) of one AI image, from the cache when the same prompt was drawn before.
    Raises LLMError when the image model fails."""
    path = _cache(prompt, model)
    if path.is_file():
        return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii"), 0.0
    result = images.generate(provider, model, prompt, None)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result.png)
    except OSError:
        pass                                    # no cache is slower, not wrong
    return "data:image/png;base64," + base64.b64encode(result.png).decode("ascii"), float(result.cost or 0.0)


def add_images(beats: list[dict], headings: dict[int, str], have: dict[int, str], knobs: dict,
               colors: dict[str, str]) -> tuple[dict[int, str], list[dict], float]:
    """AI images for the beats that need one: ({beat: data URI}, findings of the images that failed, cost)."""
    level = knobs.get("video_visuals", "balanced")
    chosen = wanted(beats, have, level, int(knobs.get("video_ai_image_limit", 10)), bool(knobs.get("video_ai_images", True)))
    if not chosen:
        return {}, [], 0.0
    provider = config.get_provider(knobs.get("image_provider") or "mock")
    model = knobs.get("image_model") or "mock-image"
    made, failed, cost = {}, [], 0.0
    for n in chosen:
        prompt = prompt_for(beats[n - 1], headings.get(n, ""), colors)
        try:
            made[n], price = make(prompt, provider, model)
            cost += price
        except LLMError as error:
            failed.append({"kind": "ai_image", "beat": n,
                           "detail": f"Beat {n}: no AI image ({str(error)[:160]}), so the beat shows text."})
    return made, failed, round(cost, 4)


def visuals_check(have: dict[int, str], count: int, level: str, failed: list[dict]) -> dict:
    shown = sum(1 for n in range(1, count + 1) if have.get(n))
    target = TARGETS.get(level, TARGETS["balanced"])
    kinds = {}
    for source in have.values():
        if source:
            kinds[source] = kinds.get(source, 0) + 1
    detail = ", ".join(f"{n} {source}" for source, n in sorted(kinds.items(), key=lambda item: -item[1]))
    short = count and shown / count < target
    return {"name": "visuals", "label": "Beats with a picture",
            "status": "warn" if short or failed else "pass",
            "summary": f"{shown} of {count} beat(s) show a picture or diagram ({detail or 'none'}); "
                       f"the setting asks for about {round(target * 100)}%",
            "findings": failed[:25], "shown": shown, "sources": kinds}
