"""Suggest a slide look from the figures and typography of a finished project."""

import base64
import io
from typing import Any, cast

from PIL import Image

from app.schemas.editor import FigureOut, SlideLookSuggestion
from pipeline import edits, palettes, templates
from pipeline.checks.layout import LayoutChecker, check_layout
from pipeline.render import fit_scales, render_slide
from pipeline.schemas import SlideSpec, Theme

SERIF_FONTS = {"Source Serif 4", "Merriweather"}
TECHNICAL_FIGURES = {"circuit", "chart", "calculation"}


def _has_white_margin(src: str) -> bool:
    try:
        with Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1], validate=True))) as image:
            image.thumbnail((96, 96))
            rgba = image.convert("RGBA")
    except (OSError, ValueError, IndexError):
        return False
    width, height = rgba.size
    edge = [(x, 0) for x in range(width)] + [(x, height - 1) for x in range(width)]
    edge += [(0, y) for y in range(1, height - 1)] + [(width - 1, y) for y in range(1, height - 1)]
    pixels = (cast(tuple[int, int, int, int], rgba.getpixel(xy)) for xy in edge)
    pale = sum(1 for r, g, b, alpha in pixels if alpha >= 245 and min(r, g, b) >= 228)
    return width >= 16 and height >= 16 and pale >= 0.70 * len(edge)


def suggest(
    state: dict[str, Any], figures: list[FigureOut], sources: dict[str, Any]
) -> SlideLookSuggestion | None:
    knobs = state.get("knobs") or {}
    if knobs.get("output_mode") != "template":
        return None
    entries = [
        e for e in state.get("results") or [] if e.get("repeat", 1) == 1 and not e.get("deleted")
    ]
    placed = {key for e in entries for key in (e.get("spec") or {}).get("figures") or []}
    originals = {
        figure.id
        for figure in figures
        if figure.id in placed
        and not figure.slot
        and any(v.key == "original" and v.on_page for v in figure.versions)
    }
    if not originals:
        return None

    theme = Theme.model_validate(state["theme"])
    on_page = [sources[key] for key in originals if key in sources]
    contrast_mismatch = palettes.contrast("#FFFFFF", theme.background) >= 3 and any(
        key in sources and _has_white_margin(sources[key].get("src", ""))
        for key in sorted(originals - {f.id for f in figures if "original" in f.backgrounds})[:12]
    )
    font = knobs.get("font") or "Inter"
    change_font = font in SERIF_FONTS and (
        contrast_mismatch
        or any(source.get("vision_kind") in TECHNICAL_FIGURES for source in on_page)
    )
    if not contrast_mismatch and not change_font:
        return None

    template = templates.DEFAULT
    reasons = []
    if contrast_mismatch:
        primary = next(
            (
                color
                for color in (theme.primary, theme.background, "#173452")
                if palettes.contrast(color, "#FFFFFF") >= 4.5
            ),
            "#173452",
        )
        accents = (theme.accent, "#9DBAD7")
        light_themes = (
            Theme(primary=primary, accent=accent, background="#FFFFFF", text="#172538")
            for accent in accents
        )
        theme = next(
            candidate for candidate in light_themes if not palettes.readability_problems(candidate)
        )
        reasons.append(
            "A white slide background blends with the light margins of the original figures."
        )
    if change_font:
        font = "Inter"
        reasons.append("Inter makes the text around detailed figures easier to scan.")
    return SlideLookSuggestion(
        template_id=template,
        template_name=templates.SLIDE_TEMPLATES[template].name,
        font=font,
        colors=[theme.primary, theme.accent, theme.text, theme.background],
        reason=" ".join(reasons),
    )


def preview(state: dict[str, Any], number: int, look: SlideLookSuggestion) -> str | None:
    """Render the saved slide in the suggested look without saving any files."""
    entry = next(
        (
            e
            for e in state.get("results") or []
            if e["slide"] == number and e.get("repeat", 1) == 1 and not e.get("deleted")
        ),
        None,
    )
    if (
        not entry
        or not entry.get("spec")
        or state.get("knobs", {}).get("output_mode") != "template"
    ):
        return None
    _, _, _, sources = edits._context(state)
    actions = [a for a in state.get("edits") or [] if a.get("repeat") == 1]
    knobs = state["knobs"]
    sources, _ = edits.figure_choices(
        sources, actions, knobs.get("show_original", True), edits.image_loader(state)
    )
    sources = edits.explained_sources(state, sources, actions)
    deleted = {a["slide"] for a in actions if a["action"] == "delete_slide"}
    numbers, total = edits.template_numbers(state["slides"], deleted, bool(knobs.get("thank_you")))
    if number not in numbers:
        return None
    primary, accent, text, background = look.colors
    theme = Theme(primary=primary, accent=accent, text=text, background=background)
    spec = SlideSpec.model_validate(entry["spec"])
    minimum = knobs.get("min_font_px", 14)

    def drawn(scale: float) -> str:
        return str(
            render_slide(
                spec,
                theme,
                numbers[number],
                total,
                scale,
                minimum,
                sources,
                footer=knobs.get("footer_text", ""),
                template=look.template_id,
                logo=knobs.get("logo", ""),
                logo_place=knobs.get("logo_place", "none"),
                font_name=look.font,
                as_cover=number == state["slides"][0],
                cover_logo=knobs.get("cover_logo", ""),
                roles=knobs.get("enhancement") == "pdf_enhance",
            )
        )

    original_scale = float(entry.get("scale") or 1)
    with LayoutChecker() as browser:
        if not browser.available:
            return drawn(original_scale)
        for scale in fit_scales(minimum):
            html = drawn(scale)
            data, _, blocked = browser.measure(html, minimum)
            if check_layout(data, blocked)["status"] == "pass":
                return html
    # Let the lecturer see the suggested style at the saved readable scale.
    return drawn(original_scale)
