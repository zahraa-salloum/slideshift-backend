"""Compile validated Studio controls with the existing Papermorph primitives."""
from __future__ import annotations

from functools import lru_cache
from math import hypot
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import video_render


SCATTERING_NOTE = "Schematic particle paths"


class VisualEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(default="", max_length=80)
    figure: str = Field(default="", pattern=r"^(?:[A-Za-z][A-Za-z0-9_:-]{0,63})?$")
    size: Literal["standard", "large", "wide"] = "large"
    placement: Literal["left", "center", "right"] = "center"
    animation: Literal["fade", "slide", "zoom", "scattering"] = "fade"
    reveal: float = Field(default=0.0, ge=0, le=0.65)
    hold: float = Field(default=0.0, ge=0, le=12)
    equation: str = Field(default="", max_length=100)
    accent: Literal["task", "whole", "chalk"] = "task"


def options(lesson: dict, beat: dict, source: dict, figures: dict, approved: dict | None = None) -> dict:
    section = beat.get("section", 0)
    sections = lesson.get("sections") or []
    pages = set(sections[section - 1].get("source_slides") or []) if 1 <= section <= len(sections) else set()
    if approved is None:
        approved = {}
    ids = (beat.get("scene") or {}).get("claim_ids", [])
    excerpts = " ".join(source[ref]["text"] for key in ids if key in approved
                        for ref in approved[key]["sources"] if ref in source)
    evidence = " ".join(excerpts.casefold().split())
    scattering = ("gold foil" in evidence and bool(re.search(r"(?:alpha|\u03b1) particles?", evidence))
                  and bool(re.search(r"deflect|bounc|scatter", evidence)))
    return {
        "scattering": scattering,
        "figures": [{"id": key, "page": row["page"], "label": row["text"] or key}
                    for key, row in source.items() if key in figures and row["kind"] == "figure"
                    and row["page"] in pages],
        "equations": list(dict.fromkeys(eq for row in source.values() if row["page"] in pages
                                      for eq in row.get("equations", []) if len(eq) <= 100)),
    }


@lru_cache(maxsize=1)
def scattering_tracks() -> tuple[tuple[tuple[float, float], ...], ...]:
    """Sample Claude's inverse-square repulsion model in normalized units.

    The motion is illustrative. Initial speeds, charges and impact distances
    are fixed by the renderer and never taken from a prompt or shown as data.
    """
    tracks = []
    for impact in (-3.2, -2.2, -1.3, -.42, 0.0, .42, 1.3, 2.2, 3.2):
        x, y, vx, vy = -6.0, impact, 3.0, 0.0
        points = [(x, y)]
        for tick in range(2500):
            r = max(hypot(x, y), .04)
            dt = .006
            kick = 1.2 * dt / r**3
            vx += kick * x
            vy += kick * y
            x += dt * vx
            y += dt * vy
            if not (-6 <= x <= 6 and -4 <= y <= 4):
                break
            if tick % 5 == 0:
                points.append((x, y))
        tracks.append(tuple(points))
    return tuple(tracks)


def _scattering_code(edit: VisualEdit) -> list[str]:
    width = {"standard": 690, "large": 765, "wide": 855}[edit.size]
    height = width * 2 / 3
    left = {"left": 165, "center": (1600 - width) / 2, "right": 1435 - width}[edit.placement]
    top = 255
    center_x, center_y = left + width / 2, top + height / 2
    paths = [
        "M" + "L".join(f"{left + (x + 6) * width / 12:.1f} {top + (4 - y) * height / 8:.1f}" for x, y in track)
        for track in scattering_tracks()
    ]
    return [
        "const diagram = G(p,{o:0});",
        f"mk('rect', {{x:{left},y:{top},width:{width},height:{height},rx:26,fill:'none',stroke:COL.dim,'stroke-width':3}},diagram);",
        f"mk('circle', {{cx:{center_x},cy:{center_y},r:13,fill:COL.task}},diagram);",
        f"LINES(diagram,{video_render.js_string(SCATTERING_NOTE)},"
        f"{{x:{center_x},y:{top + height + 43},w:{width},h:54,size:25,anchor:'middle',o:1}});",
        "show(diagram,at,.3);",
        f"const tracks = {video_render.js_json(paths)};",
        "const motion = Math.max(.15,(D-at)*.76);",
        "tracks.forEach((d,index)=>{",
        "  const trail=path(diagram,d,{fill:'none',stroke:COL.whole,'stroke-width':4,'stroke-linecap':'round'},{d:0});",
        "  const particle=G(diagram,{o:0});",
        "  mk('circle',{cx:0,cy:0,r:7,fill:COL.task},particle);",
        "  const start=at+.08+(D-at)*.14*index/tracks.length;",
        "  draw(trail,start,motion,lin);",
        "  const length=trail.getTotalLength();",
        "  prog(q=>{const point=trail.getPointAtLength(q*length);put(particle,{x:point.x,y:point.y,o:q>0 && q<1 ? 1 : 0});},start,motion,lin);",
        "});",
    ]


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
    if edit.animation == "scattering":
        return "\n".join(lines + _scattering_code(edit))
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
