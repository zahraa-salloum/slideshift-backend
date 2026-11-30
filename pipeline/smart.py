"""Diagram layouts for template slides, like SmartArt: the slide's points drawn as a process, a cycle, a hub,
a pyramid, a timeline or a 2 by 2 matrix, each point with an icon.

The model decides what (which layout, which point goes where, an icon name); this code decides how. Shapes are
fixed HTML and SVG in the four theme colours and their tints (the colour check), every word is the slide's
(text checks read the points as for any layout; numbers of steps are CSS counters, icons are aria-hidden
pictures), and the positions are computed here so no two boxes meet. A diagram that does not fit the slide
after automatic fit is drawn again as cards or bullets by code (pipeline.diagram_fallback).
"""
from __future__ import annotations

import math
import re
from html import escape

from . import board_math, icons
from .checks.text_source import tokens
from .schemas import Item, SlideIR, SlideSpec

DIAGRAMS = ("process", "cycle", "hub", "pyramid", "timeline", "matrix", "blocks", "hexagons")
ROOM_W, ROOM_H = 1152, 470          # the content area under the heading of a 1280 x 720 slide
COUNTS = {
    "process": (2, 6), "cycle": (3, 6), "hub": (2, 6), "pyramid": (2, 5),
    "timeline": (2, 6), "matrix": (4, 4), "blocks": (3, 6), "hexagons": (3, 6),
}

