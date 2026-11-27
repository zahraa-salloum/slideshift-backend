"""The visual director: a third model call that decides what the student sees in each part (row R45).

The lesson writer plans the chapter, the script writer writes the narration, and the director reads
both and plans the pictures. It groups the sections that belong together under one picture, so a
chapter needs fewer paid images (one picture for a part of two or three sections, the camera moving
over it as the voice goes on), and for each part chooses the book's own figure when it shows the
idea, else describes an AI image. For each beat it names the region of the picture to zoom to.

The director only plans. Code checks the plan: a figure must belong to the part's slides, an image
description is one plain line with no writing in the picture, a region is one of nine names, a
section is in one part at most, and the images stay within the chapter's limit. What is left out
is drawn by code as before. Images are made only from the checked plan (video_visuals.make).
"""
from __future__ import annotations

import json

from . import replies
from .checks.narration import spoken
from .video_visuals import picture_text

REGIONS = {"whole": (0.5, 0.5, 1.0), "center": (0.5, 0.5, 1.5),
           "top-left": (0.3, 0.3, 1.6), "top": (0.5, 0.3, 1.6), "top-right": (0.7, 0.3, 1.6),
           "left": (0.3, 0.5, 1.6), "right": (0.7, 0.5, 1.6),
           "bottom-left": (0.3, 0.7, 1.6), "bottom": (0.5, 0.7, 1.6), "bottom-right": (0.7, 0.7, 1.6)}
MAX_SECTIONS_PER_PART = 4

SYSTEM_DIRECTOR = """You are the visual director of an animated explainer video for university students.
A lesson and its narration are already written and checked. You decide what picture the student sees
while each part is narrated, so that every part of the chapter is easy to picture.

Group the sections into parts. A part is one or more sections (at most four) that one picture can explain,
for example the sections about protons, neutrons and the atomic number can share one picture of an atom.
Fewer parts means fewer pictures to pay for, but never put unrelated ideas under one picture: two
different models, people, experiments or processes are two parts. Every section listed must be in a part.

For each part choose one visual:
- {"kind": "figure", "figure": "<id>"}: the book's own figure, only when it shows what those sections explain. Prefer it when it does: it is free and always right. A figure listed for a section does not show every idea of the sections next to it.
- {"kind": "image", "prompt": "..."}: a new picture made by an image model. Describe in one plain sentence (at most 30 words) exactly what it shows, so a student understands the idea at a glance: the objects, how they are arranged, what is in front. A clean scientific illustration. No words, letters, numbers, labels or arrows with text in the picture.
- {"kind": "none"}: only for a part where a picture would not help, such as a quiz or a list of references.

For each beat of the part, give "focus": the region of the picture the narration is about while that beat plays,
one of whole, center, top-left, top, top-right, left, right, bottom-left, bottom, bottom-right.
Start a part on "whole", then move to the detail each beat talks about, so the camera follows the voice.
For an image you describe, place the things the beats talk about in different regions and say where in
the description, for example "the nucleus in the center, electrons on rings around it, one electron at the top right".

Reply with JSON only:
{"parts": [{"sections": [1, 2], "visual": {...}, "focus": {"<beat number>": "<region>"}}]}"""


def _beats_by_section(beats: list[dict]) -> dict[int, list[int]]:
    found: dict[int, list[int]] = {}
    for n, beat in enumerate(beats, start=1):
        found.setdefault(beat["section"], []).append(n)
    return found


def prompt_user(spec: dict, beats: list[dict], figures: dict[int, list[dict]], limit: int) -> str:
    """The director's input: each section with its heading, its narration by beat and its book figures."""
    by_section = _beats_by_section(beats)
    lines = [f'Chapter "{spec.get("title") or ""}". At most {limit} new images in the whole chapter.', ""]
    for number, section in enumerate(spec.get("sections") or [], start=1):
        if number not in by_section:
            continue
        lines.append(f"Section {number}: {section.get('heading') or '(no heading)'} ({section.get('component')})")
        for figure in figures.get(number, []):
            lines.append(f"  Book figure {figure['id']}: " + (figure.get("about") or "a picture on the slide"))
        for n in by_section[number]:
            lines.append(f"  Beat {n}: {spoken(beats[n - 1]['say'])[:400]}")
    return "\n".join(lines) + "\n\nPlan the visuals."


