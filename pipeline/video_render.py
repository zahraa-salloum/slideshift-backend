"""The interactive chapter page of Video mode, on Papermorph's engine and player
(video_assets/papermorph, MIT, see NOTICE.md there).

A chapter is Papermorph's chapter format: CHAPTER, TIMINGS (each beat's voice, marks and captions)
and BEATS ([id, title, (m, D) => {...}, extra]), then boot(). This module writes that page:

  * the palette is the theme: the board and ink settings and the six hues are all theme colours;
  * each beat's voice is inside the page (TIMINGS[id].src), so the page is one sandboxed file;
  * each beat has two pieces of code: the model's (video_code.py, linted and checked) and a fallback
    written here from the beat's lesson section. A beat whose code throws plays its fallback;
  * the chapter's quiz questions are Papermorph question cards (quiz, choice) after their section,
    and the film waits for an answer;
  * SlideShift helpers for things the model and the fallback both need: LINES (wrapped text),
    BOX (a framed label), FIGURE (a picture of the book), LINK (an arrow between two boxes).
Data is JSON in the page with no < > or &, and code is only embedded after checks/animation.py passed it.
"""
from __future__ import annotations

import base64
import json
import re
from html import escape
from pathlib import Path

from . import board_math
from .checks import equations
from .checks.narration import MARK, spoken
from .checks.text_source import tokens
from .schemas import Theme

ENGINE = Path(__file__).resolve().parent / "video_assets" / "papermorph"
HOLD = 0.6                 # Papermorph's HOLD: the picture stays this long after a beat's voice and motion end


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _mix(a: str, b: str, share: float) -> str:
    """`share` of colour a over colour b, as #rrggbb (Papermorph's COL needs solid colours)."""
    ra, rb = _rgb(a), _rgb(b)
    return "#{:02x}{:02x}{:02x}".format(*(round(x * share + y * (1 - share)) for x, y in zip(ra, rb)))


def palette(theme: Theme) -> dict[str, str]:
    """Papermorph's palette from the four theme colours: a light board in the background colour, ink in
    the text colour, tasks and questions in the primary and accent colours. Every other shade is a mix
    of two theme colours, and the six hues alternate primary and accent."""
    bg, text, primary, accent = theme.background, theme.text, theme.primary, theme.accent
    return {
        "page": bg, "board": bg, "panel": _mix(primary, bg, 0.05), "edge": _mix(text, bg, 0.18),
        "chalk": text, "dim": _mix(text, bg, 0.7), "faint": _mix(text, bg, 0.4),
        "task": primary, "quiz": accent, "good": primary, "bad": accent,
        "nat": primary, "whole": accent, "int": primary, "rat": accent, "irr": primary, "real": accent,
        "rule": _mix(text, bg, 0.12), "track": _mix(text, bg, 0.12), "track-ask": _mix(accent, bg, 0.3),
        "bar-edge": _mix(text, bg, 0.12), "hover": _mix(text, bg, 0.08), "veil": _mix(text, bg, 0.85),
        "on-fill": bg,
    }


def allowed_colors(theme: Theme) -> set[tuple[int, int, int]]:
    """The colours a checked frame may show: the theme's and the mixes of them the palette makes."""
    return {_rgb(value) for value in palette(theme).values()} | {_rgb(v) for v in theme.colors().values()}


def theme_css(theme: Theme, font: str = "") -> str:
    values = palette(theme)
    css = "".join(f"--{name}:{value};" for name, value in values.items())
    css += "--vignette:rgba(0,0,0,0);color-scheme:light;"
    if font:
        css += f"--ui:'{font}',system-ui,sans-serif;"
    return css


