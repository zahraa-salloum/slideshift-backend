"""A video scene drawn by the model as SVG, kept only when code and a second model accept it (Razan, 3 December 2026).

Our own scenes are safe but plain: the critic scored December's scenes 2.2 to 2.5 of 5, many stages mostly empty.
A Gemini drawn SVG of one gas exchange scene scored 4.37, but it was graded by the model that drew it, a label sat
under two circles and no arrowhead showed which way the gases move. So here:

  1. the author model plans and draws one SVG (1600 by 900) with two to four reveal groups, in the theme colours;
  2. code cleans it (only plain shapes and text survive, every colour is moved to the nearest theme colour), then
     measures the drawing in the browser: text crossing text, a line or a dot, text cut at the edge, text too small,
     an arrow whose head is missing, words and numbers the lecture does not hold;
  3. a different model grades the drawn frame against the source and the narration (4.5 of 5 to pass);
  4. on a fail the author gets what was wrong (never coordinates) and draws once more. Still failing, the beat keeps
     its safe code drawn scene.

The model decides what to show and how to compose it; code decides the colours, what markup may exist and whether
the result may be shown. Everything the drawing holds is rebuilt from a parsed tree, never passed through as text.
"""
from __future__ import annotations

import json
import math
import re
from copy import deepcopy
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from . import replies

SVG_NS = "http://www.w3.org/2000/svg"
WIDTH, HEIGHT = 1600, 900
TARGET = 4.5
MIN_FONT = 20                 # px on the 1600 by 900 stage: smaller is not read in a video
OVERLAP_SHARE = 0.12          # of the smaller text box, two texts may share this much
MAX_UNKNOWN_SHARE = 0.34      # of a label's words, at most this many may be missing from the source
WEIGHTS = {"source_accuracy": 0.35, "visual_explanation": 0.25, "legibility": 0.2, "composition": 0.2}

ELEMENTS = {"svg", "g", "defs", "marker", "desc", "title", "rect", "circle", "ellipse", "line", "polyline",
            "polygon", "path", "text", "tspan"}
ATTRIBUTES = {"id", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "width", "height", "d", "points",
              "fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "opacity",
              "fill-opacity", "stroke-opacity", "font-size", "font-weight", "font-style", "text-anchor",
              "dominant-baseline", "transform", "viewBox", "marker-end", "marker-start", "markerWidth",
              "markerHeight", "refX", "refY", "orient", "markerUnits", "dx", "dy", "letter-spacing"}
NEUTRALS = ["#FFFFFF", "#F4F5F7", "#D9DCE1", "#9AA0A6", "#5F6368", "#222222", "#000000"]

AUTHOR = """You design and draw one scene of an animated lecture video for university students. Read the source
lines and the narration. Decide what a viewer must understand, which visual teaches it best, and how the scene
builds up while the voice speaks. You choose the composition. No example is given.

Rules that code checks, and a drawing that breaks one is not shown:
- Only facts, names and numbers from the source. A label uses the source's own words.
- Every label is at least 28 px (a title 40 px), fully inside the 1600 by 900 frame, and touches no other label,
  line, arrow or dot. Leave 40 px of space around each label.
- Leave the top left corner (x under 320, y under 120) empty, shapes too: the video puts its chapter badge there.
- A movement or direction is an arrow with a visible arrowhead (a <marker> on marker-end).
- Few words: labels, not paragraphs. At most 40 words of text in the whole scene.
- Use only these colours: {colors}.
- Maths is written as printed, never as code: indices and layer numbers in Unicode (Z₁⁽²⁾, θ₂₂⁽¹⁾, e⁻⁰·⁴⁸),
  × for a product, a − b for a minus. A label with ^, _, * or a backslash is refused.

Keep the SVG short: no comments, whole number coordinates, at most 60 elements.
Return one complete SVG only: width="1600" height="900" viewBox="0 0 1600 900". Put a one sentence design
rationale in <desc>. Put the scene in two to four top level groups <g id="reveal-1"> ... <g id="reveal-4">, added
in order as the narration goes on. A title may sit outside them. Only plain shapes, text and markers: no style
blocks, scripts, images, gradients, filters, links, fonts or CSS classes."""