def parse_plan(reply: str, beats: list[dict], figures: dict[int, list[dict]], limit: int) -> tuple[list[dict], list[str]]:
    """The checked plan: [{"sections", "beats", "visual", "focus"}], and notes on what was dropped."""
    from .pipeline import _strip_fences      # pipeline imports this module through video.py
    try:
        data, _ = replies.read_object(_strip_fences(reply or ""))
    except (ValueError, json.JSONDecodeError):
        return [], ["The visual plan could not be read, so code chose the visuals."]
    raw = data.get("parts") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return [], ["The visual plan has no parts, so code chose the visuals."]
    by_section = _beats_by_section(beats)
    used: set[int] = set()
    plan, notes, images = [], [], 0
    for position, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        sections = [s for s in item.get("sections") or [] if isinstance(s, int) and not isinstance(s, bool)
                    and s in by_section and s not in used and s != 0][:MAX_SECTIONS_PER_PART]
        if not sections:
            notes.append(f"Part {position} names no narrated section that is still free, so it is left out.")
            continue
        own = [n for s in sections for n in by_section[s]]
        visual = item.get("visual") if isinstance(item.get("visual"), dict) else {}
        kind = visual.get("kind")
        if kind == "figure":
            allowed = {f["id"] for s in sections for f in figures.get(s, [])}
            if visual.get("figure") not in allowed:
                notes.append(f"Part {position}: figure {str(visual.get('figure'))[:20]!r} is not one of its sections' "
                             "figures, so it is left out.")
                continue
            checked = {"kind": "figure", "figure": visual["figure"]}
        elif kind == "image":
            prompt = picture_text(visual.get("prompt"))
            if not prompt:
                notes.append(f"Part {position}: the image has no description, so it is left out.")
                continue
            if images >= limit:
                notes.append(f"Part {position}: the chapter reached its limit of {limit} AI images.")
                continue
            images += 1
            checked = {"kind": "image", "prompt": prompt}
        else:
            continue
        focus_raw = item.get("focus") if isinstance(item.get("focus"), dict) else {}
        focus = {n: (str(focus_raw.get(str(n))) if str(focus_raw.get(str(n))) in REGIONS else "whole") for n in own}
        used.update(sections)
        plan.append({"sections": sections, "beats": own, "visual": checked, "focus": focus})
    return plan, notes


def mock_reply(context: dict) -> str:
    """The offline model's plan: each narrated section a part, its book figure if it has one, else an
    image of its heading, the camera going from the whole picture to the center."""
    beats, figures = context["beats"], context["figures"]
    parts = []
    for section, numbers in sorted(_beats_by_section(beats).items()):
        if not section:
            continue
        heading = ((context["spec"].get("sections") or [{}] * section)[section - 1].get("heading") or "the idea")
        own = figures.get(section) or figures.get(str(section)) or []
        visual = ({"kind": "figure", "figure": own[0]["id"]} if own
                  else {"kind": "image", "prompt": f"a clean illustration of {heading}"})
        parts.append({"sections": [section], "visual": visual,
                      "focus": {str(n): ("whole" if i == 0 else "center") for i, n in enumerate(numbers)}})
    return json.dumps({"parts": parts})


def direct(spec: dict, beats: list[dict], figures: dict[int, list[dict]], limit: int, ask) -> tuple[list[dict], list[str], object]:
    """One director call: (checked plan, notes, the LLMResult). LLMError is left to the caller."""
    user = prompt_user(spec, beats, figures, limit)
    result = ask(SYSTEM_DIRECTOR, user, {"mode": "video_director", "spec": spec, "beats": beats, "figures": figures,
                                         "limit": limit, "repair": False, "attempt": 0})
    plan, notes = parse_plan(result.text, beats, figures, limit)
    return plan, notes, result