CSS = """
.dia{position:relative;width:100%;height:450px}
.dia.short{height:385px}
.content:has(.bridge) .dia{height:410px}
.content:has(.bridge) .dia.short{height:350px}
.withfig.diagram-content{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}
.withfig.diagram-content.left{grid-template-columns:minmax(0,1fr) minmax(0,2fr)}
.diagram-content .dia .box{padding:8px;gap:0.2em}
.diagram-content .dia .box .icon{width:1.2em;height:1.2em}
.dia .icon{width:1.5em;height:1.5em;flex:none;color:var(--primary)}
.dia .points{display:contents}
.dia .points>li,.dia .pyramid>li,.dia .timeline>li,.dia .matrix>li{margin:0}
.dia .points>li::before,.dia .pyramid>li::before,.dia .timeline>li::before,.dia .matrix>li::before{content:none}
.dia .pt{overflow-wrap:anywhere;font-weight:600;line-height:1.25}
.dia .subs{margin:0.3em 0 0 0;padding:0;list-style:none;font-size:0.8em;font-weight:400;color:var(--text)}
.dia .box .subs{max-width:100%;overflow-wrap:anywhere}
.dia .subs li{padding:0;margin:0 0 0.2em 0}
.dia .subs li::before{content:none}
.dia svg.lines{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.dia .box{position:absolute;display:flex;flex-direction:column;align-items:center;justify-content:safe center;gap:0.3em;
  text-align:center;padding:12px 16px;border-radius:14px;background:var(--background);overflow:hidden;
  transform:translate(-50%,-50%);border:3px solid var(--primary-line);box-shadow:0 2px 0 var(--line)}
.dia .box.alt{border-color:var(--accent)}
.dia .core{position:absolute;display:flex;align-items:safe center;justify-content:center;text-align:center;
  padding:8px 14px;border-radius:18px;background:var(--primary);color:var(--background);font-weight:700;
  font-size:1.05em;overflow:hidden;overflow-wrap:anywhere}
ol.process{counter-reset:step;display:flex;align-items:stretch;gap:34px;height:100%;margin:0;padding:12px 0}
ol.process>li{counter-increment:step;flex:1 1 0;min-width:0;min-height:240px;max-height:100%;position:relative;margin:0;
  padding:20px 18px;justify-content:center;
  display:flex;flex-direction:column;align-items:center;text-align:center;gap:0.4em;border-radius:14px;
  background:var(--primary-soft);border-top:8px solid var(--primary)}
ol.process>li:nth-child(even){border-top-color:var(--accent)}
ol.process>li::before{content:counter(step);position:static;display:flex;align-items:center;justify-content:center;
  width:1.7em;height:1.7em;border-radius:999px;background:var(--primary);color:var(--background);font-weight:700}
ol.process>li:not(:last-child)::after{content:"";position:absolute;right:-30px;top:50%;margin-top:-13px;
  border:13px solid transparent;border-left:20px solid var(--accent);border-right:0}
.pyramid{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;height:100%}
.pyramid>.lvl{flex:1 1 0;max-height:110px;display:flex;align-items:center;justify-content:center;gap:0.6em;text-align:center;
  padding:10px 24px;border-radius:10px;background:var(--primary);color:var(--background);font-size:1.1em}
.pyramid>.lvl .icon{color:var(--background)}
.pyramid>.lvl .subs{color:var(--background)}
.pyramid>.lvl.alt{background:var(--accent);color:var(--text)}
.pyramid>.lvl.alt .icon,.pyramid>.lvl.alt .subs{color:var(--text)}
.timeline{display:grid;height:100%;position:relative}
.timeline::before{content:"";position:absolute;left:0;right:0;top:50%;height:6px;margin-top:-3px;background:var(--primary-line);border-radius:3px}
.timeline>li{display:grid;grid-template-rows:1fr 46px 1fr;padding:0}
.timeline .slot{grid-row:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;text-align:center;gap:0.3em;
  padding:0 8px 6px 8px;font-size:1.1em}
.timeline .slot.down{grid-row:3;padding:6px 8px 0 8px}
.timeline .slot.down{justify-content:flex-start}
.timeline .dot{grid-row:2;align-self:center;justify-self:center;width:26px;height:26px;border-radius:999px;background:var(--primary);
  border:5px solid var(--background);box-shadow:0 0 0 3px var(--primary);z-index:1}
.timeline .dot.alt{background:var(--accent);box-shadow:0 0 0 3px var(--accent)}
.matrix{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:16px;height:100%}
.matrix>.q{display:flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:0.35em;padding:16px 22px;
  border-radius:14px;background:var(--primary-soft);border-left:10px solid var(--primary)}
.matrix>.q:nth-child(2),.matrix>.q:nth-child(3){background:var(--accent-soft);border-left-color:var(--accent)}
/* PowerPoint SmartArt Gallery: Basic Block List (balanced shaded blocks, odd last row centered) */
.dia .blocks{display:flex;flex-wrap:wrap;justify-content:center;align-content:center;gap:14px 18px;height:100%;margin:0;padding:4px 0;list-style:none}
.dia .blocks>li{flex:0 1 calc(33.33% - 14px);min-height:110px;max-height:148px;margin:0;padding:14px 18px;border-radius:14px;
  display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:0.25em;
  background:var(--primary);color:var(--background);box-shadow:0 4px 12px var(--line);overflow:hidden}
.dia .blocks.two-col>li{flex:0 1 calc(46% - 12px);min-height:104px;max-height:122px}
.dia .blocks>li::before{content:none}
.dia .blocks>li .pt,.dia .blocks>li .icon,.dia .blocks>li .subs,.dia .blocks>li .subs li{color:var(--background)}
.dia .blocks>li:nth-child(even){background:var(--accent);color:var(--text)}
.dia .blocks>li:nth-child(even) :is(.pt,.icon,.subs,.subs li){color:var(--text)}
.dia .blocks>li:nth-child(3n){background:var(--primary-soft);color:var(--text);border:3px solid var(--primary)}
.dia .blocks>li:nth-child(3n) .pt,.dia .blocks>li:nth-child(3n) .icon,.dia .blocks>li:nth-child(3n) .subs,.dia .blocks>li:nth-child(3n) .subs li{color:var(--text)}
/* PowerPoint SmartArt Gallery: Alternating Hexagons (exported as native MSO_SHAPE.HEXAGON) */
.dia .hexagons{display:flex;flex-wrap:wrap;justify-content:center;align-content:center;gap:14px 20px;height:100%;margin:0;padding:0;list-style:none}
.dia .hexagons>li{flex:0 1 285px;height:184px;margin:0;padding:22px 36px;
  clip-path:polygon(14% 0%,86% 0%,100% 50%,86% 100%,14% 100%,0% 50%);
  display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:0.25em;
  background:var(--primary);color:var(--background);overflow:hidden}
.dia .hexagons>li::before{content:none}
.dia .hexagons>li .pt,.dia .hexagons>li .icon,.dia .hexagons>li .subs,.dia .hexagons>li .subs li{color:var(--background)}
.dia .hexagons>li:nth-child(even){background:var(--primary-soft);color:var(--text)}
.dia .hexagons>li:nth-child(even) .pt,.dia .hexagons>li:nth-child(even) .icon,.dia .hexagons>li:nth-child(even) .subs,.dia .hexagons>li:nth-child(even) .subs li{color:var(--text)}
"""

