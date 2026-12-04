"""Deterministic template renderer.

Turns a SlideSpec into one self contained 1280 by 720 HTML slide. Every
color comes from the four theme variables and every position from the CSS
below, so the model has no way to change either.
"""
from __future__ import annotations

import re
from contextvars import ContextVar
from html import escape

from .config import SLIDE_HEIGHT, SLIDE_WIDTH
from .diagram_render import SLIDE_PRINT, page_assets
from .figures import figure_html, on_fixed_slides
from .fonts import font_css, roles_css
from .logo import slide_parts as logo_parts
from . import board_math, icons, smart
from .schemas import Item, SlideSpec, Theme
from .templates import NO_FIGURE_FRAME, closed, slide_css

BASE_FONT_PX = 24
SMALLEST_EM = 0.85          # the smallest scaled text in the stylesheet (table cells)
FIT_SCALES = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]
WIDE = 1.4                  # a figure this many times wider than tall goes under the text, not beside it
VERY_WIDE = 2.0             # one figure this wide among others takes them all under the text (row 342)
DENSE_ROWS = 8              # a table with more rows gets tighter rows, so a long one still fits the slide

CSS = """
*{box-sizing:border-box}
/* Each paragraph takes its direction from its first letter, as PowerPoint does: an Arabic line with an
   English term read out of order (FAILURE_TESTS case 12, row 363). An English line is unchanged, and a
   line stays on the left, by its bullet, as in PowerPoint (right aligned it left the bullet alone). */
h1,h2,h3,h4,h5,h6,p,li,td,th,figcaption,blockquote,dt,dd{unicode-bidi:plaintext;text-align:left}
html,body{margin:0;padding:0}
body{width:%(w)dpx;height:%(h)dpx;overflow:hidden;position:relative;
  background:var(--background);color:var(--text);
  font-family:"Segoe UI",Arial,Helvetica,sans-serif;font-size:%(font)spx;line-height:1.35}
.strip{height:14px;background:var(--primary)}
.content{padding:38px 64px 0 64px}
.content:has(.bridge){padding-top:24px}
.bridge{display:inline-flex;align-items:center;gap:8px;margin:0 0 10px 0;padding:4px 14px;border-radius:999px;
  background:var(--primary-soft);border-left:4px solid var(--accent);color:var(--primary);
  font-size:max(14px,0.68em);font-weight:600;line-height:1.3;max-width:100%%}
h1{margin:0;color:var(--primary);font-size:1.75em;line-height:1.15}
.rule{width:96px;height:6px;background:var(--accent);margin:12px 0 22px 0}
.subtitle{font-size:1.1em;margin-top:10px}
ul,ol{margin:0;padding:0;list-style:none}
li{position:relative;padding-left:1.4em;margin-bottom:0.55em}
ul li::before{content:"";position:absolute;left:0;top:0.45em;width:0.5em;height:0.5em;background:var(--accent)}
ul li.plain,ol>li.plain{padding-left:0;counter-increment:none}
ul li.plain::before,ol>li.plain::before{content:none}
ul li.cont{padding-left:1.4em}
ul.sub{margin-top:0.4em;font-size:0.9em}
ul.two{column-count:2;column-gap:48px}
ul.two li{break-inside:avoid}
ul.sub li{margin-bottom:0.3em}
ul.sub li::before{background:var(--background);border:2px solid var(--accent)}
ol{counter-reset:step}
ol>li{counter-increment:step}
ol>li::before{content:counter(step);position:absolute;left:0;top:0;color:var(--primary);font-weight:700}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:48px}
.col h2{margin:0 0 12px 0;padding-top:10px;border-top:6px solid var(--accent);color:var(--primary);font-size:1.15em}
table{border-collapse:collapse;width:100%%;font-size:0.85em}
th{background:var(--primary);color:var(--background);text-align:left;padding:10px 14px}
td{padding:10px 14px;border-bottom:2px solid var(--primary)}
table.dense{line-height:1.2}
table.dense th,table.dense td{padding:0.25em 0.6em}
.caption{margin:0 0 14px 0}
.caption.under{margin:20px 0 0 0}
.callout{border-left:12px solid var(--accent);padding:6px 0 6px 28px;font-size:1.3em;margin-bottom:24px}
ul.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
ul.cards.three{grid-template-columns:repeat(3,minmax(0,1fr))}
.withfig ul.cards.three{grid-template-columns:repeat(2,minmax(0,1fr))}
.withfig ul.cards:has(.math-eq){grid-template-columns:1fr;gap:14px}
ul.cards>li{margin:0;padding:18px 22px;border-top:6px solid var(--accent);background:var(--primary-soft);border-radius:10px;min-width:0;overflow:hidden;overflow-wrap:anywhere}
ul.cards>li::before{content:none}
ul.cards>li>.head{display:block;font-weight:700;color:var(--primary)}
ul.key>li{padding-left:0;font-size:1.35em;font-weight:700;color:var(--primary);margin-bottom:0}
ul.key>li::before{content:none}
ul.key>li>.rule{margin:14px 0 18px 0}
ul.key ul.sub{font-size:0.75em;font-weight:400;color:var(--text)}
ol.options>li::before{content:counter(step, upper-alpha)}
ol.own>li{padding-left:0;counter-increment:none}
ol.own>li::before{content:none}
.answer{margin-top:22px;border-left:12px solid var(--accent);padding:4px 0 4px 28px}
.answer .label{font-weight:700;color:var(--primary)}
.question{font-size:1.15em;margin-bottom:20px}
.explanation{margin-top:14px}
.cover{height:%(h)dpx;background:var(--primary);color:var(--background);
  display:flex;flex-direction:column;justify-content:center;padding:0 96px}
.cover h1{color:var(--background);font-size:2.4em}
.cover .subtitle{white-space:pre-line}
.cover .title-icon{display:block;width:42px;height:42px;flex:none;margin:0 0 14px;color:inherit}
.cover .cover-trace{display:block;width:100%%;height:66px;flex:none;margin-top:20px}
.cover-header{font-size:.72em;font-weight:700;letter-spacing:.12em;text-transform:uppercase;margin-bottom:18px}
.cover .rule{margin:22px 0}
/* A title slide after the first is a section divider (row 289): not a second cover. No big logo, the
   slide's own background with a band in the main colour, the heading in the main colour. Two classes,
   so it wins over a template's .cover; a template styles its dividers with .cover.section. */
.cover.section{background:var(--background);color:var(--text);border-left:16px solid var(--primary);padding:0 96px 0 96px}
.cover.section::before,.cover.section::after{display:none}
.cover.section h1{color:var(--primary);font-size:2.4em}
.cover.section .subtitle{color:var(--text)}
.withfig{display:grid;grid-template-columns:1fr 1fr;gap:40px;align-items:center;min-height:460px}
.withfig.left>div:first-child{order:2}
.withfig.source-figure-focus{grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:30px}
.withfig.source-figure-focus.left{grid-template-columns:minmax(0,1.2fr) minmax(0,1fr)}
.source-figure-focus .cols{grid-template-columns:1fr;gap:14px}
.source-figure-focus .col h2{border-top-width:3px;margin-bottom:8px;padding-top:6px}
.source-figure-focus .col li{margin-bottom:0.33em}
.source-figure-focus .caption.under{margin-top:12px}
/* PDF to Slides: the picture carries the slide, its short lead in a dotted box under it. */
.caption.picture-note{align-self:center;margin:16px 0 0 0;padding:10px 18px;border:2px dotted var(--primary);border-radius:10px;
  background:var(--primary-soft);max-width:100%%;box-sizing:border-box}
/* A presentation's visual carries the slide (visual_progress, presentation): it takes three fifths of it. */
.withfig.hero{grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:32px;min-height:500px}
.withfig.hero.left{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}
.withfig.hero .side .fig img{max-height:520px;width:100%%;height:auto}
.withfig:has(.side .fig[data-size="medium"]){grid-template-columns:2fr 1fr}
.withfig:has(.side .fig[data-size="small"]){grid-template-columns:3fr 1fr}
.withfig.left:has(.side .fig[data-size="medium"]){grid-template-columns:1fr 2fr}
.withfig.left:has(.side .fig[data-size="small"]){grid-template-columns:1fr 3fr}
.figs .fig[data-size="medium"] img{max-height:70%%}
.figs .fig[data-size="small"] img{max-height:45%%}
.side{display:flex;flex-direction:column;justify-content:center;align-items:center;gap:16px}
.fig img{display:block;width:auto;height:auto;max-width:100%%;max-height:460px;object-fit:contain;margin:0 auto}
.side.many .fig img{max-height:232px}
.content.below{display:flex;flex-direction:column;height:%(below)dpx;padding-bottom:64px;box-sizing:border-box}
.fig{margin:0}
.fig figcaption.fig-explain{display:block;margin:10px auto 0;max-width:46ch;font-size:.82em;line-height:1.35;color:var(--text);text-align:center}
.fig:has(.fig-explain)>.ai-image{bottom:auto;top:8px}
.fig:has(>.ai-image){position:relative;width:fit-content;max-width:100%%;margin-left:auto;margin-right:auto}.fig>.ai-image{position:absolute;right:8px;bottom:8px;margin:0;padding:2px 8px;border-radius:999px;background:var(--text);color:var(--background);font-size:12px;font-weight:600;line-height:1.4;opacity:.85}
.figs{flex:1;min-height:0;display:grid;gap:24px;margin-top:18px}
.figs .fig{min-height:0;min-width:0;height:100%%;display:flex;flex-direction:column;align-items:center;justify-content:center}
.figs .fig img{max-height:100%%;min-height:0}
/* The footer texts share the logo's line: 26 px tall, 8 px from the bottom, so all three are centred on
   it (the text sat higher than the logo). */
.pageno{position:absolute;right:28px;bottom:8px;line-height:26px;font-size:%(foot)dpx;color:var(--text)}
.pageno.cover-pageno,.cover-pageno{color:var(--background)}
.foot-course{position:absolute;left:28px;bottom:8px;line-height:26px;max-width:60%%;font-size:%(foot)dpx;color:var(--text)}
.foot-course.cover-pageno{color:var(--background)}
/* The course logo (logo.py), placed by code: big on the cover, small in the footer. */
.cover-logo{display:block;align-self:flex-start;width:auto;height:auto;max-width:360px;max-height:150px;margin-bottom:28px;position:relative;z-index:1}
.foot-logo{position:absolute;left:28px;bottom:8px;height:26px;object-fit:contain;object-position:left center}
.head-logo{position:absolute;top:22px;right:32px;height:58px;max-width:240px;object-fit:contain;object-position:right center;z-index:2}
body:has(>.head-logo) .content h1{box-sizing:border-box;max-width:calc(100%% - 248px)}
body:has(>.head-logo) .content .bridge{max-width:calc(100%% - 260px)}
.math-eq{display:inline-flex;align-items:center;vertical-align:middle;margin:0 0.08em;max-width:100%%;line-height:1.35;overflow:visible}
.math-eq math{font-family:"Cambria Math","STIX Two Math","Latin Modern Math","Segoe UI Symbol",serif;font-size:1.02em}
.math-eq.block{display:inline-flex;margin:0.18em 0 0.06em 0;padding:0.18em 0.5em;border-left:4px solid var(--accent);background:var(--primary-soft);border-radius:6px;max-width:100%%;line-height:1.35;overflow:visible}
.content :is(li,p.caption) > .math-eq:is(.block,:has(mfrac,mtable)){display:flex;width:max-content}
.cards .math-eq math{font-size:0.9em}
.eq-ref{font-size:0.86em;opacity:0.78;margin-left:0.25em;white-space:nowrap}
@media print{html{height:%(h)dpx;overflow:hidden}}
"""