REVIEWER = """You grade one frame of a university lecture video against its source lines and narration. Judge only
what is drawn. Scores from 1 to 5 with one decimal: 4.5 is ready for a classroom, 4.7 is unusually strong.
- source_accuracy: every drawn claim, direction and number agrees with the source.
- visual_explanation: a student understands the idea at a glance from the drawing, not from reading text.
- legibility: every label is readable at video size and nothing covers it.
- composition: balanced, uncluttered, no large empty or crowded areas.
A blocker is a wrong direction, a fact or number the source does not hold, a covered or cut label, or an arrow
without a visible head. Return JSON only:
{"source_accuracy": 4.0, "visual_explanation": 4.0, "legibility": 4.0, "composition": 4.0, "blockers": [],
 "problem": "what a viewer can not tell or what is wrong, in one or two sentences, never a layout or coordinates"}"""


# ------------------------------------------------------------------------------------------------- cleaning
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _hex(value: str) -> tuple[int, int, int] | None:
    value = value.strip().lower()
    named = {"white": "#ffffff", "black": "#000000", "red": "#ff0000", "blue": "#0000ff", "green": "#008000",
             "gray": "#808080", "grey": "#808080"}
    value = named.get(value, value)
    match = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", value)
    if match:
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return tuple(int(digits[k:k + 2], 16) for k in (0, 2, 4))
    match = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", value)
    return tuple(min(255, int(v)) for v in match.groups()) if match else None


def palette(colors: dict[str, str]) -> list[str]:
    """The colours a drawing may use: the theme's four, a light tint of the two brand colours, and neutrals."""
    out = [c.upper() for c in (colors.get("primary"), colors.get("accent"), colors.get("text"),
                                colors.get("background")) if c]
    for name in ("primary", "accent"):
        rgb = _hex(colors.get(name) or "")
        if rgb:
            out.append("#%02X%02X%02X" % tuple(round(v + (255 - v) * 0.85) for v in rgb))
    return list(dict.fromkeys(out + NEUTRALS))


def nearest(value: str, allowed: list[str]) -> str:
    rgb = _hex(value)
    if rgb is None:
        return allowed[0]
    return min(allowed, key=lambda c: sum((a - b) ** 2 for a, b in zip(rgb, _hex(c))))


def clean(raw: str, colors: dict[str, str]) -> tuple[ET.Element, list[str]]:
    """The drawing rebuilt from its parsed tree: unknown elements and attributes dropped, every colour moved to the
    nearest allowed one, url() only to a marker of its own. Returns (root, what was changed). Raises ValueError."""
    start, end = raw.find("<svg"), raw.rfind("</svg>")
    if start < 0 or end <= start:
        raise ValueError(f"the reply holds no complete SVG ({len(raw)} characters, "
                         f"{'cut before </svg>' if start >= 0 else 'no <svg> at all'})")
    text = raw[start:end + 6]
    if re.search(r"<!(DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("the SVG declares entities")
    try:
        source = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"the SVG does not parse ({error})") from None
    allowed = palette(colors)
    changes: list[str] = []
    markers = {el.get("id") for el in source.iter() if _local(el.tag) == "marker" and el.get("id")}

    def copy(node: ET.Element) -> ET.Element | None:
        tag = _local(node.tag)
        if tag not in ELEMENTS:
            changes.append(f"dropped <{tag}>")
            return None
        out = ET.Element(f"{{{SVG_NS}}}{tag}")
        for name, value in node.attrib.items():
            name = _local(name)
            if name not in ATTRIBUTES:
                if name not in ("version", "xmlns"):
                    changes.append(f"dropped {name}")
                continue
            value = str(value)[:4000]
            if name in ("fill", "stroke"):
                if value.strip().lower() in ("none", "transparent"):
                    value = "none"
                elif value.startswith("url("):
                    changes.append(f"dropped {name} {value[:30]}")
                    continue
                else:
                    snapped = nearest(value, allowed)
                    if _hex(value) != _hex(snapped):
                        changes.append(f"colour {value} → {snapped}")
                    value = snapped
            elif name in ("marker-end", "marker-start"):
                found = re.fullmatch(r"url\(#([\w-]+)\)", value.strip())
                if not found or found.group(1) not in markers:
                    changes.append(f"dropped {name} to a missing marker")
                    continue
            elif "url(" in value or "javascript" in value.lower():
                continue
            out.set(name, value)
        out.text = node.text if tag in ("text", "tspan", "desc", "title") else None
        out.tail = node.tail if tag == "tspan" else None
        for child in node:
            kept = copy(child)
            if kept is not None:
                out.append(kept)
        return out

    root = copy(source)
    if root is None or _local(root.tag) != "svg":
        raise ValueError("the drawing is not an SVG")
    # Shown as a picture in the video, the drawing does not see the page's font: it is set here, by code.
    for name, value in (("width", str(WIDTH)), ("height", str(HEIGHT)), ("viewBox", f"0 0 {WIDTH} {HEIGHT}"),
                        ("font-family", "'Segoe UI', Arial, sans-serif")):
        root.set(name, value)
    reveals(root)
    return root, changes