ICON_CSS = """
ul.cards>li>.icon{display:block;width:1.6em;height:1.6em;margin-bottom:0.3em;color:var(--accent)}
ul.rows{display:flex;flex-direction:column;gap:12px}
ul.rows>li{display:flex;align-items:center;gap:18px;margin:0;padding:12px 20px 12px 14px;border-radius:12px;
  background:var(--primary-soft);border-left:8px solid var(--primary)}
ul.rows>li:nth-child(even){border-left-color:var(--accent)}
ul.rows>li::before{content:none}
ul.rows>li>.icon{width:1.6em;height:1.6em;flex:none;padding:0.35em;border-radius:999px;background:var(--background);
  color:var(--primary);box-sizing:content-box}
ul.rows>li>.words{display:flex;flex-direction:column;min-width:0}
ul.rows .pt{font-weight:600}
ul.rows .subs{margin:0.25em 0 0 0;padding:0;font-size:0.85em}
ul.rows .subs li{padding:0;margin:0 0 0.15em 0}
ul.rows .subs li::before{content:none}
"""


def icon_names(items: list[Item]) -> list[str]:
    """One icon for every point, or none at all: a diagram with icons on some points only looks broken."""
    names = [icons.pick(item.icon, item.text) for item in items]
    return names if names and all(names) else [""] * len(items)


def _point(item: Item, icon: str = "") -> str:
    """One point: its icon, its words, its sub-points."""
    subs = ('<ul class="subs">' + "".join(f"<li>{board_math.inline_html(s)}</li>" for s in item.sub) + "</ul>") if item.sub else ""
    return icons.inline_svg(icon) + f'<span class="pt">{board_math.inline_html(item.text)}</span>' + subs


def _points(spec: SlideSpec) -> list[str]:
    return [_point(item, name) for item, name in zip(spec.items, icon_names(spec.items))]


def _li(item: Item, body: str, classes: str = "", style: str = "", at: float | None = None) -> str:
    """One shape of a diagram. With `at` (Explain with an animation) it appears at that second, as a timed
    build the page plays and pptx_export turns into a PowerPoint entrance animation."""
    names = (classes + (" plain" if not item.bullet else "") + (" build" if at is not None else "")).strip()
    cls = f' class="{names}"' if names else ""
    if at is not None:
        style = (style + ";" if style else "") + f"--at:{at:.2f}s"
    position = f' style="{style}"' if style else ""
    timed = f' data-at="{at:.2f}"' if at is not None else ""
    return f"<li{cls}{position}{timed}>{body}</li>"


def _at(spec: SlideSpec, index: int) -> float | None:
    """The second item `index` appears at, on an explained slide (spec.builds["times"]); None on any other."""
    times = (spec.builds or {}).get("times") or []
    return float(times[index]) if index < len(times) else None


def _arrowhead(x: float, y: float, angle: float, size: float = 14) -> str:
    a1, a2 = angle + 2.6, angle - 2.6
    pts = [(x, y), (x + size * math.cos(a1), y + size * math.sin(a1)), (x + size * math.cos(a2), y + size * math.sin(a2))]
    return '<polygon fill="var(--accent)" points="' + " ".join(f"{px:.1f},{py:.1f}" for px, py in pts) + '"/>'


def _ring(n: int, rx: float, ry: float, start: float = -math.pi / 2) -> list[tuple[float, float, float]]:
    cx, cy = ROOM_W / 2, ROOM_H / 2
    return [(cx + rx * math.cos(start + 2 * math.pi * k / n), cy + ry * math.sin(start + 2 * math.pi * k / n),
             start + 2 * math.pi * k / n) for k in range(n)]