OWN_NUMBER = re.compile(r"^\s*\d{1,2}[.)]\s")    # an item that starts with its own number, "1. Design"
_COUNT = re.compile(r"^\s*(\d{1,2})[.)]\s+")


def counted_steps(spec: SlideSpec) -> SlideSpec | None:
    """Points that carry their own numbers counting 1, 2, 3 ... in order, as steps with the numbers taken
    off: the template draws them as its numbered badges. With "1." typed in, the steps of EECE 503P C0
    slide 8 had no badges, unlike slide 2, and points written as bullets kept a bullet before their
    "1." (run 7403ef9683e2, row 344). Numbers that do not count up ("3." first, "2.1") stay. None when
    the slide is not such a list."""
    if spec.layout not in ("bullets", "steps") or len(spec.items) < 2:
        return None
    found = [_COUNT.match(item.text) for item in spec.items]
    if not all(found) or [int(match.group(1)) for match in found] != list(range(1, len(spec.items) + 1)):
        return None
    items = [item.model_copy(update={"text": item.text[match.end():], "bullet": True})
             for item, match in zip(spec.items, found)]
    return spec.model_copy(update={"layout": "steps", "items": items})

# A template slide becomes a PDF or PowerPoint page, so a rebuilt diagram on it keeps only what
# prints: its series names as a legend, with no buttons, sliders or hover values, and printed as it
# looks on screen (SLIDE_PRINT).
STATIC_DIAGRAMS = ("body .dg-tools,body .dg-params input,body .dg-tip,body .dg-tip.on{display:none}"
                   "body .dg-key{pointer-events:none}"
                   # An equation sizes itself from its box: centred to its content in a slide's figure
                   # it had none and vanished (row 238, run f7ea723fb1a9 slide 18).
                   ".figs .fig>.dg-eqs{align-self:stretch;flex:0 1 auto}" + SLIDE_PRINT)


