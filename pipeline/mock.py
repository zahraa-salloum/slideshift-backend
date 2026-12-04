"""Offline fake model, so the lab works with no API key.

It is deliberately imperfect in the same ways real models are. The higher
the temperature, the more often it makes the three mistakes this project is
about: a slightly wrong brand color, an invented footer and an overlapping
box (raw HTML mode), or added and dropped bullet points (template mode).
At temperature 0 it is always faithful. A fixed seed makes it repeatable.
"""
from __future__ import annotations

import json
import random
import time
from html import escape

from .prompts import SLIDE_MARKER
from .checks.structure import plain_lines
from .schemas import outline_of

DEFAULT_TEMPERATURE = 0.7   # used when the temperature knob is switched off


def _shift(hex_color: str, amount: int) -> str:
    channels = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    shifted = [max(0, min(255, c + (amount if c < 128 else -amount))) for c in channels]
    return "#{:02X}{:02X}{:02X}".format(*shifted)


def _lines(slide: dict, include_notes: bool) -> list[dict]:
    """The slide body as items: {"text": ..., "sub": [sub-bullets]}."""
    outline = outline_of(slide.get("elements", []))
    if outline is None:     # a deck uploaded before bullet levels were recorded
        outline = [{"text": line.strip(), "sub": False}
                   for element in slide.get("elements", []) if element["kind"] != "title"
                   for line in element["text"].splitlines() if line.strip()]
    lines: list[dict] = []
    for paragraph, plain in zip(outline, plain_lines(outline)):
        if paragraph["sub"] and lines:
            lines[-1]["sub"].append(paragraph["text"])
        else:
            lines.append({"text": paragraph["text"], "sub": [], "bullet": not plain})
    if include_notes and slide.get("notes"):
        lines.append({"text": slide["notes"], "sub": [], "bullet": True})
    return lines


def _figure_ids(slide: dict, rng: random.Random, sloppy: float) -> list[str]:
    """The slide's figure ids, with one sometimes forgotten, as a real model may do."""
    ids = [figure["id"] for figure in slide.get("figures", [])]
    if ids and rng.random() < sloppy * 0.3:
        ids.pop()                                         # lost figure
    return ids