def _box_size(n: int, kind: str) -> tuple[float, float]:
    """Width and height of each box of a ring, smaller as there are more, so neighbours never meet."""
    if kind == "hub":
        return (300 if n <= 4 else 250), (150 if n <= 4 else 120)
    return (290 if n <= 4 else 240), (150 if n <= 4 else 118)


def _ring_boxes(spec: SlideSpec, spots: list[tuple[float, float, float]], width: float, height: float) -> str:
    boxes = []
    for index, (item, point, (x, y, _)) in enumerate(zip(spec.items, _points(spec), spots)):
        style = (f"left:{100 * x / ROOM_W:.3f}%;top:{y:.0f}px;width:{100 * width / ROOM_W:.3f}%;"
                 f"max-height:{height:.0f}px")
        boxes.append(_li(item, point, "box alt" if index % 2 else "box", style, _at(spec, index)))
    return f'<ul class="points">{"".join(boxes)}</ul>'


def cycle(spec: SlideSpec) -> str:
    """The points round a ring, joined by arrows going one way; the slide's lead line, if any, in the middle."""
    n = len(spec.items)
    w, h = _box_size(n, "cycle")
    rx, ry = ROOM_W / 2 - w / 2 - 10, ROOM_H / 2 - h / 2 - 4
    spots = _ring(n, rx, ry)
    cx, cy = ROOM_W / 2, ROOM_H / 2
    lines = [f'<ellipse cx="{cx}" cy="{cy}" rx="{rx:.1f}" ry="{ry:.1f}" fill="none" stroke="var(--primary-line)" '
             'stroke-width="6"/>']
    for k in range(n):        # an arrow half way between each point and the next, along the ring
        mid = -math.pi / 2 + 2 * math.pi * (k + 0.5) / n
        x, y = cx + rx * math.cos(mid), cy + ry * math.sin(mid)
        tangent = math.atan2(ry * math.cos(mid), -rx * math.sin(mid))
        lines.append(_arrowhead(x + 10 * math.cos(tangent), y + 10 * math.sin(tangent), tangent, 20))
    boxes = _ring_boxes(spec, spots, w, h)
    core = (f'<div class="core" style="left:36.111%;top:{cy - 40:.0f}px;width:27.778%;height:80px">'
            f"{escape(spec.text)}</div>") if spec.text else ""
    return f'<div class="dia cycle"><svg class="lines connectors" viewBox="0 0 {ROOM_W} {ROOM_H}" preserveAspectRatio="none" aria-hidden="true">{"".join(lines)}</svg>{core}{boxes}</div>'


def hub(spec: SlideSpec) -> str:
    """The main idea (text) in the middle, its parts around it, each joined to it by a line."""
    n = len(spec.items)
    w, h = _box_size(n, "hub")
    rx, ry = ROOM_W / 2 - w / 2 - 6, ROOM_H / 2 - h / 2 - 2
    spots = [(ROOM_W / 2 + rx * (-1 if k == 0 else 1), ROOM_H / 2, 0.0) for k in range(2)] if n == 2 else _ring(n, rx, ry)
    cx, cy = ROOM_W / 2, ROOM_H / 2
    lines = "".join(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" stroke="var(--accent)" stroke-width="5" '
                    'stroke-dasharray="2 12" stroke-linecap="round" fill="none"/>' for x, y, _ in spots)
    boxes = _ring_boxes(spec, spots, w, h)
    core = (f'<div class="core" style="left:36.979%;top:{cy - 55:.0f}px;width:26.042%;height:110px">'
            f"{escape(spec.text)}</div>")
    return f'<div class="dia hub"><svg class="lines connectors" viewBox="0 0 {ROOM_W} {ROOM_H}" preserveAspectRatio="none" aria-hidden="true">{lines}</svg>{core}{boxes}</div>'