def js_json(value: object) -> str:
    """A JavaScript value (string, list, object) with no < > or &, so it can never end or open a tag."""
    return (json.dumps(value, ensure_ascii=True)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def js_string(value: str) -> str:
    return js_json(str(value))


# ------------------------------------------------------------------ marks
def mark_times(say: str, explain: str, words: list[tuple[str, float, float]]) -> dict[str, float]:
    """The time each [[mark]] of a beat is said: the start of the word after it, on the clip's clock."""
    pieces = MARK.split(say)
    said = len(spoken(say).split())
    total = said + len(explain.split())
    times: dict[str, float] = {}
    before = 0
    for index, piece in enumerate(pieces):
        if index % 2 == 0:
            before += len(piece.split())
            continue
        if not words:
            times[piece] = 0.0
            continue
        position = min(len(words) - 1, before if len(words) == total else round(before * len(words) / max(total, 1)))
        times[piece] = round(words[position][1], 3)
    return times


# ---------------------------------------------------- SlideShift helpers (JS)
HELPERS_JS = r"""
/* SlideShift helpers on Papermorph's engine. Fixed code, shared by the model's beats and the fallback. */
const SS_FAILED = {};
const SS_BEAT = {};
const SS_MEASURE = document.createElement('canvas').getContext('2d');
function SS_wrap(str, w, size, weight) {
  SS_MEASURE.font = weight + ' ' + size + 'px ' + UI;
  const lines = [];
  let line = '';
  for (const word of String(str).trim().split(/\s+/)) {
    const next = line ? line + ' ' + word : word;
    if (line && SS_MEASURE.measureText(next).width > w) {
      lines.push(line);
      line = word;
    } else line = next;
  }
  if (line) lines.push(line);
  return lines;
}
const SS_SUP = {'0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹','-':'⁻','−':'⁻','+':'⁺',
  'n':'ⁿ','x':'ˣ','y':'ʸ','k':'ᵏ','i':'ⁱ','a':'ᵃ','b':'ᵇ','c':'ᶜ','d':'ᵈ','e':'ᵉ','m':'ᵐ','t':'ᵗ'};
const SS_SUB = {'0':'₀','1':'₁','2':'₂','3':'₃','4':'₄','5':'₅','6':'₆','7':'₇','8':'₈','9':'₉','a':'ₐ','e':'ₑ','o':'ₒ',
  'x':'ₓ','h':'ₕ','k':'ₖ','l':'ₗ','m':'ₘ','n':'ₙ','p':'ₚ','s':'ₛ','t':'ₜ','-':'₋','+':'₊'};
function SS_pretty(str) {
  // A line of plain text (a heading, a label, a caption) shows "log_2" and "3^x" as log₂ and 3ˣ when every character
  // has a small form; the rest stays as written (logarithms sheet: "Problem: Solve 3^x = 20" on the title).
  const small = (body, table) => [...body].every(c => c in table) ? [...body].map(c => table[c]).join('') : null;
  return String(str)
    .replace(/(?<=[A-Za-z0-9)])_(\{([^}]*)\}|([A-Za-z0-9])(?![A-Za-z_]))/g, (m, all, braced, one) => small(braced ?? one, SS_SUB) ?? m)
    .replace(/(?<=[A-Za-z0-9)])\^(\{([^}]*)\}|([-−]?[A-Za-z0-9]+))/g, (m, all, braced, one) => small(braced ?? one, SS_SUP) ?? m);
}
function SS_fit(str, w, h, size, weight) {
  str = SS_pretty(str);
  for (let font = size; font >= 8; font -= 1) {
    const lines = SS_wrap(str, w, font, weight);
    const step = Math.ceil(font * 1.3);
    if (lines.length * step <= h && lines.every(line => SS_MEASURE.measureText(line).width <= w)) {
      return { lines, size: font, step };
    }
  }
  throw new Error('Text does not fit its drawing area');
}
function LINES(p, str, { x = 120, y = 300, w = 1360, size = 34, fill = COL.chalk, weight = 500, anchor = 'start', o = 0, middle = false, h = 300 } = {}) {
  const fit = SS_fit(str, w, h, size, weight);
  const height = fit.lines.length * fit.step;
  const top = middle ? y - height / 2 : y - fit.size;
  const g = G(p, { o });
  g.setAttribute('data-lines', '1');
  fit.lines.forEach((text, i) => T(g, text, { x, y: top + fit.size + i * fit.step, size: fit.size, fill, weight, anchor }));
  g._box = [anchor === 'middle' ? x - w / 2 : anchor === 'end' ? x - w : x, top, w, height];
  return g;
}
function STACK(p, items, w) {
  const x = 170, top = 232, gap = 24, height = 580;
  for (const size of [38, 34, 30, 26, 22, 18, 14]) {
    const fits = items.map(text => SS_fit(text, w, height, size, 500));
    if (fits.reduce((sum, fit) => sum + fit.lines.length * fit.step, 0) + gap * (items.length - 1) > height) continue;
    let y = top;
    return items.map((text, i) => {
      const fit = fits[i], group = SS_LIFT(G(p, { o: 0 }), true);
      mk('circle', { cx: x - 30, cy: y + fit.size * .62, r: 8, fill: COL.whole }, group);
      LINES(group, text, { x, y: y + fit.size, w, h: height, size: fit.size, o: 1 });
      y += fit.lines.length * fit.step + gap;
      return group;
    });
  }
  throw new Error('The section does not fit on the stage');
}
// A light shadow under each new item (a CSS class in the theme's text colour, never a colour of
// the model's). It fades in with the item, so it is seen where something appears.
function SS_LIFT(e, soft) { e.classList.add(soft ? 'ss-lift-soft' : 'ss-lift'); return e; }
function BOX(p, label, { x = 640, y = 380, w = 320, h = 140, tone = 'task', size = 30, o = 0 } = {}) {
  const ink = COL[tone] || COL.task, g = SS_LIFT(G(p, { x, y, o }));
  mk('rect', { x: 0, y: 0, width: w, height: h, rx: 18, fill: COL.board, stroke: ink, 'stroke-width': 4 }, g);
  LINES(g, label, { x: w / 2, y: h / 2, w: w - 36, h: h - 24, size, fill: ink, weight: 700, anchor: 'middle', o: 1, middle: true });
  g._box = [x, y, w, h];
  return g;
}
function FIGURE(p, id, { x = 400, y = 200, w = 800, h = 560, o = 0 } = {}) {
  const src = SS_FIGURES[id];
  if (!src) throw new Error('no figure ' + String(id).slice(0, 20));
  const g = SS_LIFT(G(p, { x, y, o }));
  mk('image', { href: src, x: 0, y: 0, width: w, height: h, preserveAspectRatio: 'xMidYMid meet' }, g);
  g._box = [x, y, w, h];
  return g;
}
// The safe scene (row R39): a beat whose own scene failed the stage check is drawn again with this,
// which can not overlap, clip or go blank. Lines are measured and grouped into pages that fit the area
// below the heading; each figure is a page of its own. Pages follow each other over the beat, and a
// page is gone before the next one comes in, so two pages are never on the stage together.
function SS_SAFE(p, items, figs, D) {
  const x = 170, top = 250, bottom = 850, w = 1260, gap = 22, height = bottom - top;
  const pages = [];
  let page = [], used = 0;
  for (const text of items) {
    const fit = SS_fit(text, w, height, 34, 500), h = fit.lines.length * fit.step;
    if (page.length && used + gap + h > height) { pages.push(page); page = []; used = 0; }
    used += (page.length ? gap : 0) + h;
    page.push({ text, fit });
  }
  if (page.length) pages.push(page);
  for (const id of figs) if (SS_FIGURES[id]) pages.push(id);
  const slot = D / Math.max(1, pages.length);
  pages.forEach((pg, i) => {
    const g = G(p, { o: 0 }), start = i ? i * slot + .35 : 0;
    if (typeof pg === 'string') FIGURE(g, pg, { x: 240, y: 240, w: 1120, h: 610, o: 1 });
    else {
      let y = top;
      pg.forEach(({ text, fit }, j) => {
        const item = SS_LIFT(G(g, { o: 0 }), true);
        mk('circle', { cx: x - 30, cy: y + fit.size * .62, r: 8, fill: COL.whole }, item);
        LINES(item, text, { x, y: y + fit.size, w, h: height, size: fit.size, o: 1 });
        show(item, start + .1 + .45 * slot * j / pg.length, .4);
        y += fit.lines.length * fit.step + gap;
      });
    }
    show(g, start, .3);
    if (i < pages.length - 1) hide(g, (i + 1) * slot, .3);
  });
  return pages.length;
}
function LINK(p, a, b, t0, { tone = 'task' } = {}) {
  if (!a || !a._box || !b || !b._box) throw new Error('LINK needs two placed boxes');
  const [ax, ay, aw, ah] = a._box, [bx, by, bw, bh] = b._box;
  const ca = [ax + aw / 2, ay + ah / 2], cb = [bx + bw / 2, by + bh / 2];
  const edge = (box, c, to) => { const dx = to[0] - c[0], dy = to[1] - c[1];
    const k = Math.min(dx ? box[2] / 2 / Math.abs(dx) : 1e9, dy ? box[3] / 2 / Math.abs(dy) : 1e9) + 0.04; return [c[0] + dx * k, c[1] + dy * k]; };
  const s = edge(a._box, ca, cb), e = edge(b._box, cb, ca), ang = Math.atan2(e[1] - s[1], e[0] - s[0]), q = 18;
  const ink = COL[tone] || COL.task;
  const line = path(p, `M${s[0]} ${s[1]}L${e[0]} ${e[1]}`, { stroke: ink, 'stroke-width': 5, fill: 'none', 'stroke-linecap': 'round' }, { d: 0 });
  const head = path(p, `M${e[0]} ${e[1]}L${e[0] - q * Math.cos(ang - .45)} ${e[1] - q * Math.sin(ang - .45)}L${e[0] - q * Math.cos(ang + .45)} ${e[1] - q * Math.sin(ang + .45)}Z`, { fill: ink }, { o: 0 });
  draw(line, t0, .8); show(head, t0 + .7, .2);
  return line;
}
"""


# A light shadow in the theme's text colour. The colour check reads fills and strokes, and a shadow
# is neither, so it stays a fixed rule here: code decides it, the model can not set or change it.
LIFT_CSS = ("#scene .ss-lift{filter:drop-shadow(0 6px 12px color-mix(in srgb,var(--chalk) 16%,transparent))}"
            "#scene .ss-lift-soft{filter:drop-shadow(0 3px 6px color-mix(in srgb,var(--chalk) 10%,transparent))}")

QUIZ_CSS = """
.card.band.quiz {
  top: auto !important;
  bottom: 16px;
  grid-template-columns: 108px minmax(0, 1fr);
  grid-template-areas: "pic head" "pic body" "pic fb" ". acts";
  row-gap: 12px;
  max-height: 610px;
  overflow: auto;
  animation-name: ss-quiz-in;
}
@keyframes ss-quiz-in { from { opacity: 0; transform: translateY(-10px); } }
.band.quiz .body, .band.quiz .head, .band.quiz .opt { min-width: 0; overflow-wrap: anywhere; }
.band.quiz .opt { max-width: 100%; text-align: start; }
"""


# --------------------------------------------------------------- fallback
PAGE_FOOTER = re.compile(r"^\s*(page\s*)?\d{1,3}\s*(of|/)\s*\d{1,3}\s*$", re.IGNORECASE)


def _items(section: dict) -> list[str]:
    """The section's points, without a page footer the lesson plan copied ("Page 1 of 9", run bjtvideo02)."""
    return [item for item in _all_items(section) if not PAGE_FOOTER.match(str(item))]


def _all_items(section: dict) -> list[str]:
    items = []
    for item in section.get("items") or []:
        if isinstance(item, dict):
            text = item.get("title") or item.get("text") or ""
            if item.get("title") and item.get("text"):
                text = f"{item['title']}: {item['text']}"
            items.append(text)
        elif isinstance(item, str):
            items.append(item)
    for row in section.get("rows") or []:
        items.append(" · ".join(str(cell) for cell in row))
    for group in section.get("groups") or []:
        items.append(f"{group.get('label', '')}: {', '.join(group.get('items') or [])}")
    if not items and section.get("text"):
        # A full stop after an initial ("J. J. Thomson") or a short abbreviation ("e.g.") ends no sentence
        # (atoms run 7f7e32ce4124 showed "…proposed by J." and "J." as two points).
        sentences = [s.strip() for s in re.split(r"(?<![A-Z])(?<!\b[a-z]\.[a-z])(?<!\be\.g)(?<!\bi\.e)\.\s+(?=[A-Z0-9(‘\"])",
                                                  str(section["text"]).replace("\n", " ")) if s.strip()]
        items = [s if s.endswith(".") else s + "." for s in sentences[:5]]
    return [" ".join(text.split())[:200] for text in items if text.strip()][:6]


def fallback_code(beat: dict, section: dict | None, title: str, figures: list[str]) -> str:
    """The beat's animation written by code from its lesson section, on Papermorph's engine: the heading
    comes in, the parts build one by one on the beat's reveal marks (or spread over the beat), a
    highlighted phrase pulses its part, and a figure is shown and slowly zoomed."""
    if section is None:
        return (f"const p = panel(0);\n"
                f"const t = LINES(p, {js_string(title)}, {{x: 800, y: 440, w: 1300, size: 64, weight: 700, anchor: 'middle', middle: true, fill: COL.task}});\n"
                "show(t, .3, .9);")
    heading = section.get("heading") or title
    lines = ["const p = panel(0);",
             f"const t = LINES(p, {js_string(heading)}, {{x: 120, y: 110, w: 1360, h: 112, size: 52, weight: 700, fill: COL.task}});",
             "show(t, 0, .3);",
             "mk('rect', {x: 120, y: 190, width: 96, height: 6, rx: 3, fill: COL.whole}, p);"]
    items = _items(section)
    if figures and not items:
        lines += [f"const f = FIGURE(p, {js_string(figures[0])}, {{x: 300, y: 210, w: 1000, h: 620}});",
                  "show(f, .6, .8);", "tw(f, {s: 1.06}, D * .45, Math.max(1, D * .5));"]
        return "\n".join(lines)
    if not items:
        return "\n".join(lines)
    if figures:
        lines += [f"const f = FIGURE(p, {js_string(figures[0])}, {{x: 890, y: 230, w: 600, h: 530}});",
                  "show(f, .2, .5);"]
    reveals = sorted((name, action["reveal"]) for name, action in beat["marks"].items() if "reveal" in action)
    shown: dict[int, str] = {}
    for name, count in reveals:
        for index in range(count):
            shown.setdefault(index, name)
    lines.append(f"const ids = STACK(p, {js_json(items)}, {660 if figures else 1260});")
    for index in range(len(items)):
        name = shown.get(index)
        when = f"m({js_string(name)})" if name else f"D * {min(0.85, 0.55 * index / len(items)):.3f}"
        lines.append(f"show(ids[{index}], {when}, .5);")
    for name, action in beat["marks"].items():
        if "highlight" in action:
            wanted = " ".join(tokens(action["highlight"]))
            target = next((i for i, text in enumerate(items) if wanted and wanted in " ".join(tokens(text))), None)
            if target is not None:
                lines.append(f"pulse(ids[{target}], m({js_string(name)}), 1.04);")
            elif wanted and wanted in " ".join(tokens(heading)):
                lines.append(f"pulse(t, m({js_string(name)}), 1.04);")
    return "\n".join(lines)


def _drawn_equation_ok(text: str) -> bool:
    # The same rule as the stage check: a short line with "=" must be a complete, true equation (row R37).
    return not ("=" in text and len(re.findall(r"[A-Za-z]{3,}", text)) <= 6 and not equations.sound(text))


def safe_code(section: dict | None, title: str, figures: list[str]) -> str:
    """The safe scene of a beat (row R39): the heading, then the section's lines stacked in pages that
    fit, then each figure alone. No motion but fading in and out, so nothing can overlap or leave the
    stage. `section` must be the book version (video.book_section), so every line is the book's."""
    # Notation as printed, never as code: the backprop safe pages read "\Theta₂1^(2)" (run 86f40f558427).
    heading = board_math.readable((section or {}).get("heading") or title)
    items = [board_math.readable(text) for text in (_items(section) if section else []) if _drawn_equation_ok(text)]
    lines = ["const p = panel(0);",
             f"const t = LINES(p, {js_string(heading)}, {{x: 240, y: 118, w: 1240, h: 112, size: 52, weight: 700, fill: COL.task}});",
             "show(t, 0, .3);",
             "mk('rect', {x: 240, y: 196, width: 96, height: 6, rx: 3, fill: COL.whole}, p);"]
    if items or figures:
        lines.append(f"SS_SAFE(p, {js_json(items)}, {js_json(list(figures))}, D);")
    return "\n".join(lines)


# -------------------------------------------------------------- questions
def questions_of(spec: dict, beats: list[dict]) -> list[dict]:
    """The quiz questions of the chapter's lesson plan, each placed after the last beat of a section at
    or before its own. The lesson checks already passed them."""
    found = []
    for position, section in enumerate(spec.get("sections") or [], start=1):
        if section.get("component") != "quiz":
            continue
        after = max((index for index, beat in enumerate(beats) if beat["section"] <= position), default=len(beats) - 1)
        for number, q in enumerate(section.get("questions") or [], start=1):
            options = [board_math.plain_text(" ".join(str(o).split()))[:200] for o in q.get("options") or []][:6]
            if len(options) < 2:
                continue
            answer = int(q.get("answer_index") or 0)
            found.append({"id": f"q{position}_{number}", "after": after,
                          "question": board_math.plain_text(str(q.get("question", "")))[:300],
                          "options": options, "answer": answer if 0 <= answer < len(options) else 0,
                          "explanation": board_math.plain_text(str(q.get("explanation") or ""))[:400]})
    return found


# -------------------------------------------------------------------- page
def _uri(data: bytes, media: str) -> str:
    return f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"


BOOT_JS = r"""
const BEATS = [];
SS_DATA.beats.forEach((b, i) => {
  const n = i + 1;
  BEATS.push(['b' + n, b.title, (m, D) => {
    const own = SS_BEAT['m' + n], spare = SS_BEAT['f' + n];
    try { (own || spare)(m, D); }
    catch (e) { SS_FAILED[i] = String(e && e.message || e).slice(0, 300); if (own && spare) spare(m, D); }
  }, b.extra || {}]);
  const q = SS_DATA.questions.filter((x) => x.after === i);
  if (q.length) BEATS.push(['q' + n, 'Question', () => { SS_QUESTION_SCENE(q, SS_DATA.questions); }, {
    dur: 1, lead: false,
    ask: (done) => quiz(BAND, q.map((x) => ({ id: x.id, prompt: x.question,
      build: choice(x.options, x.answer, x.explanation || 'Right.', x.options.map(() => x.explanation ? 'Not quite. ' + x.explanation : 'Not quite.')) })), done),
  }]);
});
// The closing scene (Razan, 29 November 2026): the student sees that the video is over, what it covered and what
// comes next. Drawn by code in the theme colours, no narration.
BEATS.push(['end', 'The end', () => { SS_END_SCENE(); }, { dur: 5, lead: false }]);
boot();
SS_COVER_OUTLINE();
SS_COVER_ART();
"""

# Templates of the beginning, the question pauses and the end (Razan, 29 November 2026): the same in every video, in
# the theme's colours, text from the plan only (the section headings, the chapter titles).
TEMPLATES_JS = r"""
function SS_QUESTION_SCENE(here, all) {
  // Behind a question: a question mark in a circle and which question it is, so the pause reads as a question.
  const p = panel(0), first = all.indexOf(here[0]) + 1;
  const ring = mk('circle', {cx: 800, cy: 215, r: 112, fill: COL.task}, p);
  ring.style.opacity = '.12';
  mk('circle', {cx: 800, cy: 215, r: 84, fill: COL.task}, p);
  T(p, '?', {x: 800, y: 262, size: 132, weight: 800, fill: COL.board, anchor: 'middle'});
  T(p, 'Check your understanding', {x: 800, y: 390, size: 40, weight: 700, fill: COL.task, anchor: 'middle'});
  const which = here.length > 1 ? `Questions ${first} to ${first + here.length - 1} of ${all.length}` : `Question ${first} of ${all.length}`;
  T(p, which, {x: 800, y: 440, size: 26, weight: 500, fill: COL.dim, anchor: 'middle'});
}
function SS_END_SCENE() {
  // The closing scene: a check mark, the chapter, its sections ticked one by one, and the next chapter.
  const p = panel(0), outline = SS_DATA.outline || [];
  const badge = G(p, {o: 0});
  mk('circle', {cx: 800, cy: 190, r: 86, fill: COL.task}, badge);
  path(badge, 'M760 192 L790 222 L846 160', {fill: 'none', stroke: COL.board, 'stroke-width': 16,
       'stroke-linecap': 'round', 'stroke-linejoin': 'round'}, {d: 1});
  show(badge, .1, .4);
  const head = LINES(p, `End of Chapter ${CHAPTER.number}`, {x: 800, y: 340, w: 1200, h: 70, size: 52, weight: 700,
                     anchor: 'middle', middle: true, fill: COL.task});
  show(head, .4, .35);
  const name = LINES(p, CHAPTER.title, {x: 800, y: 402, w: 1200, h: 50, size: 32, anchor: 'middle', middle: true, fill: COL.dim});
  show(name, .55, .35);
  const shown = outline.slice(0, 5), top = 470, row = 52;
  shown.forEach((text, k) => {
    const g = G(p, {o: 0}), y = top + k * row;
    mk('circle', {cx: 560, cy: y, r: 15, fill: COL.task}, g);
    path(g, `M552 ${y} L558 ${y + 6} L569 ${y - 6}`, {fill: 'none', stroke: COL.board, 'stroke-width': 4,
         'stroke-linecap': 'round'}, {d: 1});
    LINES(g, text, {x: 592, y: y + 11, w: 640, h: 44, size: 28, fill: COL.chalk, o: 1});
    show(g, .8 + k * .35, .3);
  });
  if (SS_DATA.next) {
    const next = LINES(p, 'Next: ' + SS_DATA.next, {x: 800, y: top + shown.length * row + 40, w: 1200, h: 46, size: 30,
                       weight: 600, anchor: 'middle', middle: true, fill: COL.task});
    show(next, .9 + shown.length * .35, .35);
  }
}
function SS_COVER_ART() {
  // A small opening animation above the title (Razan, 2 December 2026): one node for each part of the video,
  // joined by a path a dot travels along, lighting each part in turn. Drawn by code in the theme colours, no words.
  const kicker = document.querySelector('#cover .cover-k');
  if (!kicker) return;
  const n = Math.max(3, Math.min(5, (SS_DATA.outline || []).length || 3)), w = 520, h = 120, gap = (w - 80) / (n - 1);
  const xs = Array.from({length: n}, (_, i) => 40 + i * gap), ys = xs.map((_, i) => (i % 2 ? 78 : 42));
  const d = xs.map((x, i) => (i ? 'L' : 'M') + x + ' ' + ys[i]).join(' ');
  const svgNs = 'http://www.w3.org/2000/svg', svg = document.createElementNS(svgNs, 'svg');
  svg.setAttribute('class', 'ss-cover-art'); svg.setAttribute('viewBox', `0 0 ${w} ${h}`); svg.setAttribute('aria-hidden', 'true');
  const add = (tag, attrs) => { const e = document.createElementNS(svgNs, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); svg.append(e); return e; };
  add('path', {d, class: 'ss-art-line', pathLength: 100});
  xs.forEach((x, i) => {
    add('circle', {cx: x, cy: ys[i], r: 22, class: 'ss-art-node', style: `animation-delay:${(i * 3.2 / n).toFixed(2)}s`});
    add('text', {x, y: ys[i] + 7, class: 'ss-art-num', 'text-anchor': 'middle'}).textContent = String(i + 1);   // the parts below
  });
  const dot = add('circle', {r: 7, class: 'ss-art-dot'});
  const move = document.createElementNS(svgNs, 'animateMotion');
  move.setAttribute('dur', '3.2s'); move.setAttribute('repeatCount', 'indefinite'); move.setAttribute('path', d);
  dot.append(move);
  kicker.before(svg);
}
function SS_COVER_OUTLINE() {
  // The beginning: what the video covers, under its title, before Play.
  const outline = (SS_DATA.outline || []).slice(0, 5), go = document.querySelector('#cover .go');
  if (!outline.length || !go) return;
  const box = document.createElement('div');
  box.className = 'ss-outline';
  const label = document.createElement('p');
  label.className = 'ss-outline-k';
  label.textContent = 'In this video';
  box.append(label);
  const list = document.createElement('ol');
  for (const text of outline) {
    const item = document.createElement('li');
    item.textContent = text;
    list.append(item);
  }
  box.append(list);
  go.before(box);
}
"""
TEMPLATES_CSS = (
    # The cover is opaque: half see-through, the first scene's words showed under the title (2 December 2026).
    ".cover{background:var(--page)!important}"
    ".ss-cover-art{width:420px;height:auto;margin:0 0 18px;overflow:visible;animation:rise .7s cubic-bezier(.2,.8,.2,1) backwards}"
    ".ss-art-line{fill:none;stroke:color-mix(in srgb,var(--task) 45%,transparent);stroke-width:4;stroke-linecap:round;"
    "stroke-dasharray:100;stroke-dashoffset:100;animation:ss-draw 1.2s ease-out .2s forwards}"
    ".ss-art-node{fill:var(--board);stroke:var(--task);stroke-width:4;transform-box:fill-box;transform-origin:center;"
    "animation:ss-pulse 3.2s ease-in-out infinite}"
    ".ss-art-num{fill:var(--task);font:700 20px/1 var(--ui)}"
    ".ss-art-dot{fill:var(--quiz)}"
    "@keyframes ss-draw{to{stroke-dashoffset:0}}"
    "@keyframes ss-pulse{0%,100%{transform:scale(1)}12%{transform:scale(1.35)}24%{transform:scale(1)}}"
    "@media (prefers-reduced-motion:reduce){.ss-art-node,.ss-art-line{animation:none;stroke-dashoffset:0}.ss-art-dot{display:none}}"
    ".ss-outline{margin:-18px 0 40px;text-align:left;animation:rise .7s cubic-bezier(.2,.8,.2,1) .14s backwards}"
    ".ss-outline-k{margin:0 0 10px;font:600 18px/1.2 var(--ui);letter-spacing:.12em;text-transform:uppercase;"
    "color:var(--quiz);text-align:center}"
    ".ss-outline ol{margin:0;padding:0;list-style:none;counter-reset:part;display:flex;flex-wrap:wrap;gap:10px 14px;"
    "justify-content:center;max-width:1180px}"
    ".ss-outline li{counter-increment:part;font:500 22px/1.2 var(--ui);color:var(--chalk);background:var(--board);"
    "border:2px solid color-mix(in srgb,var(--task) 35%,transparent);border-radius:999px;padding:8px 18px}"
    ".ss-outline li::before{content:counter(part);display:inline-grid;place-items:center;width:28px;height:28px;"
    "margin-right:10px;border-radius:50%;background:var(--task);color:var(--board);font-weight:700;font-size:16px}"
)


def page(title: str, theme: Theme, beats: list[dict], codes: dict[int, str], fallbacks: dict[int, str],
         figures: dict[str, str], questions: list[dict], font: str = "", capture: bool = False,
         number: int = 1, illustrated: bool = False, outline: list[str] | None = None, next_title: str = "") -> str:
    """One HTML file that plays the chapter on Papermorph's engine. `beats` hold audio, extension, voice
    (seconds), marks, cues and title; `codes` the checked model code per beat (1 based), `fallbacks` the
    code written by code; `figures` the pictures used, as data URIs. `capture`: no cover, for the checks
    and the MP4 maker, which freeze frames with seek() and evalTo()."""
    timings, data_beats = {}, []
    for index, beat in enumerate(beats, start=1):
        media = "audio/wav" if beat["extension"] == "wav" else "audio/mpeg"
        timings[f"b{index}"] = {"dur": round(beat["voice"], 3), "marks": beat["marks"],
                                "cues": [[c["at"], ("AI added · " if c.get("ai") else "") + c["text"], c["end"]]
                                         for c in beat["cues"]],
                                "src": _uri(beat["audio"], media)}
        data = {"title": beat.get("title") or f"Part {index}"}
        if beat.get("comprehension", 0) > HOLD:
            data["extra"] = {"minDur": round(beat["voice"] + beat["comprehension"], 3)}
        data_beats.append(data)
    minutes = max(1, round(sum(b["voice"] for b in beats) / 60))
    chapter = {"number": number, "title": title, "minutes": minutes, "film": not questions}
    scripts = [f"<script>SS_BEAT['f{n}'] = (m, D) => {{\n{code}\n}};</script>" for n, code in sorted(fallbacks.items())]
    # Each beat in its own script tag: a syntax error loses only that beat, which then plays its fallback.
    scripts += [f"<script>SS_BEAT['m{n}'] = (m, D) => {{\n{code}\n}};</script>" for n, code in sorted(codes.items())]
    css = (ENGINE / "engine.css").read_text(encoding="utf-8") + LIFT_CSS + QUIZ_CSS + TEMPLATES_CSS
    illustration_js, chapter_badge = "", ""
    if illustrated:
        from .illustrated_video import HELPERS_JS as illustration_js
        from .math_scenes import JS as math_js
        from .vector_scenes import JS as geometry_js

        illustration_js += math_js + geometry_js + (ENGINE / "semantic.js").read_text(encoding="utf-8")

        css += ("#chapter-badge{position:absolute;left:64px;top:46px;z-index:1;"
                "border-radius:24px;background:var(--task);color:var(--board);"
                "font:700 20px/1.2 var(--ui);padding:10px 18px;pointer-events:none}"
                "#frame:has(#cover:not([hidden])) #chapter-badge{visibility:hidden}")
        chapter_badge = (
            "<script>document.getElementById('frame').append("
            "Object.assign(document.createElement('span'),"
            f"{{id:'chapter-badge',textContent:'Chapter {number:02d}'}}));</script>"
        )
    notice = ""
    if any(key.startswith("library:") for key in figures):
        from .video_art import ROOT

        path = ROOT / "LICENSE-TABLER.txt"
        if path.is_file():
            notice = "<!-- " + path.read_text(encoding="utf-8").replace("--", "") + " -->\n"
    capture_css = ("#cover,#bar,#caption,.paused-mark{display:none!important}"
                   "#frame{left:0;top:0;transform:none;border-radius:0;box-shadow:none}" if capture else "")
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{escape(title)}</title>"
            f"<style>:root{{{theme_css(theme, font)}}}{css}#stage{{background:var(--board)}}#bHome{{display:none!important}}"
            f"{capture_css}</style></head><body>"
            "<script>window.SS_ERRORS = []; addEventListener('error', (e) => SS_ERRORS.push(String(e.message || e).slice(0, 300)));"
            + ("window.SS_CAPTURE = true;" if capture else "") + "</script>"
            f"<script>{(ENGINE / 'engine.js').read_text(encoding='utf-8')}</script>"
            f"<script>const CHAPTER = {js_json(chapter)}; window.TIMINGS = {js_json(timings)};"
            f" const SS_FIGURES = {js_json(figures)}; const SS_DATA = {js_json({'beats': data_beats, 'questions': questions, 'outline': [str(t)[:80] for t in (outline or [])][:8], 'next': str(next_title or '')[:90]})};"
            f"{HELPERS_JS}{illustration_js}{TEMPLATES_JS}</script>"
            + "".join(scripts)
            + f"<script>{BOOT_JS}</script>{chapter_badge}{notice}</body></html>")


def beat_index(beats_with_questions: list[str], beat: int) -> int:
    """Where beat `beat` (0 based, of the narrated beats) is in the page's BEATS, which has question beats too."""
    narrated = [i for i, name in enumerate(beats_with_questions) if name.startswith("b")]
    return narrated[beat]
