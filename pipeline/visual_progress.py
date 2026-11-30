"""Deck-memory progressive visual planner for PDF-to-Slides.

When a dense technical PDF (such as a circuit analysis or worked derivation) is split into many slides,
the original source schematic only lands on the first slide, leaving later step/calculation slides
completely text-only.

This module reviews the WHOLE ordered split deck in one LLM call with sequential slide-to-slide memory:
- Tracks which source figure (e.g. original amplifier schematic, small-signal T-model) is active and
  what values or circuit changes were established on previous slides;
- Suggests an explanatory visual for each figure-less slide explaining WHAT CHANGED on that slide:
  * "annotate": keeps the crisp original figure intact and overlays a themed "What Changed" header
    and color-coded memory vs. newly-solved value badges;
  * "edit_image": sends the original figure PNG as reference to the image model (images.generate)
    to create a clean modified diagram showing the physical/topological change (with automatic
    fallback to "annotate" if image generation fails or exceeds budget).
"""
from __future__ import annotations

import io
import json
import re
import textwrap
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageFont

from . import config, images as image_gen, replies
from .llm import LLMError, LLMResult
from .schemas import Deck, Figure, SlideIR, Theme

MAX_SLIDES = 24
MAX_AI_IMAGES = 5
MAX_CALLOUTS = 6

PLAN_SYSTEM = """You are an autonomous visual & illustration director reviewing a complete ordered slide deck
derived from a lecture PDF. Some slides already have a source figure (circuit schematic, model, chart, or photo).
Other slides explain concepts, analogies, calculations, or circuit transformations with NO figure yet.

Walk through the slides in order from slide 1 to the end, keeping MEMORY of:
1. Which reference figure from earlier slides is currently being analyzed or transformed;
2. What node voltages, currents, parameters, or circuit modifications were already solved on prior slides;
3. What NEW change, calculation, or concept happens on the current slide and how it connects to the next slide.

For every slide that currently has NO figure (unless it is a pure cover/divider), AUTONOMOUSLY decide the best visual:
- "mode": "annotate" when an earlier reference figure applies and this slide solves or verifies values on it
  (carry forward 1-2 key prior values with "is_new": false, and highlight NEW values solved on THIS slide
  with "is_new": true).
- "mode": "edit_image" when an earlier reference figure physically or topologically changes on this slide
  (for example: opening a coupling capacitor for DC analysis, shorting capacitors and grounding VCC for AC
  small-signal analysis, or illustrating DC+AC superposition). Provide a concise "image_prompt" describing
  how to modify the original reference figure cleanly on a pure white background.
- "mode": "illustrate" ONLY when the slide teaches a physical/conceptual system, analogy, or real-world
  phenomenon where NO earlier schematic applies and a text-free illustration genuinely helps intuition.
  NEVER use "illustrate" on pure mathematics, probability, integral, algebra, or derivation calculation slides
  (return "mode": "none" for pure math/equation steps so equations stay clean and uncluttered!).
- "mode": "none" when the slide is pure math/equations, already dense, or a decorative visual would add no value.

Rules:
- Only use exact numbers, labels, and facts that appear in the deck's slides. Never invent values.
- Only reference a "source_figure" ID that exists in the provided Reference Figures list (or "" for illustrate).
- Keep "change_summary" under 90 characters (plain text using Unicode symbols like rπ, β, α, Ω, ≈, ≠, →).
- Keep each callout "label" under 18 chars and "value" under 22 chars; at most 5 callouts per slide.

Reply with one JSON object and nothing else:
{
  "visuals": [
    {
      "slide": 2,
      "source_figure": "s1f1",
      "mode": "annotate",
      "change_summary": "DC bias solved: VE = 0.66V, IE = 0.66mA, VOUT(DC) = 8.5V (Active)",
      "callouts": [
        {"label": "VB (prev)", "value": "1.36V", "is_new": false},
        {"label": "VE", "value": "0.66V", "is_new": true},
        {"label": "VOUT(DC)", "value": "8.5V", "is_new": true}
      ],
      "image_prompt": ""
    },
    {
      "slide": 3,
      "source_figure": "",
      "mode": "illustrate",
      "change_summary": "Visual analogy of one-way non-reciprocal current flow",
      "callouts": [],
      "image_prompt": "Minimalist flat vector illustration of a sleek one-way valve regulating glowing current flow"
    }
  ]
}"""

Ask = Callable[[str, str, dict], LLMResult]


