"""Compile validated Studio controls with the existing Papermorph primitives."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import video_render


class VisualEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(default="", max_length=80)
    figure: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_:-]{0,63}$")
    size: Literal["standard", "large", "wide"] = "large"
    placement: Literal["left", "center", "right"] = "center"
    animation: Literal["fade", "slide", "zoom"] = "fade"
    reveal: float = Field(default=0.0, ge=0, le=0.65)
    hold: float = Field(default=0.0, ge=0, le=12)
    equation: str = Field(default="", max_length=100)
    accent: Literal["task", "whole", "chalk"] = "task"


def options(lesson: dict, beat: dict, source: dict, figures: dict) -> dict:
    section = beat.get("section", 0)
    sections = lesson.get("sections") or []
    pages = set(sections[section - 1].get("source_slides") or []) if 1 <= section <= len(sections) else set()
    return {
        "figures": [{"id": key, "page": row["page"], "label": row["text"] or key}
                    for key, row in source.items() if key in figures and row["kind"] == "figure"
                    and row["page"] in pages],
        "equations": list(dict.fromkeys(eq for row in source.values() if row["page"] in pages
                                      for eq in row.get("equations", []) if len(eq) <= 100)),
    }


def render(edit: VisualEdit, title: str) -> str:
    widths = {"standard": 750, "large": 1010, "wide": 1230}
    w = widths[edit.size]
    h = 450 if edit.equation else {"standard": 430, "large": 540, "wide": 610}[edit.size]
    x = {"left": 165, "center": (1600 - w) // 2, "right": 1435 - w}[edit.placement]
    y = 250
    geometry = f"{{x: {x}, y: {y}, w: {w}, h: {h}, o: 0}}"
    lines = [
        "const p = panel(0);",
        f"const title = LINES(p, {video_render.js_string(title)}, "
        f"{{x: 800, y: 168, w: 1360, h: 94, size: 52, weight: 700, anchor: 'middle', fill: COL.{edit.accent}}});",
        "show(title, 0, .3);",
        f"const at = D * {edit.reveal};",
    ]
    if edit.animation == "zoom":
        # Adjust the SVG geometry so the object grows around its own center.
        sx, sy = round(w * .08), round(h * .08)
        lines.extend([
            f"const frame = G(p, {{x: {x}, y: {y}, o: 0}});",
            f"const art = FIGURE(frame, {video_render.js_string(edit.figure)}, "
            f"{{x: 0, y: 0, w: {w}, h: {h}, o: 1}});",
            "const image = art.querySelector('image');",
            f"const tween = q => {{ image.setAttribute('x', {sx} * (1-q));"
            f"image.setAttribute('y', {sy} * (1-q));"
            f"image.setAttribute('width', {w} - {2*sx} * (1-q));"
            f"image.setAttribute('height', {h} - {2*sy} * (1-q)); }};",
            "tween(0); prog(tween, at, .65); show(frame, at, .35);",
        ])
    else:
        lines.append(f"const art = FIGURE(p, {video_render.js_string(edit.figure)}, {geometry});")
        if edit.animation == "slide":
            lines.append(f"put(art, {{y: {y+40}}}); tw(art, {{o: 1, y: {y}}}, at, .6);")
        else:
            lines.append("show(art, at, .4);")
    if edit.equation:
        lines.extend([
            f"const eq = LINES(p, {video_render.js_string(edit.equation)}, "
            "{x: 800, y: 775, w: 1290, h: 95, size: 44, anchor: 'middle', weight: 700});",
            "show(eq, Math.min(at + .45, D - .35), .3);",
        ])
    return "\n".join(lines)