def reveals(root: ET.Element) -> list[str]:
    ids = [el.get("id") for el in root if _local(el.tag) == "g" and re.fullmatch(r"reveal-\d", el.get("id") or "")]
    if not 2 <= len(ids) <= 4 or ids != [f"reveal-{n}" for n in range(1, len(ids) + 1)]:
        raise ValueError("the scene needs two to four reveal groups, reveal-1 onwards, in order")
    return ids


def markup(root: ET.Element, shown: int | None = None) -> str:
    """The SVG as text, with only the first `shown` reveal groups (all with None)."""
    copy_ = deepcopy(root)
    if shown is not None:
        for child in list(copy_):
            match = re.fullmatch(r"reveal-(\d)", child.get("id") or "")
            if match and int(match.group(1)) > shown:
                copy_.remove(child)
    ET.register_namespace("", SVG_NS)
    return ET.tostring(copy_, encoding="unicode")


# ------------------------------------------------------------------------------------------------- words
def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+(?:\.\d+)?", text.lower().replace("₂", "2").replace("₃", "3").replace("⁺", "+"))


COMMON = set("a an the of in on to and or is are be by for as at with from into out its it this that these "
             "those not no more less than each per vs via inside outside left right top bottom side".split())


def word_check(labels: list[str], source: str) -> list[str]:
    """Labels whose words the lecture does not hold, and numbers it does not hold."""
    known = set(_words(source))
    stems = {w[:5] for w in known if len(w) >= 5}
    problems = []
    for label in labels:
        words = [w for w in _words(label) if w not in COMMON]
        if not words:
            continue
        numbers = [w for w in words if w[0].isdigit() and w not in known]
        if numbers:
            problems.append(f'the label "{label}" has a number the source does not: {", ".join(numbers)}')
            continue
        unknown = [w for w in words if not w[0].isdigit() and w not in known and w[:5] not in stems and len(w) > 2]
        if len(unknown) / len(words) > MAX_UNKNOWN_SHARE:
            problems.append(f'the label "{label}" uses words the source does not: {", ".join(unknown[:4])}')
    return problems