def _hex_rgb(color: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    raw = str(color or "").lstrip("#")
    if len(raw) == 6:
        try:
            return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
        except ValueError:
            pass
    return fallback


def _tint(rgb: tuple[int, int, int], weight: float) -> tuple[int, int, int]:
    return tuple(int(255 * (1 - weight) + c * weight) for c in rgb)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
        if bold
        else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
    )
    for name in candidates:
        for base in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"), Path(".")):
            path = base / name
            if path.exists():
                try:
                    return ImageFont.truetype(str(path), size)
                except OSError:
                    continue
    return ImageFont.load_default()


def _pretty_math(text: str) -> str:
    """Turn plain ASCII math shorthands from LLM JSON into crisp Unicode for diagram headers/chips."""
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    s = re.sub(r"\br_pi\b", "rπ", s, flags=re.I)
    s = re.sub(r"\br_e\b", "re", s)
    s = re.sub(r"\bg_m\b", "gm", s)
    s = re.sub(r"\bbeta\b", "β", s)
    s = re.sub(r"\balpha\b", "α", s)
    s = re.sub(r"\bomega\b", "ω", s)
    s = re.sub(r"\bapprox\b", "≈", s)
    s = s.replace("!=", "≠").replace("->", "→").replace("=>", "⇒")
    return s


def render_annotated_figure(
    ref_png: bytes,
    change_summary: str,
    callouts: list[dict],
    theme: Theme,
) -> tuple[bytes, int, int]:
    """Compose a crisp, high-DPI progressive visual keeping the original schematic intact,
    framed by a themed 'What Changed' header and color-coded memory vs. new-value callout chips."""
    primary = _hex_rgb(theme.primary, (11, 110, 133))
    accent = _hex_rgb(theme.accent, (79, 158, 175))
    ink = _hex_rgb(theme.text, (20, 24, 31))
    soft_primary = _tint(primary, 0.10)
    soft_muted = (242, 244, 247)
    border_muted = (205, 212, 220)

    with Image.open(io.BytesIO(ref_png)) as src:
        base = src.convert("RGBA")
        white_bg = Image.new("RGBA", base.size, (255, 255, 255, 255))
        white_bg.alpha_composite(base)
        fig = white_bg.convert("RGB")

    # Normalize working canvas width to ~960px for crisp typography without shrinking the schematic.
    canvas_w = max(840, min(1120, fig.width + 64))
    max_fig_w = canvas_w - 56
    max_fig_h = 460
    scale = min(max_fig_w / max(fig.width, 1), max_fig_h / max(fig.height, 1), 1.6)
    new_w = max(1, round(fig.width * scale))
    new_h = max(1, round(fig.height * scale))
    if (new_w, new_h) != fig.size:
        fig = fig.resize((new_w, new_h), Image.Resampling.LANCZOS)

    f_tag = _font(16, bold=True)
    f_head = _font(22, bold=True)
    f_lbl = _font(15, bold=False)
    f_val = _font(21, bold=True)

    summary_lines = textwrap.wrap(_pretty_math(change_summary) or "Step update", width=54)[:2]
    header_h = 34 + len(summary_lines) * 28 + 14

    chips = [c for c in callouts[:MAX_CALLOUTS] if c.get("label") or c.get("value")]
    cols = min(len(chips), 3) if chips else 0
    rows = (len(chips) + cols - 1) // cols if cols else 0
    chip_h = 68
    chip_gap = 14
    footer_h = (rows * chip_h + max(0, rows - 1) * chip_gap + 28) if rows else 18

    canvas_h = header_h + new_h + 36 + footer_h
    canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    # Outer subtle frame
    draw.rounded_rectangle((2, 2, canvas_w - 3, canvas_h - 3), radius=16, outline=border_muted, width=2)

    # Header bar
    draw.rounded_rectangle((2, 2, canvas_w - 3, header_h), radius=14, fill=primary)
    draw.rectangle((2, header_h - 14, canvas_w - 3, header_h), fill=primary)
    draw.text((22, 12), "WHAT CHANGED ON THIS STEP", fill=_tint(accent, 0.35), font=f_tag)
    y = 36
    for line in summary_lines:
        draw.text((22, y), line, fill=(255, 255, 255), font=f_head)
        y += 28

    # Original schematic placed cleanly in the center
    fig_x = (canvas_w - new_w) // 2
    fig_y = header_h + 18
    canvas.paste(fig, (fig_x, fig_y))

    # Color-coded callout chips along the bottom (carried-over memory vs newly solved on this slide)
    if chips and cols:
        grid_y = fig_y + new_h + 22
        pad_x = 24
        chip_w = (canvas_w - 2 * pad_x - (cols - 1) * chip_gap) // cols
        for idx, chip in enumerate(chips):
            r, c = divmod(idx, cols)
            x0 = pad_x + c * (chip_w + chip_gap)
            y0 = grid_y + r * (chip_h + chip_gap)
            x1, y1 = x0 + chip_w, y0 + chip_h
            is_new = bool(chip.get("is_new", True))
            bg = soft_primary if is_new else soft_muted
            bdr = accent if is_new else border_muted
            draw.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=bg, outline=bdr, width=2)
            # Left accent bar for newly computed values
            if is_new:
                draw.rounded_rectangle((x0, y0, x0 + 7, y1), radius=4, fill=primary)
            lbl = _pretty_math(chip.get("label") or "")[:22]
            val = _pretty_math(chip.get("value") or "")[:24]
            draw.text((x0 + 16, y0 + 10), lbl, fill=primary if is_new else (90, 100, 112), font=f_lbl)
            draw.text((x0 + 16, y0 + 32), val, fill=ink, font=f_val)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue(), canvas_w, canvas_h