def process(spec: SlideSpec) -> str:
    items = "".join(_li(item, point, at=_at(spec, k)) for k, (item, point) in enumerate(zip(spec.items, _points(spec))))
    return f'<div class="dia"><ol class="process">{items}</ol></div>'


def pyramid(spec: SlideSpec) -> str:
    """Levels, the first point at the top and narrowest, each level wider than the one above."""
    n = len(spec.items)
    rows = []
    for k, (item, point) in enumerate(zip(spec.items, _points(spec))):
        width = 42 + (100 - 42) * (k / max(1, n - 1))
        rows.append(_li(item, point, "lvl alt" if k % 2 else "lvl", f"width:{width:.0f}%", _at(spec, k)))
    return f'<div class="dia"><ol class="pyramid">{"".join(rows)}</ol></div>'


def timeline(spec: SlideSpec) -> str:
    """Points along a line in order, above and below it in turn."""
    n = len(spec.items)
    events = []
    for index, (item, point) in enumerate(zip(spec.items, _points(spec))):
        slot = "slot down" if index % 2 else "slot"
        dot = "dot alt" if index % 2 else "dot"
        events.append(_li(item, f'<div class="{slot}">{point}</div><span class="{dot}" aria-hidden="true"></span>',
                          at=_at(spec, index)))
    columns = f"grid-template-columns:repeat({n},minmax(0,1fr))"
    return f'<div class="dia"><ol class="timeline" style="{columns}">{"".join(events)}</ol></div>'


def matrix(spec: SlideSpec) -> str:
    cells = "".join(_li(item, point, "q", at=_at(spec, k)) for k, (item, point) in enumerate(zip(spec.items, _points(spec))))
    return f'<div class="dia"><ul class="matrix">{cells}</ul></div>'


def blocks(spec: SlideSpec) -> str:
    """PowerPoint SmartArt 'Basic Block List': bold balanced blocks (2+2+1 for 5, 2+2 for 4, 3 for 3)."""
    n = len(spec.items)
    cls = "blocks two-col" if n in (4, 5) else "blocks"
    cells = "".join(_li(item, point, at=_at(spec, k)) for k, (item, point) in enumerate(zip(spec.items, _points(spec))))
    return f'<div class="dia"><ul class="{cls}">{cells}</ul></div>'


def hexagons(spec: SlideSpec) -> str:
    """Honeycomb tiles with one label per item."""
    cells = "".join(_li(item, point, at=_at(spec, k)) for k, (item, point) in enumerate(zip(spec.items, _points(spec))))
    return f'<div class="dia"><ul class="hexagons">{cells}</ul></div>'


def html(spec: SlideSpec) -> str:
    """The diagram of a slide whose layout is one of DIAGRAMS, with the lead line above it (not for a cycle or a
    hub, which show it in the middle)."""
    lead = f'<p class="caption lead">{escape(spec.text)}</p>' if spec.text and spec.layout not in ("cycle", "hub") else ""
    drawn = {"process": process, "cycle": cycle, "hub": hub, "pyramid": pyramid, "timeline": timeline,
             "matrix": matrix, "blocks": blocks, "hexagons": hexagons}[spec.layout](spec)
    return lead + (drawn.replace('<div class="dia', '<div class="dia short', 1) if lead else drawn)


def icon_rows(items: list[Item]) -> str:
    """Bullets drawn as rows with an icon each, when every point has an icon the model named (or code matched by
    a word) and there are 2 to 6 of them; empty otherwise, and the plain bullets are drawn."""
    names = icon_names(items)
    if not 2 <= len(items) <= 6 or not all(names) or not any(icons.exists(item.icon) for item in items):
        return ""
    rows = []
    for item, name in zip(items, names):
        subs = ('<ul class="subs">' + "".join(f"<li>{board_math.inline_html(s)}</li>" for s in item.sub) + "</ul>") if item.sub else ""
        rows.append(_li(item, icons.inline_svg(name) + f'<div class="words"><span class="pt">{board_math.inline_html(item.text)}</span>'
                        f"{subs}</div>"))
    return '<ul class="rows">' + "".join(rows) + "</ul>"


