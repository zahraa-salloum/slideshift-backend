"""The conversion pipeline: prompt, model call, parse, render, check, repair.

Nothing here knows about HTTP or the UI, so this file (with checks/,
render.py, llm.py and schemas.py) is the part to copy into the main project.
"""
from __future__ import annotations

import dataclasses
import difflib
import json
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import traceback
import uuid
from datetime import datetime
from itertools import combinations
from pathlib import Path

import pymupdf
from pydantic import ValidationError

from . import config, creative, diagrams, errors, figures as figure_tools, knobs as knob_defs, lesson, math_text, prompts, replies
from . import logo as logo_tools, smart, tools as tool_defs, video, video_subject
from . import chapters as chapter_tools
from .checks import LayoutChecker, diagram_trouble, has_overflow, run_checks, visible_text
from .checks.structure import nest_items
from .llm import LLMError, LLMResult, call_llm, call_with_tools
from .render import counted_steps, fit_scales, render_slide
from .schemas import NO_FIGURE_LAYOUTS, Deck, Paragraph, RunRequest, SlideElement, SlideIR, SlideSpec, Theme
from .tools import Toolbox

_MARKER = re.compile(r"^\s*=+\s*SLIDE\s+(\d+)\s*=+\s*$", re.IGNORECASE | re.MULTILINE)
_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n?|\n?\s*```\s*$")
MAX_CONSECUTIVE_ERRORS = 3
TOOL_STEPS = ("render", "browser", "checks")     # the timed steps of our own code, per attempt
SHAPES_FOR_IMAGE = 4      # with "auto" input, a slide with this many drawn shapes is also sent as an image

RUNS: dict[str, dict] = {}
_CANCELLED: set[str] = set()
_LOCK = threading.Lock()
EARLIER_WAIT_SECONDS = 900     # a later part waits at most this long for the review of the parts before it


# ------------------------------------------------------------------ storage
def load_deck(deck_id: str) -> Deck:
    if not config.ID_PATTERN.match(deck_id):
        raise KeyError("Bad deck id")
    path = config.DECKS_DIR / deck_id / "deck.json"
    if not path.exists():
        raise KeyError("Deck not found. Upload it again.")
    return Deck.model_validate_json(path.read_text(encoding="utf-8"))


def _run_dir(run_id: str) -> Path:
    return config.RUNS_DIR / run_id


def _save(run: dict) -> None:
    path = _run_dir(run["id"]) / "run.json"
    with _LOCK:
        text = json.dumps(run, ensure_ascii=False, indent=1)
    path.write_text(text, encoding="utf-8")


def cost_fields(provider: dict, model: str, input_tokens: int, output_tokens: int, passed: int) -> dict:
    """Cost of a run in USD and, for a provider with its own billing unit, in that unit."""
    in_price, out_price = _price(provider, model)
    fields = {"cost": None, "cost_per_pass": None, "usage_units": None, "usage_unit_name": None,
              "usage_free_per_day": None}
    if in_price is None or out_price is None:
        return fields
    cost = (input_tokens * in_price + output_tokens * out_price) / 1_000_000
    fields["cost"] = round(cost, 6)
    fields["cost_per_pass"] = round(cost / passed, 6) if passed else None
    unit = provider.get("usage_unit") or {}
    if unit.get("usd_per_unit"):
        fields.update(usage_units=round(cost / unit["usd_per_unit"], 1), usage_unit_name=unit.get("name", "units"),
                      usage_free_per_day=unit.get("free_per_day"))
    return fields


def _with_cost(run: dict, providers: dict[str, dict] | None = None) -> dict:
    """Fill in the cost of a finished run that was saved before its model had a price."""
    summary = run.get("summary") or {}
    if not summary.get("slides") or summary.get("cost") is not None:
        return run
    try:
        provider = (providers or {}).get(run["provider"]) or config.get_provider(run["provider"])
    except KeyError:
        return run
    summary.update(cost_fields(provider, run["model"], summary.get("input_tokens", 0),
                               summary.get("output_tokens", 0), summary.get("passed", 0)))
    return run


def get_run(run_id: str, providers: dict[str, dict] | None = None) -> dict | None:
    if not config.ID_PATTERN.match(run_id):
        return None
    with _LOCK:
        if run_id in RUNS:
            return _with_cost(json.loads(json.dumps(RUNS[run_id])), providers)
    path = _run_dir(run_id) / "run.json"
    if path.exists():
        run = json.loads(path.read_text(encoding="utf-8"))
        if run.get("status") == "running":      # the server was restarted in the middle of it
            run["status"] = "error"
            run["error"] = "The server stopped before this run finished."
        return _with_cost(run, providers)
    return None


def list_runs() -> list[dict]:
    """Newest first, without the heavy per slide data."""
    rows = []
    if not config.RUNS_DIR.exists():
        return rows
    providers = {provider["id"]: provider for provider in config.load_providers()}
    for folder in config.RUNS_DIR.iterdir():
        run = get_run(folder.name, providers) if folder.is_dir() else None
        if not run:
            continue
        rows.append({key: run.get(key) for key in
                     ("id", "created", "status", "label", "deck_id", "deck_name", "provider", "model",
                      "knobs", "theme", "slides", "summary", "error", "slide_input")})
    rows.sort(key=lambda row: row["created"], reverse=True)
    return rows


def cancel_run(run_id: str) -> None:
    _CANCELLED.add(run_id)


# ------------------------------------------------------------------ prompts
def _element_text(element: SlideElement) -> str:
    """The element as the model sees it: "- " marks a bullet, indentation a sub-bullet."""
    if not element.paragraphs:
        return element.text
    # An item has one "sub" list, so a deeper bullet is shown as a sub-bullet too (slide 70 of ch01).
    return "\n".join("  " * min(paragraph.level, 1) + ("- " if paragraph.bullet else "") + paragraph.text
                     for paragraph in element.paragraphs)


def places_figures(knobs: dict) -> bool:
    """Template and lesson mode place figures by id. In raw HTML mode the model can not embed them."""
    return knobs["output_mode"] != "raw_html"


def _with_legend(slides: list[SlideIR], text: str, figures: bool = False, knobs: dict | None = None) -> str:
    """Put the reading notes the slides need in front of them, so they reach the model even
    when the prompts were edited in the UI."""
    knobs = knobs or {}
    bullets = any(paragraph.bullet for slide in slides for element in slide.elements
                  for paragraph in element.paragraphs)
    notes = ([prompts.pick(knobs, prompts.SOURCE_LEGEND, prompts.SOURCE_LEGEND_POSITIVE)] if bullets else []) + \
            ([prompts.pick(knobs, figure_tools.FIGURES_NOTE, figure_tools.FIGURES_NOTE_POSITIVE)]
             if figures and any(figure_tools.prompt_line(slide) for slide in slides) else [])
    return "\n\n".join(notes + [text])


def format_slide(slide: SlideIR, include_notes: bool, text_visible: bool, image_index: int | None,
                 figures: bool = False) -> str:
    lines = [prompts.SLIDE_MARKER.replace("{n}", str(slide.number))]
    if image_index is not None:
        lines.append(f"(Image {image_index} attached to this message shows this slide.)")
    if figures and (line := figure_tools.prompt_line(slide)):
        lines.append(line)
    if text_visible:
        if not slide.elements:
            lines.append("(No text could be extracted from this slide.)")
        for element in slide.elements:
            # The text of a picture is labelled with it, so the model shows one or the other (ocr.py).
            label = f"text of picture {element.figure}" if element.figure else element.kind
            lines.append(f"[{label}]\n{_element_text(element)}")
        if include_notes and slide.notes:
            lines.append(f"[speaker notes]\n{slide.notes}")
        if slide.pictures and not (figures and slide.figures):
            lines.append(f"(The original slide also contains {slide.pictures} picture(s).)")
    return "\n".join(lines)


def _slide_image(deck: Deck, slide: SlideIR, width: int) -> bytes | None:
    if not slide.image:
        return None
    path = config.DECKS_DIR / deck.id / slide.image
    if not path.exists():
        return None
    pixmap = pymupdf.Pixmap(str(path))
    if pixmap.width > width:
        height = max(1, round(pixmap.height * width / pixmap.width))
        pixmap = pymupdf.Pixmap(pixmap, width, height)
    return pixmap.tobytes("png")


_GARBLED_MATH_FONT = re.compile(
    r"[\uf000-\uf8ff\ufffd]|[𝑃𝑝𝑉𝐼𝐽𝐾𝐶𝐹][_\^]?\{?[!\"#$%&'()*+,./:;<=>?@]{2,}\}?"
)


def slide_input(slide: SlideIR, mode: str) -> str:
    """What the model sees of one slide: "text", "image" or "both".

    With "auto" a generalized multimodal rule decides:
    - A slide with no extracted text (scanned) is sent as "image".
    - A slide with drawn shapes, OCR text from a picture, garbled PDF math-font tokens
      (e.g. PUA/Symbol-font corruption), OR embedded figures paired with sparse text
      (< 120 chars, e.g. title + equation/diagram figure) gets "both" (text + page image)
      so the model never hallucinates equations it could not see.
    """
    if mode != "auto":
        return mode
    if not slide.elements:
        return "image"
    if slide.shapes >= SHAPES_FOR_IMAGE or any(element.from_picture for element in slide.elements):
        return "both"
    body_blob = " ".join(slide.source_texts(False)).strip()
    if slide.figures and len(body_blob) < 120:
        return "both"
    if _GARBLED_MATH_FONT.search(body_blob):
        return "both"
    return "text"


def slides_block(deck: Deck, slides: list[SlideIR], knobs: dict) -> tuple[str, list[bytes]]:
    """The slides as the model sees them: (text for the {slides} placeholder, images)."""
    images: list[bytes] = []
    blocks = []
    text_shown = False
    for slide in slides:
        choice = slide_input(slide, knobs["input_mode"])
        image = _slide_image(deck, slide, knobs["image_width"]) if choice in ("image", "both") else None
        index = None
        if image is not None:
            images.append(image)
            index = len(images)
        # With no image available we always fall back to text, so the model is never sent nothing.
        text_visible = choice in ("text", "both") or image is None
        text_shown = text_shown or text_visible
        blocks.append(format_slide(slide, knobs["include_notes"], text_visible, index, places_figures(knobs)))
    text = "\n\n".join(blocks)
    return (_with_legend(slides, text, places_figures(knobs), knobs) if text_shown else text), images


def neighbours(deck: Deck, slides: list[SlideIR], before: int, after: int) -> list[SlideIR]:
    """The slides around the ones being converted, in deck order, never one that is being converted."""
    numbers = {slide.number for slide in slides}
    positions = [index for index, slide in enumerate(deck.slides) if slide.number in numbers]
    wanted: set[int] = set()
    for position in positions:
        wanted.update(range(max(0, position - before), position))
        wanted.update(range(position + 1, min(len(deck.slides), position + 1 + after)))
    return [deck.slides[index] for index in sorted(wanted) if deck.slides[index].number not in numbers]


def neighbours_block(deck: Deck, slides: list[SlideIR], knobs: dict) -> str:
    """Nearby slides as plain text, for context only. No notes, images or figures, and no slide
    marker, so the model does not mistake them for slides to convert."""
    nearby = neighbours(deck, slides, knobs["context_before"], knobs["context_after"])
    if not nearby:
        return ""
    blocks = []
    for slide in nearby:
        lines = [f"--- nearby slide {slide.number}, context only ---"]
        lines += [_element_text(element) for element in slide.elements if element.kind != "notes"] or ["(no text)"]
        blocks.append("\n".join(lines))
    note = prompts.pick(knobs, prompts.NEIGHBOURS_NOTE, prompts.NEIGHBOURS_NOTE_POSITIVE)
    return (prompts.fill(note, {"marker": prompts.SLIDE_MARKER.replace("{n}", "n")}) + "\n\n"
            + "\n\n".join(blocks) + "\n\n")


# The original and the positive default of each system prompt knob.
SYSTEM_DEFAULTS = {
    "system_template": (prompts.SYSTEM_TEMPLATE, prompts.SYSTEM_TEMPLATE_POSITIVE),
    "system_raw": (prompts.SYSTEM_RAW, prompts.SYSTEM_RAW_POSITIVE),
    "system_lesson": (lesson.SYSTEM_LESSON, lesson.SYSTEM_LESSON_POSITIVE),
}


def system_text(knobs: dict, key: str) -> str:
    """The system prompt of knob `key`. Left at either default it follows the instruction style.
    A prompt edited in the UI is used as written."""
    text = knobs[key]
    original, positive_text = SYSTEM_DEFAULTS[key]
    if text not in (original, positive_text):
        return text
    return positive_text if prompts.positive(knobs) else original


def deck_context(deck: Deck, slides: list[SlideIR], knobs: dict) -> str:
    """The Deck context block for a call about `slides`, or "" when the knob is off."""
    if knobs["deck_context"] == "outline":
        titles = "\n".join(f"{slide.number}. {slide.title or '(no title)'}" for slide in deck.slides)
        return f"{prompts.pick(knobs, prompts.OUTLINE_NOTE, prompts.OUTLINE_NOTE_POSITIVE)}\n{titles}\n\n"
    if knobs["deck_context"] == "neighbours":
        return neighbours_block(deck, slides, knobs)
    if knobs["deck_context"] == "full":
        titles = "\n".join(f"{slide.number}. {slide.title or '(no title)'}" for slide in deck.slides)
        outline = f"{prompts.pick(knobs, prompts.OUTLINE_NOTE, prompts.OUTLINE_NOTE_POSITIVE)}\n{titles}\n\n"
        return outline + neighbours_block(deck, slides, knobs)
    return ""


def build_prompt(deck: Deck, slides: list[SlideIR], theme: Theme, knobs: dict) -> tuple[str, str, list[bytes]]:
    """Return (system prompt, user prompt, images) for one model call."""
    slides_text, images = slides_block(deck, slides, knobs)
    if knobs["output_mode"] == "template" and set(knobs["components"]) & {"cards", *smart.DIAGRAMS}:
        slides_text += smart.icon_block(slides)          # the icons a diagram's points may name (smart.py)
    outline = deck_context(deck, slides, knobs)

    comp_lines = [f"- {prompts.COMPONENT_DOCS[name]}" for name in knobs["components"]] + [prompts.ITEMS_NOTE]
    enh_text = prompts.pick(knobs, prompts.ENHANCEMENT_TEXT[knobs["enhancement"]],
                            prompts.ENHANCEMENT_TEXT_POSITIVE[knobs["enhancement"]])
    if knobs.get("style_guide"):
        enh_text = (
            f"{enh_text}\nLecturer writing & presentation style guide (mirror this wording tone, "
            f"bullet rhythm, and emphasis while keeping every source fact exact): {knobs['style_guide']}"
        )
    if knobs.get("_pedagogical_guidance"):
        enh_text = f"{enh_text}\n\n{knobs['_pedagogical_guidance']}"
    if knobs.get("_teaching_focus"):
        enh_text += ("\nUse the teaching focus to answer the learner question in a short explanation. Explain the "
                     "mechanism or equation in plain terms and tell students what to notice in the figure. Preserve "
                     "the source facts, exact formulas, and conditions. Use the same example and labels as nearby slides. "
                     "State what changes and why before using formal terminology. Give each formula its own line after "
                     "introducing the variables. If there is a diagram, give it a short explanation and reserve the rest "
                     "of the slide for what the student should see in it. Keep dense derivations on their dedicated slides.")
        slides_text += "\n\nTeaching focus for these slides (context only):\n" + knobs["_teaching_focus"]
    if knobs.get("_scientific_audit_notes"):
        enh_text = f"{enh_text}\n\n{knobs['_scientific_audit_notes']}"
    values = {
        "theme": "\n".join(f"--{name}: {value}" for name, value in theme.colors().items()),
        "components": "\n".join(comp_lines),
        "enhancement": enh_text,
        "count": str(len(slides)),
        "outline": outline,
        "slides": slides_text,
    }
    system_key = "system_template" if knobs["output_mode"] == "template" else "system_raw"
    template_sys = system_text(knobs, system_key)
    if (system_key == "system_template" and knobs.get("enhancement") == "pdf_enhance"
            and knobs[system_key] in SYSTEM_DEFAULTS["system_template"]):
        template_sys = prompts.SYSTEM_TEMPLATE_PDF_ENHANCE
    return prompts.fill(template_sys, values), prompts.fill(knobs["user_prompt"], values), images


# ------------------------------------------------------------------ parsing
def split_reply(text: str, numbers: list[int]) -> dict[int, str]:
    """Cut a model reply into one chunk per slide using the === SLIDE n === markers.

    With one slide in the call, a reply with one marker of another number is still that slide's
    reply: the model copied the number of a nearby slide it was shown (see marker_notes).
    """
    matches = list(_MARKER.finditer(text))
    if not matches:
        return {numbers[0]: text} if len(numbers) == 1 else {}
    if len(numbers) == 1 and len(matches) == 1:
        return {numbers[0]: text[matches[0].end():]}
    chunks: dict[int, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        chunks.setdefault(int(match.group(1)), text[match.end():end])
    return chunks


def marker_notes(text: str, number: int, chunks: dict[int, str]) -> list[str]:
    """What to tell about the slide markers of a reply, for slide `number`.

    Run 5e0fc2abf03c, slide 10: the reply had 159 tokens but was reported as empty, because
    its marker named another slide. Now that is said, and the reply is kept to read.
    """
    marked = [int(match.group(1)) for match in _MARKER.finditer(text)]
    if number in chunks:
        if marked and number not in marked:
            return [f"{replies.WRONG_MARKER}: the reply was marked as slide {marked[0]}, not slide {number}. "
                    "It was used for this slide."]
        return []
    if text.strip():
        return [f"{replies.NO_MARKER}: no part of the reply was marked === SLIDE {number} ===. "
                f"The marks found were {marked or 'none'}."]
    return []


def _strip_fences(text: str) -> str:
    text = text.strip()
    previous = None
    while previous != text:
        previous = text
        text = _FENCE.sub("", text).strip()
    return text


def parse_template(chunk: str, allowed: list[str], source_figures: list[str] | None = None) -> tuple[SlideSpec | None, list[str]]:
    """The slide spec in one slide's reply. With a spec, the list holds warnings, without one, the problems."""
    try:
        data, rest = replies.read_object(_strip_fences(chunk))
    except json.JSONDecodeError as error:
        return None, [f"The JSON is not valid: {error.msg} at character {error.pos}."]
    except ValueError:
        return None, ["The reply does not contain a JSON object."]
    try:
        # Equations written as LaTeX become the source's plain notation (row 260).
        spec = SlideSpec.model_validate(math_text.plain_strings(data))
    except ValidationError as error:
        problems = [f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}" for item in error.errors()[:6]]
        return None, ["The JSON does not match the slide schema. " + "; ".join(problems)]
    spec.source_figure_focus = False
    spec.title_art = False
    if source_figures and spec.layout == "figure" and not spec.figures:
        spec.figures = source_figures.copy()
    problems = spec.problems(allowed)
    return (None, problems) if problems else (spec, replies.extra_note(rest))


def parse_raw_html(chunk: str) -> tuple[str | None, list[str]]:
    text = _strip_fences(chunk)
    if not text:
        return None, ["The reply is empty."]
    lower = text.lower()
    start = lower.find("<!doctype")
    if start < 0:
        start = lower.find("<html")
    end = lower.rfind("</html>")
    if start >= 0 and end > start:
        return text[start:end + len("</html>")], []
    if start >= 0:
        return text[start:], ["The HTML document has no closing </html> tag. The reply was probably cut off."]
    if "<" in text and ">" in text:
        return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"></head><body>'
                + text + "</body></html>"), []
    return None, ["The reply does not contain HTML."]


# ------------------------------------------------------------- one attempt
def _tables(slide: SlideIR) -> int:
    return sum(1 for element in slide.elements if element.kind == "table")


def _format_check(problems: list[str], fatal: bool) -> dict:
    return {
        "name": "format", "label": "Valid output",
        "status": "fail" if problems and fatal else ("warn" if problems else "pass"),
        "summary": problems[0] if problems else "The reply could be read",
        "findings": [{"kind": "format", "detail": problem, "error_type": errors.reply_type(problem)}
                     for problem in problems],
    }


def footer_numbers(selected: list[int], deleted: set[int] | None = None,
                   closing: bool = False) -> tuple[dict[int, int], int]:
    """({deck slide number: number in the footer}, total) for the slides of a run. The footer counts
    the slides the lecturer chose, closed up over deleted ones, so 7 slides out of a 70 slide deck
    read "1 / 7" to "7 / 7", not their place in the deck. `closing`: the course's Thank you comes
    after them and counts too, so 156 slides read "1 / 157" up to the Thank you, 157 (row 294)."""
    left = [number for number in sorted(selected) if number not in (deleted or set())]
    return {number: position for position, number in enumerate(left, start=1)}, len(left) + int(closing)


def _pdf_source_figures(slide: SlideIR, assets: dict[str, dict]) -> list[str]:
    """Keep source illustrations even when the model omits their IDs from the slide plan."""
    transcribed = {element.figure for element in slide.elements if element.from_picture}
    transcribed -= figure_tools.only_content(slide)
    return [figure.id for figure in slide.figures
            if not (figure.cover or figure.logo or figure.scan or figure.slot or assets.get(figure.id, {}).get("hidden"))
            and figure.vision_kind not in ("edu_visual", "calculation", "equation", "table")
            and (figure.id not in transcribed or figure.drawn or figure.vision_kind in ("photo", "chart", "circuit", "illustration"))]


def evaluate(chunk: str | None, slide: SlideIR, total: int, theme: Theme, knobs: dict,
             browser: LayoutChecker | None, truncated: bool, figures: dict[str, dict] | None = None,
             notes: list[str] | None = None, shown: int | None = None) -> dict:
    """Parse one slide's chunk, render it if needed and run every check. `figures` are the
    pictures of the slides, from figures.sources(). `notes` are from marker_notes(). `shown` is the
    number in the footer, "shown / total", when it is not the deck number (see footer_numbers())."""
    started = time.perf_counter()
    problems: list[str] = list(notes or [])
    spec = html = None
    suppressed_figs: set[str] = set()
    lock_violations: list[dict] = []
    render_failures: list[dict] = []
    pdf_slides = _academic_pdf_slides(knobs)
    source_figures = _pdf_source_figures(slide, figures or {}) if pdf_slides and "figure" in knobs["components"] else []

    def render_template(spec: SlideSpec, scale: float = 1.0) -> str:
        from . import board_math

        board_math.start_render_log()
        rendered = render_slide(spec, theme, shown or slide.number, total, scale, knobs["min_font_px"], figures,
                                footer=knobs.get("footer_text", ""), template=knobs.get("slide_template", "classic"),
                                template_css=knobs.get("slide_template_css") or None,
                                logo=knobs.get("logo", ""), logo_place=knobs.get("logo_place", "none"),
                                font_name=knobs.get("font", ""), cover_logo=knobs.get("cover_logo", ""),
                                roles=pdf_slides)
        render_failures[:] = [{**item, "slide": slide.number} for item in board_math.pop_render_log()]
        return rendered

    if chunk is None or not chunk.strip():
        problems = problems or ["The model returned nothing for this slide."]
    elif knobs["output_mode"] == "template":
        worked = None
        if slide.worked_stage and knobs.get("enhancement") == "pdf_enhance":
            from .split import worked_spec

            worked = worked_spec(slide, knobs["components"])
        spec, found = (worked, []) if worked is not None else parse_template(chunk, knobs["components"], source_figures)
        if spec is not None and worked is None:
            spec.worked_stage = ""
        problems += found
        if spec and not smart.has_arrow_evidence(spec.layout, slide,
                                                 allow_derivation=(knobs.get("enhancement") == "pdf_enhance")):
            problems.append(f"The source does not establish the order or repetition required by {spec.layout}.")
            spec = smart.without_arrows(spec, slide, knobs["components"])
        if spec:
            spec.figures, dropped = figure_tools.drop_unknown(spec.figures, [slide])
            problems += figure_tools.dropped_note(dropped)
            recovered = [figure.id for figure in slide.figures
                         if figure.vision_kind or figure.id in source_figures]
            if recovered and "figure" in knobs["components"]:
                visual_only = not any(element.kind in ("text", "table") and element.text.strip()
                                      for element in slide.elements)
                if visual_only:
                    spec = SlideSpec(layout="figure", title=slide.title, figures=spec.figures)
                elif spec.layout == "title":
                    spec = spec.model_copy(update={"layout": "figure", "text": spec.subtitle or spec.text, "subtitle": ""})
            if spec.layout not in NO_FIGURE_LAYOUTS:
                spec.figures.extend(figure_id for figure_id in recovered if figure_id not in spec.figures)
            # A title-only or figure-only layout discards spec.items! Never allow them to eat a problem
            # statement or substantive body content (> 2 source lines or >= 25 body words).
            # A presentation's picture slide is kept: its words are in the speaker notes. Turned back into the
            # page's lines as bullets, the threats slide of the defense showed 15 broken bullets beside its picture
            # (run fb4d7f708f86, 3 December 2026).
            # "Keep my content": a picture never stands for the page's text (slide 2 of run 0a89555df3b7 showed
            # only a new picture and lost the problem statement).
            picture_slide = (knobs.get("_presentation") and spec.layout == "figure" and spec.figures
                             and not keep_content(knobs))
            if spec.layout in ("title", "figure") and not picture_slide:
                src_lines = [t for t in slide.source_texts(False) if t.strip() and t.strip().casefold() != (spec.title or "").strip().casefold()]
                src_words = sum(len(re.findall(r"\w+", t)) for t in src_lines)
                text_words = len(re.findall(r"\w+", spec.text or ""))
                if len(spec.items) >= 1 or (spec.layout == "title" and (len(src_lines) >= 3 or src_words >= 25)) or (spec.layout == "figure" and src_words >= 20 and text_words < src_words * 0.5):
                    from .schemas import Item
                    kept_items = list(spec.items) if spec.items else [Item(text=line) for line in src_lines[:10]]
                    spec = spec.model_copy(update={
                        "layout": "bullets",
                        "text": spec.subtitle or spec.text,
                        "subtitle": "",
                        "items": kept_items,
                    })
                    problems.append("Title/figure layout had substantive body content and was upgraded to bullets to preserve source text.")
            # A figure layout with no figure is an empty page under a title: EECE 503P C0 slide 38, one
            # sentence and no picture, became that (run e968b3975bea, row 340). It is a title slide.
            if spec.layout == "figure" and not spec.figures and not any(f.slot for f in slide.figures) \
                    and "title" in knobs["components"]:
                spec = spec.model_copy(update={"layout": "title", "subtitle": spec.subtitle or spec.text, "text": ""})
                problems.append("A figure layout with no figure was shown as a title slide by code.")
            # Points numbered 1, 2, 3 ... are steps: the template's numbered badges, not bullets before
            # typed numbers (run 7403ef9683e2, slides 2 and 8, row 344).
            steps = counted_steps(spec)
            if steps is not None and (spec.layout == "steps" or "steps" in knobs["components"]):
                spec = steps
            # The place for an AI picture on a creative slide is placed by code, never by the model.
            # A cover or a quiz shows no figures, so it gets no picture place either (row 247).
            if spec.layout not in NO_FIGURE_LAYOUTS:
                spec.figures += [figure.id for figure in slide.figures if figure.slot and figure.id not in spec.figures]
            if knobs.get("_equation_registry"):
                from . import equation_registry
                spec, lock_violations = equation_registry.enforce_locked_equations(spec, knobs["_equation_registry"])
            if pdf_slides:
                if spec.layout in smart.DIAGRAMS and len(spec.items) >= 3 and "bullets" in knobs["components"]:
                    names = {" ".join(item.text.casefold().split()) for item in spec.items}
                    if len(names) >= 3 and any(
                        figure.id in spec.figures and figure.drawn and figure.vision_kind != "edu_visual"
                        and names.issubset({" ".join(label.casefold().split()) for label in figure.labels})
                        for figure in slide.figures
                    ):
                        spec.layout = "bullets"
                family = {"timeline": "timeline", "process": "scientific_mechanism"}.get(spec.layout)
                box_like_kinds = {
                    "timeline",
                    "scientific_mechanism",
                    "process_mechanism",
                    "comparison",
                    "state_comparison",
                    "concept_hub",
                    "structure_function",
                    "architecture_flowchart",
                    "matrix_grid",
                }
                derived = knobs.get("_edu_visual_types") or {}
                placed = {figure.id: figure for figure in slide.figures if figure.id in spec.figures}
                supplemental = [figure.id for figure in placed.values() if figure.vision_kind == "edu_visual"]
                if supplemental:
                    original = any(figure.vision_kind != "edu_visual" and not figure.logo and not figure.cover
                                   for figure in placed.values())
                    if original or spec.layout == "table":
                        suppressed_figs.update(supplemental)
                    else:
                        if family:
                            suppressed_figs.update(fid for fid in supplemental if derived.get(fid) == family)
                        if spec.layout in smart.DIAGRAMS:
                            suppressed_figs.update(
                                fid for fid in supplemental if derived.get(fid) in box_like_kinds
                            )
                        remaining = [fid for fid in supplemental if fid not in suppressed_figs]
                        suppressed_figs.update(remaining[1:])
                    spec.figures = [fid for fid in spec.figures if fid not in suppressed_figs]
            suppressed_figs |= _suppress_duplicate_figures(
                spec, slide, preserve_source_drawings=knobs.get("enhancement") == "pdf_enhance",
            )
            if knobs.get("_presentation") and not keep_content(knobs):
                from .visual_progress import picture_only
                spec = picture_only(spec, slide)
            if pdf_slides:
                # A page's "Figure N." caption is not a point, a picture that shows the points carries
                # the slide, and a picture beside text gets the larger side (pdf_layout).
                from . import pdf_layout
                spec = pdf_layout.drop_captions(spec)
                if not keep_content(knobs):
                    spec = pdf_layout.picture_tells(spec, slide)
                if not (keep_content(knobs) and any(visual_progress_ai(f) for f in spec.figures)):
                    spec = pdf_layout.larger_picture(spec, slide)
            html = render_template(spec)
    else:
        html, found = parse_raw_html(chunk)
        problems += found
    if truncated:
        problems.append("The reply hit the max output tokens limit and was cut off.")

    timings = {"render": round(time.perf_counter() - started, 4)}
    outcome = {"html": html, "spec": spec.model_dump() if spec else None, "raw": chunk or "",
               "scale": 1.0, "screenshot": None, "timings": timings,
               "suppressed_figures": sorted(suppressed_figs),
               "render_failures": render_failures,
               "lock_violations": lock_violations}
    if html is None:
        outcome["checks"] = [_format_check(problems, fatal=True)]
        return outcome
    def check_page(page: str) -> tuple[list[dict], bytes | None]:
        return run_checks(page, slide.source_texts(knobs["include_notes"], set(spec.figures) if spec else set()),
                          theme.colors(), knobs, browser, slide.outline(), timings, _tables(slide),
                          allowed_texts=slide.source_texts(knobs["include_notes"]), blank=slide.blank)

    checks, screenshot = check_page(html)
    if spec is not None and pdf_slides:
        generated = {figure.id for figure in slide.figures if figure.vision_kind == "edu_visual"}
        geometry = next((check.get("figure_sizes", []) for check in checks if check["name"] == "layout"), [])
        undersized = {box["id"] for box in geometry if box["id"] in generated
                      and (box["width"] < 340 or box["height"] < 120)}
        if undersized:
            spec.figures = [figure_id for figure_id in spec.figures if figure_id not in undersized]
            suppressed_figs.update(undersized)
            html = render_template(spec)
            checks, screenshot = check_page(html)
            outcome.update(html=html, spec=spec.model_dump(), suppressed_figures=sorted(suppressed_figs),
                           visual_rejections=[{"figure": box["id"], "reason": "too_small", **box}
                                              for box in geometry if box["id"] in undersized])
        if len(spec.figures) == 1 and spec.figures[0] in source_figures:
            figure_id = spec.figures[0]
            asset = (figures or {}).get(figure_id, {})
            before = next((box for box in geometry if box["id"] == figure_id), None)
            if before and not any(asset.get(key) for key in ("place", "size", "diagram")) and spec.layout != "figure":
                wide = asset["width"] >= asset["height"]
                min_width = min(440 if wide else 420, asset["width"] * 0.8)
                needs_room = before["width"] < min_width and (
                    wide or before["height"] < min(200, asset["height"] * 0.8)
                )
            else:
                needs_room = False
            if needs_room:
                spec.source_figure_focus = True
                primary_failures = render_failures.copy()
                scales = fit_scales(knobs["min_font_px"]) if knobs["auto_fit"] else [1.0]
                for scale in scales:
                    if scale < 0.8:
                        break
                    candidate = render_template(spec, scale)
                    candidate_checks, candidate_screenshot = check_page(candidate)
                    candidate_layout = next(check for check in candidate_checks if check["name"] == "layout")
                    after = next((box for box in candidate_layout.get("figure_sizes", []) if box["id"] == figure_id), None)
                    if (after and candidate_layout["status"] == "pass" and not worse(candidate_checks, checks)
                            and after["width"] >= before["width"] * 1.25):
                        html, checks, screenshot = candidate, candidate_checks, candidate_screenshot
                        outcome.update(html=html, spec=spec.model_dump(), scale=scale)
                        break
                    if not has_overflow(candidate_layout):
                        break
                if not outcome["spec"]["source_figure_focus"]:
                    spec.source_figure_focus = False
                    render_failures[:] = primary_failures
    outcome["checks"] = [_format_check(problems, fatal=False)] + checks + _figure_checks(spec, slide, html, figures, suppressed_figs)
    outcome["screenshot"] = screenshot
    return outcome


MIN_CROP_WORDS = 6      # a crop with fewer words is a label or a logo, not the slide said twice (row 480)


def _suppress_duplicate_figures(spec: SlideSpec, slide: SlideIR, *,
                                preserve_source_drawings: bool = False) -> set[str]:
    """Remove cropped PDF equation/table screenshots from spec.figures when the slide already renders
    the equivalent native table or clean MathML equations. Keeps genuine diagrams, circuits, photos,
    and true plots intact. Returns the set of suppressed figure IDs so _figure_checks allows omitting them."""
    if not spec.figures or not slide.figures:
        return set()
    by_id = {f.id: f for f in slide.figures}
    has_native_table = spec.layout == "table" and bool(spec.rows)
    spec_blob = " ".join([
        spec.title,
        spec.text,
        *(it if isinstance(it, str) else f"{it.text} {' '.join(it.sub)}" for it in spec.items),
        *(c for row in spec.rows for c in row),
        # The two columns too: the cost table sat under the same costs in two columns (row 480).
        *(part for column in (spec.left, spec.right) if column
          for part in (column.heading, *(f"{it.text} {' '.join(it.sub)}" for it in column.items))),
    ]).casefold()
    spec_tokens = set(re.findall(r"[a-z0-9.]+", spec_blob))
    has_math_items = bool(re.search(r"[=∫∑≤≥≠]|/[0-9a-z(]", spec_blob))
    suppressed: set[str] = set()
    for fid in list(spec.figures):
        fig = by_id.get(fid)
        if fig is None or fig.slot or not fig.drawn:
            continue
        # Never suppress real recovered circuits, photos, or illustrations.
        if fig.vision_kind in ("circuit", "photo", "illustration"):
            continue
        name_low = (fig.vision_name or "").casefold()
        label_tokens = set(re.findall(r"[a-z0-9.]+", " ".join(fig.labels).casefold()))
        # Case 0: Degenerate decorative divider/rule strips (e.g. horizontal blue lines extracted by PyMuPDF).
        if not fig.vision_kind and fig.width and fig.height:
            short_side = min(fig.width, fig.height)
            long_side = max(fig.width, fig.height)
            if short_side <= 22 or (long_side / max(short_side, 1) >= 10.0 and not label_tokens):
                suppressed.add(fid)
                continue
        # Case 1: Native table already rendered and figure is a plain-table crop or mislabeled table chart.
        # A crop whose words are the table's own cells is that table, whatever kept the source drawings:
        # Razan's document showed its review table twice, the page's crop under the rebuilt table
        # (run ff28de1a4a70, slides 6 and 13).
        if has_native_table and label_tokens and len(label_tokens & spec_tokens) / len(label_tokens) >= 0.8:
            suppressed.add(fid)
            continue
        # The same for any slide of PDF to Slides: a crop of at least six words whose words are all on the
        # slide already is the slide said twice (the cost table under the same costs as points, run
        # f3cf561fe836 slide 14, row 477).
        if (preserve_source_drawings and not fig.vision_kind and len(label_tokens) >= MIN_CROP_WORDS
                and len(label_tokens & spec_tokens) / len(label_tokens) >= 0.8):
            suppressed.add(fid)
            continue
        if has_native_table and (
            (not preserve_source_drawings and not fig.vision_kind)
            or fig.vision_kind == "calculation"
            or "table" in name_low
            or (fig.vision_kind == "chart" and label_tokens and len(label_tokens & spec_tokens) / max(len(label_tokens), 1) >= 0.6)
            or (fig.vision_kind == "chart" and fig.width > fig.height * 2.3 and "distribution" in name_low)
        ):
            suppressed.add(fid)
            continue
        # Case 2: Unclassified PyMuPDF equation crop (drawn=True, no vision_kind) whose math is already on the slide.
        # In PDF enhancement, matching a plot's data labels proves its values were reused,
        # not that its axes, trend, or geometry were reproduced.
        if not preserve_source_drawings and not fig.vision_kind and has_math_items:
            if (label_tokens and len(label_tokens & spec_tokens) / max(len(label_tokens), 1) >= 0.5) or fig.width > fig.height * 2.2:
                suppressed.add(fid)
                continue
        # Case 3: Image-only calculation crop duplicated alongside transcribed math steps.
        if fig.vision_kind == "calculation" and has_math_items:
            suppressed.add(fid)
    if suppressed:
        spec.figures = [fid for fid in spec.figures if fid not in suppressed]
    return suppressed


def _figure_checks(spec: SlideSpec | None, slide: SlideIR, html: str,
                   figures: dict[str, dict] | None = None,
                   suppressed: set[str] | None = None) -> list[dict]:
    """The figures check of one slide, and the diagrams check when figures were rebuilt,
    or nothing when the slide has no figures to check."""
    if spec is None:
        return [figure_tools.skipped("Raw HTML mode can not place figures")] if slide.figures else []
    removed = {figure_id for figure_id, figure in (figures or {}).items() if figure.get("hidden")}
    if suppressed:
        removed |= suppressed
    check = figure_tools.check_figures([(figure_id, [slide.number]) for figure_id in spec.figures], [slide],
                                       html=html, removed=removed)
    rebuilt = diagrams.page_check(html, figures)
    return [found for found in (check, rebuilt) if found]


def auto_nest(outcome: dict, slide: SlideIR, total: int, theme: Theme, knobs: dict,
              browser: LayoutChecker | None, figures: dict[str, dict] | None = None,
              shown: int | None = None) -> dict | None:
    """Template mode only: give the items the bullet structure of the source slide. No model call.

    Moves flattened sub-bullets back under their bullet, takes the bullet off plain lines and puts
    it back on bullets written as plain lines.
    """
    outline = slide.outline()
    if not (knobs["auto_nest"] and outcome.get("spec") and outline):
        return None
    structure = next((check for check in outcome["checks"] if check["name"] == "structure"), None)
    if not structure or not any(finding["kind"] in ("flattened", "extra_bullet", "missing_bullet")
                                for finding in structure["findings"]):
        return None
    spec = SlideSpec.model_validate(outcome["spec"])
    counts = [nest_items(column.items, outline) for column in (spec, spec.left, spec.right) if column is not None]
    moved, unbulleted, bulleted = (sum(count[i] for count in counts) for i in range(3))
    use_callout = spec.layout == "key_point" and "callout" in knobs["components"] and (
        moved or any(finding["kind"] == "extra_bullet" for finding in structure["findings"]))
    if use_callout:
        spec.layout = "callout"
    if not (use_callout or moved or unbulleted or bulleted) or spec.problems(knobs["components"]):
        return None
    note = "; ".join(part for part in (
        "shown as a callout to keep the paragraph and bullet levels" if use_callout else "",
        f"{moved} sub-bullet(s) moved under their bullet" if moved else "",
        f"bullet removed from {unbulleted} plain line(s)" if unbulleted else "",
        f"bullet put back on {bulleted} line(s)" if bulleted else "") if part)
    started = time.perf_counter()
    html = render_slide(spec, theme, shown or slide.number, total, 1.0, knobs["min_font_px"], figures,
                           footer=knobs.get("footer_text", ""), template=knobs.get("slide_template", "classic"),
                           template_css=knobs.get("slide_template_css") or None,
                           logo=knobs.get("logo", ""), logo_place=knobs.get("logo_place", "none"),
                           font_name=knobs.get("font", ""), cover_logo=knobs.get("cover_logo", ""), roles=_academic_pdf_slides(knobs))
    timings = {"render": round(time.perf_counter() - started, 4)}
    checks, screenshot = run_checks(html, slide.source_texts(knobs["include_notes"], set(spec.figures)),
                                    theme.colors(), knobs, browser, outline, timings, _tables(slide),
                                    allowed_texts=slide.source_texts(knobs["include_notes"]), blank=slide.blank)
    suppressed = set(outcome.get("suppressed_figures") or ())
    return {**outcome, "html": html, "spec": spec.model_dump(), "screenshot": screenshot,
            "checks": [outcome["checks"][0]] + checks + _figure_checks(spec, slide, html, figures, suppressed), "note": note,
            "timings": timings}


def auto_fit(outcome: dict, slide: SlideIR, total: int, theme: Theme, knobs: dict,
             browser: LayoutChecker | None, figures: dict[str, dict] | None = None,
             shown: int | None = None) -> dict | None:
    """Template mode only: shrink text step by step until the slide fits. No model call."""
    if not (knobs["auto_fit"] and outcome.get("spec") and browser and browser.available):
        return None
    layout = next((check for check in outcome["checks"] if check["name"] == "layout"), None)
    if not layout or not has_overflow(layout):
        return None
    spec = SlideSpec.model_validate(outcome["spec"])
    best = None
    timings: dict[str, float] = {}
    for scale in fit_scales(knobs["min_font_px"])[1:]:
        started = time.perf_counter()
        html = render_slide(spec, theme, shown or slide.number, total, scale, knobs["min_font_px"], figures,
                           footer=knobs.get("footer_text", ""), template=knobs.get("slide_template", "classic"),
                           template_css=knobs.get("slide_template_css") or None,
                           logo=knobs.get("logo", ""), logo_place=knobs.get("logo_place", "none"),
                           font_name=knobs.get("font", ""), cover_logo=knobs.get("cover_logo", ""), roles=_academic_pdf_slides(knobs))
        timings["render"] = round(timings.get("render", 0) + time.perf_counter() - started, 4)
        checks, screenshot = run_checks(html, slide.source_texts(knobs["include_notes"], set(spec.figures)),
                                        theme.colors(), knobs, browser, slide.outline(), timings,
                                        _tables(slide), allowed_texts=slide.source_texts(knobs["include_notes"]), blank=slide.blank)
        suppressed = set(outcome.get("suppressed_figures") or ())
        best = {**outcome, "html": html, "scale": scale, "screenshot": screenshot,
                "checks": [outcome["checks"][0]] + checks + _figure_checks(spec, slide, html, figures, suppressed), "timings": timings}
        layout = next(check for check in checks if check["name"] == "layout")
        if not has_overflow(layout):
            break
    return best


def diagram_fallback(outcome: dict, slide: SlideIR, total: int, theme: Theme, knobs: dict,
                     browser: LayoutChecker | None, figures: dict[str, dict] | None,
                     shown: int | None = None) -> dict | None:
    """A diagram slide (smart.py) that still runs off or is cut after automatic fit, drawn again by code as
    steps or bullets with every word kept (no model call). None when it fits or is not a diagram."""
    spec = outcome.get("spec") or {}
    if spec.get("layout") not in smart.DIAGRAMS or not (browser and browser.available):
        return None
    layout = next((check for check in outcome["checks"] if check["name"] == "layout"), None)
    if not layout or not (has_overflow(layout) or any(
            finding["kind"] in ("overlap", "small_text") for finding in layout["findings"])):
        return None
    candidate = evaluate(json.dumps(smart.plain(spec, knobs["components"]), ensure_ascii=False), slide, total, theme,
                         knobs, browser, False, figures, shown=shown)
    candidate = auto_fit(candidate, slide, total, theme, knobs, browser, figures, shown) or candidate
    if not candidate.get("html") or worse(candidate["checks"], outcome["checks"]):
        return None
    return {**candidate, "raw": outcome.get("raw", candidate.get("raw"))}


def picture_fallback(outcome: dict, slide: SlideIR, total: int, theme: Theme, knobs: dict,
                     browser: LayoutChecker | None, figures: dict[str, dict] | None,
                     shown: int | None = None) -> tuple[dict, list[str]] | None:
    """(the slide with its rebuilt figures shown as their pictures, their ids), when it still runs off
    after automatic fit and the pictures make it fit. A picture shrinks to fit, while a code panel or a
    flow keeps its text readable: EECE 490 C3 slide 92, three code panels and a table, ran off the
    slide in every run (run 89241de7de7a, row 306). None when nothing is rebuilt or it still runs off."""
    if not (outcome.get("spec") and figures and browser and browser.available):
        return None
    layout = next((check for check in outcome["checks"] if check["name"] == "layout"), None)
    if not layout or not (has_overflow(layout) or diagram_trouble(layout)):
        return None
    spec = SlideSpec.model_validate(outcome["spec"])
    rebuilt = [figure_id for figure_id in dict.fromkeys(spec.figures)
               if (figures.get(figure_id) or {}).get("diagram") and figures[figure_id].get("fits_slide") is not False]
    if not rebuilt:
        return None
    pictures = {**figures, **{figure_id: {**figures[figure_id], "fits_slide": False} for figure_id in rebuilt}}
    candidate = evaluate(json.dumps(outcome["spec"], ensure_ascii=False), slide, total, theme, knobs, browser,
                         False, pictures, shown=shown)
    candidate = auto_fit(candidate, slide, total, theme, knobs, browser, pictures, shown) or candidate
    fixed = next((check for check in candidate["checks"] if check["name"] == "layout"), None)
    if not fixed or has_overflow(fixed) or (fixed["status"] == "fail" and layout["status"] != "fail"):
        return None
    candidate = {**candidate, "raw": outcome.get("raw", candidate.get("raw")),
                 "checks": [outcome["checks"][0]] + candidate["checks"][1:]}
    return candidate, rebuilt


# The checks that say whether the slide's content is all there and nothing else: its words and its
# figures. worse() ranks them before layout and bullets.
CONTENT_CHECKS = ("lost_text", "added_text", "figures")


def fail_count(checks: list[dict]) -> int:
    return sum(1 for check in checks if check["status"] == "fail")


def worse(candidate: list[dict], best: list[dict]) -> bool:
    """Whether a repair's checks are worse than the version kept so far. A reply that can not be
    read runs only the format check, so it shows one failure. Counted alone it beat a plan with
    three, and a whole lesson part was dropped (row 98). So a readable reply always comes first.
    Next come the content checks: a version that lost the slide's words or figures, or added words
    that are not on it, is worse than one whose only problem is layout or bullets. Counted equally, a repair that
    brought back every word but ran over the footer lost to a first reply that kept 24% of the
    words, and that reply was shown (row 165, CENG415 ch1 slides 10, 34, 42, 46).
    With as many failures as before, a repair that breaks a check which passed (it fixed lost text
    but dropped a figure) is worse too, so the earlier version is kept."""
    def rank(checks: list[dict]) -> tuple[bool, int, int]:
        unreadable = any(check["name"] == "format" and check["status"] == "fail" for check in checks)
        content = sum(1 for check in checks if check["name"] in CONTENT_CHECKS and check["status"] == "fail")
        return unreadable, content, fail_count(checks)
    if rank(candidate) != rank(best):
        return rank(candidate) > rank(best)
    passed = {check["name"] for check in best if check["status"] != "fail"}
    return any(check["status"] == "fail" and check["name"] in passed for check in candidate)


def _attempt_record(kind: str, outcome: dict, result: LLMResult | None, share: float = 1.0, note: str = "") -> dict:
    return {
        "kind": kind, "note": note,
        # What the model wrote in this attempt, kept so a failed first attempt can be read later.
        "raw": outcome.get("raw", "")[:20000] if result else "",
        "checks": {check["name"]: check["status"] for check in outcome["checks"]},
        "scale": outcome.get("scale", 1.0),
        "input_tokens": round(result.input_tokens * share) if result else 0,
        "output_tokens": round(result.output_tokens * share) if result else 0,
        "latency": round(result.latency * share, 3) if result else 0.0,
        # Model time split in two: waiting for the first piece of text, then generating the rest.
        "first_token": result.first_token if result else None,
        "generation": round(result.generation * share, 3) if result and result.generation is not None else None,
        "usage_estimated": bool(result and result.usage_estimated),
        "truncated": bool(result and result.truncated),
        "retries": result.retries if result else 0,
        # What went wrong in this model call, counted by summarise(). Steps without a call add nothing.
        "errors": errors.from_checks(outcome["checks"]) if result else [],
        "sent": result.sent if result else {},
        # With Use tools: every tool call of this attempt (tools.Toolbox.run) and the model requests it took.
        "tool_calls": list(result.tool_log) if result else [],
        "rounds": result.rounds if result else 0,
        # Seconds our own code spent on this attempt: building the HTML, the browser, the other checks.
        "timings": dict(outcome.get("timings") or {}),
    }


def _findings_text(checks: list[dict]) -> str:
    lines = []
    for check in checks:
        if check["status"] != "fail":
            continue
        for finding in check["findings"][:6]:
            lines.append(f"- [{check['label']}] {finding['detail']}")
    return "\n".join(lines[:14])


# ----------------------------------------------------------------- the run
def _price(provider: dict, model: str) -> tuple[float | None, float | None]:
    for entry in provider.get("models", []):
        if entry.get("id") == model:
            return entry.get("input_price"), entry.get("output_price")
    return None, None


CLOSING_WORDS = {"thank", "thanks", "you", "for", "your", "attention", "listening", "any", "questions",
                 "question", "q", "a", "and", "the", "end", "merci"}


def without_closing(slides: list[SlideIR], numbers: list[int]) -> list[int]:
    """`numbers` without the deck's own closing slide ("Thank you", "Thank you! Questions?") at its end, when the
    course adds its Thank you: EECE 490 C3 ended with both (run af7f3bfb0b28, row 292). A slide with a
    figure or other words stays, and one slide always stays."""
    by_number = {slide.number: slide for slide in slides}
    kept = list(numbers)
    while len(kept) > 1:
        slide = by_number[kept[-1]]
        text = " ".join([slide.title] + [element.text for element in slide.elements])
        words = re.findall(r"[a-z]+", text.lower())
        if not words or slide.figures or not set(words) <= CLOSING_WORDS or not {"thank", "thanks"} & set(words):
            break
        kept.pop()
    return kept


def start_run(request: RunRequest) -> dict:
    """Validate the request, register the run and start it in a background thread."""
    deck = load_deck(request.deck_id)
    knobs = knob_defs.validate(request.knobs)
    provider = config.get_provider(request.provider)
    if not request.model.strip():
        raise ValueError("Choose a model first.")
    if provider["type"] == "openai" and provider["missing"]:
        raise ValueError(f"Provider '{provider['id']}' is not set up. Add {', '.join(provider['missing'])} "
                         "to the .env file, then press Reload providers.")
    if tools_on(knobs) and provider["type"] not in ("openai", "mock"):
        raise ValueError("Tools work with OpenAI compatible providers (Gemini among them) and the mock model. "
                         "Switch Use tools off for this provider.")
    known = {slide.number for slide in deck.slides}
    numbers = sorted(set(request.slides) & known) or sorted(known)
    if knobs.get("thank_you"):
        numbers = without_closing(deck.slides, numbers)

    run_id = uuid.uuid4().hex[:12]
    # Pictures that show the course logo: the template draws the logo itself (logo.py).
    logo_figures = logo_tools.find(deck, numbers, knobs.get("logo", ""))
    logo_tools.mark(deck, logo_figures)
    run = {
        "id": run_id, "created": datetime.now().isoformat(timespec="seconds"), "status": "running",
        "label": request.label.strip()[:80], "deck_id": deck.id, "deck_name": deck.name,
        "provider": provider["id"], "model": request.model.strip(), "theme": request.theme.colors(),
        "knobs": knobs, "slides": numbers,
        "progress": {"done": 0, "message": "Starting",
                     "total": knobs["repeats"] * (1 if knobs["output_mode"] == "lesson" else len(numbers))},
        "results": [], "summary": {}, "error": "", "browser": "", "logo_figures": logo_figures,
        "browser_start_seconds": 0.0, "deck_read_seconds": round(sum(deck.timings.values()), 3),
        # What the model sees of each slide ("text", "image" or "both"), decided by slide_input().
        "slide_input": {str(slide.number): slide_input(slide, knobs["input_mode"])
                        for slide in deck.slides if slide.number in numbers},
    }
    _run_dir(run_id).mkdir(parents=True, exist_ok=True)
    with _LOCK:
        RUNS[run_id] = run
    _save(run)
    threading.Thread(target=_execute, args=(run, deck, provider, request.theme), daemon=True).start()
    return get_run(run_id)


def _failed_call(error: LLMError) -> dict:
    """The attempt record of a repair call that got no reply."""
    return {"kind": "repair", "note": f"Repair call failed: {error}", "raw": "", "checks": {}, "scale": 1.0,
            "input_tokens": 0, "output_tokens": 0, "latency": 0.0, "retries": 0, "sent": {},
            "errors": [error.error_type]}


def _store_result(run: dict, slide: SlideIR, repeat: int, outcome: dict | None, attempts: list[dict],
                  error: LLMError | None = None, parts: list[dict] | None = None) -> None:
    name = f"s{slide.number}_r{repeat}"
    folder = _run_dir(run["id"])
    has_html = bool(outcome and outcome.get("html"))
    if has_html:
        (folder / f"{name}.html").write_text(outcome["html"], encoding="utf-8")
    if outcome and outcome.get("screenshot"):
        (folder / f"{name}.png").write_bytes(outcome["screenshot"])
    replace_at = next((index for index, entry in enumerate(run["results"])
                       if entry["slide"] == slide.number and entry["repeat"] == repeat), None) if _academic_pdf_slides(run.get("knobs", {})) else None
    if replace_at is not None:
        attempts = run["results"][replace_at].get("attempts", []) + attempts
    checks = outcome["checks"] if outcome else []
    status = "error" if error else ("fail" if fail_count(checks) else "pass")
    entry = {
        "slide": slide.number, "repeat": repeat, "status": status, "error": str(error) if error else "",
        "error_type": error.error_type if error else "",
        "has_html": has_html, "has_screenshot": bool(outcome and outcome.get("screenshot")),
        "spec": outcome.get("spec") if outcome else None,
        "raw": ((outcome.get("raw") if outcome else "") or "")[:20000],
        "scale": outcome.get("scale", 1.0) if outcome else 1.0,
        "checks": checks, "attempts": attempts,
        "input_tokens": sum(a["input_tokens"] for a in attempts),
        "output_tokens": sum(a["output_tokens"] for a in attempts),
        "latency": round(sum(a["latency"] for a in attempts), 3),
        "calls": sum(1 for a in attempts if a["kind"] in ("generate", "repair")),
        "timings": {key: round(sum((a.get("timings") or {}).get(key, 0) for a in attempts), 3)
                    for key in TOOL_STEPS},
        "text": visible_text(outcome["html"]) if has_html else "",
        "render_failures": list(outcome.get("render_failures") or []) if outcome else [],
        "lock_violations": list(outcome.get("lock_violations") or []) if outcome else [],
        "visual_rejections": list(outcome.get("visual_rejections") or []) if outcome else [],
        # A lesson split into parts (lesson_part_size): one record per part, see _part_record().
        "parts": parts or [],
    }
    with _LOCK:
        if replace_at is not None:
            prior = run["results"][replace_at]
            if not has_html and prior.get("has_html"):
                retained = ("status", "error", "error_type", "has_html", "has_screenshot", "spec", "raw",
                            "scale", "checks", "text", "render_failures", "lock_violations", "visual_rejections", "parts")
                entry.update({field: prior[field] for field in retained if field in prior})
            run["results"][replace_at] = entry
        else:
            run["results"].append(entry)
            run["progress"]["done"] += 1


def _process_slide(run: dict, deck: Deck, provider: dict, theme: Theme, slide: SlideIR, repeat: int,
                   chunk: str | None, result: LLMResult, share: float, browser: LayoutChecker,
                   figures: dict[str, dict], notes: list[str] | None = None) -> None:
    knobs = run["knobs"]
    numbers, total = footer_numbers(run.get("slides") or [item.number for item in deck.slides],
                                   closing=bool(run["knobs"].get("thank_you")))
    shown = numbers.get(slide.number)
    attempts: list[dict] = []

    def consider(outcome: dict, kind: str, llm_result: LLMResult | None, part: float = 1.0) -> dict:
        attempts.append(_attempt_record(kind, outcome, llm_result, part))
        nested = auto_nest(outcome, slide, total, theme, knobs, browser, figures, shown)
        if nested is not None and not worse(nested["checks"], outcome["checks"]):
            attempts.append(_attempt_record("auto_nest", nested, None, note=nested["note"]))
            outcome = nested
        fitted = auto_fit(outcome, slide, total, theme, knobs, browser, figures, shown)
        if fitted is not None:
            attempts.append(_attempt_record("auto_fit", fitted, None,
                                            note=f"text scaled to {fitted['scale']:.0%}"))
            outcome = fitted
        fallback = picture_fallback(outcome, slide, total, theme, knobs, browser, figures, shown)
        if fallback is not None:
            outcome, figure_ids = fallback
            figure_tools.no_room(figures, figure_ids)
            attempts.append(_attempt_record("picture_fallback", outcome, None,
                                            note=f"{', '.join(figure_ids)} shown as the original picture, "
                                                 "since the slide did not fit with the rebuilt version"))
        flat = diagram_fallback(outcome, slide, total, theme, knobs, browser, figures, shown)
        if flat is not None:
            attempts.append(_attempt_record("diagram_fallback", flat, None,
                                            note=f"the {outcome['spec']['layout']} diagram did not fit: "
                                                 f"shown as {flat['spec']['layout']}"))
            outcome = flat
        return outcome

    first = evaluate(chunk, slide, total, theme, knobs, browser, result.truncated, figures, notes, shown)
    if chunk is None:
        first["raw"] = result.text          # nothing in it was marked for this slide, but it can be read
    best = consider(first, "generate", result, share)
    loops = knobs["repair_loops"]
    while fail_count(best["checks"]) and loops > 0 and run["id"] not in _CANCELLED:
        loops -= 1
        attempt_number = knobs["repair_loops"] - loops
        with _LOCK:
            run["progress"]["message"] = f"Repairing slide {slide.number} (attempt {attempt_number})"
        values = {
            "number": str(slide.number),
            "findings": _findings_text(best["checks"]),
            "slides": _with_legend([slide], format_slide(slide, knobs["include_notes"], True, None,
                                                         places_figures(knobs)), places_figures(knobs), knobs),
            "previous": best["raw"][:12000],
        }
        if any(
            finding.get("kind") == "copied_teaching_prose"
            for check in best["checks"] if check["status"] == "fail"
            for finding in check.get("findings", [])
        ):
            values["previous"] = "(The previous draft repeated source passages. Write a fresh teaching version.)"
            values["findings"] += (
                "\n- Rebuild the explanation directly from the source. Start with its causal question or takeaway, "
                "then explain each distinct fact in short, connected steps. Keep every measurement, condition, "
                "equation, table entry, and relevant figure. Use two columns for a contrast, cards for independent "
                "concepts, or a process layout only when the source establishes a sequence."
            )
        system, _, images = build_prompt(deck, [slide], theme, knobs)
        context = {"slides": [slide.model_dump()], "theme": theme.colors(), "mode": knobs["output_mode"],
                   "enhancement": knobs["enhancement"], "components": knobs["components"],
                   "include_notes": knobs["include_notes"], "repeat": repeat, "repair": True,
                   "attempt": attempt_number}
        try:
            repaired = _ask(run, provider, run["model"], system, prompts.fill(knobs["repair_prompt"], values), images,
                            knobs, context, _toolbox(run, deck, provider, theme, [slide], browser, figures))
        except LLMError as error:
            attempts.append(_failed_call(error))
            break
        new_chunk = split_reply(repaired.text, [slide.number]).get(slide.number, repaired.text)
        candidate = consider(evaluate(new_chunk, slide, total, theme, knobs, browser, repaired.truncated,
                                      figures, shown=shown), "repair", repaired)
        if not worse(candidate["checks"], best["checks"]):
            best = candidate
        else:
            attempts[-1]["note"] = (attempts[-1]["note"] + " " if attempts[-1]["note"] else "") + \
                "Worse than the earlier version, so the earlier one was kept."
    # No reply could be used: the slide still gets a page, built by code from its own text (row 336).
    if not best.get("html") and knobs["output_mode"] == "template":
        from . import fallback
        spec = fallback.source_spec(slide, knobs["components"])
        built = evaluate(spec.model_dump_json(), slide, total, theme, knobs, browser, False, figures,
                         [fallback.NOTE], shown) if spec else {}
        if built.get("html"):
            best = consider(built, "source_fallback", None)
            attempts[-1]["note"] = fallback.NOTE
    _store_result(run, slide, repeat, best, attempts)


LESSON_SLIDE = SlideIR(number=0)     # a lesson is stored as "slide 0" so results keep one shape


def _lesson_rules(deck: Deck, slides: list[SlideIR], knobs: dict, part: tuple[int, int] | None,
                  with_context: bool) -> str:
    """The lines added to a lesson call: the structure settings and, for one part of a split lesson,
    which part it is and the Deck context. A repair leaves the context out, it only fixes findings."""
    rules = lesson.structure_rules(knobs)
    if part is None:
        return rules
    rules = (rules or "\n") + prompts.fill(lesson.PART_RULE, {"part": str(part[0]), "parts": str(part[1])}) + "\n"
    return rules + ("\n" + deck_context(deck, slides, knobs) if with_context else "")


def _repair_input(deck: Deck, slides: list[SlideIR], knobs: dict, best: dict, slides_text: str,
                  images: list[bytes]) -> tuple[str, str, list[bytes], dict]:
    """What a lesson repair is sent: (slides text, previous plan, images, record for the attempt).

    Lesson repair input "full" sends every slide and the plan up to the MAX_PREVIOUS_CHARS cut, and
    records the failing sections that fell past the cut. "focused" sends the failing sections in
    full, the rest as one line each, and only the slides the findings are about."""
    previous = best["spec"]
    if not previous:
        return slides_text, best["raw"][:20000], images, {"repair_input": "full", "hidden_sections": []}
    failing, named = lesson.focus(previous, best["checks"], [slide.number for slide in slides])
    if knobs["lesson_repair_input"] != "focused":
        shown = lesson.shown_sections(previous)
        return slides_text, lesson.numbered_plan(previous), images, {
            "repair_input": "full", "hidden_sections": [number for number in failing if number > shown]}
    if not (failing or named):
        return slides_text, lesson.numbered_plan(previous), images, {
            "repair_input": "full, the findings name no section or slide", "hidden_sections": []}
    chosen = [slide for slide in slides if slide.number in named]
    if chosen:
        slides_text, images = slides_block(deck, chosen, knobs)
        slides_text = f"{lesson.FOCUSED_SLIDES_NOTE}\n{slides_text}"
    return slides_text, lesson.focused_plan(previous, failing), images, {
        "repair_input": "focused", "hidden_sections": [], "focused_sections": failing,
        "focused_slides": [slide.number for slide in chosen]}


def _plan_lesson(run: dict, deck: Deck, provider: dict, theme: Theme, slides: list[SlideIR], repeat: int,
                 browser: LayoutChecker, figures: dict[str, dict],
                 part: tuple[int, int] | None = None) -> tuple[dict | None, list[dict], LLMError | None]:
    """One planning call for `slides`, then render, check and repair. `part` is (part, parts) when
    the lesson is split. Returns (best outcome, attempts, the error of the planning call)."""
    knobs = run["knobs"]
    where = f" (part {part[0]} of {part[1]})" if part else ""
    with _LOCK:
        run["progress"]["message"] = ("Planning the lesson" + where
                                      + (f", repeat {repeat}" if knobs["repeats"] > 1 else ""))
        _lesson_progress(run, stage="plan")
    slides_text, images = slides_block(deck, slides, knobs)
    system = prompts.fill(system_text(knobs, "system_lesson"), lesson.prompt_values(knobs))
    context = {"slides": [slide.model_dump() for slide in slides], "theme": theme.colors(), "mode": "lesson",
               "include_notes": knobs["include_notes"], "repeat": repeat, "repair": False, "attempt": 0}
    try:
        result = _ask(run, provider, run["model"], system,
                      prompts.fill(lesson.USER_LESSON, {"count": str(len(slides)), "slides": slides_text,
                                                        "rules": _lesson_rules(deck, slides, knobs, part, True)}),
                      images, knobs, context, _toolbox(run, deck, provider, theme, slides, browser, figures))
    except LLMError as error:
        return None, [], error
    best = lesson.evaluate(result.text, slides, theme, knobs, browser, result.truncated, figures)
    attempts = [_attempt_record("generate", best, result)]
    loops = knobs["repair_loops"]
    while fail_count(best["checks"]) and loops > 0 and run["id"] not in _CANCELLED:
        loops -= 1
        attempt_number = knobs["repair_loops"] - loops
        with _LOCK:
            run["progress"]["message"] = f"Repairing the lesson{where} (attempt {attempt_number})"
            _lesson_progress(run, stage="repair")
        # With a usable plan the model returns only its changes. Without one there is nothing to patch.
        previous = best["spec"]
        repair_text, shown, repair_images, record = _repair_input(deck, slides, knobs, best, slides_text, images)
        # Only the failed sections may change: the others passed and stay as they are (row 210).
        allowed = lesson.repair_scope(previous, best["checks"], [s.number for s in slides]) if previous else None
        findings = _findings_text(best["checks"])
        if allowed:
            findings += "\n\n" + lesson.ONLY_FAILED.format(sections=", ".join(map(str, allowed)))
            record["repair_sections"] = allowed
        values = {"findings": findings, "slides": repair_text, "previous": shown,
                  "rules": _lesson_rules(deck, slides, knobs, part, False)}
        try:
            repaired = _ask(run, provider, run["model"], system,
                            prompts.fill(lesson.REPAIR_PATCH if previous else lesson.REPAIR_LESSON, values),
                            repair_images, knobs, {**context, "repair": True, "attempt": attempt_number,
                                                   "previous": previous},
                            _toolbox(run, deck, provider, theme, slides, browser, figures, previous))
        except LLMError as error:
            attempts.append(_failed_call(error))
            break
        candidate = (lesson.evaluate_patch(previous, repaired.text, slides, theme, knobs, browser,
                                           repaired.truncated, figures, allowed) if previous else
                     lesson.evaluate(repaired.text, slides, theme, knobs, browser, repaired.truncated, figures))
        attempts.append({**_attempt_record("repair", candidate, repaired), **record})
        if not worse(candidate["checks"], best["checks"]):
            best = candidate
        else:
            attempts[-1]["note"] = "Worse than the earlier version, so the earlier one was kept."
    return best, attempts, None


def _part_record(number: int, slides: list[SlideIR], best: dict | None, attempts: list[dict],
                 error: LLMError | None) -> dict:
    """One part of a split lesson, as kept in the result: its slides, how its own checks ended, and
    its cost. The joined page is checked again as a whole, so this shows where a failure came from."""
    checks = best["checks"] if best else []
    lost = next((check for check in checks if check["name"] == "lost_text"), {})
    return {
        "part": number, "slides": [slide.number for slide in slides],
        "status": "error" if error else ("fail" if fail_count(checks) else "pass"),
        "error": str(error) if error else "",
        "checks": {check["name"]: check["status"] for check in checks},
        "recall": lost.get("recall"),
        "truncated": any(attempt.get("truncated") for attempt in attempts),
        "calls": len(attempts),
        "input_tokens": sum(attempt["input_tokens"] for attempt in attempts),
        "output_tokens": sum(attempt["output_tokens"] for attempt in attempts),
    }


def _cut_off(best: dict | None, attempts: list[dict]) -> bool:
    """Every call of a part was cut off at the token limit and left no usable plan."""
    return bool(attempts) and not (best and best.get("spec")) and all(a.get("truncated") for a in attempts)


def _lesson_progress(run: dict, **values: object) -> None:
    """Where a lecture run is, for the processing page: {"parts", "done", "part", "stage", and "first"
    and "last", the slides of the part in hand}. A lecture
    is one result, so the run's own done/total stayed at 0 of 1 while its parts were planned one by
    one, and the page showed 0% until the end (row 211). Call it holding _LOCK."""
    run["progress"].setdefault("lesson", {"parts": 1, "done": 0, "part": 1, "stage": "plan"}).update(values)


def _process_lesson(run: dict, deck: Deck, provider: dict, theme: Theme, slides: list[SlideIR], repeat: int,
                    browser: LayoutChecker, figures: dict[str, dict]) -> None:
    """Lesson mode: plan, render, check and repair the selected slides as one lesson. With Slides per
    lesson part above 0 a long selection is planned part by part, then the parts are joined into
    one page and the whole page is checked again."""
    best, attempts, error, records = _lesson_outcome(run, deck, provider, theme, slides, repeat, browser, figures)
    _store_result(run, LESSON_SLIDE, repeat, best, attempts, error=error, parts=records)


def _lesson_outcome(run: dict, deck: Deck, provider: dict, theme: Theme, slides: list[SlideIR], repeat: int,
                    browser: LayoutChecker, figures: dict[str, dict]
                    ) -> tuple[dict | None, list[dict], LLMError | None, list[dict]]:
    """The planned, rendered and checked lesson of `slides`: (best outcome, attempts, error, part records).
    Shared by lesson mode (one lesson) and video mode (one lesson for each chapter)."""
    knobs = run["knobs"]
    parts = lesson.split_parts(slides, knobs["lesson_part_size"], knobs["lesson_part_split"])
    with _LOCK:
        _lesson_progress(run, parts=len(parts), done=0, part=1, stage="plan",
                         first=parts[0][0].number, last=parts[0][-1].number)
    if len(parts) == 1:
        best, attempts, error = _plan_lesson(run, deck, provider, theme, slides, repeat, browser, figures)
        with _LOCK:
            _lesson_progress(run, done=1, stage="done")
        return best, attempts, error, []
    attempts: list[dict] = []
    specs: list[dict | None] = []
    records: list[dict] = []
    number = 0
    while parts:
        if run["id"] in _CANCELLED:
            raise InterruptedError
        part_slides = parts.pop(0)
        number += 1
        with _LOCK:
            _lesson_progress(run, parts=number + len(parts), done=number - 1, part=number,
                             first=part_slides[0].number, last=part_slides[-1].number)
        best, part_attempts, error = _plan_lesson(run, deck, provider, theme, part_slides, repeat, browser,
                                                  figures, (number, number + len(parts)))
        if error:
            part_attempts = [{**_failed_call(error), "kind": "generate",
                              "note": f"Planning call failed: {error}"}]
        for attempt in part_attempts:
            attempt["part"] = number
        attempts += part_attempts
        if _cut_off(best, part_attempts) and len(part_slides) > 1:
            # The reply was cut off at the token limit even after the repair, so the part has no
            # usable plan and its slides would be missing from the page (run 18f44f9f4c28 lost
            # slides 1 to 20 this way). Its two halves are planned again in its place.
            half = (len(part_slides) + 1) // 2
            parts[:0] = [part_slides[:half], part_slides[half:]]
            part_attempts[-1]["note"] = (f"Reply cut off at the token limit: slides {part_slides[0].number} "
                                         f"to {part_slides[-1].number} are planned again in two halves.")
            records.append({**_part_record(number, part_slides, best, part_attempts, error), "status": "split"})
            continue
        specs.append(best["spec"] if best else None)
        records.append(_part_record(number, part_slides, best, part_attempts, error))
    # The parts list is empty by now: the count is the plans made (it once said "Joining 0 parts").
    with _LOCK:
        run["progress"]["message"] = f"Joining {len(specs)} parts into one lesson"
        _lesson_progress(run, parts=number, done=number, stage="join")
    joined = lesson.join_plans(specs)
    final = lesson.evaluate(json.dumps(joined, ensure_ascii=False) if joined else "", slides, theme, knobs,
                            browser, False, figures)
    with _LOCK:
        _lesson_progress(run, stage="done")
    attempts.append(_attempt_record("join", final, None,
                                    note=f"{len(specs)} parts joined into one page and checked again as a whole."))
    return final, attempts, None, records


# -------------------------------------------------------------------- video
# Checks of the chapter's lesson page that do not apply to its video: the video draws its own stage, and
# the stage has its own overlap check (checks/animation.py). A screen too tall to show without scrolling
# failed every chapter of a real deck (run 2cad1514aff7), though nothing in the video was wrong.
VIDEO_IGNORES = frozenset({"layout"})


def lesson_check(failed: list[dict]) -> dict:
    """The chapter lesson's failed checks, shown on the video as a warning: the video is checked on its own."""
    findings = [{"kind": check["name"], "detail": f"{check['label']}: {finding['detail']}"}
                for check in failed for finding in (check.get("findings") or [])[:3]]
    return {"name": "lesson", "label": "Chapter lesson plan", "status": "warn",
            "summary": "The lesson plan failed these checks: " + ", ".join(check["label"] for check in failed[:3])
                       + ". The video's own words and stage were checked against the slides again.",
            "findings": findings[:12]}


def _narratable(spec: dict) -> bool:
    """Whether a lesson plan has a section the video can narrate: one that is not a quiz."""
    return any(isinstance(section, dict) and section.get("component") != "quiz"
               for section in spec.get("sections") or [])


def video_on(knobs: dict) -> bool:
    return knobs["output_mode"] == "lesson" and bool(knobs.get("video"))


def video_chapters(run: dict, deck: Deck, slides: list[SlideIR]) -> list[dict]:
    """The chapters of a video run, cut to the selected slides: the wizard's list, else found by code."""
    raw = run["knobs"].get("video_chapters") or ""
    found = None
    if raw.strip():
        try:
            found = chapter_tools.clean(json.loads(raw), len(deck.slides))
        except (ValueError, TypeError):
            found = None
    if found is None:
        found, _ = chapter_tools.detect(deck)
    # Each chapter fits the video length the lecturer chose, not only the 10 minute ceiling: a 15 page
    # biology chapter made for 3 minutes ran to 223 seconds and was not made at all (benchmark,
    # 2 December 2026). A longer chapter is split into parts.
    minutes = int(run["knobs"].get("video_minutes") or chapter_tools.MAX_MINUTES)
    found = chapter_tools.fit(found, deck, min(max(1, minutes), chapter_tools.MAX_MINUTES))
    selected = {slide.number for slide in slides}
    return [chapter for chapter in found
            if any(chapter["first"] <= number <= chapter["last"] for number in selected)]


def _chapter_finished(chapter: dict | None) -> bool:
    """A chapter that reached its end: made, waiting for review, or failed for a reason of its own."""
    return bool(chapter) and chapter.get("stage") == "done" and chapter.get("state") in ("pass", "review", "fail")


def resume_run(run_id: str) -> dict:
    """Continue a video run that stopped part way (the worker was restarted or the machine went down,
    row R40). Chapters are independent, so the finished ones are kept and the run goes on from the
    first unfinished chapter, in the same run folder. Only a video run can be resumed."""
    if not config.ID_PATTERN.match(run_id):
        raise KeyError("Bad run id")
    with _LOCK:
        if run_id in RUNS and RUNS[run_id]["status"] == "running":
            return get_run(run_id) or {}            # still going in this process
    path = _run_dir(run_id) / "run.json"
    if not path.exists():
        raise KeyError("Run not found")
    run = json.loads(path.read_text(encoding="utf-8"))
    if run["knobs"].get("output_mode") != "lesson" or not video_on(run["knobs"]):
        raise ValueError("Only a video run can be resumed.")
    deck = load_deck(run["deck_id"])
    logo_tools.mark(deck, run.get("logo_figures") or [])
    provider = config.get_provider(run["provider"])
    run.update(status="running", error="", resumed=int(run.get("resumed") or 0) + 1)
    run.pop("failure", None)
    run["progress"]["message"] = "Resuming"
    with _LOCK:
        RUNS[run_id] = run
    _save(run)
    threading.Thread(target=_execute, args=(run, deck, provider, Theme(**run["theme"])), daemon=True).start()
    return get_run(run_id) or {}


def _video_progress(run: dict, index: int, **values: object) -> None:
    """Call it holding _LOCK."""
    run["video"]["chapters"][index].update(values)



def _approved_claims(folder: Path) -> dict:
    """The approved claims of a chapter's source review (education_plan.json), {} when it has none. Prefixed with
    the folder, so claims of two earlier parts never share an id."""
    try:
        plan = json.loads((folder / "education_plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {f"{folder.name}:{cid}": claim for cid, claim in (plan.get("approved") or {}).items() if isinstance(claim, dict)}

def _failure_details(error: Exception, stage: str) -> dict:
    frames = traceback.extract_tb(error.__traceback__)
    last = frames[-1] if frames else None
    return {"stage": stage, "type": type(error).__name__,
            "location": {"file": Path(last.filename).name, "line": last.lineno, "function": last.name} if last else {}}


def _process_video(run: dict, deck: Deck, provider: dict, theme: Theme, slides: list[SlideIR], repeat: int,
                   browser: LayoutChecker, figures: dict[str, dict]) -> None:
    """Video mode: for each chapter, a checked lesson page, then its narrated video (video.py).
    A chapter that fails does not stop the others. Each lesson is stored as result `slide` = chapter number."""
    knobs = run["knobs"]
    chapters = video_chapters(run, deck, slides)
    # A resumed run (resume_run, row R40) keeps the chapters it finished and makes only the others.
    # Kept only when it covers the same pages, so a run started before a change to the chapter split
    # never shows a finished chapter on other pages.
    before = {(c.get("number"), c.get("first"), c.get("last")): c
              for c in (run.get("video") or {}).get("chapters") or [] if _chapter_finished(c)}
    with _LOCK:
        run["video"] = {"chapters": [before.get((chapter["number"], chapter["first"], chapter["last"]))
                                     or {**chapter, "state": "waiting", "stage": "", "note": ""} for chapter in chapters]}
        run["progress"]["total"] = len(chapters) * knobs["repeats"]
        done = {c["number"] for c in run["video"]["chapters"] if _chapter_finished(c)}
        # A chapter cut off half way may have stored its lesson already: it is made again from the start.
        run["results"] = [r for r in run["results"] if r.get("repeat") != repeat or r.get("slide") in done]
        run["progress"]["done"] = len([r for r in run["results"] if r.get("repeat") == repeat])
    # Chapters are made side by side (knob video_parallel_chapters), each with its own browser: one after another,
    # the 3 parts of the backprop exercise took 14.7 minutes (run 7aec2cdef4b6, 3 December 2026). A later part of
    # a split chapter waits only for the source review of the parts before it, whose network it keeps.
    reviewed = {chapter["number"]: threading.Event() for chapter in chapters}
    for chapter in chapters:
        if chapter["number"] in done:
            reviewed[chapter["number"]].set()

    def earlier_claims(chapter: dict):
        """The approved claims of the earlier parts of a split chapter (network_scene), read when needed."""
        def wait() -> dict:
            claims: dict = {}
            for number in range(chapter["number"] - chapter.get("part", 1) + 1, chapter["number"]):
                reviewed[number].wait(EARLIER_WAIT_SECONDS)
                claims.update(_approved_claims(_run_dir(run["id"]) / "chapters" / f"ch{number:02d}"))
            return claims
        return wait

    def make(index: int, chapter: dict, browser: LayoutChecker) -> None:
        if run["id"] in _CANCELLED:
            raise InterruptedError
        part = [slide for slide in slides if chapter["first"] <= slide.number <= chapter["last"]]
        with _LOCK:
            run["progress"]["message"] = f"Chapter {chapter['number']} of {len(chapters)}: planning the lesson"
            _video_progress(run, index, state="working", stage="plan")
        best, attempts, error, records = _lesson_outcome(run, deck, provider, theme, part, repeat, browser, figures)
        planned_by_code = False
        # Row R42, widened: a plan that was read but kept no section to narrate is as useless to the video as no
        # plan. Both sections of run 19c8f80c05de were figures of a diagram that could not be cut out; code left
        # the figures out, the plan kept no section, and the video stopped on "no narratable sections".
        empty_plan = bool(best and best.get("spec")) and not _narratable(best["spec"])
        if not error and (empty_plan or not (best and best.get("spec"))):
            # Row R42: the plan could not be read even after its repairs, and the chapter made no video
            # (run 9d6451d1836d). Code writes a plain plan from the slides instead: one section per slide.
            plan = lesson.code_plan(part, knobs["lesson_components"], knobs["include_notes"], set(figures))
            coded = lesson.evaluate(json.dumps(plan), part, theme, knobs, browser, False, figures)
            if coded.get("spec"):
                best, planned_by_code = coded, True
        _store_result(run, SlideIR(number=chapter["number"]), repeat, best, attempts, error=error, parts=records)
        if error or not best or not best.get("spec"):
            with _LOCK:
                _video_progress(run, index, state="fail", stage="done",
                                note=f"The chapter could not be planned ({error or 'the plan could not be read'}), "
                                     "so no video was made.")
            _save(run)
            return
        # The lesson's own checks do not stop the video: what the video says and shows is checked against
        # the book again, beat by beat (narration_source, stage). Gemini's lesson plans reworded a line or
        # added "Slide 25" and every chapter of a 77 slide deck made no video (run 07dd30801b71). Their
        # findings are kept on the chapter as a warning.
        lesson_findings = [check for check in best["checks"]
                           if check["status"] == "fail" and check["name"] not in VIDEO_IGNORES]

        def stage(name: str, index: int = index, chapter: dict = chapter) -> None:
            words = {"plan": "reviewing the lesson content", "script": "writing the script",
                     "voice": "making the voice", "animation": "animating it",
                     "video": "making the MP4"}
            with _LOCK:
                run["progress"]["message"] = f"Chapter {chapter['number']} of {len(chapters)}: {words[name]}"
                _video_progress(run, index, stage=name)
            if name == "script":                    # the source review is written: later parts may read it
                reviewed[chapter["number"]].set()

        def ask(system: str, user: str, context: dict) -> LLMResult:
            # The visual director may use its own model and a low thinking effort (row R45): Gemini
            # 3.8 Flash spent its whole answer thinking at the default effort and the plan was cut.
            model = context.get("use_model") or run["model"]
            call_knobs = {**knobs, "effort": context["effort"]} if context.get("effort") else knobs
            if schema := context.get("response_schema"):
                call_knobs = {**call_knobs, "video_response_schema": schema, "video_schema_name": context["mode"],
                              "max_tokens": max(call_knobs["max_tokens"], 8192)}
            if context.get("max_tokens"):                      # a drawn SVG scene needs a long reply (svg_scene)
                call_knobs = {**call_knobs, "max_tokens": max(call_knobs["max_tokens"], int(context["max_tokens"]))}
            pictures = list(context.get("images") or [])      # the scene critic looks at frames (row R48)
            if model == run["model"]:
                return _ask(run, provider, model, system, user, pictures, call_knobs, context, None)
            result = call_llm(provider, model, system, user, pictures, call_knobs, context)
            price = cost_fields(provider, model, result.input_tokens, result.output_tokens, 0)["cost"] or 0.0
            with _LOCK:                       # priced at its own model's rates, not the run's
                run["extra_cost"] = round(float(run.get("extra_cost") or 0) + price, 6)
            return result

        folder = _run_dir(run["id"]) / "chapters" / f"ch{chapter['number']:02d}"
        # Biology: the slides' own pictures and few drawings, with the costly visual calls off (video_subject).
        chapter_knobs, subject_changed = video_subject.chapter_knobs(knobs, run.get("subject_profile"))
        video_part, video_figures, video_spec, slide_pictures = part, figures, best["spec"], {}
        if video_subject.is_biology(run.get("subject_profile")):
            video_part, video_figures, slide_pictures = video_subject.slide_pictures(
                part, config.DECKS_DIR / deck.id, figures)
            video_spec = video_subject.attach(best["spec"], slide_pictures)
        try:
            record = video.make_chapter(folder, chapter["title"], video_spec, video_part, theme, chapter_knobs,
                                        video_figures,
                                        browser, ask, stage, number=chapter["number"],
                                        deck_dir=config.DECKS_DIR / deck.id,
                                        use_source_plan=provider.get("id") == "gemini"
                                        and knobs.get("video_animation") == "illustrated",
                                        next_title=next((c["title"] for c in chapters
                                                         if c["number"] == chapter["number"] + 1), ""),
                                        earlier_claims=earlier_claims(chapter))
        except InterruptedError:
            raise
        except Exception as error:
            failed_stage = run["video"]["chapters"][index].get("stage") or "plan"
            failure = _failure_details(error, failed_stage)
            detail = (f"The model call failed during {failed_stage}: {error}" if isinstance(error, LLMError) else
                      f"The chapter failed during {failed_stage} ({failure['type']}).")
            record = {"status": "fail", "note": detail, "failure": failure,
                      "checks": [{"name": "generation", "label": "Chapter generation", "status": "fail",
                                  "summary": detail, "findings": []}],
                      "beats": None, "attempts": [], "ai_texts": [], "has_player": False, "has_mp4": False}
        if lesson_findings:
            record["checks"] = [lesson_check(lesson_findings)] + list(record.get("checks") or [])
        if video_subject.is_biology(run.get("subject_profile")):
            record["checks"] = [video_subject.check(subject_changed, slide_pictures)] + list(record.get("checks") or [])
        if record.get("ai_images") or record.get("image_cost"):
            # AI images of the video (row R43) are paid per picture, counted like AI pictures of slides.
            with _LOCK:
                pictures = run.setdefault("pictures", {"wanted": 0, "made": 0, "failed": 0, "cost": 0.0, "reasons": []})
                pictures["made"] += len(record.get("ai_images") or [])
                pictures["cost"] = round(pictures["cost"] + float(record.get("image_cost") or 0), 6)
        if planned_by_code:
            why = ("The model's plan kept no section to narrate" if empty_plan
                   else "The model's plan could not be read after its repairs")
            record["checks"] = [{"name": "plan", "label": "Lesson plan", "status": "warn",
                                 "summary": f"{why}, so the lesson was written by code from the slides, "
                                            "one section per slide.",
                                 "findings": []}] + list(record.get("checks") or [])
        with _LOCK:
            _video_progress(run, index, state=record["status"], stage="done", note=record.get("note", ""),
                            **{key: record.get(key) for key in ("checks", "beats", "ai_texts", "seconds", "voice",
                                                                "has_player", "has_mp4", "attempts", "animation",
                                                                "questions", "input_tokens", "output_tokens",
                                                                "measure", "ai_images", "image_cost", "failure")})
        _save(run)
        if record.get("has_player"):
            # The chapter's canonical scene model, first version (VIDEO_QUALITY_PLAN phase 2). It never fails a
            # chapter: a problem is recorded on the chapter instead.
            from . import scene_model
            try:
                scene_model.build_and_store(run["id"], chapter["number"])
            except Exception as error:  # noqa: BLE001
                with _LOCK:
                    run["video"]["chapters"][index]["scene_model_error"] = f"{type(error).__name__}: {str(error)[:200]}"
                _save(run)


    def made(index: int, chapter: dict, browser: LayoutChecker) -> None:
        try:
            make(index, chapter, browser)
        finally:
            reviewed[chapter["number"]].set()     # a failed part never keeps the next one waiting

    def own_browser(index: int, chapter: dict) -> None:
        with LayoutChecker() as own:              # a Playwright browser serves only the thread that opened it
            made(index, chapter, own)

    todo = [(index, chapter) for index, chapter in enumerate(chapters) if chapter["number"] not in done]
    workers = max(1, min(int(knobs.get("video_parallel_chapters") or 1), len(todo)))
    if not (isinstance(browser, LayoutChecker) and browser.available):
        workers = 1                               # no browser, or one given by the caller: keep it, one at a time
    if workers == 1:
        for index, chapter in todo:
            made(index, chapter, browser)
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:   # in order: part 1 always starts before part 2
        for future in [pool.submit(own_browser, index, chapter) for index, chapter in todo]:
            future.result()
    with _LOCK:                                   # chapters finish in any order: stored in chapter order
        run["results"].sort(key=lambda entry: (entry.get("repeat", 0), entry.get("slide", 0)))
    _save(run)

# -------------------------------------------------------------------- tools
def tools_on(knobs: dict) -> bool:
    """Use tools is on and the mode has tools: template and lesson, never raw HTML (the baseline)."""
    return bool(knobs.get("use_tools")) and places_figures(knobs)


def model_reads_figures(knobs: dict) -> bool:
    """With figure mode "rebuild", the read_figure tool decides which figures are read, so they are
    not all read before the run."""
    return tools_on(knobs) and "read_figure" in knobs["tools"]


def spend(run: dict, result: LLMResult) -> LLMResult:
    """Count a finished model call's tokens on the run as it happens, for the cost so far
    (pipeline_runner.poll). A lecture is stored as one result at its end, and figures are read
    before any slide, so the cost so far stayed at $0 until the end (row 308)."""
    with _LOCK:
        spent = run.setdefault("spent", {"input_tokens": 0, "output_tokens": 0})
        spent["input_tokens"] += int(result.input_tokens or 0)
        spent["output_tokens"] += int(result.output_tokens or 0)
    return result


def _ask(run: dict, provider: dict, model: str, system: str, user: str, images: list[bytes], knobs: dict,
         context: dict, toolbox: Toolbox | None) -> LLMResult:
    """One model call, with tools when `toolbox` is given."""
    if toolbox is None:
        return spend(run, call_llm(provider, model, system, user, images, knobs, context))
    return spend(run, call_with_tools(provider, model, system, user, images, knobs, context, toolbox))


def _figure_call(run: dict, provider: dict):
    def call(system: str, user: str, images: list[bytes], context: dict) -> LLMResult:
        return spend(run, call_llm(provider, run["model"], system, user, images, run["knobs"], context))
    return call


def _toolbox(run: dict, deck: Deck, provider: dict, theme: Theme, slides: list[SlideIR],
             browser: LayoutChecker | None, figures: dict[str, dict], previous: dict | None = None) -> Toolbox | None:
    """The tools for one call about `slides`, or None when tools are off. `previous` is the plan a
    lesson repair patches, so check_output checks the changes the same way the repair will be."""
    knobs = run["knobs"]
    if not tools_on(knobs):
        return None
    numbers, total = footer_numbers(run.get("slides") or [item.number for item in deck.slides],
                                   closing=bool(run["knobs"].get("thank_you")))

    def check(draft: str, number: int | None) -> dict:
        if knobs["output_mode"] == "lesson":
            outcome = (lesson.evaluate_patch(previous, draft, slides, theme, knobs, browser, False, figures)
                       if previous else lesson.evaluate(draft, slides, theme, knobs, browser, False, figures))
        else:
            slide = next(item for item in slides if item.number == number)
            chunk = split_reply(draft, [number]).get(number, draft)
            shown = numbers.get(slide.number)
            outcome = evaluate(chunk, slide, total, theme, knobs, browser, False, figures, shown=shown)
            # The same free fixes the real answer gets, so the model is not asked to fix what code fixes.
            outcome = auto_nest(outcome, slide, total, theme, knobs, browser, figures, shown) or outcome
            outcome = auto_fit(outcome, slide, total, theme, knobs, browser, figures, shown) or outcome
        failed = [found for found in outcome["checks"] if found["status"] == "fail"]
        return {"passed": not failed, "failed_checks": [found["label"] for found in failed],
                "problems": _findings_text(outcome["checks"]).splitlines()}

    return Toolbox(names=list(knobs["tools"]), mode=knobs["output_mode"], slides=slides,
                   include_notes=knobs["include_notes"], max_calls=knobs["max_tool_calls"], check=check,
                   read_figure=_figure_reader(run, deck, provider, slides, figures),
                   describe=lambda slide: format_slide(slide, knobs["include_notes"], True, None, True))


def _figure_reader(run: dict, deck: Deck, provider: dict, slides: list[SlideIR], figures: dict[str, dict]):
    """The read_figure tool: the text inside a figure, and with figure mode "rebuild" the figure is
    read and drawn again (once per run). Its record joins run["diagrams"] like an up front rebuild."""
    knobs = run["knobs"]
    deck_dir = config.DECKS_DIR / deck.id

    def read(figure_id: str) -> dict:
        slide = next(item for item in slides if any(figure.id == figure_id for figure in item.figures))
        figure = next(item for item in slide.figures if item.id == figure_id)
        inside = diagrams.figure_texts(diagrams.source_pdf(deck_dir), [slide]).get(figure_id, "")
        found = {"figure": figure_id, "slide": slide.number,
                 "text_inside": inside or "(no text inside, the figure is a picture)"}
        if knobs["figure_mode"] != "rebuild":
            return found
        record = (figures.get(figure_id) or {}).get("record")
        if record is None:
            records = diagrams.rebuild([slide.model_copy(update={"figures": [figure]})], figures, provider,
                                       run["model"], knobs, deck_dir, _figure_call(run, provider),
                                       lambda: run["id"] in _CANCELLED)
            record = records[0]
            with _LOCK:
                run.setdefault("diagrams", []).append(record)
        return {**found, "status": record["status"], "kind": record["kind"], "reason": record["reason"],
                "shown_as": "a rebuilt diagram" if record["status"] == "rebuilt" else "the original picture"}

    return read


def _rebuild_figures(run: dict, deck: Deck, provider: dict, slides: list[SlideIR], figures: dict[str, dict]) -> None:
    """Figure mode "rebuild": every figure is read by the model and drawn again where it passes
    its checks (diagrams.py). `figures` is updated in place, so every page after this uses it."""
    knobs = run["knobs"]

    # The processing page shows this as its own step, "Read the figures" (row 313): it ran under
    # "Plan the lecture", which looked as if the figures were never read first.
    with _LOCK:
        run["progress"]["figures"] = {"done": 0, "total": len(figures)}

    def progress(message: str) -> None:
        reading = re.match(r"Reading figure (\d+) of (\d+)", message)
        with _LOCK:
            run["progress"]["message"] = message
            if reading:
                run["progress"]["figures"] = {"done": int(reading[1]) - 1, "total": int(reading[2])}

    records = diagrams.rebuild(slides, figures, provider, run["model"], knobs, config.DECKS_DIR / deck.id,
                               _figure_call(run, provider), lambda: run["id"] in _CANCELLED, progress)
    with _LOCK:
        run["diagrams"] = records
        total = run["progress"]["figures"]["total"]
        run["progress"]["figures"] = {"done": total, "total": total}
    _save(run)


def replaces_pictures(knobs: dict) -> bool:
    """AI pictures: photos and drawings get a new picture from the image model."""
    return knobs.get("picture_mode") == "replace" and places_figures(knobs)


def _sort_pictures(run: dict, deck: Deck, provider: dict, slides: list[SlideIR], figures: dict[str, dict]) -> None:
    """AI pictures with figures kept: each figure is read once, with no diagram kind allowed, only to
    learn whether it is a photo, a drawing or something else. Nothing on the page changes, so the
    readings go to run["picture_reads"], never into `figures` or run["diagrams"]."""
    knobs = run["knobs"]

    def progress(message: str) -> None:
        with _LOCK:
            run["progress"]["message"] = message.replace("Reading figure", "Sorting picture")

    records = diagrams.rebuild(slides, dict(figures), provider, run["model"], {**knobs, "diagram_kinds": []},
                               config.DECKS_DIR / deck.id, _figure_call(run, provider),
                               lambda: run["id"] in _CANCELLED, progress)
    with _LOCK:
        run["picture_reads"] = records
    _save(run)


AI_PICTURES = "ai_pictures"


def waiting_check(waiting: int, total: int, noun: str = "slide") -> dict:
    """The warning a page gets while its AI pictures wait for the lecturer (picture approval on)."""
    many = "s" if total > 1 else ""
    text = (f"{waiting} of {total} AI picture{many} {'waits' if waiting == 1 else 'wait'} for your approval. "
            f"The {noun} uses the original until you approve {'it' if waiting == 1 else 'them'}.")
    return {"name": AI_PICTURES, "label": "AI pictures", "status": "warn", "summary": text,
            "findings": [{"kind": "ai_picture_waiting", "detail": text}]}


def auto_picture_prompt(run: dict, figure_id: str) -> str | None:
    """The prompt the AI pictures step would send for this figure now, or None when the run did not
    make its pictures. "Try again" uses it, so a picture made before a prompt fix is not asked for again
    with the old prompt."""
    from . import images
    knobs = run.get("knobs") or {}
    if run.get("creative"):
        return creative.picture_prompt(run, figure_id)
    record = next((r for r in run.get("picture_reads") or run.get("diagrams") or []
                   if r.get("figure") == figure_id and r.get("picture") in ("photo", "drawing")), None)
    if knobs.get("picture_mode") != "replace" or record is None:
        return None
    deck = load_deck(run["deck_id"])
    slide = next((s for s in deck.slides if any(f.id == figure_id for f in s.figures)), None)
    if slide is None:
        return None
    return images.picture_prompt(slide.title, knobs.get("picture_style", "match"), Theme(**run["theme"]).colors(),
                                 record["picture"])


def owners_of(slides: list[SlideIR], number: int) -> list:
    return next((slide.figures for slide in slides if slide.number == number), [])


def _make_pictures(run: dict, deck: Deck, slides: list[SlideIR], theme: Theme) -> None:
    """AI pictures: the image model makes a new picture of every photo and drawing chosen in the
    settings. Each one is kept as a new version of its figure (a figure_image edit, as when the
    lecturer asks for one, marked "auto"). With approval off it is also chosen and the pages are
    built again. With approval on the pages keep the originals and warn until the lecturer decides."""
    from . import edits, images
    knobs = run["knobs"]
    records = run.get("picture_reads") or run.get("diagrams") or []
    wanted = [record for record in records
              if record["status"] == "kept" and record.get("picture") in knobs["picture_kinds"]]
    report = {"wanted": len(wanted), "made": 0, "failed": 0, "cost": 0.0, "reasons": []}
    with _LOCK:
        run["pictures"] = report
    if not wanted:
        return
    try:
        image_provider = config.get_provider(knobs["image_provider"])
    except KeyError:
        report.update(failed=len(wanted), reasons=[f"no image provider {knobs['image_provider']}"])
        return
    owners = {figure.id: (slide, figure) for slide in slides for figure in slide.figures}
    folder = _run_dir(run["id"]) / edits.IMAGES_DIR
    folder.mkdir(exist_ok=True)
    made: list[dict] = []
    for position, record in enumerate(wanted, start=1):
        if run["id"] in _CANCELLED:
            raise InterruptedError
        with _LOCK:
            run["progress"]["message"] = f"Making AI picture {position} of {len(wanted)} ({record['figure']})"
        slide, figure = owners[record["figure"]]
        prompt = images.plain_background(
            images.picture_prompt(slide.title, knobs["picture_style"], theme.colors(), record["picture"]),
            bool(knobs.get("picture_remove_background")))
        try:
            result = images.generate(image_provider, knobs["image_model"], prompt,
                                     (config.DECKS_DIR / deck.id / figure.file).read_bytes())
        except (LLMError, OSError) as error:
            report["failed"] += 1
            report["reasons"].append(f"{figure.id}: {error}"[:300])
            continue
        name = f"{figure.id}_{uuid.uuid4().hex[:8]}.png"
        (folder / name).write_bytes(result.png)
        stamp = datetime.now().isoformat(timespec="seconds")
        made.append({"action": "figure_image", "repeat": 1, "at": stamp, "figure": figure.id, "image": name,
                     "prompt": result.sent["prompt"], "provider": image_provider["id"],
                     "model": result.sent["model"], "width": result.width, "height": result.height,
                     "cost": result.cost, "latency": result.latency, "auto": True})
        made += _auto_background(run, made[-1], report)
        if not knobs["picture_approval"]:
            made.append({"action": "figure", "repeat": 1, "at": stamp, "figure": figure.id, "choice": "image",
                         "image": name, "auto": True})
        report["made"] += 1
        report["cost"] = round(report["cost"] + (result.cost or 0.0), 6)
    with _LOCK:
        run["edits"] = list(run.get("edits") or []) + made
    if not made:
        return
    if not knobs["picture_approval"]:
        with _LOCK:
            run["progress"]["message"] = "Putting the AI pictures on the pages"
        edits._rebuild(run, 1)
        return
    waiting = {action["figure"] for action in made}
    lesson_mode = knobs["output_mode"] == "lesson"
    with _LOCK:
        for entry in run["results"]:
            if entry.get("repeat", 1) != 1 or not entry.get("has_html"):
                continue
            own = waiting if lesson_mode else {figure.id for figure in owners_of(slides, entry["slide"])} & waiting
            if own:
                entry["checks"] = [check for check in entry["checks"] if check["name"] != AI_PICTURES] + [
                    waiting_check(len(own), len(own), "page" if lesson_mode else "slide")]


def creative_on(knobs: dict) -> bool:
    """Creative slides: new slides planned from the deck's text (creative.py). Template mode only."""
    return bool(knobs.get("creative")) and knobs["output_mode"] == "template"


def split_on(knobs: dict) -> bool:
    """Dense pages become several slides (split.py). Slides mode only; creative slides plan their own."""
    return knobs["output_mode"] == "template" and int(knobs.get("split_dense_words") or 0) > 0


FIT_SCALE = 0.85    # a split slide must fit with its text at 85% of the template's size (auto fit goes lower)


def _split_dense(run: dict, deck: Deck, provider: dict, theme: Theme, *,
                 protected_pages: set[int] | None = None) -> Deck:
    """Pages that hold more than a slide can show are planned into several slides by the model and checked
    by code (split.py). The run is then about the new deck; a deck with no dense page is kept as it is."""
    from . import split

    knobs = run["knobs"]
    with _LOCK:
        run["progress"]["message"] = "Looking for pages too full for one slide"

    teaching = _academic_pdf_slides(knobs)
    plan_knobs = {**knobs, "max_tokens": max(knobs["max_tokens"], 5600)} if teaching else knobs

    def ask(system: str, user: str, context: dict) -> LLMResult:
        return spend(run, call_llm(provider, run["model"], system, user, [], plan_knobs, context))

    from .checks.layout import check_layout
    from .render import min_scale

    page_figures = figure_tools.sources(config.DECKS_DIR / deck.id, [s for s in deck.slides if s.number in run["slides"]])
    scale = max(FIT_SCALE, min_scale(knobs["min_font_px"]))
    with LayoutChecker() as browser:
        def fits(title: str, texts: list[str], figure_ids: list[str]) -> bool:
            """The slide's lines as plain points, with its figure, fit at a readable size (no model call)."""
            if not browser.available:
                return True
            spec = SlideSpec(layout="bullets", title=title, items=texts, figures=figure_ids)
            html = render_slide(spec, theme, 1, 1, scale, knobs["min_font_px"], page_figures,
                                template=knobs.get("slide_template", "classic"),
                                template_css=knobs.get("slide_template_css") or None, font_name=knobs.get("font", ""), roles=_academic_pdf_slides(knobs))
            data, _, blocked = browser.measure(html, knobs["min_font_px"])
            return not has_overflow(check_layout(data, blocked))

        new, record = split.split(deck, run["slides"], int(knobs["split_dense_words"]), ask, fits,
                                  worked_examples=teaching, pedagogy=run.get("pedagogical_plan") if teaching else None,
                                  protected_pages=protected_pages, keep_figures_apart=keep_content(knobs))
    if new is None:
        return deck
    numbers = [slide.number for slide in new.slides]
    logo_figures = logo_tools.find(new, numbers, knobs.get("logo", ""))
    logo_tools.mark(new, logo_figures)
    with _LOCK:
        run.update(deck_id=new.id, slides=numbers, logo_figures=logo_figures, split=record,
                   slide_input={str(slide.number): slide_input(slide, knobs["input_mode"]) for slide in new.slides})
        run["progress"]["total"] = knobs["repeats"] * len(numbers)
        pages = len(record["pages"])
        run["progress"]["message"] = f"Split {pages} full page{'s' if pages != 1 else ''}: {len(numbers)} slides"
    _save(run)
    return new


def _enrich_visual_progression(run: dict, deck: Deck, provider: dict, theme: Theme) -> Deck:
    """PDF to slides: review the whole ordered deck with memory of earlier figures and steps, and attach
    progressive annotated or reference-edited visuals to figure-less slides explaining what changed."""
    from . import generation_config, visual_progress

    knobs = run["knobs"]
    teaching = _academic_pdf_slides(knobs)
    if not (teaching or split_on(knobs)) or provider["type"] == "mock" or creative_on(knobs) or knobs.get("enhancement") == "faithful":
        return deck
    with _LOCK:
        run["progress"]["message"] = "Planning progressive visuals across slides"

    def ask(system: str, user: str, context: dict) -> LLMResult:
        return spend(run, call_llm(provider, run["model"], system, user, [],
                                   {**knobs, "temperature": 0.2, "max_tokens": 5000 if teaching else 3200}, context))

    image_provider = None
    image_model = str(knobs.get("image_model") or "")
    if knobs.get("image_provider") and image_model:
        try:
            cand = config.get_provider(knobs["image_provider"])
            if cand.get("type") != "mock" and cand.get("api_key"):
                image_provider = cand
        except KeyError:
            image_provider = None

    visualization = ((run.get("generation_config") or {}).get("effective_config") or {}).get("visualization") or {}
    allowed_categories = set(visualization.get("allowed_categories") or []) if visualization.get("visual_mode") == "custom" else None
    remaining_visuals = None
    if teaching:
        max_visuals = generation_config.max_visuals_for_density(
            visualization.get("visual_density", "adaptive"), len(run["slides"]),
            (run.get("pedagogical_plan") or {}).get("subject", "general"),
        )
        remaining_visuals = max_visuals - int((run.get("edu_visuals") or {}).get("attached") or 0)
        if knobs.get("_presentation"):
            remaining_visuals = None          # a presentation: a visual on every content slide
    updated, report = visual_progress.enrich(deck, theme, ask, image_provider, image_model,
                                             allowed_categories=allowed_categories,
                                             teaching_slides=[number for number in run["slides"]
                                                              if number != (run.get("opening_slide") or {}).get("number")
                                                              and number not in run.get("section_dividers", {})]
                                             if teaching else None,
                                             pedagogy=run.get("pedagogical_plan") if teaching else None,
                                             visual_limit=remaining_visuals,
                                             # "More visuals" (visual_rich): every content slide gets one.
                                             cover_all=visualization.get("visual_density") == "visual_rich",
                                             presentation=bool(knobs.get("_presentation")),
                                             balanced=keep_content(knobs))
    with _LOCK:
        run["deck_id"] = updated.id
        run["visual_progress"] = report
        if report.get("cost"):
            run["extra_cost"] = round(float(run.get("extra_cost") or 0.0) + float(report["cost"]), 6)
    _save(run)
    return updated


def _plan_creative(run: dict, deck: Deck, provider: dict) -> Deck:
    """Creative slides: plan the new slides from the deck's text and save them as a deck of their
    own. From here on the run is about the new deck: its slides are the ones written and checked."""
    knobs = run["knobs"]
    with _LOCK:
        run["progress"]["message"] = "Planning the new slides"
    plan_knobs = {**knobs, "max_tokens": max(int(knobs.get("max_tokens") or 0), creative.PLAN_MAX_TOKENS)}

    def ask(system: str, user: str, context: dict) -> LLMResult:
        return spend(run, call_llm(provider, run["model"], system, user, [], plan_knobs, context))

    planned, step = creative.plan(deck, run["slides"], knobs, ask)
    lines = creative.source_lines(deck, run["slides"])
    new = creative.derive(deck, planned, lines)
    numbers = [slide.number for slide in new.slides]
    logo_figures = logo_tools.find(new, numbers, knobs.get("logo", ""))
    logo_tools.mark(new, logo_figures)
    with _LOCK:
        run.update(deck_id=new.id, slides=numbers, logo_figures=logo_figures,
                   creative=creative.record(deck, planned, lines, step, int(knobs.get("creative_pictures") or 0)),
                   slide_input={str(slide.number): slide_input(slide, knobs["input_mode"]) for slide in new.slides})
        run["progress"]["total"] = knobs["repeats"] * len(numbers)
        run["progress"]["message"] = f"Planned {len(numbers)} new slides"
    _save(run)
    return new


def _make_creative_pictures(run: dict, deck: Deck, slides: list[SlideIR], theme: Theme) -> None:
    """Creative slides: the image model makes the picture of every new slide the plan gave one, at
    most the number the lecturer allowed (the plan is cut to it). Each is kept as a version of the
    slide's picture place (a figure_image edit marked "auto"). With approval off it is chosen and
    the slides are built again; with approval on the slides have no picture until one is approved."""
    from . import edits, images
    knobs = run["knobs"]
    # A slide the model made a cover or a quiz shows no picture, so none is made for it (row 247).
    no_room = {entry["slide"] for entry in run.get("results") or []
               if ((entry.get("spec") or {}).get("layout")) in NO_FIGURE_LAYOUTS}
    wanted = [row for row in (run.get("creative") or {}).get("slides") or []
              if row.get("slot") and row.get("number") not in no_room]
    report = {"wanted": len(wanted), "made": 0, "failed": 0, "cost": 0.0, "reasons": [],
              "allowed": int(knobs.get("creative_pictures") or 0)}
    with _LOCK:
        run["pictures"] = report
    if not wanted:
        return
    try:
        image_provider = config.get_provider(knobs["image_provider"])
    except KeyError:
        report.update(failed=len(wanted), reasons=[f"no image provider {knobs['image_provider']}"])
        return
    folder = _run_dir(run["id"]) / edits.IMAGES_DIR
    folder.mkdir(exist_ok=True)
    made: list[dict] = []
    for position, row in enumerate(wanted, start=1):
        if run["id"] in _CANCELLED:
            raise InterruptedError
        with _LOCK:
            run["progress"]["message"] = f"Making AI picture {position} of {len(wanted)} (slide {row['number']})"
        prompt = images.plain_background(
            images.creative_prompt(row["title"], row["picture"], knobs["picture_theme"],
                                   knobs["picture_theme_text"], theme.colors()),
            bool(knobs.get("picture_remove_background")))
        try:
            result = images.generate(image_provider, knobs["image_model"], prompt, None)
        except (LLMError, OSError) as error:
            report["failed"] += 1
            report["reasons"].append(f"slide {row['number']}: {error}"[:300])
            continue
        name = f"{row['slot']}_{uuid.uuid4().hex[:8]}.png"
        (folder / name).write_bytes(result.png)
        stamp = datetime.now().isoformat(timespec="seconds")
        made.append({"action": "figure_image", "repeat": 1, "at": stamp, "figure": row["slot"], "image": name,
                     "prompt": result.sent["prompt"], "provider": image_provider["id"],
                     "model": result.sent["model"], "width": result.width, "height": result.height,
                     "cost": result.cost, "latency": result.latency, "auto": True, "slot": True,
                     "alt": row["title"]})
        made += _auto_background(run, made[-1], report)
        if not knobs["picture_approval"]:
            made.append({"action": "figure", "repeat": 1, "at": stamp, "figure": row["slot"], "choice": "image",
                         "image": name, "auto": True})
        report["made"] += 1
        report["cost"] = round(report["cost"] + (result.cost or 0.0), 6)
    with _LOCK:
        run["edits"] = list(run.get("edits") or []) + made
    if not made:
        return
    if not knobs["picture_approval"]:
        with _LOCK:
            run["progress"]["message"] = "Putting the AI pictures on the slides"
        edits._rebuild(run, 1)
        return
    waiting = {action["figure"] for action in made}
    with _LOCK:
        for entry in run["results"]:
            if entry.get("repeat", 1) != 1 or not entry.get("has_html"):
                continue
            if {figure.id for figure in owners_of(slides, entry["slide"])} & waiting:
                entry["checks"] = [check for check in entry["checks"] if check["name"] != AI_PICTURES] + [
                    creative_waiting_check()]


def _auto_background(run: dict, made: dict, report: dict) -> list[dict]:
    """edits.auto_background, with a note in the run's picture report when a picture kept its background."""
    from . import edits

    found = edits.auto_background(run, made)
    if run["knobs"].get("picture_remove_background") and not found:
        report["reasons"].append(f"{made['figure']}: the background was not plain, so it was kept")
    return found


def creative_waiting_check() -> dict:
    """The warning a creative slide gets while its AI picture waits for the lecturer."""
    text = "The AI picture for this slide waits for your approval. Until then the slide has no picture."
    return {"name": AI_PICTURES, "label": "AI picture", "status": "warn", "summary": text,
            "findings": [{"kind": "ai_picture_waiting", "detail": text}]}


def _read_picture_pages(run: dict, deck: Deck, slides: list[SlideIR]) -> bool:
    """Slides whose page is only a picture: their text and figures, read once and kept in deck.json
    (scanned.py, row 315). A failure leaves them read from their picture by the AI, as before."""
    from . import scanned
    deck_dir = config.DECKS_DIR / deck.id
    source = diagrams.source_pdf(deck_dir)
    if source.is_file() and not run.get("opening_slide") and any(not slide.elements and not slide.picture_page for slide in slides):
        scanned.mark(source, deck.slides)     # a deck uploaded before row 315
    if not any(slide.picture_page and slide.picture_read < scanned.VERSION for slide in slides):
        return False

    def progress(done: int, total: int) -> None:
        with _LOCK:
            run["progress"]["message"] = f"Reading the slide pictures: {done} of {total}"

    try:
        read = scanned.read(diagrams.source_pdf(deck_dir), deck_dir, slides, progress,
                            lambda: run["id"] in _CANCELLED)
    except Exception as error:  # noqa: BLE001 - the run goes on with the pictures, as before
        with _LOCK:
            run["progress"]["message"] = f"The slide pictures could not be read: {error}"
        return False
    if read:
        (deck_dir / "deck.json").write_text(deck.model_dump_json(indent=1), encoding="utf-8")
        with _LOCK:
            run["slide_input"] = {str(slide.number): slide_input(slide, run["knobs"]["input_mode"])
                                  for slide in deck.slides if slide.number in run["slides"]}
    return bool(read)


def _read_text_pictures(run: dict, deck: Deck, slides: list[SlideIR]) -> None:
    """The pictures of text the upload had no time for, read before planning (ocr.read_left, row 320).
    A failure leaves them read from the slide picture by the AI, as before."""
    from . import ocr
    if creative_on(run["knobs"]) or all(slide.pictures_read >= ocr.VERSION or slide.picture_page
                                        for slide in slides):
        return
    deck_dir = config.DECKS_DIR / deck.id

    def progress(done: int, total: int) -> None:
        with _LOCK:
            run["progress"]["message"] = f"Reading the text in the slide pictures: {done} of {total}"

    try:
        ocr.read_left(diagrams.source_pdf(deck_dir), slides, progress, lambda: run["id"] in _CANCELLED)
    except Exception as error:  # noqa: BLE001 - the run goes on with the pictures, as before
        with _LOCK:
            run["progress"]["message"] = f"The text in the slide pictures could not be read: {error}"
        return
    (deck_dir / "deck.json").write_text(deck.model_dump_json(indent=1), encoding="utf-8")
    with _LOCK:
        run["slide_input"] = {str(slide.number): slide_input(slide, run["knobs"]["input_mode"])
                              for slide in deck.slides if slide.number in run["slides"]}


def _recover_figures(run: dict, deck: Deck, provider: dict, theme: Theme) -> Deck:
    from . import figure_vision

    knobs = run["knobs"]
    if not knobs.get("find_missing_figures") or provider["type"] == "mock" or creative_on(knobs):
        return deck
    with _LOCK:
        run["progress"]["message"] = "Inspecting PDF pages for missed figures"

    def ask(system, user, images):
        return _ask(run, provider, run["model"], system, user, images,
                    {**knobs, "temperature": 0.1, "max_tokens": 3600}, {}, None)

    color = theme.background.lstrip("#")
    light_background = sum(int(color[i:i+2], 16) * weight for i, weight in zip((0, 2, 4), (0.21, 0.72, 0.07))) >= 170
    updated, report = figure_vision.recover(deck, run["slides"], ask, lambda slide: _slide_image(deck, slide, 1050),
                                            provider["id"] + ":" + run["model"], light_background,
                                            # A video writes a worked example's equations on its board too
                                            # (video.draw_section_anchors): clean lines, numbers checked there.
                                            include_calculations=True)
    with _LOCK:
        run["vision_figures"] = report
        if updated.id != deck.id:
            run.update(deck_id=updated.id, vision_source_deck_id=deck.id)
    return updated


def _academic_pdf_slides(knobs: dict) -> bool:
    return knobs.get("output_mode") == "template" and knobs.get("enhancement") == "pdf_enhance"


# "Add teaching aids": the slides teach, not only decorate (Razan, 4 December 2026: "colourful but not educational").
EDUCATIONAL_GUIDANCE = (
    "Teach every concept, do not only list it: state the idea in plain words first, then why it matters or what it "
    "is used for, then the source's own example, equation or figure that shows it. Explain each symbol of an "
    "equation the first time it appears, and show a calculation step by step. Keep every equation, calculation, "
    "table and figure of the source. A slide that only names things without explaining them is not finished.")


def visual_progress_ai(figure_id: str) -> bool:
    """A picture or chart this run added (s12p1), not a figure of the source."""
    from .visual_progress import AI_PICTURE
    return bool(AI_PICTURE.match(figure_id))


def keep_content(knobs: dict) -> bool:
    """PDF to Slides "Keep my content, add visuals" (and "Use only my file"): the words are checked against the
    file only, so every point of the source stays on its slide and a new picture is added beside the text, never
    in its place. A picture that "showed" the points replaced them, and a 9 step pipeline became a picture of 4
    boxes (run 6791877c8e82, Razan, 4 December 2026)."""
    academic = (knobs.get("generation_config") or {}).get("academic") or {}
    return _academic_pdf_slides(knobs) and academic.get("verification_level") == "source_only"


def _source_title(run: dict, number: int) -> str:
    """The title of the PDF page that slide `number` was planned from, or "" when the deck was not split."""
    record = run.get("split") or {}
    page = next((p for p, slides in (record.get("became") or {}).items() if number in slides), None)
    source = config.DECKS_DIR / str(record.get("source_deck_id") or "") / "deck.json"
    if page is None or not record.get("source_deck_id") or not source.exists():
        return ""
    original = Deck.model_validate_json(source.read_text(encoding="utf-8"))
    return next((slide.title for slide in original.slides if str(slide.number) == str(page)), "")


def _cover_on_its_own(run: dict, deck: Deck, selected: list[SlideIR]) -> tuple[Deck, SlideIR]:
    """A document's own cover keeps the document's title and only its cover lines. The plan of Razan's
    document titled the cover "The Problem: PDFs vs. Teaching" and put the problem's paragraph under it, where
    the cover showed it nowhere (run 5a81794c7cae, row 481): the title is the PDF page's own, and the lines
    after the cover's become the next slide, under the plan's title."""
    from . import identity

    first = selected[0]
    title = _source_title(run, first.number)
    paragraphs = [paragraph for element in first.elements if element.kind == "text"
                  for paragraph in (element.paragraphs or [Paragraph(text=line) for line in element.text.splitlines()])
                  if paragraph.text.strip()]
    keep = identity.cover_length([" ".join(p.text.split()) for p in paragraphs])
    if not title and keep >= len(paragraphs):
        return deck, first
    cover_title = title or first.title
    cover = first.model_copy(update={"title": cover_title, "figures": [], "elements": [
        SlideElement(id="opening-title", kind="title", text=cover_title),
        *([SlideElement(id="opening-lines", kind="text", text="\n".join(p.text for p in paragraphs[:keep]),
                        paragraphs=paragraphs[:keep])] if keep else []),
        *[element for element in first.elements if element.kind == "notes"]]})
    rest = paragraphs[keep:]
    if not rest:
        slides = [cover if slide.number == first.number else slide for slide in deck.slides]
        updated = deck.model_copy(update={"slides": slides})
        (config.DECKS_DIR / deck.id / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")
        return updated, cover
    # The cover's content becomes a slide of its own after it, and every later slide moves up by one.
    content = first.model_copy(update={"number": first.number + 1, "elements": [
        SlideElement(id="cover-content-title", kind="title", text=first.title),
        SlideElement(id="cover-content", kind="text", text="\n".join(p.text for p in rest), paragraphs=rest)]})
    shifted = [slide.model_copy(update={"number": slide.number + 1}) if slide.number > first.number else slide
               for slide in deck.slides]
    slides = [s for slide in shifted for s in ((cover, content) if slide.number == first.number else (slide,))]
    updated = deck.model_copy(update={"id": uuid.uuid4().hex[:12], "slides": slides})
    shutil.copytree(config.DECKS_DIR / deck.id, config.DECKS_DIR / updated.id)
    (config.DECKS_DIR / updated.id / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")

    def moved(numbers: list[int]) -> list[int]:
        return sorted({n + 1 if n > first.number else n for n in numbers}
                      | ({first.number + 1} if first.number in numbers else set()))

    numbers = moved(run["slides"])
    record = run.get("split") or {"source_deck_id": deck.id, "pages": [],
                                  "became": {str(number): [number] for number in run["slides"]}}
    if record.get("became"):
        record["became"] = {page: moved(nums) for page, nums in record["became"].items()}
        for page in record.get("pages", []):
            page["slides"] = moved(page.get("slides", []))
    with _LOCK:
        run.update(deck_id=updated.id, slides=numbers)
        if record:
            run["split"] = record
        run["slide_input"] = {str(slide.number): slide_input(slide, run["knobs"]["input_mode"])
                              for slide in updated.slides if slide.number in numbers}
        run["progress"]["total"] = run["knobs"]["repeats"] * len(numbers)
    _save(run)
    return updated, cover


def _pdf_title_pages(deck: Deck, numbers: list[int]) -> tuple[bool, dict[int, str]]:
    """Classify original PDF pages before any model can re-title or split them."""
    from . import identity, split

    selected = set(numbers)
    cover = False
    dividers = {}
    for slide in deck.slides:
        if slide.number not in selected:
            continue
        shaped = split.slide_shaped(deck, slide.number)
        if slide.number == 1 and identity.compact_cover(slide, slide_shaped=shaped):
            cover = True
            continue
        subtitle = identity.divider_subtitle(slide, slide_shaped=shaped)
        if subtitle is not None:
            dividers[slide.number] = subtitle
    return cover, dividers


def _opening_slide(run: dict, deck: Deck, *, source_cover: bool = False) -> Deck:
    """Reserve the first slide for a cover while leaving every source page in the lesson."""
    if deck.kind != "pdf":
        return deck
    chosen = set(run["slides"])
    selected = [slide for slide in deck.slides if slide.number in chosen]
    if not selected:
        return deck
    from . import identity, split

    first = selected[0]
    if source_cover or identity.is_cover(first):
        # The document opens with its own cover (title, course, authors, university): a second, generic cover
        # before it repeated the introduction with the project's course (defense PDF, 3 December 2026).
        named = identity.course_code(first)
        header = str(run["knobs"].get("opening_header") or "")
        footer = str(run["knobs"].get("footer_text") or "")
        if named and header and header not in named and footer.startswith(header):
            # The footer names the course the document names, not the one the project was filed under.
            with _LOCK:
                run["knobs"]["footer_text"] = (named + footer[len(header):])[:120]
                run["knobs"]["opening_header"] = named
        if not source_cover:
            deck, first = _cover_on_its_own(run, deck, selected)
        parts = identity.cover_parts(first, keep_all=source_cover)
        with _LOCK:
            run["opening_slide"] = {"number": first.number, "title": parts["title"],
                                    "header": parts["header"] if source_cover else parts["header"] or named or header,
                                    "subtitle": parts["subtitle"],
                                    "own_cover": True}
        return deck
    # An authored first slide can open with content, such as a chapter heading and a quotation.
    # Keep that page in the content flow without inserting a second opening from the file name.
    became = (run.get("split") or {}).get("became") or {}
    if (_academic_pdf_slides(run["knobs"]) and first.number == 1 and first.title
            and (not became or first.number in became.get("1", [])) and split.slide_shaped(deck, first.number)):
        return deck
    title = " ".join((run.get("label") or Path(deck.name).stem or "Lecture").split())[:120]
    header = (run["knobs"].get("opening_header") or
              (run.get("subject_profile") or {}).get("subject_label") or "Lecture")[:120]
    # The first page opens with a byline (course, term, authors) before its content: the byline belongs on the
    # cover, not on the first content slide (run 0a89555df3b7, slide 2, Razan, 5 December 2026).
    byline = identity.byline_elements(first)
    subtitle = "\n".join(" ".join(line.split()) for element in byline for line in element.text.splitlines()
                         if line.strip())
    cover = SlideIR(number=1, title=title, elements=[SlideElement(id="opening-title", kind="title", text=title)])
    numbering = {slide.number: index for index, slide in enumerate(selected, start=2)}
    content = [slide.model_copy(update={"number": numbering[slide.number]}) for slide in selected]
    if byline:
        gone = {element.id for element in byline}
        content[0] = content[0].model_copy(update={"elements": [e for e in content[0].elements if e.id not in gone]})
    updated = deck.model_copy(update={"id": uuid.uuid4().hex[:12], "slides": [cover, *content]})
    from_folder = config.DECKS_DIR / deck.id
    to_folder = config.DECKS_DIR / updated.id
    shutil.copytree(from_folder, to_folder)
    (to_folder / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")

    record = run.get("split") or {"source_deck_id": deck.id, "pages": [], "became": {}}
    became = record.get("became") or {str(n): [n] for n in numbering}
    record["became"] = {page: [numbering[n] for n in numbers if n in numbering] for page, numbers in became.items()}
    for page in record.get("pages", []):
        page["slides"] = [numbering[n] for n in page.get("slides", []) if n in numbering]
    numbers = [slide.number for slide in updated.slides]
    with _LOCK:
        run.update(deck_id=updated.id, slides=numbers, split=record,
                   opening_slide={"number": 1, "title": title, "header": header, "subtitle": subtitle},
                   slide_input={str(slide.number): slide_input(slide, run["knobs"]["input_mode"]) for slide in content})
        run["progress"]["total"] = run["knobs"]["repeats"] * len(numbers)
    _save(run)
    return updated


def _verify_scientific(run: dict, deck: Deck, provider: dict) -> Deck:
    """Hybrid deterministic (SymPy/rules) + multimodal scientific & completeness verification before splitting."""
    from . import scientific_verify

    knobs = run["knobs"]
    if creative_on(knobs) or not (split_on(knobs) or _academic_pdf_slides(knobs)):
        return deck
    with _LOCK:
        run["progress"]["message"] = "Verifying equations, completeness, and scientific accuracy"

    ask = None
    image = None
    if provider["type"] != "mock":
        def ask(system, user, images):
            return _ask(run, provider, run["model"], system, user, images,
                        {**knobs, "temperature": 0.1, "max_tokens": 3000}, {}, None)
        image = lambda slide: _slide_image(deck, slide, 1050)

    updated, audit = scientific_verify.verify_deck(
        deck, run["slides"], ask, image, provider["id"] + ":" + run["model"]
    )
    with _LOCK:
        run["scientific_audit"] = audit
        if updated.id != deck.id:
            run["deck_id"] = updated.id
    _save(run)
    return updated


def _plan_pedagogy(run: dict, deck: Deck, provider: dict) -> dict | None:
    """Phase 2: Subject classification & pedagogical planning between scientific verification and splitting."""
    from . import pedagogical_planner

    knobs = run["knobs"]
    if creative_on(knobs) or not (split_on(knobs) or _academic_pdf_slides(knobs)):
        return None
    with _LOCK:
        run["progress"]["message"] = "Planning subject-aware teaching sequence"
    ask = None
    if provider["type"] != "mock":
        def ask(system, user, context):
            return _ask(run, provider, run["model"], system, user, [],
                        {**knobs, "temperature": 0.2, "max_tokens": 4300 if _academic_pdf_slides(knobs) else 2200}, context, None)
    eff_pres = ((run.get("generation_config") or {}).get("effective_config") or {}).get("presentation") or {}
    eff_out = ((run.get("generation_config") or {}).get("effective_config") or {}).get("output") or {}
    plan = pedagogical_planner.plan_pedagogy(
        deck,
        run["slides"],
        educational_mode=str(eff_pres.get("presentation_mode") or knobs.get("presentation_mode") or knobs.get("educational_mode") or "smart_auto"),
        audience_level=str(eff_pres.get("audience_level") or knobs.get("audience_level") or "university"),
        detail_level=str(eff_pres.get("detail_level") or knobs.get("detail_level") or "balanced"),
        audit=run.get("scientific_audit"),
        ask=ask,
        model=provider["id"] + ":" + run["model"],
        beginner_teaching=_academic_pdf_slides(knobs),
    )
    guidance = pedagogical_planner.author_guidance(plan)
    extra_directives: list[str] = []
    if eff_pres.get("teaching_sequence"):
        extra_directives.append("Follow this teaching sequence: " + " -> ".join(eff_pres["teaching_sequence"][:8]))
    if eff_out.get("knowledge_checks"):
        extra_directives.append("Include a brief formative Knowledge Check question on the final summary slide.")
    if extra_directives:
        guidance = (guidance + "\n" if guidance else "") + "\n".join(extra_directives)
    if plan.get("archetype") == "project_presentation":
        # A defense or a report keeps the authors' words: the lecture guidance asked for teaching steps, and the
        # teaching prose check then failed four slides that kept the authors' sentences (run 2165cfcb578b).
        guidance = "This document presents the authors' own project or study, already as a presentation. Keep its order, its wording, its numbers and its figures. One clear message per slide; do not rewrite it as a lecture, add teaching steps, or explain what the authors did not write. It is shown to an audience, so the visual carries the slide: show the slide's main message and at most four short points of about ten words, in the authors' words, and leave out the rest (code moves it to the speaker notes, word for word; never mention the notes on the slide). Always keep every equation, calculation and table of the page on its slide."
        if keep_content(knobs):
            guidance = guidance.replace(
                "show the slide's main message and at most four short points of about ten words, in the authors' "
                "words, and leave out the rest (code moves it to the speaker notes, word for word; never mention the "
                "notes on the slide). Always keep every equation, calculation and table of the page on its slide.",
                "summarise the page for teaching, in the authors' words: one short lead statement and at most four or "
                "five short points of at most fifteen words, as cards, SmartArt (process for ordered steps, blocks for "
                "parts, timeline, hub, matrix), two_column for a comparison or a callout for one key statement. Never a "
                "chunk of text. Keep EVERY equation, calculation, number and table exactly. A new picture goes beside "
                "the text, never in its place. A page's figures may be on a slide of their own right after it: then do "
                "not describe them again.")
        knobs["_presentation"] = True
    elif _academic_pdf_slides(knobs):
        academic = ((run.get("generation_config") or {}).get("effective_config") or {}).get("academic") or {}
        if academic.get("verification_level") == "source_only":
            guidance += (
                "\nUse the uploaded material as the only source of claims and examples. Organize and "
                "faithfully reword it while preserving its conditions, quantities, equations and conclusions."
            )
        elif academic.get("additional_examples"):
            guidance += (
                "\nUse a brief hypothetical example only where it helps teach the source concept. "
                "Label it Example and keep it distinct from the source's data and conclusions."
            )
    if _academic_pdf_slides(knobs) and not keep_content(knobs) and not knobs.get("_presentation") and (
            (knobs.get("generation_config") or {}).get("academic") or {}).get("additional_examples"):
        guidance += "\n" + EDUCATIONAL_GUIDANCE
    with _LOCK:
        run["pedagogical_plan"] = plan
        if guidance:
            knobs["_pedagogical_guidance"] = guidance
    _save(run)
    return plan


def _attach_edu_visuals(run: dict, deck: Deck, theme: Theme, provider: dict | None = None) -> Deck:
    """Attach audited scientific diagrams to slides with or without a page split."""
    from . import edu_visuals

    knobs = run["knobs"]
    academic_pdf = _academic_pdf_slides(knobs)
    if creative_on(knobs) or knobs.get("enhancement") == "faithful" or not (split_on(knobs) or academic_pdf):
        return deck
    if knobs.get("_presentation"):
        # Lecture teaching diagrams chosen by subject words: the defense slide on the video mode mentions a biology
        # example and was given a drawing of the lungs (run 4e621026d633, slide 5). A presentation gets its visuals
        # from visual_progress (presentation=True).
        return deck
    effective = (run.get("generation_config") or {}).get("effective_config") or {}
    eff_vis = effective.get("visualization") or {}
    use_scientific_plan = academic_pdf and eff_vis.get("visual_mode", "smart_auto") in ("smart_auto", "custom")

    ask = None
    if use_scientific_plan and provider is not None and provider.get("type") != "mock":
        def ask(system: str, user: str) -> str:
            return _ask(run, provider, run["model"], system, user, [],
                        {**knobs, "temperature": 0.1, "max_tokens": 1600}, {"mode": "scientific_visual_plan"}, None).text

    updated, report = edu_visuals.attach_educational_visuals(
        deck,
        theme,
        audit=run.get("scientific_audit"),
        pedagogy=run.get("pedagogical_plan"),
        vis_config=eff_vis,
        selected_slides=[number for number in run["slides"]
                         if number != (run.get("opening_slide") or {}).get("number")
                         and number not in run.get("section_dividers", {})],
        source_verified_visuals=use_scientific_plan,
        visual_ask=ask,
    )
    with _LOCK:
        run["deck_id"] = updated.id
        run["edu_visuals"] = report
        if academic_pdf:
            knobs["_edu_visual_types"] = {entry["figure"]: entry["kind"] for entry in report.get("visuals", [])}
        if report.get("visual_intelligence_plan"):
            run["visual_intelligence_plan"] = report["visual_intelligence_plan"]
    _save(run)
    return updated


def _resolve_generation_config(run: dict, deck: Deck) -> dict:
    """Phase 2.0: Resolve centralized GenerationConfig (user_config + ai_decisions -> effective_config)."""
    from . import generation_config

    knobs = run["knobs"]
    plan = generation_config.recommend_plan(deck, run.get("slides"))
    resolved = generation_config.resolve_config(knobs.get("generation_config"), plan)
    data = resolved.model_dump()
    with _LOCK:
        run["generation_config"] = data
        run["subject_profile"] = {
            "subject": plan.detected_subject,
            "subject_label": plan.subject_label,
            "archetype": plan.document_archetype,
        }
    _save(run)
    return data


def _check_cancelled(run_id: str) -> None:
    if run_id in _CANCELLED:
        raise InterruptedError


_NON_EDU_STOPPER = re.compile(r"^\s*(?:stop[\s.…!]*|pause[\s.…!]*|break[\s.…!]*|end\s+of\s+(?:part|section|lecture)[\s.…!]*)$", re.IGNORECASE)


def _is_non_educational_stopper(slide: SlideIR) -> bool:
    """Return True for standalone non-educational pause/STOP slides (e.g. 'STOP……..') with no real body content."""
    if slide.picture_page or slide.pictures:
        return False
    lines = [t.strip() for t in slide.source_texts(False) if t.strip()]
    title = (slide.title or "").strip()
    if not lines and not title and not slide.figures:
        return True
    header = title or (lines[0] if lines else "")
    if header and _NON_EDU_STOPPER.match(header) and len(lines) <= 2:
        body_words = sum(len(re.findall(r"\w+", t)) for t in lines if t.casefold() != header.casefold())
        if body_words <= 12:
            return True
    return False


def _execute(run: dict, deck: Deck, provider: dict, theme: Theme) -> None:
    from . import identity
    from .pedagogical_planner import lesson_focus

    knobs = run["knobs"]
    started = time.perf_counter()
    raw_deck = deck
    vision_deck = deck
    opening_enabled = deck.kind == "pdf" and not creative_on(knobs) and (split_on(knobs) or _academic_pdf_slides(knobs))
    scanned_source = False
    try:
        _check_cancelled(run["id"])
        _resolve_generation_config(run, deck)
        _check_cancelled(run["id"])
        deck = _recover_figures(run, deck, provider, theme)
        _check_cancelled(run["id"])
        if opening_enabled:
            selected = set(run["slides"])
            source_slides = [slide for slide in deck.slides if slide.number in selected]
            scanned_source = _read_picture_pages(run, deck, source_slides)
            _read_text_pictures(run, deck, source_slides)
        vision_deck = deck
        deck = _verify_scientific(run, deck, provider)
        _check_cancelled(run["id"])
        from . import document_ir
        doc_ir = document_ir.build_document_ir(
            deck, run["slides"], enhancement=knobs.get("enhancement", "pdf_enhance"), audit=run.get("scientific_audit")
        )
        with _LOCK:
            run["document_ir"] = doc_ir.model_dump()
        _plan_pedagogy(run, deck, provider)
        _check_cancelled(run["id"])
        if creative_on(knobs):
            deck = _plan_creative(run, deck, provider)
        elif split_on(knobs) or _academic_pdf_slides(knobs):
            source_cover, source_dividers = (
                _pdf_title_pages(deck, run["slides"]) if _academic_pdf_slides(knobs) else (False, {})
            )
            protected_pages = set(source_dividers)
            if source_cover:
                protected_pages.add(1)
            if split_on(knobs):
                deck = _split_dense(run, deck, provider, theme, protected_pages=protected_pages)
                _check_cancelled(run["id"])
            deck = _opening_slide(run, deck, source_cover=source_cover)
            became = (run.get("split") or {}).get("became") or {}
            run["section_dividers"] = {
                number: subtitle for page, subtitle in source_dividers.items()
                for number in became.get(str(page), [page])
            }
            deck = _attach_edu_visuals(run, deck, theme, provider)
            _check_cancelled(run["id"])
            eff_vis_mode = (((run.get("generation_config") or {}).get("effective_config") or {}).get("visualization") or {}).get("visual_mode", "smart_auto")
            if eff_vis_mode not in ("source_only", "none"):
                deck = _enrich_visual_progression(run, deck, provider, theme)
        _check_cancelled(run["id"])
        slides = [
            slide for slide in deck.slides
            if slide.number in run["slides"] and not _is_non_educational_stopper(slide)
        ]
        if slides and len(slides) != len(run["slides"]):
            with _LOCK:
                run["slides"] = [s.number for s in slides]
        ocr_ran = scanned_source if opening_enabled else _read_picture_pages(run, deck, slides)
        if ocr_ran:
            # Re-classify subject after OCR so scanned Physics/Math/Bio decks get accurate subject labels!
            from . import subject_classifier
            re_cls = subject_classifier.classify(deck, run["slides"])
            with _LOCK:
                run["subject_profile"] = {
                    "subject": re_cls["subject"],
                    "subject_label": re_cls["subject_label"],
                    "archetype": re_cls["archetype"],
                }
        if ocr_ran and knobs.get("thank_you"):
            # The deck's own "Thank You" was a picture with no text when the run began, so it stayed, and
            # the lecture had two (EECE 490 C2, run ebef491c1433, row 316). Read now, it is left out.
            kept = without_closing(deck.slides, run["slides"])
            if kept != run["slides"]:
                with _LOCK:
                    run["slides"] = kept
                slides = [slide for slide in slides if slide.number in kept]
        if not opening_enabled:
            _read_text_pictures(run, deck, slides)
    except InterruptedError:
        _finish(run, provider, started, "cancelled", "Stopped by the user.")
        return
    except Exception as error:  # noqa: BLE001 - a failed plan is a failed run, reported like any other
        run["failure"] = _failure_details(error, "document preparation")
        _finish(run, provider, started, "error", str(error) or type(error).__name__)
        return
    size = knobs["slides_per_call"]
    opening = run.get("opening_slide")
    title_pages = {}
    if opening_enabled:
        visualization = ((run.get("generation_config") or {}).get("effective_config") or {}).get("visualization") or {}
        title_art = _academic_pdf_slides(knobs) and visualization.get("visual_mode") not in ("source_only", "none")
        dividers = run.get("section_dividers", {})
        for slide in slides:
            if opening and slide.number == opening["number"]:
                title_pages[slide.number] = SlideSpec(layout="title", title=opening["title"], title_art=title_art,
                                                     text=opening["header"], subtitle=opening.get("subtitle", ""))
            elif slide.number in dividers:
                title_pages[slide.number] = SlideSpec(layout="title", title=" ".join(slide.title.split()),
                                                     subtitle=dividers[slide.number], title_art=title_art)
            elif not _academic_pdf_slides(knobs) and identity.is_divider(slide):
                title = " ".join(slide.title.split())
                subtitle = next((" ".join(line.split()) for line in slide.source_texts(False)
                                 if " ".join(line.split()) != title), "")
                title_pages[slide.number] = SlideSpec(layout="title", title=title, subtitle=subtitle)
    author_slides = [slide for slide in slides if slide.number not in title_pages]
    batches = [author_slides[i:i + size] for i in range(0, len(author_slides), size)]
    consecutive_errors = 0
    figures = figure_tools.sources(config.DECKS_DIR / deck.id, slides)
    phase = "rendering"
    try:
        if knobs["figure_mode"] == "rebuild" and places_figures(knobs) and figures:
            if model_reads_figures(knobs):
                run["diagrams"] = []          # filled by read_figure, only for the figures the model asks for
            else:
                _rebuild_figures(run, deck, provider, author_slides, figures)
        if replaces_pictures(knobs) and figures and not run.get("diagrams"):
            _sort_pictures(run, deck, provider, author_slides, figures)
        browser_started = time.perf_counter()
        with LayoutChecker() as browser:
            with _LOCK:
                run["browser"] = browser.browser_name if browser.available else browser.reason
                run["browser_start_seconds"] = round(time.perf_counter() - browser_started, 3)
            for repeat in range(1, knobs["repeats"] + 1):
                if knobs["output_mode"] == "lesson":
                    if run["id"] in _CANCELLED:
                        raise InterruptedError
                    process = _process_video if video_on(knobs) else _process_lesson
                    process(run, deck, provider, theme, slides, repeat, browser, figures)
                    _save(run)
                    continue
                for slide in slides:
                    spec = title_pages.get(slide.number)
                    if spec is None:
                        continue
                    numbered, total = footer_numbers(run["slides"], closing=bool(knobs.get("thank_you")))
                    as_cover = bool(opening and slide.number == opening["number"])
                    html = render_slide(spec, theme, numbered[slide.number], total, 1.0, knobs["min_font_px"],
                                        footer=knobs.get("footer_text", ""), template=knobs.get("slide_template", "classic"),
                                        template_css=knobs.get("slide_template_css") or None, font_name=knobs.get("font", ""),
                                        logo=knobs.get("logo", ""), logo_place=knobs.get("logo_place", "none"),
                                        cover_logo=knobs.get("cover_logo", ""), as_cover=as_cover, roles=_academic_pdf_slides(knobs))
                    title_checks, screenshot = run_checks(html, slide.source_texts(False), theme.colors(), knobs, browser, None)
                    _store_result(run, slide, repeat, {
                        "spec": spec.model_dump(),
                        "raw": "",
                        "html": html,
                        "screenshot": screenshot,
                        "checks": [check for check in title_checks if check["name"] in ("colors", "layout")]
                        if _academic_pdf_slides(knobs) else [],
                    }, [])
                for batch in batches:
                    if run["id"] in _CANCELLED:
                        raise InterruptedError
                    numbers = [slide.number for slide in batch]
                    label = f"slide {numbers[0]}" if len(numbers) == 1 else f"slides {numbers[0]} to {numbers[-1]}"
                    with _LOCK:
                        run["progress"]["message"] = (f"Generating {label}"
                                                      + (f", repeat {repeat}" if knobs["repeats"] > 1 else ""))
                    batch_knobs = dict(knobs)
                    if _academic_pdf_slides(knobs) and not knobs.get("_presentation"):
                        batch_knobs["_teaching_focus"] = lesson_focus(run.get("pedagogical_plan"), batch) or (
                            "Assume the learner is new to this topic. Introduce the terms needed for this slide, "
                            "then explain how the result follows from the inputs using the source."
                        )
                    if run.get("scientific_audit"):
                        from . import scientific_verify
                        batch_notes = scientific_verify.notes_for_slides(batch, run["scientific_audit"])
                        if batch_notes:
                            batch_knobs["_scientific_audit_notes"] = batch_notes
                        reg = (run["scientific_audit"] or {}).get("equation_registry")
                        if reg:
                            batch_knobs["_equation_registry"] = reg
                    system, user, images = build_prompt(deck, batch, theme, batch_knobs)
                    context = {"slides": [slide.model_dump() for slide in batch], "theme": theme.colors(),
                               "mode": knobs["output_mode"], "enhancement": knobs["enhancement"],
                               "components": knobs["components"], "include_notes": knobs["include_notes"],
                               "repeat": repeat, "repair": False, "attempt": 0}
                    try:
                        result = _ask(run, provider, run["model"], system, user, images, knobs, context,
                                      _toolbox(run, deck, provider, theme, batch, browser, figures))
                        consecutive_errors = 0
                    except LLMError as error:
                        consecutive_errors += 1
                        for slide in batch:
                            _store_result(run, slide, repeat, None, [], error=error)
                        _save(run)
                        if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                            raise RuntimeError(f"Stopped after {MAX_CONSECUTIVE_ERRORS} failed model calls "
                                               f"in a row. Last error: {error}") from error
                        continue
                    chunks = split_reply(result.text, numbers)
                    # Temporarily pass equation registry on run["knobs"] for locked-equation enforcement in _process_slide.
                    if batch_knobs.get("_equation_registry"):
                        knobs["_equation_registry"] = batch_knobs["_equation_registry"]
                    for position, slide in enumerate(batch):
                        # The tool calls of a call with several slides are counted once, with its first slide.
                        shared = result if position == 0 else dataclasses.replace(result, tool_log=[])
                        _process_slide(run, deck, provider, theme, slide, repeat, chunks.get(slide.number),
                                       shared, 1 / len(batch), browser, figures,
                                       marker_notes(result.text, slide.number, chunks))
                    knobs.pop("_equation_registry", None)
                    _save(run)
        phase = "picture preparation"
        eff_vis_mode_pic = (((run.get("generation_config") or {}).get("effective_config") or {}).get("visualization") or {}).get("visual_mode", "smart_auto")
        if replaces_pictures(knobs) and figures and eff_vis_mode_pic not in ("source_only", "none"):
            _make_pictures(run, deck, slides, theme)
        if creative_on(knobs):
            _make_creative_pictures(run, deck, slides, theme)
        if run.get("scientific_audit") is not None:
            phase = "scientific verification"
            from . import scientific_verify
            all_render_failures = [
                rf for entry in run["results"] for rf in (entry.get("render_failures") or [])
            ]
            all_lock_violations = [
                lv for entry in run["results"] for lv in (entry.get("lock_violations") or [])
            ]
            with _LOCK:
                run["scientific_audit"] = scientific_verify.verify_generated_slides(
                    run["results"],
                    run["scientific_audit"],
                    render_failures=all_render_failures,
                    lock_violations=all_lock_violations,
                    run_dir=_run_dir(run["id"]),
                    page_to_slides=(run.get("split") or {}).get("became"),
                )
                eff_vis = ((run.get("generation_config") or {}).get("effective_config") or {}).get("visualization") or {}
                run["educational_quality"] = scientific_verify.evaluate_educational_quality(
                    run["results"],
                    edu_visuals=run.get("edu_visuals"),
                    pedagogy=run.get("pedagogical_plan"),
                    subject_info=run.get("subject_profile"),
                    vis_config=eff_vis,
                )
                run["scientific_audit"]["educational_quality"] = run["educational_quality"]
                run["quality_score"] = scientific_verify.compute_quality_score(
                    run["scientific_audit"],
                    run["educational_quality"],
                    results=run["results"],
                )
                run["scientific_audit"]["quality_score"] = run["quality_score"]
            # Phase 2.4: Independent Multimodal Quality Review & Bounded Auto-Repair (max 3 attempts/slide)
            phase = "independent review"
            from . import independent_review
            run_folder = _run_dir(run["id"])
            rev_ask = None
            if provider["type"] != "mock":
                def rev_ask(sys_p, usr_p, imgs):
                    return _ask(run, provider, run["model"], sys_p, usr_p, imgs,
                                {**knobs, "temperature": 0.1, "max_tokens": 2400}, {}, None)
            with LayoutChecker() as rev_browser:
                def _render_png(snum: int) -> bytes | None:
                    hp = run_folder / f"s{snum}_r1.html"
                    if not hp.is_file() or not rev_browser.available:
                        return None
                    shot = rev_browser.shoot(hp.read_text(encoding="utf-8"), "() => null", None)
                    return shot[0] if isinstance(shot, tuple) else shot

                prio_pages = ((run.get("document_ir") or {}).get("strategy") or {}).get("multimodal_pages") or []
                review = independent_review.run_independent_review(
                    run["results"],
                    deck,
                    run_folder,
                    ask=rev_ask,
                    source_image=lambda s: _slide_image(deck, s, 900),
                    render_slide_png=_render_png,
                    multimodal_priority_pages=prio_pages,
                    footer_text=knobs.get("footer_text", ""),
                    subject_profile=run.get("subject_profile"),
                )
                repair_rep = None
                repairable = [issue for issue in review["critical_issues"] if issue["slide"] not in title_pages]
                if repairable and provider["type"] != "mock":
                    by_num_slides = {s.number: s for s in author_slides}
                    def _repair_one(snum: int, slide_issues: list[dict], attempt: int) -> dict:
                        sl = by_num_slides.get(snum)
                        if sl is None:
                            return {"resolved": False, "remaining_issues": slide_issues, "regressed": False}
                        before_det = [i for i in independent_review.deterministic_rendered_checks(run["results"], deck, run_folder) if i["slide"] == snum]
                        defect_txt = "\n".join(f"- [{i['kind']}] {i['detail']}" for i in slide_issues)
                        rep_knobs = {**knobs, "input_mode": "both", "_scientific_audit_notes": f"INDEPENDENT REVIEW DEFECTS TO FIX ON SLIDE {snum} (attempt {attempt}):\n{defect_txt}"}
                        sys_p, usr_p, rep_imgs = build_prompt(deck, [sl], theme, rep_knobs)
                        try:
                            rep_res = _ask(run, provider, run["model"], sys_p, usr_p, rep_imgs, rep_knobs, {}, None)
                            rep_chunks = split_reply(rep_res.text, [snum])
                            _process_slide(run, deck, provider, theme, sl, 1, rep_chunks.get(snum, rep_res.text),
                                           rep_res, 1.0, rev_browser, figures, marker_notes(rep_res.text, snum, rep_chunks))
                        except Exception:  # noqa: BLE001
                            return {"resolved": False, "remaining_issues": slide_issues, "regressed": False}
                        after_det = [i for i in independent_review.deterministic_rendered_checks(run["results"], deck, run_folder) if i["slide"] == snum]
                        if len(after_det) > len(before_det):
                            return {"resolved": False, "remaining_issues": after_det, "regressed": True}
                        return {"resolved": len(after_det) == 0, "remaining_issues": after_det, "regressed": False}

                    repair_rep = independent_review.bounded_repair_loop(repairable, _repair_one)
                    if repair_rep["total_repair_attempts"] > 0:
                        with _LOCK:
                            run["scientific_audit"] = scientific_verify.verify_generated_slides(
                                run["results"],
                                run["scientific_audit"],
                                run_dir=run_folder,
                                page_to_slides=(run.get("split") or {}).get("became"),
                            )
                            run["quality_score"] = scientific_verify.compute_quality_score(
                                run["scientific_audit"], run.get("educational_quality"), results=run["results"]
                            )
                            run["scientific_audit"]["quality_score"] = run["quality_score"]

            unresolved_crit = review["critical_issues"]
            if repair_rep:
                unresolved_crit = [issue for issue in unresolved_crit if issue["slide"] in title_pages]
                unresolved_crit += repair_rep["unresolved_critical_issues"]
            effective_rev = {**review, "critical_issues": unresolved_crit}
            with _LOCK:
                run["quality_score"] = scientific_verify.compute_quality_score(
                    run["scientific_audit"],
                    run.get("educational_quality"),
                    results=run["results"],
                    independent_review=effective_rev,
                )
                run["scientific_audit"]["quality_score"] = run["quality_score"]
            needs_rev = bool(unresolved_crit or run["scientific_audit"].get("needs_review") or not run["quality_score"].get("passed", True))
            actionable = list(repair_rep["actionable_errors"] if repair_rep else review["actionable_errors"])
            for failed in run["quality_score"]["slide_check_failures"]:
                message = f"Slide {failed['slide']}: {failed['summary']}"
                if message not in actionable:
                    actionable.append(message)
            for hf in (run["scientific_audit"].get("hard_failures") or []):
                msg_hf = f"{hf.get('kind')}: {hf.get('detail')}"
                if msg_hf not in actionable:
                    actionable.append(msg_hf)
            with _LOCK:
                run["independent_review"] = review
                if repair_rep:
                    run["repair_report"] = repair_rep
                run["needs_review"] = needs_rev
                run["delivery_status"] = "degraded" if needs_rev else "success"
                run["actionable_errors"] = actionable

            # Phase 2.4 + Academic Verification Engine: extract claims & equations, retrieve real external evidence (if enabled),
            # persist academic_verification.json for the Presentation Editor's Academic Review Center.
            phase = "academic verification"
            from . import academic_verify
            eff_acad = ((run.get("generation_config") or {}).get("effective_config") or {}).get("academic") or {}
            if ((run.get("pedagogical_plan") or {}).get("archetype") == "project_presentation"
                    or (run.get("subject_profile") or {}).get("archetype") == "project_presentation"):
                # The project's own records are the evidence for its results: a search by keywords gave the
                # defense deck "Harry - yer a wizard" and rice technology (3 December 2026).
                eff_acad = {**eff_acad, "external_evidence_retrieval": False}
            def _acad_progress(msg: str) -> None:
                with _LOCK:
                    run["progress"]["message"] = msg
            acad_ask = None
            if provider["type"] != "mock" and eff_acad.get("verification_level") != "source_only":
                def acad_ask(system_prompt: str, user_prompt: str) -> str:
                    return _ask(
                        run,
                        provider,
                        run["model"],
                        system_prompt,
                        user_prompt,
                        [],
                        {**knobs, "temperature": 0.0, "max_tokens": 3000},
                        {},
                        None,
                    ).text
            acad_report = academic_verify.run_academic_verification(
                deck,
                run["results"],
                eff_acad,
                audit=run.get("scientific_audit"),
                progress_cb=_acad_progress,
                ask=acad_ask,
                source_deck=raw_deck,
                page_to_slides=(run.get("split") or {}).get("became"),
                document_ir=run.get("document_ir"),
                collect_slide_sources=_academic_pdf_slides(knobs),
            )
            from . import academic_sources
            academic_sources.keep_relevant_references(acad_report.get("items") or [], deck)
            academic_verify.save_verification(run_folder, acad_report)
            with _LOCK:
                run["academic_verification_summary"] = acad_report["summary"]

            phase = "diagnostic export"
            scientific_verify.write_debug_artifacts(
                run_folder,
                raw_deck=raw_deck,
                vision_deck=vision_deck,
                audit=run["scientific_audit"],
                split_record=run.get("split"),
                results=run["results"],
                educational_quality=run.get("educational_quality"),
                generation_config_record=run.get("generation_config"),
            )
            dbg_dir = run_folder / "debug"
            dbg_dir.mkdir(exist_ok=True)
            if run.get("document_ir"):
                (dbg_dir / "02b_document_ir.json").write_text(json.dumps(run["document_ir"], indent=2, ensure_ascii=False), encoding="utf-8")
            (dbg_dir / "10_independent_review.json").write_text(
                json.dumps({"review": review, "repair": repair_rep, "delivery_status": run["delivery_status"], "actionable_errors": actionable}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        status, message = "done", ""
    except InterruptedError:
        status, message = "cancelled", "Stopped by the user."
    except Exception as error:  # noqa: BLE001 - report every failure to the UI instead of dying silently
        run["failure"] = _failure_details(error, phase)
        status, message = "error", str(error) or type(error).__name__
    _finish(run, provider, started, status, message)


def _finish(run: dict, provider: dict, started: float, status: str, message: str) -> None:
    with _LOCK:
        run["status"] = status
        run["error"] = message
        run["progress"]["message"] = "Finished" if status == "done" else message
        try:
            run["summary"] = summarise(run, provider, time.perf_counter() - started)
        except Exception as error:
            run.setdefault("failure", _failure_details(error, "run summary"))
            if status == "done":
                run.update(status="error", error="The run could not finish its summary.")
                run["progress"]["message"] = run["error"]
    _save(run)
    _CANCELLED.discard(run["id"])


def summarise(run: dict, provider: dict, wall_seconds: float) -> dict:
    results = run["results"]
    checks: dict[str, dict[str, int]] = {}
    for entry in results:
        for check in entry["checks"]:
            bucket = checks.setdefault(check["name"], {"label": check["label"], "pass": 0, "fail": 0,
                                                       "warn": 0, "skipped": 0})
            bucket[check["status"]] = bucket.get(check["status"], 0) + 1
    figure_step = diagrams.summary(run.get("diagrams") or [])
    sorting = diagrams.summary(run.get("picture_reads") or [])
    # The figure reading calls are part of the run, so their tokens are part of its cost.
    # Creative slides: the planning call is part of the run too.
    planning = (run.get("creative") or {}).get("plan") or {}
    pedagogy = run.get("pedagogical_plan") or {}
    visual = run.get("vision_figures") or {}
    audit = run.get("scientific_audit") or {}
    split_plan = run.get("split") or {}
    progress_plan = run.get("visual_progress") or {}
    plan_calls = (visual.get("calls", 0) + int(audit.get("calls") or 0)
                  + sum(page.get("calls", 0) for page in split_plan.get("pages", []))
                  + (1 if progress_plan.get("input_tokens") else 0)
                  + int(pedagogy.get("calls") or 0))
    input_tokens = (sum(entry["input_tokens"] for entry in results) + figure_step["input_tokens"]
                    + sorting["input_tokens"] + int(planning.get("input_tokens") or 0)
                    + visual.get("input_tokens", 0) + int(audit.get("input_tokens") or 0)
                    + split_plan.get("input_tokens", 0)
                    + int(progress_plan.get("input_tokens") or 0)
                    + int(pedagogy.get("input_tokens") or 0))
    output_tokens = (sum(entry["output_tokens"] for entry in results) + figure_step["output_tokens"]
                     + sorting["output_tokens"] + int(planning.get("output_tokens") or 0)
                     + visual.get("output_tokens", 0) + int(audit.get("output_tokens") or 0)
                     + split_plan.get("output_tokens", 0)
                     + int(progress_plan.get("output_tokens") or 0)
                     + int(pedagogy.get("output_tokens") or 0))
    passed = sum(1 for entry in results if entry["status"] == "pass")
    money = cost_fields(provider, run["model"], input_tokens, output_tokens, passed)
    pictures = run.get("pictures")
    if pictures and pictures.get("cost") and money["cost"] is not None:
        money["cost"] = round(money["cost"] + pictures["cost"], 6)      # AI pictures are paid per picture
    if run.get("extra_cost") and money["cost"] is not None:
        money["cost"] = round(money["cost"] + run["extra_cost"], 6)     # calls on another model (the visual director)

    consistency: dict[str, float] = {}
    by_slide: dict[int, list[dict]] = {}
    for entry in results:
        by_slide.setdefault(entry["slide"], []).append(entry)
    for number, entries in by_slide.items():
        texts = [entry["text"] for entry in entries if entry["has_html"]]
        if len(texts) > 1:
            ratios = [difflib.SequenceMatcher(None, a, b).ratio() for a, b in combinations(texts, 2)]
            consistency[str(number)] = round(sum(ratios) / len(ratios), 4)

    error_types: dict[str, dict] = {}
    found = [entry["error_type"] for entry in results if entry.get("error_type")]
    found += [kind for entry in results for attempt in entry["attempts"] for kind in attempt.get("errors", [])]
    found += ["diagram_fallback" for record in run.get("diagrams") or [] if record["status"] == "fallback"]
    for kind in found:
        bucket = error_types.setdefault(kind, {"label": errors.LABELS.get(kind, kind), "count": 0})
        bucket["count"] += 1

    scores = [check["closeness"]["score"] for entry in results for check in entry["checks"]
              if check.get("closeness")]

    attempts = [attempt for entry in results for attempt in entry["attempts"]]
    firsts = [attempt["first_token"] for attempt in attempts if attempt.get("first_token") is not None]
    generation = sum(attempt["generation"] for attempt in attempts if attempt.get("generation"))
    generated = sum(attempt["output_tokens"] for attempt in attempts if attempt.get("generation"))
    tool = {key: round(sum((entry.get("timings") or {}).get(key, 0) for entry in results), 2) for key in TOOL_STEPS}
    tool_calls = [call for attempt in attempts for call in attempt.get("tool_calls") or []]
    # Figures read by the read_figure tool are already inside the time of the call that asked for them.
    figure_seconds = 0.0 if model_reads_figures(run.get("knobs") or {}) else figure_step["seconds"]
    model_seconds = round(sum(entry["latency"] for entry in results) + figure_seconds, 2)
    browser_start = run.get("browser_start_seconds") or 0.0

    return {
        # Where the time went. "other" is what is left: saving files, waiting between retries and so on.
        "first_token_mean": round(sum(firsts) / len(firsts), 3) if firsts else None,
        "tokens_per_second": round(generated / generation, 1) if generation else None,
        "render_seconds": tool["render"], "browser_seconds": tool["browser"], "check_seconds": tool["checks"],
        "browser_start_seconds": browser_start,
        "other_seconds": round(max(0.0, wall_seconds - model_seconds - sum(tool.values()) - browser_start), 2),
        "deck_read_seconds": run.get("deck_read_seconds"),
        "tokens_estimated": any(attempt.get("usage_estimated") for attempt in attempts),
        "slides": len(results), "passed": passed,
        "failed": sum(1 for entry in results if entry["status"] == "fail"),
        "errors": sum(1 for entry in results if entry["status"] == "error"),
        "checks": checks,
        # Failed calls and unusable replies by type, across every attempt (see errors.py).
        "error_types": error_types,
        "input_tokens": input_tokens, "output_tokens": output_tokens,
        "calls": sum(entry["calls"] for entry in results)
                 + sum(1 for record in run.get("diagrams") or [] if record["input_tokens"])
                 + int(planning.get("calls") or 0) + plan_calls,
        # Creative slides: how the plan went, and how many lines of the deck are on a new slide.
        "creative": ({"slides": len(results), "lines": len((run.get("creative") or {}).get("lines") or []),
                      "placed": sum(1 for line in (run.get("creative") or {}).get("lines") or [] if line.get("new")),
                      "fallback": bool(planning.get("fallback"))} if run.get("creative") else None),
        # The figure step (figure mode "rebuild"): figures rebuilt, kept, put back, and its own tokens.
        "diagrams": figure_step if run.get("diagrams") else None,
        # AI pictures: photos and drawings sent to the image model, made, failed, and what they cost.
        "pictures": pictures,
        "retries": sum(a["retries"] for entry in results for a in entry["attempts"]),
        "model_seconds": model_seconds,
        "wall_seconds": round(wall_seconds, 2),
        **money,
        "consistency": consistency,
        "consistency_mean": round(sum(consistency.values()) / len(consistency), 4) if consistency else None,
        # How near the output is to the source, from 0 to 1. Sits beside pass or fail (checks/closeness.py).
        "closeness_mean": round(sum(scores) / len(scores), 4) if scores else None,
        # Long lessons: how many parts, replies cut off, what the repairs cost, and repairs whose
        # failing section fell past the cut of the previous plan (lesson repair input "full").
        "lesson_parts": sum(len(entry.get("parts") or []) for entry in results),
        "truncated_calls": sum(1 for attempt in attempts if attempt.get("truncated")),
        "repair_input_tokens": sum(attempt["input_tokens"] for attempt in attempts if attempt["kind"] == "repair"),
        "repairs_with_hidden_sections": sum(1 for attempt in attempts if attempt.get("hidden_sections")),
        # Use tools: model requests (a call with tools is several), and the tool calls by name.
        "model_requests": plan_calls + sum(attempt.get("rounds") or 1 for attempt in attempts
                              if attempt["kind"] in ("generate", "repair") and attempt.get("input_tokens")),
        "tool_calls": len(tool_calls),
        "tool_calls_by_name": {name: sum(1 for call in tool_calls if call["name"] == name) for name in tool_defs.NAMES},
        "tool_errors": sum(1 for call in tool_calls if call.get("error")),
        "tool_seconds": round(sum(call.get("seconds", 0) for call in tool_calls), 2),
    }