def min_scale(min_font_px: int) -> float:
    """Smallest scale that keeps the smallest template text readable."""
    return min_font_px / (BASE_FONT_PX * SMALLEST_EM)


def fit_scales(min_font_px: int) -> list[float]:
    floor = min_scale(min_font_px)
    return [scale for scale in FIT_SCALES if scale >= floor - 1e-9] or [1.0]


def _lines(text: str) -> str:
    """Text with its own line breaks kept (run 27ac8a2e6150, slide 1: a name, an email and a course
    code on separate lines ran into one line). Blank and wrapped lines are left to the browser."""
    return "<br>".join(board_math.inline_html(line.strip()) for line in text.splitlines() if line.strip())


# A long list of short lines (the 25 shifted lines of a Caesar cipher on ch02 slide 16) is shown in two
# columns: in one it ran off the slide even at 70% text (row 269).
TWO_COLUMN_ITEMS = 12
TWO_COLUMN_CHARS = 40


# PDF to Slides (render_slide roles): the name of a point, before its colon, is bold.
_TERMS: ContextVar[bool] = ContextVar("render_terms", default=False)
TERM = re.compile(r"^([^:]{2,48}):\s+(\S.*)$", re.DOTALL)


def _point(text: str) -> str:
    """A point's text. With the type roles on, "Name: detail" has its name in bold."""
    found = TERM.match(text) if _TERMS.get() else None
    if found is None or "$" in found.group(1) or len(found.group(1).split()) > 6:
        return board_math.inline_html(text)
    return f'<b class="term">{board_math.inline_html(found.group(1))}:</b> {board_math.inline_html(found.group(2))}'


def _list(items: list[Item], tag: str = "ul") -> str:
    parts = []
    two = (tag == "ul" and len(items) >= TWO_COLUMN_ITEMS
           and all(len(item.text) <= TWO_COLUMN_CHARS and not item.sub for item in items))
    for item in items:
        names = [] if item.bullet else ["plain"]
        if not item.text and item.sub:
            names.append("cont")          # sub-bullets that continue after a plain line keep their indent
        cls = f' class="{" ".join(names)}"' if names else ""
        sub = ""
        if item.sub:
            sub = '<ul class="sub">' + "".join(f"<li>{board_math.inline_html(entry)}</li>" for entry in item.sub) + "</ul>"
        parts.append(f"<li{cls}>{_point(item.text)}{sub}</li>")
    cls = ' class="two"' if two else ""
    return f"<{tag}{cls}>{''.join(parts)}</{tag}>"


# A slide with no title (a tweet, an illustration, two pictures and their labels) starts a little below
# the top: its first part touched the template's top band on EECE 503P C0 slides 18 and 21 (row 339).
# After the template's CSS, so every template keeps it.
UNTITLED_GAP = "html body .content.untitled>:first-child{margin-top:40px}"


def _untitled(spec: SlideSpec) -> str:
    return "" if spec.title else " untitled"


def _heading(spec: SlideSpec) -> str:
    bridge = (f'<div class="bridge" data-role="bridge">{board_math.inline_html(spec.bridge.strip()[:120])}</div>'
              if spec.bridge.strip() else "")
    if not spec.title:
        return bridge
    return f'{bridge}<h1>{board_math.inline_html(spec.title)}</h1><div class="rule"></div>'


FIGURE_WIDTH = 1152         # the width under the content for figures, in px
FIGURE_ROOM = 600           # about the height left on a slide with no heading and no text
HEADING_PX, LINE_PX = 110, 40
FIGURE_GAP = 24


LINE_CHARS = 95             # about the characters of one line of text across the slide
MIN_BELOW = 220             # less room than this under the text, and wide figures go beside it
MIN_GRAPHIC_BELOW = 400     # a generated teaching graphic needs this much height under the text to be readable
MAX_SIDE_FIGURES = 3        # the most figures stacked in the column beside the text
SHORT_TEXT_LINES = 2        # text of at most this many lines leaves two or more figures the room under it