# ------------------------------------------------------------------------------------------------- measuring
MEASURE_JS = r"""
(args) => {
  const [minFont, share] = args;
  const svg = document.querySelector('svg');
  const out = {labels: [], problems: []};
  const texts = [...svg.querySelectorAll('text')].filter(t => (t.textContent || '').trim());
  const shapes = [...svg.querySelectorAll('line, polyline, path, circle, ellipse, polygon, rect')];
  const box = (e) => { const b = e.getBBox(); const m = e.getCTM(); if (!m) return b;
    const p = svg.createSVGPoint(); const pts = [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height],
      [b.x + b.width, b.y + b.height]].map(([x, y]) => { p.x = x; p.y = y; return p.matrixTransform(m); });
    const xs = pts.map(q => q.x), ys = pts.map(q => q.y);
    return {x: Math.min(...xs), y: Math.min(...ys), width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys)}; };
  const name = (t) => (t.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60);
  const boxes = texts.map(t => [t, box(t)]);
  for (const [t, b] of boxes) {
    out.labels.push(name(t));
    const size = parseFloat(getComputedStyle(t).fontSize) * (t.getCTM() ? Math.hypot(t.getCTM().a, t.getCTM().b) : 1);
    if (size < minFont) out.problems.push(`"${name(t)}" is ${Math.round(size)} px, too small to read in a video`);
    if (b.x < -1 || b.y < -1 || b.x + b.width > 1601 || b.y + b.height > 901)
      out.problems.push(`"${name(t)}" is cut by the edge of the frame`);
  }
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const [a, A] = boxes[i], [c, C] = boxes[j];
    if (a.contains(c) || c.contains(a)) continue;
    const w = Math.min(A.x + A.width, C.x + C.width) - Math.max(A.x, C.x);
    const h = Math.min(A.y + A.height, C.y + C.height) - Math.max(A.y, C.y);
    if (w > 0 && h > 0 && w * h > share * Math.min(A.width * A.height, C.width * C.height))
      out.problems.push(`"${name(a)}" and "${name(c)}" overlap`);
  }
  // A line, arrow or dot crossing a label: sample the label's box, inset so the frame a label sits in is not hit.
  for (const [t, b] of boxes) {
    const hit = new Set();
    for (const s of shapes) {
      if (s.closest('defs, marker')) continue;
      const sb = box(s);
      // A filled shape much bigger than the label is the background it sits on; a dot or badge sitting on it covers it.
      // A badge that holds the label whole (a + inside its ion) carries it, it does not cover it.
      const holds = sb.x <= b.x + 1 && sb.y <= b.y + 1 && sb.x + sb.width >= b.x + b.width - 1 && sb.y + sb.height >= b.y + b.height - 1;
      const encloses = holds || sb.width * sb.height > 3 * b.width * b.height;
      const fill = getComputedStyle(s).fill, stroke = getComputedStyle(s).stroke;
      const m = s.getCTM(), inv = m ? m.inverse() : null;
      if (sb.x > b.x + b.width || sb.x + sb.width < b.x || sb.y > b.y + b.height || sb.y + sb.height < b.y) continue;
      let crossed = false;
      const nx = Math.max(4, Math.ceil(b.width / 6)), ny = Math.max(3, Math.ceil(b.height / 6));
      for (let gx = 1; gx < nx && !crossed; gx++) for (let gy = 1; gy < ny && !crossed; gy++) {
        const p = svg.createSVGPoint(); p.x = b.x + b.width * gx / nx; p.y = b.y + b.height * gy / ny;
        const q = inv ? p.matrixTransform(inv) : p;
        if (stroke && stroke !== 'none' && s.isPointInStroke(q)) crossed = true;
        else if (!encloses && fill && fill !== 'none' && s.isPointInFill(q)) crossed = true;
      }
      if (crossed) hit.add(s.tagName);
    }
    if (hit.size) out.problems.push(`a ${[...hit].join(' or ')} crosses "${name(t)}"`);
  }
  // An arrowhead: a marker used on a line must draw something visible.
  for (const s of svg.querySelectorAll('[marker-end], [marker-start]')) {
    const id = (s.getAttribute('marker-end') || s.getAttribute('marker-start')).match(/#([\w-]+)/);
    const mk = id && svg.getElementById(id[1]);
    const shape = mk && mk.querySelector('path, polygon, polyline');
    const paint = shape && getComputedStyle(shape).fill;
    if (!shape || (paint === 'none' && getComputedStyle(shape).stroke === 'none'))
      out.problems.push('an arrow has no visible head');
  }
  // The video's chapter badge sits in the top left corner: a label there is hidden under it (BMEN run 33dd7d21f830).
  for (const [t, b] of boxes) if (b.x < 320 && b.y < 120) out.problems.push(`"${name(t)}" sits under the chapter badge in the top left corner`);
  for (const s of shapes) { if (s.closest('defs, marker')) continue; const sb = box(s);
    if (sb.width * sb.height < 0.8 * 1600 * 900 && sb.x < 300 && sb.y < 100 && sb.x + sb.width > 60 && sb.y + sb.height > 40) {
      out.problems.push('a shape runs behind the chapter badge in the top left corner'); break; } }
  out.words = texts.map(t => t.textContent).join(' ').split(/\s+/).filter(Boolean).length;
  return out;
}
"""