def _template(slide: dict, lines: list[dict], context: dict, rng: random.Random, sloppy: float) -> str:
    allowed = context.get("components") or ["bullets"]
    figures = _figure_ids(slide, rng, sloppy)
    if not lines and slide.get("figures") and "figure" in allowed:
        spec = {"layout": "figure", "title": slide.get("title", ""), "figures": figures}
    elif not lines and "title" in allowed:
        spec = {"layout": "title", "title": slide.get("title", ""), "subtitle": ""}
    else:
        wants_steps = context.get("enhancement") != "faithful" and len(lines) >= 3 and rng.random() < 0.5
        layout = "steps" if wants_steps and "steps" in allowed else "bullets"
        if layout not in allowed:
            layout = allowed[0]
        items = [line["text"] if line["bullet"] and not line["sub"] else line for line in lines]
        if len(items) > 2 and rng.random() < sloppy * 0.4:
            items.pop()                                   # lost text
        if rng.random() < sloppy * 0.6:
            items.append("Remember: this will be on the exam.")   # added text
        spec = {"layout": layout, "title": slide.get("title", ""), "items": items, "figures": figures}
    text = json.dumps(spec, ensure_ascii=False, indent=1)
    if rng.random() < sloppy * 0.15:
        text = text[: max(10, len(text) // 2)]            # cut off reply, broken JSON
    return text


def _raw_html(slide: dict, lines: list[dict], context: dict, rng: random.Random, sloppy: float) -> str:
    theme = context.get("theme") or {}
    primary = theme.get("primary", "#12355B")
    title_color = "var(--primary)"
    extras, head_extra = "", ""
    if rng.random() < sloppy * 0.7:
        title_color = _shift(primary, 28)                 # a red that is not quite the brand red
    if rng.random() < sloppy * 0.7:
        extras += ('<footer style="position:absolute;left:60px;bottom:14px;font-size:13px;color:#888888">'
                   "Generated with AI. All rights reserved.</footer>")
    if rng.random() < sloppy * 0.6:
        extras += ('<div style="position:absolute;left:120px;top:210px;width:420px;padding:18px;'
                   'background:var(--accent);font-size:22px">Key idea of this slide</div>')
    if rng.random() < sloppy * 0.3:
        head_extra = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Roboto">'
    variables = ";".join(f"--{name}:{value}" for name, value in theme.items())
    items = ""
    for line in lines:
        sub = "".join(f"<li>{escape(entry)}</li>" for entry in line["sub"])
        plain = "" if line["bullet"] else ' class="plain"'
        items += f"<li{plain}>{escape(line['text'])}{'<ul>' + sub + '</ul>' if sub else ''}</li>"
    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">" + head_extra +
        f"<style>:root{{{variables}}}"
        "body{margin:0;width:1280px;height:720px;overflow:hidden;position:relative;"
        "background:var(--background);color:var(--text);font-family:Arial,sans-serif}"
        f"h1{{margin:0;padding:56px 60px 18px 60px;font-size:44px;color:{title_color}}}"
        "ul{margin:0;padding:0 60px 0 96px;font-size:26px;line-height:1.5}"
        "ul ul{padding:0 0 0 40px;font-size:22px}li.plain{list-style:none}"
        "</style></head><body>"
        f"<h1>{escape(slide.get('title', ''))}</h1><ul>{items}</ul>{extras}</body></html>"
    )


def tool_calls(context: dict, knobs: dict, system: str, user_text: str, names: list[str]) -> list[dict]:
    """With tools on, the mock's first reply: one call of each offered tool, in the OpenAI format."""
    slides = context.get("slides") or []
    first = slides[0] if slides else {}
    words = " ".join(line["text"] for line in _lines(first, False)).split() if first else []
    figure_ids = [figure["id"] for slide in slides for figure in slide.get("figures", [])]
    wanted: list[tuple[str, dict]] = []
    if "get_slide" in names and first:
        wanted.append(("get_slide", {"slide": first["number"]}))
    if "find_text" in names and words:
        wanted.append(("find_text", {"query": " ".join(words[:3])}))
    if "read_figure" in names and figure_ids:
        wanted.append(("read_figure", {"figure": figure_ids[0]}))
    if "check_output" in names:
        draft = generate(context, knobs, system, user_text)
        if context.get("mode") == "lesson":
            wanted.append(("check_output", {"draft": draft}))
        elif first:
            wanted.append(("check_output", {"draft": draft, "slide": first["number"]}))
    return [{"id": f"call_{index}", "type": "function",
             "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
            for index, (name, args) in enumerate(wanted)]


def generate(context: dict, knobs: dict, system: str, user_text: str) -> str:
    """Return the reply text for every slide in the call."""
    time.sleep(0.15)
    temperature = knobs.get("temperature")
    sloppy = min(1.0, (DEFAULT_TEMPERATURE if temperature is None else temperature) / 1.2)
    if context.get("repair"):
        sloppy *= 0.2                                     # a repair is usually better, not always
    seed = knobs.get("seed")
    if context.get("mode") in ("edit_lesson", "edit_template"):
        from .patches import mock_reply as patch_reply    # a change made through a prompt (patches.py)
        return patch_reply(context)
    if context.get("mode") in ("template_idea", "template_css"):
        from .template_ai import mock_reply as template_reply    # Generate a template (template_ai.py)
        return template_reply(context)
    if context.get("mode") == "picture_prompt":
        from .picture_draft import mock_reply    # Write it for me (picture_draft.py)
        return mock_reply(context)
    if context.get("mode") == "picture_subject":
        from .picture_draft import mock_place_reply    # Write it for me on a picture place (row 262)
        return mock_place_reply(context)
    if context.get("mode") == "split_plan":
        from .split import mock_plan as split_plan     # a dense page split into slides (split.py)
        return split_plan(context)
    if context.get("mode") == "creative_plan":
        from .creative import mock_plan          # the plan of creative slides (creative.py)
        return mock_plan(context)
    if context.get("mode") == "video_script":
        from .video import mock_reply as video_reply      # the narration script of a chapter (video.py)
        salt = seed if seed is not None else time.time_ns()
        return video_reply(context, sloppy, random.Random(f"{salt}-video-{context.get('attempt', 0)}"))
    if context.get("mode") in ("video_svg_author", "video_svg_review"):
        from .svg_scene import mock_reply as svg_reply        # a drawn scene and its grade (svg_scene)
        return svg_reply(context)
    if context.get("mode") == "video_critic":
        from .video_critic import mock_reply as critic_reply    # the scores of a chapter's scenes
        return critic_reply(context)
    if context.get("mode") == "video_anchors":
        return json.dumps({"sections": {
            str(n): {"figure": figures[0]["id"]}
            for n, figures in context["fallback_figures"].items() if figures
        }})
    if context.get("mode") == "video_storyboard":
        from .storyboard import mock_reply as storyboard_reply    # the storyboard of a chapter
        return storyboard_reply(context)
    if context.get("mode") == "video_director":
        from .video_director import mock_reply as director_reply    # the visual plan of a chapter
        return director_reply(context)
    if context.get("mode") == "video_code":
        from .video_code import mock_reply as code_reply    # the animation code of a chapter (video_code.py)
        salt = seed if seed is not None else time.time_ns()
        return code_reply(context, sloppy, random.Random(f"{salt}-code-{context.get('attempt', 0)}"))
    if context.get("mode") == "diagram":
        from .diagrams import mock_reply   # imported here, as for lesson mode
        return mock_reply(context, knobs, sloppy)
    if context.get("mode") == "lesson":
        from .lesson import mock_patch, mock_plan   # imported here because lesson.py is not needed by the other modes
        salt = seed if seed is not None else time.time_ns()
        rng = random.Random(f"{salt}-lesson-{context.get('repeat', 0)}-{context.get('attempt', 0)}")
        return (mock_patch if context.get("previous") else mock_plan)(context, knobs, sloppy, rng)
    parts = []
    for slide in context.get("slides", []):
        salt = seed if seed is not None else time.time_ns()
        rng = random.Random(f"{salt}-{slide['number']}-{context.get('repeat', 0)}-{context.get('attempt', 0)}")
        lines = _lines(slide, bool(context.get("include_notes")))
        maker = _raw_html if context.get("mode") == "raw_html" else _template
        parts.append(SLIDE_MARKER.replace("{n}", str(slide["number"])) + "\n"
                     + maker(slide, lines, context, rng, sloppy))
    return "\n\n".join(parts)