def parse_plan(text: str, valid_slides: set[int], valid_figures: set[str]) -> list[dict]:
    """Parse {"visuals": [...]} from the visual-progression planner."""
    try:
        data, _ = replies.read_object(text)
    except (ValueError, json.JSONDecodeError):
        return []
    rows = data.get("visuals") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict] = []
    seen: set[int] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        num = row.get("slide")
        if type(num) is not int or num not in valid_slides or num in seen:
            continue
        mode = str(row.get("mode") or "none").strip().lower()
        if mode not in ("annotate", "edit_image", "illustrate", "none"):
            mode = "annotate"
        if mode == "none":
            continue
        src_fig = str(row.get("source_figure") or "").strip()
        if src_fig and src_fig not in valid_figures:
            src_fig = ""
        summary = " ".join(str(row.get("change_summary") or "").split())[:100]
        raw_callouts = row.get("callouts") if isinstance(row.get("callouts"), list) else []
        callouts = []
        for item in raw_callouts[:MAX_CALLOUTS]:
            if not isinstance(item, dict):
                continue
            lbl = " ".join(str(item.get("label") or "").split())[:24]
            val = " ".join(str(item.get("value") or "").split())[:26]
            if lbl or val:
                callouts.append({"label": lbl, "value": val, "is_new": item.get("is_new", True) is not False})
        prompt = " ".join(str(row.get("image_prompt") or "").split())[:400]
        if not src_fig and mode == "annotate":
            continue
        if mode in ("edit_image", "illustrate") and not prompt:
            mode = "annotate" if src_fig else "none"
            if mode == "none":
                continue
        seen.add(num)
        out.append({
            "slide": num,
            "source_figure": src_fig,
            "mode": mode,
            "change_summary": summary,
            "callouts": callouts,
            "image_prompt": prompt,
        })
    return out


def _deck_summary(deck: Deck) -> tuple[str, dict[str, tuple[int, Figure]], set[int]]:
    """Build the full ordered deck text + reference figures map + slides lacking figures."""
    refs: dict[str, tuple[int, Figure]] = {}
    missing_slides: set[int] = set()
    blocks: list[str] = []
    for slide in deck.slides[:MAX_SLIDES]:
        own = [f for f in slide.figures if not f.cover and not f.logo and not f.slot]
        for fig in own:
            # Only real raster circuits, diagrams, charts, or photos serve as visual references (never equation crops or SVGs).
            if fig.vision_kind not in ("calculation", "edu_visual") and not fig.file.lower().endswith(".svg"):
                refs[fig.id] = (slide.number, fig)
        lines = [line for line in slide.source_texts(False) if line.strip()][:10]
        if not own and lines:
            missing_slides.add(slide.number)
        fig_str = ", ".join(f"{f.id} ({f.vision_kind or 'figure'}: {f.vision_name or f.file})" for f in own) or "NONE"
        body = "\n".join(f"  - {line[:180]}" for line in lines) or "  (no text)"
        blocks.append(f"Slide {slide.number}: {slide.title or '(untitled)'}\n  Figures: {fig_str}\n{body}")
    ref_lines = [
        f"- {fid} (from slide {snum}, kind={fig.vision_kind or 'figure'}): {fig.vision_name or fig.vision_caption or fig.file}"
        for fid, (snum, fig) in refs.items()
    ]
    user = (
        "Reference Figures available in this deck:\n"
        + ("\n".join(ref_lines) if ref_lines else "(none)")
        + "\n\nOrdered slides (plan explanatory visuals ONLY for slides currently showing Figures: NONE):\n\n"
        + "\n\n".join(blocks)
    )
    return user, refs, missing_slides