def _room_left(spec: SlideSpec) -> int:
    """About the height left under the heading and text. Each item counts its wrapped lines: counted
    as one line each, seven long steps left a 16:9 picture 0 px tall (creative slide 17, row 199)."""
    texts = [item.text for item in spec.items] + [sub for item in spec.items for sub in item.sub]
    texts += spec.text.splitlines()
    lines = sum(max(1, -(-len(text) // LINE_CHARS)) for text in texts)
    return FIGURE_ROOM - (HEADING_PX if spec.title else 0) - LINE_PX * lines


def figure_room(spec: SlideSpec) -> int:
    """About the height left for the figures under the heading and text, only to choose their grid."""
    return max(200, _room_left(spec))


def figure_grid(shown: list[dict], height: int = FIGURE_ROOM - HEADING_PX) -> tuple[int, int]:
    """(columns, rows) that show the figures under the content as big as they can be, never bigger than
    they are. One row of four made each figure 190 px wide on a 1152 px slide (run 27ac8a2e6150,
    slide 4). On a tie, the grid with fewer empty cells wins, so four figures make two by two."""
    if not shown:
        return 1, 1
    width = FIGURE_WIDTH
    best: tuple = ()
    for columns in range(1, len(shown) + 1):
        rows = -(-len(shown) // columns)
        cell_w = (width - FIGURE_GAP * (columns - 1)) / columns
        cell_h = (height - FIGURE_GAP * (rows - 1)) / rows
        smallest = min(min(cell_w / (f.get("width") or 4), cell_h / (f.get("height") or 3), 1.0) for f in shown)
        key = (round(smallest, 2), -(columns * rows - len(shown)), columns)
        if not best or key > best[0]:
            best = (key, columns, rows)
    return best[1], best[2]


SIDE_ROOM = 480             # the height of the figure column beside the text, in px
SIDE_WIDTH = 548            # its width, in px
SIDE_GAP = 16


def _side_heights(ids: list[str], figures: dict[str, dict]) -> str:
    """A style giving each picture in the column beside the text a share of the column's height, in
    proportion to its own size, so together they fit. Each was capped at 232 px whatever its size, so
    three figures ran off the slide and a big network diagram was shown as small as its legend
    (CENG415 ch1 slide 10, row 175)."""
    # A rebuilt figure shown as its picture (fits_slide False) is a picture here too (row 306).
    shown = [(figure_id, figures[figure_id]) for figure_id in dict.fromkeys(ids)
             if figure_id in figures and not (figures[figure_id].get("diagram")
                                              and figures[figure_id].get("fits_slide") is not False)]
    if len(shown) < 2:
        return ""
    heights = {figure_id: float(f["height"] or 1) * min(1.0, SIDE_WIDTH / float(f["width"] or 1))
               for figure_id, f in shown}
    room = SIDE_ROOM - SIDE_GAP * (len(shown) - 1)
    scale = min(1.0, room / sum(heights.values()))
    rules = "".join(f'.side.many .fig[data-figure="{escape(figure_id)}"] img{{max-height:{int(height * scale)}px}}'
                    for figure_id, height in heights.items())
    return f"<style>{rules}</style>"


PLACES = ("right", "left", "below")       # where the figures of a slide go (figure_place edits)


def picture_place(spec: SlideSpec, figures: dict[str, dict], number: int) -> str:
    """Where the slide's figures go. The lecturer's choice for its first figure counts (figure_place).
    Otherwise wide figures and the figure layout go below the content, and the others beside it,
    on the right on odd slides and the left on even ones, so pictures do not sit in the same place
    slide after slide (row 248)."""
    shown = [figures[figure_id] for figure_id in spec.figures if figure_id in figures]
    if len(shown) == 1 and shown[0].get("vision_place") == "hero" and not shown[0].get("place"):
        # Beside the text; alone under the title (visual_progress.picture_only) it takes the slide's width.
        return "below" if spec.layout == "figure" else "right" if number % 2 else "left"
    if spec.layout == "figure":
        if len(shown) == 1 and shown[0].get("vision_place") and len(spec.text.splitlines()) > 3:
            return "right" if number % 2 else "left"
        return "below"
    chosen = next((f.get("place") for f in shown if f.get("place") in PLACES), None)
    if chosen:
        return chosen
    if spec.source_figure_focus and len(shown) == 1 and not shown[0].get("size"):
        return "right" if number % 2 else "left"
    if len(shown) == 1 and shown[0].get("drawn") and shown[0].get("vision_kind") == "illustration":
        # A generated teaching graphic under a table or a list had 150 to 220 px left and showed as a sliver
        # (C2 run 99923d492549, slides 15, 24 and 33; Razan, 2 December 2026): under the text only with room
        # for it to be read, otherwise beside the text at the column's full width.
        if _room_left(spec) >= MIN_GRAPHIC_BELOW and spec.layout not in smart.DIAGRAMS:
            return "below"
        return "right" if number % 2 else "left"
    if len(shown) == 1:
        hint = shown[0].get("vision_place")
        if hint in ("left", "right") and spec.layout not in smart.DIAGRAMS:
            return hint
        if hint == "below" and _room_left(spec) >= MIN_BELOW and spec.layout not in smart.DIAGRAMS:
            return hint
    if spec.layout in smart.DIAGRAMS and len(shown) <= MAX_SIDE_FIGURES:
        return "right" if number % 2 else "left"
    if all(f["width"] >= WIDE * f["height"] for f in shown) and _room_left(spec) >= MIN_BELOW:
        return "below"
    # One very wide figure among others goes under the text too: beside it, stacked with a tall one,
    # the LLM diagram of EECE 503P C0 slide 36 (2.4 times wider than tall) was 139 x 59 px (row 342).
    if len(shown) > 1 and any(f["width"] >= VERY_WIDE * f["height"] for f in shown) and _room_left(spec) >= MIN_BELOW:
        return "below"
    # Two or more figures under a line or two of text go under it, side by side. Beside the text they
    # were stacked in one narrow column: EECE 490 C3 slides 47 and 49 showed two charts as small as
    # icons, slide 47's under a code panel and off the slide (run 89241de7de7a, row 299).
    # More figures than a column beside the text holds go under it too: four on EECE 490 C3 slide 92
    # were 44 px tall beside three lines (row 306).
    if len(shown) > MAX_SIDE_FIGURES:
        return "below"
    if len(shown) > 1 and _room_left(spec) >= FIGURE_ROOM - HEADING_PX - SHORT_TEXT_LINES * LINE_PX:
        return "below"
    return "right" if number % 2 else "left"


def is_cover(spec: SlideSpec, number: int) -> bool:
    """The lecture's cover: its first slide, in the title layout. A title slide further on is a section
    divider, drawn apart so it does not look like a second cover (row 289)."""
    return spec.layout == "title" and number == 1


def _body(spec: SlideSpec, figures: dict[str, dict], cover_logo: str = "", number: int = 1,
          cover: bool | None = None) -> tuple[str, str]:
    """Return (inner html, inline script) for the slide.

    Figures sit beside the content, or fill the slide in the figure layout. A cover and a quiz have none.
    """
    if spec.layout == "title":
        subtitle = f'<div class="subtitle">{board_math.inline_html(spec.subtitle)}</div>' if spec.subtitle else ""
        kind = "cover" if (is_cover(spec, number) if cover is None else cover) else "cover section"
        header = f'<div class="cover-header">{escape(spec.text)}</div>' if kind == "cover" and spec.text else ""
        trace = icons.cover_trace(spec.title) if spec.title_art and kind == "cover" else ""
        mark = icons.title_mark(spec.title) if spec.title_art else icons.pick("", spec.title)
        icon = icons.inline_svg(mark, "title-icon") if not trace else ""
        return (f'<div class="{kind}">{cover_logo}{header}{icon}<h1>{board_math.inline_html(spec.title)}</h1>'
                f'<div class="rule"></div>{subtitle}{trace}</div>'), ""
    if spec.layout == "explained":
        # Explain with an animation: the figure sits inside the explanation, with its circles over it.
        html = explained_html(spec, figure_html(spec.figures, on_fixed_slides(figures)))
        return f'<div class="strip"></div><div class="content{_untitled(spec)}">{_heading(spec)}{html}</div>', EXPLAINED_JS
    content, script = _content(spec)
    pictures = figure_html(spec.figures, on_fixed_slides(figures)) if spec.layout != "quiz" else ""
    shown = [figures[figure_id] for figure_id in spec.figures if figure_id in figures]
    place = picture_place(spec, figures, number)
    if pictures and place == "below":
        # Wide figures go under the content and take the rest of the slide.
        columns, rows = figure_grid(shown, figure_room(spec))
        grid = f"grid-template-columns:repeat({columns},minmax(0,1fr));grid-template-rows:repeat({rows},minmax(0,1fr))"
        figs = f'<div class="figs" style="{grid}">{pictures}</div>'
        # A picture that shows the points has its short note under it (pdf_layout.picture_tells).
        body = f"{figs}{content}" if spec.picture_note else f"{content}{figs}"
        return (f'<div class="strip"></div><div class="content below{_untitled(spec)}">{_heading(spec)}{body}'
                f'</div>'), script
    if pictures:
        side = "side many" if len(set(spec.figures)) > 1 else "side"
        sizes = _side_heights(spec.figures, figures) if side == "side many" else ""
        where = "withfig left" if place == "left" else "withfig"
        if spec.source_figure_focus and len(shown) == 1 and not (shown[0].get("place") or shown[0].get("size")):
            where += " source-figure-focus"
        if spec.layout in smart.DIAGRAMS:
            where += " diagram-content"
        if len(shown) == 1 and shown[0].get("vision_place") == "hero" and not shown[0].get("size"):
            where += " hero"
        content = (f'<div class="{where}"><div>{content}</div><div class="{side}">{sizes}{pictures}</div></div>')
    return f'<div class="strip"></div><div class="content{_untitled(spec)}">{_heading(spec)}{content}</div>', script


# Explain with an animation (explain_scene.py): the figure, the slide's parts appearing one by one at their
# times (data-at, read by pptx_export for PowerPoint entrance animations), and circles on the figure's labels.
# A browser run by the checks (navigator.webdriver) and printing show the finished slide.
EXPLAINED_CSS = """
.xpl{display:flex;gap:30px;align-items:center;height:480px}
.xpl-fig{flex:1 1 54%;height:100%;display:flex;align-items:center;justify-content:center;min-width:0}
.xpl-wrap{position:relative;display:inline-block;max-width:100%;max-height:100%;line-height:0}
.xpl-wrap .fig{margin:0;padding:0;border:0;max-width:100%}
.xpl-wrap .fig img{display:block;width:auto;height:auto;max-width:100%;max-height:470px}
.xpl-ring{position:absolute;transform:translate(-50%,-50%);border:5px solid var(--accent);
  border-radius:50%;box-sizing:border-box;pointer-events:none}
.xpl-parts{flex:1 1 46%;margin:0;padding:0;display:flex;flex-direction:column;gap:12px;min-width:0}
.xpl.solo .xpl-parts{flex:1 1 100%}
.xpl-parts>.xpl-part{margin:0;padding:10px 16px;border-left:7px solid var(--primary);background:var(--primary-soft);
  border-radius:10px;line-height:1.3}
.xpl-parts>.xpl-part:nth-child(even){border-left-color:var(--accent)}
.xpl-step{display:block;font-size:.72em;font-weight:700;color:var(--muted);margin-bottom:4px}
.xpl-math{display:block;font-family:'Cambria Math',Cambria,serif;font-size:1.1em}
.xpl-math math{display:inline-block}
.build{opacity:0;animation:xpl-in .5s ease-out forwards;animation-delay:var(--at)}
@keyframes xpl-in{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.xpl .xpl-wrap .xpl-ring{animation-name:xpl-fade;transform:translate(-50%,-50%)!important}
@keyframes xpl-fade{from{opacity:0}to{opacity:1}}
.xpl.illus .xpl-illus{flex:1 1 62%;height:100%;min-width:0;position:relative}
.xpl.illus.solo .xpl-illus{flex:1 1 100%}
.xpl-side{flex:0 1 36%;height:100%;display:flex;align-items:center;justify-content:center;min-width:0}
.xpl-side .fig{margin:0;max-width:100%}
.xpl-side .fig img{display:block;max-width:100%;max-height:440px;width:auto;height:auto}
.xpl-illus .dia{height:470px}
.nest{position:relative;height:470px}
.nest-ring{position:absolute;border:4px solid var(--primary);border-radius:44px;background:var(--primary-soft)}
.nest-ring.alt{border-color:var(--accent);background:var(--accent-soft)}
.nest-text{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;
  padding:4px 18px;box-sizing:border-box;line-height:1.2}
.nest-label{font-weight:700;color:var(--primary);font-size:1.05em}
.nest-rest{font-size:.72em;color:var(--text)}
.xpl-parts.drawn{flex:0 1 36%;gap:8px;max-height:100%}
.xpl-parts.drawn>.xpl-part{padding:7px 12px}
.xpl-thumb .fig{margin:0}.xpl-thumb .fig img{display:block;max-width:100%;max-height:150px;width:auto}
.xpl-thumb.small .fig img{max-height:70px}
.xpl-done .build{animation:none!important;opacity:1!important;transform:none!important}
@media print{.build{animation:none!important;opacity:1!important;transform:none!important}}
"""
EXPLAINED_JS = "if (navigator.webdriver) document.documentElement.classList.add('xpl-done');"


def illustration_html(plan: dict) -> str:
    """The model's illustration of an explained slide (explain_scene.plan), drawn by code, each shape at its time:
    nested rings for types inside types, or one of the diagram layouts (smart.py) with timed shapes."""
    shapes = plan.get("shapes") or []
    kind = plan.get("illustration")
    if kind == "nested":
        n = len(shapes)
        band = 100 / (n + 0.9)                     # each ring's own band at its top, the innermost gets the rest
        rings = []
        for k, shape in enumerate(shapes):
            at = float(shape["at"])
            rest = (f'<span class="nest-rest">{escape(shape["rest"])}</span>'
                    if shape.get("rest") and shape["rest"] != shape["label"] else "")
            rings.append(f'<div class="nest-ring build{" alt" if k % 2 else ""}" data-at="{at:.2f}" '
                         f'style="--at:{at:.2f}s;top:{k * band:.2f}%;left:{k * 5.5:.2f}%;right:{k * 5.5:.2f}%;'
                         f'bottom:{k * 2:.2f}%"><div class="nest-text" style="height:{100 * band / (100 - k * band):.2f}%">'
                         f'<span class="nest-label">{escape(shape["label"])}</span>{rest}</div></div>')
        return f'<div class="nest">{"".join(rings)}</div>'
    items = [{"text": shape["label"], "sub": [shape["rest"]] if shape.get("rest") and shape["rest"] != shape["label"] else []}
             for shape in shapes]
    drawn = SlideSpec.model_validate({"layout": kind, "items": items, "text": plan.get("center") or "",
                                      "builds": {"times": [shape["at"] for shape in shapes]}})
    return smart.html(drawn)


def explained_html(spec: SlideSpec, figure: str = "") -> str:
    """The explained layout: the model's illustration beside the slide's figure, or (no illustration) the figure
    with its circles and the slide's parts in order, each at its time."""
    plan = spec.builds or {}
    if plan.get("drawing"):
        # Explain with an animation (explain_drawing.py): the concept drawn step by step beside the slide's points.
        from . import explain_drawing

        parts = plan.get("parts") or []
        # The slide's points with their maths (board_math), smaller when there are many so the column fits beside
        # the drawing (it ran up into the title, ECG slide 2).
        chars = sum(len(p.get("text", "")) for p in parts)
        size = ".62em" if chars > 520 else ".68em" if chars > 380 else ".75em" if chars > 260 else ".8em"
        side = "".join(f'<div class="xpl-part build" data-at="{float(p["at"]):.2f}" style="--at:{float(p["at"]):.2f}s">'
                       f'{board_math.inline_html(p.get("text", ""))}</div>' for p in parts)
        # The slide's picture under its points, smaller when the points are many (it was pushed off the slide, ECG
        # slide 2); it is never left out, since it is the slide's own.
        picture = (f'<div class="xpl-thumb{" small" if chars > 380 else ""}">{figure}</div>' if figure else "")
        return (f'<div class="xpl illus"><div class="xpl-illus">{explain_drawing.html(plan["drawing"])}</div>'
                f'<div class="xpl-parts drawn" style="font-size:{size}">{side}{picture}</div></div>')
    if plan.get("shapes"):
        side = f'<div class="xpl-side">{figure}</div>' if figure else ""
        return f'<div class="xpl illus{"" if figure else " solo"}"><div class="xpl-illus">{illustration_html(plan)}</div>{side}</div>'
    parts = plan.get("parts") or []
    rings, items = [], []
    for part in parts:
        at = float(part.get("at", 0))
        timed = f'data-at="{at:.2f}"'
        for ring in part.get("rings") or []:
            # Sized to its label: the word's width and height plus a margin, never smaller than a small circle.
            w, h = float(ring.get("w") or 0) * 100, float(ring.get("h") or 0) * 100
            rings.append(f'<span class="xpl-ring build" {timed} style="--at:{at:.2f}s;'
                         f'left:{float(ring["x"]) * 100:.2f}%;top:{float(ring["y"]) * 100:.2f}%;'
                         f'width:max(52px,calc({w:.2f}% + 30px));height:max(44px,calc({h:.2f}% + 24px))"></span>')
        if part.get("kind") == "equation" and part.get("mathml"):
            step = ""
            if part.get("step"):
                step = (f'<span class="xpl-step">Step {int(part["step"])}'
                        + (f' · {escape(part["step_text"])}' if part.get("step_text") else "") + "</span>")
            # Maths drawn from the slide's own line (board_math, plain MathML only).
            items.append(f'<div class="xpl-part build" {timed} style="--at:{at:.2f}s">{step}<span class="xpl-math" '
                         f'data-role="figure" aria-label="{escape(part["text"])}">{part["mathml"]}</span></div>')
        else:
            # One block per part (not a list): PowerPoint gets one shape per part, each with its own time.
            items.append(f'<div class="xpl-part build" {timed} style="--at:{at:.2f}s">{escape(part.get("text", ""))}</div>')
    picture = f'<div class="xpl-fig"><div class="xpl-wrap">{figure}{"".join(rings)}</div></div>' if figure else ""
    return f'<div class="xpl{"" if figure else " solo"}">{picture}<div class="xpl-parts">{"".join(items)}</div></div>'


def _lead(spec: SlideSpec) -> str:
    return f'<p class="caption lead">{_lines(spec.text)}</p>' if spec.text else ""


def _content(spec: SlideSpec) -> tuple[str, str]:
    """What goes under the heading, for every layout but the cover: (html, inline script)."""
    if spec.layout == "bullets":
        # The lead in sentence above the points: "The entropy of ... is a number that ..." of EECE 490 C4
        # slide 201 had no place, both replies were refused and the slide had no page (row 318).
        rows = smart.icon_rows(spec.items)
        return _lead(spec) + (rows or _list(spec.items)), ""

    if spec.layout == "steps":
        # Every step shows: a template slide is printed or exported, so nothing is revealed by clicking.
        # Numbers that count 1, 2, 3 become the badges (row 344); other numbers of the slide's own
        # ("3. Design ...") get no second number (slide 67).
        spec = counted_steps(spec) or spec
        html = _list(spec.items, "ol")
        if any(OWN_NUMBER.match(item.text) for item in spec.items):
            html = html.replace("<ol>", '<ol class="own">', 1)
        # The slide's lead in sentence above its steps or cards: the PCA paragraph of EECE 490 C3 slide
        # 62 had no place, both replies were refused and the slide had no page (run 89241de7de7a, row 301).
        return _lead(spec) + html, ""

    if spec.layout == "two_column":
        columns = []
        # A column with no heading and no items is left out: on CENG415 ch3 slide 17 the right one
        # was drawn as an empty card beside the left (row 208).
        filled = [column for column in (spec.left, spec.right) if column and (column.heading or column.items)]
        # Both empty: no columns at all. EECE 490 C3 slide 110 (two pictures, no text) showed two empty
        # pink cards above them (run 89241de7de7a, row 300).
        for column in filled:
            heading = f"<h2>{board_math.inline_html(column.heading)}</h2>" if column and column.heading else ""
            columns.append(f'<div class="col">{heading}{_list(column.items if column else [])}</div>')
        # A line that belongs to neither column (a formula, a link) goes under both. With no place for
        # it, the model dropped "dnodal = dproc + dqueue + dtrans + dprop" from CENG415 ch1 slides 35
        # and 36 in every run (row 174).
        under = f'<p class="caption under">{_lines(spec.text)}</p>' if spec.text else ""
        one = ' style="grid-template-columns:1fr"' if len(columns) == 1 else ""
        return (f'<div class="cols"{one}>{"".join(columns)}</div>' if columns else "") + under, ""

    caption = f'<p class="caption">{_lines(spec.text)}</p>' if spec.text else ""
    if spec.layout == "table":
        header = ""
        if spec.headers:
            header = "<tr>" + "".join(f"<th>{escape(cell)}</th>" for cell in spec.headers) + "</tr>"
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in spec.rows
        )
        dense = ' class="dense"' if len(spec.rows) > DENSE_ROWS else ""
        # The slide's points above its table (row 268): ch02 slide 23 had three bullets and a key
        # matrix, and the table layout had no place for the bullets, so the model dropped them.
        points = _list(spec.items) if spec.items else ""
        return f"{points}{caption}<table{dense}>{header}{rows}</table>", ""

    if spec.layout == "callout":
        box = f'<div class="callout">{_lines(spec.text)}</div>' if spec.text else ""
        points = _list(spec.items) if spec.items else ""
        return (points + box if spec.worked_stage == "problem" else box + points), ""

    if spec.layout == "cards":
        # Each point is a card, its sub-points inside: still one list with its levels (row 251).
        cards = []
        for item, mark in zip(spec.items, smart.icon_names(spec.items)):
            sub = ('<ul class="sub">' + "".join(f"<li>{board_math.inline_html(entry)}</li>" for entry in item.sub) + "</ul>"
                   if item.sub else "")
            attrs = ' class="plain"' if not item.bullet else ""
            cards.append(f'<li{attrs}>{smart.icons.inline_svg(mark)}<span class="head">{board_math.inline_html(item.text)}</span>{sub}</li>')
        three = " three" if len(spec.items) in (3, 5, 6) else ""
        return _lead(spec) + f'<ul class="cards{three}">{"".join(cards)}</ul>', ""

    if spec.layout == "key_point":
        # The main point as a large first-level item, its sub-points under it (row 251).
        sub = "".join(f"<li>{board_math.inline_html(item.text)}</li>" for item in spec.items)
        return (f'<ul class="key"><li>{board_math.inline_html(spec.text)}<div class="rule"></div>'
                f'<ul class="sub">{sub}</ul></li></ul>'), ""

    if spec.layout in smart.DIAGRAMS:
        return smart.html(spec), ""

    if spec.layout == "figure":
        if spec.picture_note and spec.text:
            # The picture shows the points: its lead is a short note under it (pdf_layout.picture_tells).
            return f'<p class="caption picture-note">{_lines(spec.text)}</p>', ""
        return caption, ""

    # quiz, as on a printed page: the options lettered, then the answer and why
    options = "".join(f"<li>{escape(option)}</li>" for option in spec.options)
    answer = spec.options[spec.answer_index] if 0 <= spec.answer_index < len(spec.options) else ""
    why = f'<div class="explanation">{escape(spec.explanation)}</div>' if spec.explanation else ""
    html = (f'<div class="question">{escape(spec.question)}</div>'
            f'<ol class="options">{options}</ol>'
            f'<div class="answer"><div class="label" data-role="ui">Answer</div><div>{escape(answer)}</div>{why}</div>')
    return html, ""


def theme_variables(theme: Theme) -> str:
    """The four theme colours and see through tints of them, for the templates. Transparency is
    ignored by the colour check, so a tint is still a theme colour."""
    def tint(hex_color: str, alpha: float) -> str:
        red, green, blue = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
        return f"rgba({red},{green},{blue},{alpha})"
    # The same names as the lecture renderer (lesson_render), so a template written for one also
    # colours the other. "vanguard" used --muted for the cover subtitle, which slides did not define,
    # so the subtitle fell back to the background colour and could not be seen (row 250).
    values = {**theme.colors(), "surface": tint(theme.primary, 0.04), "primary-soft": tint(theme.primary, 0.08),
              "primary-line": tint(theme.primary, 0.3), "accent-soft": tint(theme.accent, 0.2),
              "line": tint(theme.text, 0.16), "muted": tint(theme.text, 0.72)}
    return ";".join(f"--{name}:{value}" for name, value in values.items())


def render_slide(spec: SlideSpec, theme: Theme, number: int, total: int,
                 scale: float = 1.0, min_font_px: int = 14, figures: dict[str, dict] | None = None,
                 footer: str = "", template: str = "classic", template_css: str | None = None,
                 logo: str = "", logo_place: str = "none", font_name: str = "",
                 as_cover: bool | None = None, cover_logo: str = "", roles: bool = False) -> str:
    """Build the full HTML document for one slide. `figures` are the pictures from figures.sources().
    `footer` is the course's footer text (knob footer_text), written on the left of the footer; the
    slide number is always on the right. `template` is the slide template (knob slide_template,
    templates.py): a layer of CSS over this stylesheet, so its layouts and checks stay the same.
    `template_css` is that layer itself, when the run kept it (knob slide_template_css), so a run
    looks the same even if its template is changed or withdrawn later. `logo` is the course logo as a PNG
    data URI (knob logo) and `logo_place` where it goes (knob logo_place, logo.PLACES). `roles` (PDF to
    Slides): titles, labels and text each in their own font, and the name of a point in bold."""
    font = f"{BASE_FONT_PX * scale:.2f}".rstrip("0").rstrip(".")
    css = CSS % {"w": SLIDE_WIDTH, "h": SLIDE_HEIGHT, "font": font, "foot": max(14, min_font_px),
                 "below": SLIDE_HEIGHT - 14}
    variables = theme_variables(theme)
    css += closed(template_css if template_css is not None else slide_css(template))     # row 324
    css += NO_FIGURE_FRAME                                                               # row 326
    css += UNTITLED_GAP                                                                  # row 339
    css += f":root{{--fit:{scale}}}"       # code panels shrink with the slide's text (row 284)
    if spec.worked_stage == "problem":
        css += """
.content>ul{margin-top:.95em;max-width:1050px;font-size:1.19em}
.content>ul>li{margin-bottom:.55em}
.content>.callout{max-width:1040px;margin-top:1.2em;padding:.65em .85em;font-size:1.24em}
"""
    elif spec.worked_stage == "result":
        css += """
.content>.callout{margin-top:1.25em;padding:.4em .65em;font-size:2.55em;color:var(--primary)}
.content>.callout .math-eq{border:0;background:transparent;padding:0}
"""
    if spec.layout == "explained":
        css += EXPLAINED_CSS                                     # Explain with an animation (explain_scene.py)
        if (spec.builds or {}).get("illustration") in smart.DIAGRAMS:
            css += smart.CSS
        if (spec.builds or {}).get("drawing"):
            from . import explain_drawing

            css += explain_drawing.CSS
    # The closing Thank you is drawn as a cover too (export.thank_you_page).
    cover = is_cover(spec, number) if as_cover is None else as_cover and spec.layout == "title"
    # Keep the full title rail for long headings. The footer is outside slide content.
    if not cover and logo_place in ("top_right", "cover_top_right") and len(spec.title.strip()) > 64:
        logo_place = "footer"
    cover_logo_html, foot_logo, foot_left = logo_parts(logo, logo_place, cover, cover_logo)
    token = _TERMS.set(roles)
    try:
        inner, script = _body(spec, figures or {}, cover_logo_html, number, cover)
    finally:
        _TERMS.reset(token)
    if spec.layout in smart.DIAGRAMS:
        css += smart.CSS
    elif spec.layout in ("bullets", "cards") and '<svg class="icon"' in inner:
        css += smart.ICON_CSS
    diagram_css, diagram_script = page_assets(inner)
    css += diagram_css + (STATIC_DIAGRAMS if diagram_css else "")
    # The course or project font (knob font), built into the page: last, so it is the one used.
    css += font_css(font_name)
    if roles:
        css += roles_css(font_name)
        if spec.layout not in smart.DIAGRAMS:
            # The slide's lead line in the dotted box of a picture's note (Razan liked it on slide 7): on a
            # slide with no diagram it marks what the slide is about.
            css += (".caption.lead,.content>p.caption:not(.under):not(.picture-note){display:block;width:fit-content;"
                    "max-width:100%;box-sizing:border-box;padding:10px 18px;border:2px dotted var(--primary);"
                    "border-radius:10px;background:var(--primary-soft)}")
    script += diagram_script
    page_class = "pageno cover-pageno" if cover else "pageno"
    course_class = "foot-course cover-pageno" if cover else "foot-course"
    # The footer text moves right of a footer logo.
    shift = f' style="left:{foot_left}px"' if foot_logo else ""
    course = f'<div class="{course_class}"{shift}>{escape(footer)}</div>' if footer else ""
    script_tag = f"<script>{script}</script>" if script else ""
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en"><head><meta charset="utf-8"><title>Slide {number}</title>'
        f"<style>:root{{{variables}}}{css}</style></head>"
        f"<body>{inner}{foot_logo}{course}<div class=\"{page_class}\">{number} / {total}</div>{script_tag}</body></html>"
    )