def page(svg: str) -> str:
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><style>html,body{margin:0;background:#fff}"
            "svg{display:block;font-family:'Segoe UI',Arial,sans-serif}</style></head><body>" + svg + "</body></html>")


def measure(browser, root: ET.Element) -> tuple[dict, bytes]:
    """(what the browser measured on the finished frame, a PNG of it). `browser` is a LayoutChecker."""
    if not hasattr(browser, "_fresh_page"):
        raise RuntimeError("this browser can not measure a drawing")   # the section keeps its own scene
    tab = browser._fresh_page()
    try:
        tab.set_viewport_size({"width": WIDTH, "height": HEIGHT})
        tab.set_content(page(markup(root)), wait_until="load", timeout=30000)
        found = tab.evaluate(MEASURE_JS, [MIN_FONT, OVERLAP_SHARE])
        shot = tab.screenshot(type="png", clip={"x": 0, "y": 0, "width": WIDTH, "height": HEIGHT})
    finally:
        tab.close()
    return found, shot


RAW_MATH = re.compile(r"[\^_\\]|\w\s*\*\s*[\w(]|\)\s*\*")


def code_problems(found: dict, source: str) -> list[str]:
    problems = list(dict.fromkeys(found.get("problems") or []))
    problems += word_check(found.get("labels") or [], source)
    raw = [label for label in found.get("labels") or [] if RAW_MATH.search(str(label))]
    if raw:
        # The backprop drawings read "Z_1^(2) = 0.48" and "1/(1 + e^(-0.48))" (run 6ec93f3ddbcf).
        problems.append("maths written as code in " + ", ".join(f'"{label[:40]}"' for label in raw[:3])
                        + ": write Z₁⁽²⁾, e⁻⁰·⁴⁸ and × as printed")
    if (found.get("words") or 0) > 60:
        problems.append(f"the scene holds {found['words']} words of text: it is read, not seen")
    return problems


# ------------------------------------------------------------------------------------------------- grading
def grade(reply: str) -> dict:
    data, _ = replies.read_object(re.sub(r"^```(json)?|```$", "", (reply or "").strip()).strip())
    if not isinstance(data, dict):
        raise ValueError("the reviewer sent no JSON object")
    total = 0.0
    for name, weight in WEIGHTS.items():
        value = data.get(name)
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not 1 <= value <= 5:
            raise ValueError(f"the reviewer gave no valid {name}")
        total += float(value) * weight
    blockers = [str(b)[:300] for b in data.get("blockers") or [] if str(b).strip()]
    return {**{n: float(data[n]) for n in WEIGHTS}, "blockers": blockers,
            "problem": str(data.get("problem") or "")[:600], "score": round(total, 2)}


def mock_reply(context: dict) -> str:
    """The offline model: a plain two step scene with no labels, graded 4.6 with no blocker."""
    if context.get("mode") == "video_svg_review":
        return json.dumps({name: 4.6 for name in WEIGHTS} | {"blockers": [], "problem": ""})
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">'
            '<desc>Offline test scene.</desc><g id="reveal-1"><rect x="200" y="300" width="400" height="300" '
            'fill="#FFFFFF" stroke="#222222" stroke-width="4"/></g><g id="reveal-2"><circle cx="1100" cy="450" '
            'r="150" fill="#FFFFFF" stroke="#222222" stroke-width="4"/></g></svg>')


@dataclass
class Attempt:
    number: int
    svg: str = ""
    png: bytes = b""
    changes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)       # code
    review: dict | None = None                               # the second model
    cost: float = 0.0
    error: str = ""

    @property
    def accepted(self) -> bool:
        return (not self.error and not self.problems and self.review is not None
                and not self.review["blockers"] and self.review["score"] >= TARGET)

    def feedback(self) -> list[str]:
        out = list(self.problems)
        if self.error:
            out.append(self.error)
        if self.review:
            out += self.review["blockers"]
            if self.review["problem"]:
                out.append(self.review["problem"])
        return out


@dataclass
class Scene:
    attempts: list[Attempt]

    @property
    def chosen(self) -> Attempt | None:
        return next((a for a in reversed(self.attempts) if a.accepted), None)


REDRAW = ("The lecture's own figure is attached. Redraw that same diagram faithfully as the scene: the same "
          "parts, labels, arrows and directions, nothing added that it does not show, cleaner and in these colours.")