def enrich(
    deck: Deck,
    theme: Theme,
    ask: Ask,
    image_provider: dict | None = None,
    image_model: str = "",
) -> tuple[Deck, dict]:
    """Plan and generate progressive explanatory visuals for figure-less slides using whole-deck memory.
    Modifies the deck's folder in place (writing figure PNGs and updated deck.json) and returns (deck, report)."""
    report = {
        "planned": 0,
        "annotated": 0,
        "edited": 0,
        "illustrated": 0,
        "fallbacks": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost": 0.0,
        "slides": [],
        "error": "",
    }
    user, refs, missing_slides = _deck_summary(deck)
    if not missing_slides:
        return deck, report
    context = {"mode": "visual_progress", "slides": sorted(missing_slides), "figures": list(refs)}
    try:
        result = ask(PLAN_SYSTEM, user, context)
    except LLMError as error:
        report["error"] = str(error)[:300]
        return deck, report
    report["input_tokens"] += result.input_tokens
    report["output_tokens"] += result.output_tokens
    plan = parse_plan(result.text, missing_slides, set(refs))
    report["planned"] = len(plan)
    if not plan:
        return deck, report

    folder = config.DECKS_DIR / deck.id
    folder.mkdir(parents=True, exist_ok=True)
    slide_by_num = {s.number: s for s in deck.slides}
    ai_images_used = 0
    changed = False

    for entry in plan:
        slide = slide_by_num.get(entry["slide"])
        if slide is None or slide.figures:
            continue
        ref_fig = refs[entry["source_figure"]][1] if entry["source_figure"] in refs else None
        ref_png: bytes | None = None
        if ref_fig is not None:
            ref_path = folder / ref_fig.file
            if ref_path.exists():
                ref_png = ref_path.read_bytes()

        png: bytes | None = None
        width = height = 0
        used_mode = entry["mode"]

        if used_mode == "edit_image" and image_provider and image_model and ai_images_used < MAX_AI_IMAGES:
            try:
                prompt = (
                    f"{entry['image_prompt']} Keep a clean pure white background, sharp high-contrast lines, "
                    "and legible engineering diagram style matching the reference."
                )
                generated = image_gen.generate(image_provider, image_model, prompt, ref_png)
                png, width, height = generated.png, generated.width, generated.height
                ai_images_used += 1
                report["edited"] += 1
                report["cost"] = round(report["cost"] + (generated.cost or 0.0), 6)
            except (LLMError, OSError):
                report["fallbacks"] += 1
                used_mode = "annotate"
        elif used_mode == "illustrate" and image_provider and image_model and ai_images_used < MAX_AI_IMAGES:
            try:
                prompt = image_gen.plain_background(
                    image_gen.creative_prompt(slide.title, entry["image_prompt"], "flat", "", theme.colors()),
                    True,
                )
                generated = image_gen.generate(image_provider, image_model, prompt, None)
                png, width, height = generated.png, generated.width, generated.height
                ai_images_used += 1
                report["illustrated"] += 1
                report["cost"] = round(report["cost"] + (generated.cost or 0.0), 6)
            except (LLMError, OSError):
                report["fallbacks"] += 1
                used_mode = "annotate"

        if png is None:
            if ref_png is None:
                continue
            png, width, height = render_annotated_figure(
                ref_png,
                entry["change_summary"] or slide.title,
                entry["callouts"],
                theme,
            )
            used_mode = "annotate"
            report["annotated"] += 1

        fig_id = f"s{slide.number}p1"
        file_name = f"figure_{fig_id}.png"
        (folder / file_name).write_bytes(png)
        slide.figures.append(Figure(
            id=fig_id,
            file=file_name,
            width=width,
            height=height,
            drawn=True,
            vision_kind="illustration" if used_mode == "illustrate"
                        else (ref_fig.vision_kind if ref_fig and ref_fig.vision_kind else "circuit"),
            vision_name=entry["change_summary"] or f"Visual for {slide.title}",
            vision_place="right",
        ))
        report["slides"].append({"slide": slide.number, "figure": fig_id, "mode": used_mode,
                                 "source_figure": entry["source_figure"], "summary": entry["change_summary"]})
        changed = True

    if changed:
        (folder / "deck.json").write_text(deck.model_dump_json(), encoding="utf-8")
    return deck, report