ORDERED_TITLE = re.compile(r"\b(?:sequence|procedure|step by step|steps|cycle|feedback loop)\b", re.I)
# Numbering alone can label objectives or independent features.
ORDERED_START = re.compile(r"^\s*(?:first|second|third|then|next|finally)\b", re.I)
ORDERED_PHRASE = re.compile(r"\b(?:followed by|in this order|one after another|trying again)\b|[\u2192\u21d2\u27f6]", re.I)
REPEATS = re.compile(r"\b(?:cycle|feedback loop|repeat(?:s|ed|ing)?|again)\b", re.I)


_DERIVATION_STEP = re.compile(r"^\s*(?:\(\d{1,2}\)|\d{1,2}[.)])\s+")
_DERIVATION_VERB = re.compile(r"\b(?:determine|solve|verify|calculate|derive|find|hence|therefore|using\s*\()\b|⇒", re.I)


def has_arrow_evidence(layout: str, slide: SlideIR, *, allow_derivation: bool = False) -> bool:
    """Require evidence of order for arrows and repetition for a closed loop."""
    if layout not in ("process", "cycle"):
        return True
    lines = slide.source_texts(False)
    source = " ".join([slide.title, *lines])
    if layout == "cycle":
        return bool(REPEATS.search(source))
    outline = slide.outline() or [{"text": line} for line in lines]
    if (bool(ORDERED_TITLE.search(slide.title) or ORDERED_PHRASE.search(source))
            or sum(bool(ORDERED_START.search(line["text"])) for line in outline) >= 2):
        return True
    if allow_derivation:
        numbered = sum(bool(_DERIVATION_STEP.search(line["text"])) for line in outline)
        verbs = len(_DERIVATION_VERB.findall(source))
        return numbered >= 2 or verbs >= 2
    return False


def without_arrows(spec: SlideSpec, slide: SlideIR, allowed: list[str]) -> SlideSpec | None:
    """Keep the original labels, including list numbers the diagram would have supplied."""
    layout = next((name for name in ("cards", "bullets", "callout") if name in allowed), None)
    if layout is None:
        return None
    numbered = {}
    for paragraph in slide.outline() or []:
        match = re.match(r"^\s*\d{1,2}[.)]\s+", paragraph["text"])
        if match:
            key = tuple(tokens(paragraph["text"][match.end():]))
            numbered[key] = paragraph
    items = []
    for item in spec.items:
        original = numbered.get(tuple(tokens(item.text)))
        items.append(item.model_copy(update={"text": original["text"], "bullet": original["bullet"]})
                     if original is not None else item)
    return spec.model_copy(update={"layout": layout, "items": items})


def plain(spec: dict, allowed: list[str]) -> dict:
    """The same points without the diagram, when it did not fit: numbered steps for a process or a timeline,
    bullets otherwise, every word and sub-point kept (the middle of a cycle or a hub becomes the lead line)."""
    layout = "steps" if spec.get("layout") in ("process", "timeline") and "steps" in allowed else "bullets"
    return {"layout": layout, "title": spec.get("title", ""), "text": spec.get("text", ""),
            "items": spec.get("items") or [], "figures": spec.get("figures") or []}


def icon_block(slides, limit: int = 24) -> str:
    """The icons the model may name, for each slide: the best matches for its words (icons.shortlist)."""
    rows = []
    for slide in slides:
        names = icons.shortlist(" ".join([slide.title, *slide.source_texts(False)]), limit)
        if names:
            rows.append(f"Icons for slide {slide.number}: {', '.join(names)}")
    return ("\n\n" + "\n".join(rows)) if rows else ""


def problems(spec: SlideSpec) -> list[str]:
    """What the model must fix for a diagram layout: its number of points, a hub without its main idea."""
    low, high = COUNTS[spec.layout]
    issues = []
    if not low <= len(spec.items) <= high:
        issues.append(f"layout '{spec.layout}' needs {low} to {high} items"
                      + (" (exactly 4)" if low == high else "") + ". Use 'cards' or 'bullets' otherwise")
    if spec.layout == "hub" and not spec.text.strip():
        issues.append("layout 'hub' needs the main idea in 'text' (words from the slide) and its parts in 'items'")
    return issues