@dataclass
class Job:
    """One scene to draw: the lecture's lines, the narration, and its plain figures to redraw (with their words)."""
    source: str
    narration: str
    pictures: list = field(default_factory=list)
    figure_text: str = ""


WORKERS = 4      # model calls at once; the browser measures one drawing at a time


def draw(source: str, narration: str, colors: dict[str, str], author, reviewer, browser,
         tries: int = 2, pictures: list[bytes] = (), figure_text: str = "") -> Scene:
    """Draw, check and grade one scene (see draw_many)."""
    return draw_many([Job(source, narration, list(pictures), figure_text)], colors, author, reviewer, browser,
                     tries)[0]


def draw_many(jobs: list[Job], colors: dict[str, str], author, reviewer, browser, tries: int = 2,
              workers: int = WORKERS) -> list[Scene]:
    """Draw, check and grade every scene, at most `tries` drawings each, in rounds: the drawings of every open scene
    are asked for at once, code measures them one by one (one browser), the ones code passed are graded at once,
    and only the refused ones are drawn again. Sections drawn one after another took 15 minutes for a BMEN chapter.
    `author(system, user, pictures)` and `reviewer(system, user, png)` return (reply text, cost). With pictures (the
    lecture's plain figures) the author redraws them, and the words printed in them count as the lecture's words."""
    from concurrent.futures import ThreadPoolExecutor

    system = AUTHOR.replace("{colors}", ", ".join(palette(colors)))
    scenes = [Scene([]) for _ in jobs]

    def prompt(index: int, number: int) -> str:
        job = jobs[index]
        user: dict = {"source": job.source, "narration": job.narration}
        if job.pictures:
            user |= {"figure": REDRAW, "words_in_the_figure": job.figure_text[:2000]}
        if number > 1:
            previous = scenes[index].attempts[-1]
            user |= {"your_previous_svg": previous.svg, "what_was_wrong": previous.feedback(),
                     "instruction": "Fix every point. Choose the design yourself, and start over if that is better."}
        return json.dumps(user, ensure_ascii=False)

    def write(task: tuple[int, int]) -> tuple[Attempt, str]:
        index, number = task
        attempt, reply = Attempt(number), ""
        try:
            for _ in range(2):            # a reply cut short (seen twice in 12 BMEN drawings): ask once more
                reply, cost = author(system, prompt(index, number), list(jobs[index].pictures))
                attempt.cost += cost
                if "</svg>" in reply:
                    break
        except Exception as error:  # noqa: BLE001 - one section's failed call keeps that section's own scene
            attempt.error = f"the drawing call failed ({str(error)[:200]})"
        return attempt, reply

    def review(task: tuple[int, Attempt]) -> None:
        index, attempt = task
        job = jobs[index]
        source = job.source + (f"\nWords in the lecture's figure: {job.figure_text}" if job.figure_text else "")
        try:
            text, cost = reviewer(REVIEWER, json.dumps({"source": source, "narration": job.narration},
                                                       ensure_ascii=False), attempt.png)
            attempt.cost += cost
            attempt.review = grade(text)
        except Exception as error:  # noqa: BLE001 - no grade: the drawing is not accepted
            attempt.error = f"the grading failed ({str(error)[:200]})"

    open_ = list(range(len(jobs)))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for number in range(1, tries + 1):
            if not open_:
                break
            written = list(pool.map(write, [(index, number) for index in open_]))
            graded = []
            for index, (attempt, reply) in zip(open_, written):
                scenes[index].attempts.append(attempt)
                if attempt.error:
                    continue
                job = jobs[index]
                try:
                    root, attempt.changes = clean(reply, colors)
                    attempt.svg = markup(root)
                    found, attempt.png = measure(browser, root)
                except (ValueError, RuntimeError) as error:
                    attempt.error = str(error)[:300]
                    continue
                attempt.problems = code_problems(found, " ".join((job.source, job.narration, job.figure_text)))
                if not attempt.problems:              # code refused it: no grading call, the redraw hears why
                    graded.append((index, attempt))
            list(pool.map(review, graded))
            open_ = [index for index in open_ if not scenes[index].attempts[-1].accepted]
    return scenes
