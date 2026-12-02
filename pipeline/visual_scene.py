"""Explanatory visuals composed from a few reusable parts (the general illustration engine).

The target is the teacher's drawing, not the slide: an atom shown at its scale, a nucleus built particle by
particle, an ion made by taking an electron away, the gold foil experiment with its deflected paths. Each of those
is a combination of the same parts; no topic gets its own renderer.

Parts (kind):
  particle   a circle with a sign (+, -, 0) or a short symbol inside, coloured by tone
  cluster    particles packed together (members: [{sign, tone, count}]), a nucleus or a molecule
  ring       a dashed circle; with count, that many particles sit on it (electrons on a shell)
  box        a rectangle or slab with a label (a source, a foil, a container, a stage of a process)
  label      text with an optional pointer line to another part (to)
  arrow      a straight arrow from one part to another (from, to)
  path       a curved path from a part to a point, with bend (-1 to 1) and an arrow head: a trajectory
  dimension  a measuring bar with its label (a size, a distance)
  notation   a symbol with a superscript and a subscript (7 Li 3), labels pointing at each
  card       a card with a particle or symbol and key/value rows (a comparison column)

Positions are percentages of the drawing area (x, y the centre; size the width or radius), so the model places
things roughly and code draws them precisely in the theme colours. Steps reveal, hide or change parts as the
narration speaks; each step names the words that trigger it.

    plan(beats, wanted, content, page_texts, ask) -> {beat: Visual}     # one text call per chapter
    validate(visual, source, numbers) -> problems                        # labels from the source, numbers approved
    scene(visual, clip) -> envelope for papermorph/semantic.js (system "visual")
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from . import replies
from .checks.closeness import numbers
from .illustration import _cue, label_ok

SYSTEM = "visual"
VERSION = 1
MAX_PARTS = 24
MAX_STEPS = 8

Kind = Literal["particle", "cluster", "ring", "box", "label", "arrow", "path", "dimension", "notation", "card",
               "chart", "grid", "code", "image", "equation"]
Tone = Literal["positive", "negative", "neutral", "accent", "muted"]


def _text(value) -> str:
    """Harmless shapes a model writes for a text: a list of words, a number, null."""
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(str(v) for v in value if v is not None)
    return str(value)


class Member(BaseModel):
    sign: str = Field(default="", max_length=3)
    tone: Tone = "neutral"
    count: int = Field(default=1, ge=0, le=40)


class Row(BaseModel):
    k: str = Field(max_length=40)
    v: str = Field(max_length=24)
    _texts = field_validator("k", "v", mode="before")(lambda cls, v: _text(v))


class Series(BaseModel):
    """One curve, line or set of points of a chart: a formula in x, or points [[x, y], ...]."""
    label: str = Field(default="", max_length=40)
    expr: str = Field(default="", max_length=80)
    points: list[list[float]] = Field(default_factory=list, max_length=120)
    style: Literal["line", "points", "bars", "area"] = "line"
    tone: Tone = "accent"
    _texts = field_validator("label", "expr", mode="before")(lambda cls, v: _text(v))


class Mark(BaseModel):
    """A labelled point on a chart (a maximum, an equivalence point, a value read off)."""
    x: float
    y: float
    text: str = Field(default="", max_length=40)
    _texts = field_validator("text", mode="before")(lambda cls, v: _text(v))


def _grid(value):
    """A position or size the model wrote outside 0..100 (or as text) is brought onto the grid, not refused: one
    such number cost a beat its whole drawing (BMEN 610 run 61c4aaf41c08)."""
    try:
        return max(0.0, min(100.0, float(value)))
    except (TypeError, ValueError):
        return 50.0


class Part(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")
    kind: Kind
    x: float = Field(default=50, ge=0, le=100)
    y: float = Field(default=50, ge=0, le=100)
    size: float = Field(default=10, ge=0, le=100)
    text: str = Field(default="", max_length=60)
    sign: str = Field(default="", max_length=3)
    tone: Tone = "neutral"
    count: int | None = Field(default=None, ge=0, le=40)
    members: list[Member] = Field(default_factory=list, max_length=4)
    to: str = ""
    source: str = Field(default="", alias="from")
    bend: float = Field(default=0, ge=-1, le=1)
    end: list[float] = Field(default_factory=list, max_length=2)       # a path's end point [x, y] when no "to"
    start: list[float] = Field(default_factory=list, max_length=2)     # a path's start point [x, y] when no "from"
    sup: str = Field(default="", max_length=8)
    sub: str = Field(default="", max_length=8)
    rows: list[Row] = Field(default_factory=list, max_length=6)
    shape: Literal["rect", "round", "diamond", "circle", "cylinder"] = "rect"        # box
    xr: list[float] = Field(default_factory=list, max_length=2)                       # chart: x range
    yr: list[float] = Field(default_factory=list, max_length=2)                       # chart: y range
    xlabel: str = Field(default="", max_length=30)
    ylabel: str = Field(default="", max_length=30)
    series: list[Series] = Field(default_factory=list, max_length=4)
    marks: list[Mark] = Field(default_factory=list, max_length=6)
    fill: list[float] = Field(default_factory=list, max_length=2)                     # chart: shade under the first curve
    illustrative: bool = False                                                         # chart data drawn to show a shape
    cells: list[list[str]] = Field(default_factory=list, max_length=8)                # grid
    hi: list[list[int]] = Field(default_factory=list, max_length=12)                  # grid: highlighted [row, col]
    lines: list[str] = Field(default_factory=list, max_length=14)                     # code
    query: str = Field(default="", max_length=60)        # image: a short search phrase for a real diagram or photo
    figure: str = Field(default="", max_length=80)       # image: a figure id of the deck (or set by code after a search)
    credit: str = Field(default="", max_length=120)      # image: the credit line, set by code
    point: list[float] = Field(default_factory=list, max_length=2)   # label: where it points inside its image, in %
    crowd: bool = False                                  # particle: many scattered in an area, more or fewer, not a count
    math: str = Field(default="", max_length=240)        # equation: the source's formula, drawn as typeset maths
    model_config = {"populate_by_name": True}
    _texts = field_validator("text", "sign", "sup", "sub", "to", "source", "xlabel", "ylabel", "math",
                             mode="before")(lambda cls, v: _text(v))
    _on_grid = field_validator("x", "y", "size", mode="before")(lambda cls, v: _grid(v))
    _cells = field_validator("cells", mode="before")(
        lambda cls, v: [[_text(c) for c in row] for row in v] if isinstance(v, list) else [])
    _lines = field_validator("lines", mode="before")(lambda cls, v: [_text(x) for x in v] if isinstance(v, list) else [])


class Step(BaseModel):
    words: str = Field(default="", max_length=80)        # narration words that trigger the step
    show: list[str] = Field(default_factory=list)
    hide: list[str] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)   # change a ring's or cluster's count
    caption: str = Field(default="", max_length=120)
    _texts = field_validator("words", "caption", mode="before")(lambda cls, v: _text(v))
    _ids = field_validator("show", "hide", mode="before")(lambda cls, v: [v] if isinstance(v, str) else v or [])


class Visual(BaseModel):
    beat: int
    title: str = Field(default="", max_length=80)
    parts: list[Part] = Field(default_factory=list, max_length=MAX_PARTS)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    note: str = Field(default="", max_length=120)          # schematic caveat: "Not to scale."


class Plan(BaseModel):
    beats: list[Visual] = Field(default_factory=list)


PROMPT = """You design the explanatory visual of each beat of a narrated science lesson, the way a great teacher draws
on a board. The visual must SHOW the idea (its structure, scale, change, comparison or motion), never repeat the
slide's sentences. Build it only from these parts, placed on a 100 x 100 grid (x, y = centre; size = width or radius):

- particle  {sign: "+", "-", "0" or a 1-2 letter symbol, tone}             one particle or object
            {..., crowd: true, count: 2-12, size: area width}             many of one kind scattered in an area, to
             show a high or low concentration (more or fewer); the count is drawn, never written, and is not a fact
- cluster   {members: [{sign, tone, count}], size}                       particles packed: a nucleus, a molecule
- ring      {size: radius, count: particles on it, tone}                  a shell, an orbit, a boundary
- box       {text, size: width}                                           a source, a foil, a container, a stage
- label     {text, to: part id}                                           a name pointing at a part
- arrow     {from, to, text}                                              a direct change or flow
- path      {from, to or end: [x, y], bend: -1..1}                         a trajectory that curves or bounces back
- dimension {text, size: width}                                           a measured size or distance
- notation  {text: symbol, sup, sub}                                      a written symbol with its numbers
- card      {text: title, sign, tone, rows: [{k, v}]}                     a column of a comparison
- chart     {size: width, xr: [min, max], yr: [min, max], xlabel, ylabel,
             series: [{label, expr: "x**2" (a formula in x) or points: [[x, y], ...], style: line|points|bars|area}],
             marks: [{x, y, text}], fill: [a, b], illustrative}             a graph, a curve, a distribution, data
- grid      {cells: [["", "Positive", "Negative"], ["Positive", "90", "10"]], hi: [[1, 1]]}   a matrix or a table
- code      {lines: ["for n in numbers:", "    if n > max:"]}                code read line by line (a step's
             counts {"code1": 2} highlights line 2)
- equation  {math: the source's formula as written, e.g. "E = (RT/zF) ln(Co/Ci)", size: width}   a formula
             typeset as mathematics; never put a formula in a box, card or label. Point labels at it to name its
             symbols, and add the objects it describes around it.
- box shapes: shape rect, round, diamond (a decision), circle (a node), cylinder (a database).
- image     {figure: one of the beat's figure ids, or query: "2 to 5 word search phrase", size}   a real diagram or
             photo, for what shapes can not show honestly: an organ, a tissue, a cell under a microscope, an
             instrument, a real object or experiment. The image is then explained with labels on its parts, so give
             it no labels yourself; you may add parts around it (an arrow, a chart, a card).
- ready_images: a beat may come with real, credited diagrams found for it (id and title). When one shows the
  beat's real object (an organ, a cell, a membrane, a pump, an instrument), make it the visual: an image part with
  figure set to its id, size 60 to 80, and at most a few arrows or a small chart beside it. Do not redraw with boxes
  what the picture already shows. Leave it out if its title is about something else.
tones: positive, negative, neutral, accent, muted.

Then steps, in narration order: each step names the narration words that trigger it (words, copied from the
narration), and which parts it shows, hides, or which counts it changes ({"counts": {"ring1": 2}}), with an optional
caption. Build up the idea: start sparse, add one meaningful thing per step.

Rules:
- Every text, label, caption and number comes from the narration, the source or the approved claims. Never invent
  a number. If the source gives no count, do not draw a count. A chart's formula and marked values come from the
  source; points drawn only to show a shape (a cloud of two classes) need "illustrative": true.
- Where the source says one side has more of something (a higher concentration), draw crowds: more particles
  on that side, fewer on the other, each side labelled; never a single particle standing for a concentration.
- Code lines are copied exactly from the source. Axis ranges and positions are yours; no other number is.
- Draw the real objects: every visual has at least one particle, cluster, ring, box, notation or card that the
  narration talks about (an electron is a particle with sign "-"; properties of one thing are a card with rows).
- Never a card that only lists the slide's numbers or bullets: numbers on two sides of a membrane are particles
  or bars on each side of a box membrane; a list of values is a grid or a bar chart.
- Draw the mechanism, never a citation, a reference, an author's name or the title in a box. Abstract ideas still
  have a shape: which dimensions a method averages over is a grid with highlighted cells, a pipeline is boxes and
  arrows, a model's layers are stacked boxes, a comparison is two grids or cards side by side.
- Keep it simple: at most 24 parts and 8 steps. Keep parts inside the grid (5 to 95). Put each label at least 15
  units from what it points at and away from other labels and paths.
- If a drawing is not to scale, say so in note ("Not to scale.").

Every part is one flat object with "id" and "kind". Example of one beat:
{"beat": 3, "title": "Building a lithium-7 atom",
 "parts": [{"id": "nuc", "kind": "cluster", "x": 50, "y": 50, "size": 14,
            "members": [{"sign": "+", "tone": "positive", "count": 3}, {"sign": "0", "tone": "neutral", "count": 4}]},
           {"id": "shell", "kind": "ring", "x": 50, "y": 50, "size": 32, "count": 3, "sign": "-", "tone": "negative"},
           {"id": "lab", "kind": "label", "x": 80, "y": 20, "text": "electrons", "to": "shell", "tone": "negative"}],
 "steps": [{"words": "three protons", "show": ["nuc"]}, {"words": "electrons", "show": ["shell", "lab"]}],
 "note": "Not to scale."}

Reply with JSON only: {"beats": [ ...one object per beat as above... ]}"""

EXAMPLES_HEADER = "\n\nExamples of good visuals for this subject (patterns to follow, not content to copy):\n"


# ------------------------------------------------------------------------------------------------------------ plan
def plan(beats: list[dict], wanted: list[int], content: dict | None, page_texts: dict[int, str],
         ask, page_figures: dict[int, list[str]] | None = None,
         ready: dict[int, list[dict]] | None = None) -> tuple[dict[int, Visual], list[dict]]:
    """The model's visuals for the beats in `wanted` (1 based), in batches of BATCH beats with one retry each. A broken
    reply loses only the beats it breaks: one malformed spot lost all 22 beats of an Atoms chapter (run a12b7fca9529).
    Never raises."""
    found: dict[int, Visual] = {}
    attempts: list[dict] = []
    for start in range(0, len(wanted), BATCH):
        batch = wanted[start:start + BATCH]
        for _ in range(2):
            todo = [n for n in batch if n not in found]
            if not todo:
                break
            got, tried = _plan_batch(beats, todo, content, page_texts, ask, page_figures, ready)
            found.update(got)
            attempts += tried
        # A batch whose reply broke twice ("Expecting ',' delimiter", BMEN 610 run 61c4aaf41c08) is asked one beat at
        # a time: a short reply rarely breaks, and one bad beat costs only itself.
        for n in [n for n in batch if n not in found]:
            got, tried = _plan_batch(beats, [n], content, page_texts, ask, page_figures, ready)
            found.update(got)
            attempts += tried
    return found, attempts


REVIEWED = ("\n\nA reviewer watched your last visuals for these beats and found them unclear; draw each again so it "
            "shows the idea itself (its objects, where they are, what moves), fixing these problems:\n")


def repair(beats: list[dict], failing: dict[int, list[str]], content: dict | None, page_texts: dict[int, str],
           ask, page_figures: dict[int, list[str]] | None = None, why: str = "",
           ready: dict[int, list[dict]] | None = None) -> tuple[dict[int, Visual], list[dict]]:
    """One more plan for the beats whose visual failed its checks (or a reviewer's score), told what failed. Never
    raises."""
    found, attempts = {}, []
    todo = sorted(failing)
    for start in range(0, len(todo), BATCH):
        batch = todo[start:start + BATCH]
        note = (why or "\n\nYour last visuals for these beats broke the rules; draw them again without these problems:\n") + \
               "\n".join(f"beat {n}: {'; '.join(failing[n][:4] + [p for p in failing[n][4:] if p.startswith('the numbers you may write')])}" for n in batch)
        got, tried = _plan_batch(beats, batch, content, page_texts, lambda sy, us, op: ask(sy + note, us, op), page_figures,
                                 ready)
        found.update(got)
        attempts += tried
    return found, attempts


BATCH = 6


def _plan_batch(beats: list[dict], wanted: list[int], content: dict | None, page_texts: dict[int, str],
                ask, page_figures: dict[int, list[str]] | None = None,
                ready: dict[int, list[dict]] | None = None) -> tuple[dict[int, Visual], list[dict]]:
    if not wanted:
        return {}, []
    approved = (content or {}).get("approved") or {}
    request = {"beats": []}
    for n in wanted:
        beat = beats[n - 1]
        ids = (beat.get("scene") or {}).get("claim_ids") or []
        refs = [e for cid in ids for e in approved.get(cid, {}).get("sources") or []]
        pages = sorted({int(m.group(1)) for e in refs if (m := re.match(r"p(\d+)", e))})
        request["beats"].append({"beat": n, "narration": re.sub(r"\[\[\w\]\]", "", beat.get("say", ""))[:600],
                                 "claims": [approved[c].get("statement", "")[:240] for c in ids if c in approved],
                                 "source": " ".join(page_texts.get(p, "") for p in pages)[:1500] or None,
                                 "figures": [f for p in pages for f in (page_figures or {}).get(p, [])][:3] or None,
                                 "ready_images": (ready or {}).get(n) or None})
    attempts = []
    try:
        from .llm import lifecycle
        system = PROMPT + _examples(content, request)
        result = ask(system, json.dumps(request, ensure_ascii=False), {"mode": "video_visual", "effort": "low"})
        attempts.append({"kind": "video_visual", "input_tokens": result.input_tokens,
                         "output_tokens": result.output_tokens, "latency": result.latency, **lifecycle(result)})
        root, _, notes = replies.read_object_saving(result.text)        # a broken item is left out, the rest read
        root = _flatten(replies.unescape_literal(root))
        out = {}
        for raw in (root.get("beats") or []) if isinstance(root, dict) else []:
            try:                                                        # one bad beat does not cost the others
                visual = Visual.model_validate(raw)
            except ValidationError as error:
                attempts.append({"kind": "video_visual", "error": f"beat {raw.get('beat') if isinstance(raw, dict) else '?'}: "
                                                                  f"{str(error).splitlines()[0][:200]}"})
                continue
            if visual.beat in wanted:
                out[visual.beat] = visual
        if notes:
            attempts.append({"kind": "video_visual", "error": "; ".join(notes)[:300]})
        return out, attempts
    except (ValidationError, ValueError, TypeError, KeyError) as error:
        attempts.append({"kind": "video_visual", "error": str(error)[:300]})
    except Exception as error:                        # a model error: the beat keeps its other picture
        attempts.append({"kind": "video_visual", "error": f"{type(error).__name__}: {str(error)[:200]}"})
    return {}, attempts


_KINDS = {"particle", "cluster", "ring", "box", "label", "arrow", "path", "dimension", "notation", "card"}


def _flatten(root):
    """A part written as {"id": "nuc", "cluster": {...}} (Gemini, 1 December 2026) becomes {"id", "kind": "cluster",
    ...}; other shapes are left for the schema to judge."""
    for beat in (root.get("beats") or []) if isinstance(root, dict) else []:
        for k, part in enumerate(beat.get("parts") or [] if isinstance(beat, dict) else []):
            if isinstance(part, dict) and "kind" not in part:
                key = next((key for key in part if key in _KINDS), None)
                if key is not None:
                    inner = part.pop(key)
                    part = beat["parts"][k] = {**part, "kind": key, **(inner if isinstance(inner, dict) else {})}
            # A trajectory that starts or ends at a point, written "22 50" or [22, 50] in from or to.
            if isinstance(part, dict):
                for key, point in (("from", "start"), ("to", "end")):
                    value = part.get(key)
                    xy = value if isinstance(value, list) else re.findall(r"-?\d+(?:\.\d+)?", value) if isinstance(value, str)                         and re.fullmatch(r"\s*\[?\s*-?\d+(?:\.\d+)?\s*[ ,]\s*-?\d+(?:\.\d+)?\s*\]?\s*", value) else None
                    if xy and len(xy) == 2:
                        part[point] = [float(xy[0]), float(xy[1])]
                        part[key] = ""
    return root


# -------------------------------------------------------------------------------------------------------- validate
def _texts(part: Part) -> list[str]:
    if part.kind == "image":
        return []                         # a search phrase is not shown; the credit line is the licence's own
    return [t for t in (part.text, part.xlabel, part.ylabel, *(r.k for r in part.rows), *(s.label for s in part.series))
            if t]


def _values(part: Part) -> list[str]:
    return [t for t in (part.sup, part.sub, *(r.v for r in part.rows)) if t]


def validate(visual: Visual, source: str, allowed: set[str]) -> list[str]:
    """Problems of one visual; empty when it can be drawn."""
    problems = []
    ids = [p.id for p in visual.parts]
    if len(set(ids)) != len(ids):
        problems.append("part ids repeat")
    if not visual.parts:
        problems.append("no parts")
    # Too little to explain: a lone box or label (a citation box, the title repeated) scored 1 of 5 (CNN, run
    # 0a05c681543a). A visual needs a rich part (chart, grid, code, card, image, notation, cluster, ring) or at least
    # two objects the narration relates.
    objects = [p for p in visual.parts if p.kind not in ("label", "arrow", "path", "dimension")]
    rich = {"chart", "grid", "code", "image", "notation", "cluster", "ring", "equation"}      # a lone card is a text list (R132)
    symbol_card = any(p.kind == "card" and p.sign and p.sign not in ("0", "+", "x", "X") for p in objects)
    if visual.parts and not any(p.kind in rich for p in objects) and not symbol_card and len(objects) < 2:
        problems.append("too little to explain: one box or label")
    titles = {re.sub(r"\W+", " ", visual.title.lower()).strip()}
    for part in objects:
        if part.kind == "box" and re.sub(r"\W+", " ", part.text.lower()).strip() in titles and len(objects) < 2:
            problems.append(f"box '{part.text}' only repeats the title")
    for part in visual.parts:
        for text in _texts(part):
            if not label_ok(text, source) and not (part.kind == "notation" and len(text) <= 3):
                problems.append(f"'{text}' is not in the source")
        for text in _texts(part) + _values(part) + ([str(part.count)] if part.count and not part.crowd else []) + \
                [str(m.count) for m in part.members if m.count > 1] + [c for row in part.cells for c in row] + \
                [m.text for m in part.marks]:
            for n in numbers(text):
                if n not in allowed:
                    problems.append(f"{n} in '{part.id}' is not a number of the source")
        for ref in (part.to, part.source):
            if ref and ref not in ids:
                problems.append(f"'{part.id}' points at unknown part '{ref}'")
        if part.kind in ("arrow",) and not ((part.source or len(part.start) == 2) and (part.to or len(part.end) == 2)):
            problems.append(f"arrow '{part.id}' needs from and to")
        if part.crowd and (part.kind != "particle" or (part.count or 0) > 12):
            problems.append(f"crowd '{part.id}' must be particles, at most 12")
        if part.kind == "path" and not (part.source or part.start):
            problems.append(f"path '{part.id}' needs a start")
        if part.kind == "chart":
            problems += _chart_problems(part, source, allowed)
        if part.kind == "equation":
            problems += _equation_problems(part, source, allowed)
        if part.kind == "image" and not (part.query or part.figure):
            problems.append(f"image '{part.id}' needs a figure or a search phrase")
        if part.kind == "grid":
            for row in part.cells:
                for cell in row:
                    if cell and not (label_ok(cell, source) or len(cell) <= 3 or re.fullmatch(r"[-+]?[\d.,/]+", cell)):
                        problems.append(f"cell '{cell}' is not in the source")
        if part.kind == "code":
            code = " ".join(source.split())
            for line in part.lines:
                if line.strip() and " ".join(line.split()) not in code:
                    problems.append(f"code line '{line.strip()[:40]}' is not in the source")
    for step in visual.steps:
        for ref in [*step.show, *step.hide, *step.counts]:
            if ref not in ids:
                problems.append(f"a step uses unknown part '{ref}'")
        if step.caption and not label_ok(step.caption, source) and len(step.caption.split()) <= 6:
            problems.append(f"caption '{step.caption}' is not in the source")
        if step.caption and len(step.caption.split()) > 6:
            words = re.findall(r"[A-Za-z]{4,}", step.caption.lower())
            known = set(re.findall(r"[A-Za-z]{4,}", source.lower()))
            if words and sum(w in known or w.rstrip("s") in known for w in words) < .8 * len(words):
                problems.append(f"caption '{step.caption[:40]}' is not from the source")
        kinds = {p.id: p.kind for p in visual.parts}
        for ref, value in step.counts.items():
            if kinds.get(ref) == "code" or any(p.id == ref and p.crowd for p in visual.parts):
                continue                          # a code line it lights, or a crowd's more or fewer: not a quantity
            if str(value) not in allowed and value not in (0, 1):
                problems.append(f"count {value} is not a number of the source")
    return problems


_PART_PROBLEM = re.compile(r"^(?:'(?P<text>.+?)' is not in the source|(?P<n>\S+) in '(?P<id>[^']+)' is not a number|"
                           r"'(?P<ref>[^']+)' points at unknown part|(?:arrow|path|image|chart) '(?P<id2>[^']+)' needs|"
                           r"chart '(?P<id3>[^']+)' has no series)")


def prune(visual: Visual, source: str, allowed: set[str]) -> tuple[Visual, list[str]]:
    """The visual without the parts that break a rule (an arrow with no ends, a label not in the source, a number
    not of the source), the labels and arrows that pointed at them, and their steps. One bad arrow cost the whole
    drawing in 15 of 26 BMEN 610 beats (run 713e4ced5ee2). Returns (visual, the problems that were pruned)."""
    removed, pruned = set(), []
    for _ in range(3):
        problems = validate(visual, source, allowed)
        bad = set()
        for problem in problems:
            m = _PART_PROBLEM.match(problem)
            if not m:
                continue
            ident = m.group("id") or m.group("ref") or m.group("id2") or m.group("id3")
            if m.group("text"):
                ident = next((p.id for p in visual.parts if m.group("text") in _texts(p)), None)
            if ident:
                bad.add(ident)
                pruned.append(problem)
        if not bad:
            break
        removed |= bad
        keep = [p for p in visual.parts if p.id not in removed and p.to not in removed and p.source not in removed]
        removed |= {p.id for p in visual.parts} - {p.id for p in keep}
        steps = [st.model_copy(update={"show": [i for i in st.show if i not in removed],
                                       "hide": [i for i in st.hide if i not in removed],
                                       "counts": {k: v for k, v in st.counts.items() if k not in removed}})
                 for st in visual.steps]
        visual = visual.model_copy(update={"parts": keep, "steps": [st for st in steps if st.show or st.hide or st.counts]})
    return visual, pruned


# ----------------------------------------------------------------------------------------------------------- scene
def bare(visual: Visual) -> Visual:
    """The drawing without its free labels, its last chance before a page of text when the stage check still finds
    an overlap."""
    gone = {p.id for p in visual.parts if p.kind == "label" and not p.point}
    steps = [st.model_copy(update={"show": [i for i in st.show if i not in gone]}) for st in visual.steps]
    return visual.model_copy(update={"parts": [p for p in visual.parts if p.id not in gone],
                                     "steps": [st for st in steps if st.show or st.hide or st.counts]})


MIN_IMAGE = 40          # an image narrower than this showed its labels' figure too small to read (run 61c4aaf41c08)


def tidy(visual: Visual) -> Visual:
    """Layout fixes code makes before drawing: a symbol every card shares is a placeholder, not a meaning (three
    cards with "0" badges scored 2 of 5, run 21732bae9bf0), so it is cleared; labels that would overlap are moved
    apart (stacked labels scored 1 of 5)."""
    parts = [p.model_copy(update={"size": MIN_IMAGE}) if p.kind == "image" and p.size < MIN_IMAGE else p
             for p in visual.parts]
    cards = [p for p in parts if p.kind == "card"]
    if len(cards) > 1 and len({c.sign for c in cards}) == 1 or any(c.sign in ("0", "+", "x", "X") for c in cards):
        parts = [p.model_copy(update={"sign": ""}) if p.kind == "card" else p for p in parts]
    placed: list[tuple[float, float, float]] = []                      # x, y, half width of each label, grid units
    where = {p.id: p for p in parts}
    solid = []
    for p in parts:
        if p.kind == "box" and p.text and _holds(p, parts):     # a container: free inside, its name above it
            x0, y0, x1, _ = _box(p)
            solid.append((x0, y0 - 7, x1, y0))
        elif p.kind in ("particle", "cluster", "ring", "box", "card", "notation", "grid", "chart", "code"):
            solid.append(_box(p))
    for k, part in enumerate(parts):
        if part.kind != "label" or part.point:
            continue
        target = where.get(part.to)
        if target and target.kind not in ("arrow", "path", "label", "image", "equation") and abs(part.x - target.x) > 12:
            part = parts[k] = part.model_copy(update={"x": target.x})   # beside its part: pointers crossed
        half = min(30.0, len(part.text) * 0.62 + 2)
        y = part.y
        def clear(y: float) -> bool:
            if any(abs(y - oy) < 6.5 and abs(part.x - ox) < half + oh for ox, oy, oh in placed):
                return False
            return not any(x0 < part.x + half and part.x - half < x1 and y0 < y + 3.5 and y - 3.5 < y1
                           for x0, y0, x1, y1 in solid)
        # The nearest free height, above or below: a label on a drawn part made the stage check swap the whole
        # drawing for a page of text (BMEN 610 run ff7128b86108).
        for step in [0] + [d * k for k in range(1, 14) for d in (-1, 1)]:
            if 5 <= part.y + step * 3.5 <= 95 and clear(part.y + step * 3.5):
                y = part.y + step * 3.5
                break
        placed.append((part.x, y, half))
        if y != part.y:
            parts[k] = part.model_copy(update={"y": y})
    return visual.model_copy(update={"parts": parts})


def _mathml(math: str) -> str:
    """The formula as MathML (board_math: rules, no model); empty when it can not be written, and the renderer
    then sets the plain formula in a maths font."""
    try:
        from . import board_math
        # A run of letters is one product on its side of "/": board_math read "(RT/zF)" as R (T/z) F, which
        # changes the formula (BMEN 610 Nernst equation).
        grouped = re.sub(r"(?<![\w)\]])([A-Za-z]{2,5})\s*/\s*([A-Za-z]{2,5})(?![\w(\[])", r"((\1)/(\2))", math)
        grouped = re.sub(r"(?<![\w)\]])([A-Za-z]{2,5})\s*/\s*([A-Za-z])(?![\w(\[])", r"((\1)/\2)", grouped)
        return board_math.mathml(grouped) or ""
    except Exception:              # a formula the converter can not read is shown as plain maths text
        return ""


def _holds(box: Part, parts: list[Part]) -> bool:
    """A box with another part drawn inside it (a compartment holding ions)."""
    x0, y0, x1, y1 = _box(box)

    def width(p: Part) -> float:
        a, _, b, _ = _box(p)
        return b - a
    # Only a clearly bigger box holds: two touching circles of one size made one "hold" the other and its name
    # jumped above it (BMEN 610 run 61c4aaf41c08, beat 9).
    return box.shape != "circle" and any(
        o.id != box.id and o.kind in ("particle", "cluster", "ring", "box", "notation") and x0 < o.x < x1
        and y0 < o.y < y1 and width(box) > 1.8 * width(o) for o in parts)


def _box(p: Part) -> tuple[float, float, float, float]:
    """A part's rough extent on the 100 x 100 grid (x0, y0, x1, y1), matching the renderer's sizes."""
    if p.kind == "particle" and p.crowd:
        rx, ry = max(3.0, p.size / 2), max(3.0, p.size / 2) * 2.06
    elif p.kind == "particle":
        rx, ry = min(2.7, max(0.6, p.size * 0.48)), min(5.6, max(1.0, p.size))
    elif p.kind == "ring":
        rx, ry = max(0.6, p.size * 0.48), max(1.0, p.size)
    elif p.kind == "cluster":
        rx, ry = max(2.0, p.size * 0.8), max(4.0, p.size * 1.6)
    elif p.kind == "box":
        width = p.size if not (p.size <= 10 and p.shape == "rect") else max(2.0, p.size * 0.4)
        rx, ry = width / 2, (35.0 if p.size <= 10 and p.shape == "rect" else max(6.5, min(16.0, width * 0.47)))
    elif p.kind == "card":
        rx, ry = max(11.0, (p.size or 22) / 2), 10 + 3 * len(p.rows)
    elif p.kind == "notation":
        rx, ry = max(4.0, len(p.text) * 2.0), 6.0
    elif p.kind == "equation":
        rx, ry = min(45.0, max(10.0, (p.size or 60) / 2)), 10.0
    else:
        rx, ry = (p.size or 50) / 2, (p.size or 50) * 0.6
    return p.x - rx, p.y - ry, p.x + rx, p.y + ry


def scene(visual: Visual, clip: dict) -> dict:
    visual = tidy(visual)
    steps = [{**s.model_dump(), "at": _cue(s.words, clip) if s.words else None} for s in visual.steps]
    shown_later = {ref for s in visual.steps for ref in s.show}
    parts = [{**p.model_dump(by_alias=True), "visible": p.id not in shown_later,
              **({"drawn": sample(p)} if p.kind == "chart" else {}),
              **({"mathml": _mathml(p.math)} if p.kind == "equation" else {}),
              **({"label_top": True} if p.kind == "box" and p.text and _holds(p, visual.parts) else {})} for p in visual.parts]
    if any(p.crowd for p in visual.parts) and "scale" not in visual.note.lower():
        visual = visual.model_copy(update={"note": (visual.note + " Not to scale: amounts shown as more or fewer.").strip()})
    if any(p.kind == "chart" and p.illustrative for p in visual.parts) and "llustrative" not in visual.note:
        visual = visual.model_copy(update={"note": (visual.note + " Illustrative data.").strip()})
    return {"version": VERSION, "system": SYSTEM, "title": visual.title, "parts": parts, "steps": steps,
            "note": visual.note, "source_refs": [],
            "timing": "word timings" if steps and all(s["at"] is not None for s in steps) else "estimated staging"}


# ------------------------------------------------------------------------------------------------------------ charts
import ast
import math as _math

_SAFE_NAMES = {"x": None, "pi": _math.pi, "e": _math.e, "sin": _math.sin, "cos": _math.cos, "tan": _math.tan,
               "exp": _math.exp, "log": _math.log, "ln": _math.log, "sqrt": _math.sqrt, "abs": abs}
_SAFE_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant, ast.Add, ast.Sub,
               ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)


def formula(expr: str):
    """A formula in x as a function, or None. Only numbers, x, + - * / **, and sin cos tan exp log sqrt abs pi e:
    no names, attributes or calls beyond those, so a model's text can never run as code."""
    text = expr.replace("^", "**").replace("\u2212", "-").strip()
    text = re.sub(r"(?<=\d)\s*(?=[x(])", "*", text)                 # 2x -> 2*x
    if not text or len(text) > 80:
        return None
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, _SAFE_NODES):
            return None
        if isinstance(node, ast.Name) and node.id not in _SAFE_NAMES:
            return None
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and callable(_SAFE_NAMES.get(node.func.id))):
            return None
    code = compile(tree, "<formula>", "eval")
    names = {k: v for k, v in _SAFE_NAMES.items() if v is not None}

    def f(x: float) -> float | None:
        try:
            value = eval(code, {"__builtins__": {}}, {**names, "x": x})        # checked tree, no builtins
            return float(value) if isinstance(value, (int, float)) and _math.isfinite(value) else None
        except (ArithmeticError, ValueError, TypeError):
            return None
    return f


def _equation_problems(part: Part, source: str, allowed: set[str]) -> list[str]:
    """An equation is the source's: its numbers are source numbers and its names (two letters or more, and single
    letters as a whole) are in the source, so a formula is never invented or changed."""
    if not part.math.strip():
        return [f"equation '{part.id}' has no formula"]
    problems = [f"{n} in equation '{part.id}' is not a number of the source" for n in numbers(part.math) if n not in allowed]
    words = re.findall(r"[A-Za-z]{2,}", part.math)
    letters = set(re.findall(r"[A-Za-z]", part.math))
    known = source.lower()
    compact = re.sub(r"\s+", "", source)
    missing = [w for w in words if w.lower() not in known and w not in ("ln", "log", "exp", "sin", "cos", "tan", "sqrt")]
    if missing and len(missing) > .2 * max(1, len(words)):
        problems.append(f"equation '{part.id}' uses {', '.join(missing[:3])}, not in the source")
    if letters and sum(c in compact for c in letters) < .8 * len(letters):
        problems.append(f"equation '{part.id}' uses symbols not in the source")
    return problems


def _chart_problems(part: Part, source: str, allowed: set[str]) -> list[str]:
    problems = []
    if len(part.xr) != 2 or len(part.yr) != 2 or part.xr[0] >= part.xr[1] or part.yr[0] >= part.yr[1]:
        problems.append(f"chart '{part.id}' needs ranges xr and yr")
    for series in part.series:
        if series.expr:
            if formula(series.expr) is None:
                problems.append(f"formula '{series.expr}' can not be drawn")
            for n in numbers(series.expr.replace("**", " ")):
                if n not in allowed and n not in {"1", "2"}:
                    problems.append(f"formula '{series.expr}' uses {n}, not a number of the source")
        if series.points and not part.illustrative:
            for point in series.points:
                for value in point[1:2]:
                    text = f"{value:g}"
                    if text not in allowed:
                        problems.append(f"data value {text} is not a number of the source (mark the chart illustrative)")
                        break
    if not part.series:
        problems.append(f"chart '{part.id}' has no series")
    return problems


def sample(part: Part) -> list[dict]:
    """The chart's series as points the renderer draws: formulas sampled by code, points as given."""
    out = []
    lo, hi = (part.xr + [0, 1])[:2] if len(part.xr) == 2 else (0, 1)
    for series in part.series:
        points = series.points
        if series.expr and (f := formula(series.expr)):
            points = [[lo + (hi - lo) * k / 96, f(lo + (hi - lo) * k / 96)] for k in range(97)]
            points = [[x, y] for x, y in points if y is not None]
        out.append({"label": series.label, "style": series.style, "tone": series.tone, "points": points})
    return out


# ----------------------------------------------------------------------------------------------------------- examples
from pathlib import Path as _Path

_EXAMPLES = _Path(__file__).with_name("visual_exemplars.json")
_SUBJECT_WORDS = {
    "math": "math mathematics calculus algebra geometry statistics probability derivative integral matrix vector equation",
    "ai_ml": "machine learning neural network training loss accuracy classification regression model dataset gradient",
    "code": "code program programming algorithm function loop python java software array tree recursion database api",
    "physics": "physics force motion energy wave field charge circuit atom nucleus electron optics momentum",
    "chemistry": "chemistry molecule reaction bond acid base titration element periodic compound mole",
    "biology": "biology cell dna gene protein organism mitosis ecosystem enzyme photosynthesis",
    "engineering": "engineering stress strain load truss control system signal beam structure mechanical",
    "medicine": "medicine anatomy heart blood disease clinical patient organ diagnosis treatment ecg",
    "physiology": "neuron membrane ion ions potential nerve muscle biopotential electrode sodium potassium channel "
                  "resting depolarization repolarization synapse axon permeable diffusion gradient nernst",
}


# Subjects whose objects are real things a picture shows better than boxes (Razan, 2 December 2026): a cell, an
# organ, a membrane pump, a molecule, an instrument. Maths, code and AI ideas stay drawn by the engine.
PICTURE_SUBJECTS = {"biology", "medicine", "physiology", "chemistry"}


PHRASES = """For each beat of a narrated science lesson, write the search phrase that finds a real, labelled diagram or
photo of what the beat teaches in an encyclopedia's image library: 2 to 5 English words naming the physical object
or the textbook figure ("sodium potassium pump diagram", "neuron action potential graph", "phospholipid bilayer").
Name the object, never the beat's title words alone ("Active Maintenance" is not a search phrase). Use the subject
of the lesson to make it specific. Write "" for a beat about an abstract idea no picture shows (a definition, a
principle, a calculation). Reply with JSON only: {"phrases": {"1": "...", "2": ""}}"""


def image_phrases(beats: list[dict], wanted: list[int], subject: str, ask) -> tuple[dict[int, str], list[dict]]:
    """{beat: search phrase} from one short call; a beat the call skips or a failed call falls back to its scene
    title (image_phrase). Scene titles alone found a heathland photo for "Active Maintenance" (run ebdffcfd5b6d).
    Never raises."""
    phrases = {n: image_phrase(beats[n - 1]) for n in wanted}
    attempts = []
    try:
        from .llm import lifecycle
        request = {"subject": subject, "beats": [{"beat": n, "title": image_phrase(beats[n - 1]),
                                                  "narration": re.sub(r"\[\[\w\]\]", "", beats[n - 1].get("say", ""))[:300]}
                                                 for n in wanted]}
        result = ask(PHRASES, json.dumps(request, ensure_ascii=False), {"mode": "video_image_phrases", "effort": "low"})
        attempts.append({"kind": "video_image_phrases", "input_tokens": result.input_tokens,
                         "output_tokens": result.output_tokens, "latency": result.latency, **lifecycle(result)})
        root, _ = replies.read_object(result.text)
        for key, value in ((root or {}).get("phrases") or {}).items() if isinstance(root, dict) else []:
            n = int(key) if str(key).isdigit() else None
            text = " ".join(re.findall(r"[A-Za-z][A-Za-z-]*", str(value)))[:60]
            if n in phrases:
                phrases[n] = text if 2 <= len(text.split()) <= 6 else ("" if str(value).strip() == "" else phrases[n])
    except Exception as error:                      # the scene titles are used
        attempts.append({"kind": "video_image_phrases", "error": f"{type(error).__name__}: {str(error)[:200]}"})
    return phrases, attempts


def image_phrase(beat: dict) -> str:
    """The search phrase for a beat's ready image: its scene title (the planner's few words naming the idea)."""
    scene = beat.get("scene") or {}
    return " ".join(str(scene.get("title") or "").split())[:60]


def subject_of(text: str) -> str:
    """The subject whose words appear most in the chapter, for choosing examples."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    scores = {k: len(words & set(v.split())) for k, v in _SUBJECT_WORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "physics"


def examples(subject: str) -> list[dict]:
    try:
        return json.loads(_EXAMPLES.read_text(encoding="utf-8")).get(subject, [])
    except (OSError, ValueError):
        return []


def _examples(content: dict | None, request: dict) -> str:
    text = " ".join([(content or {}).get("subject", "")] + [b.get("narration", "") for b in request["beats"]])
    chosen = examples(subject_of(text))[:3]
    if not chosen:
        return ""
    return EXAMPLES_HEADER + "\n".join(json.dumps(e["visual"], ensure_ascii=False) for e in chosen)


# ------------------------------------------------------------------------------------------------------- explaining
ANNOTATE = """This image will be shown in a narrated lesson while the narration below is spoken. Look at the image.

1. Does it really show what the narration teaches? (fits: true or false; false for a different subject, a logo, a
   chart of something else, or an image too unclear to explain.)
2. If it fits, name the parts of the image the narration teaches, 2 to 6 of them, each with a label of 1 to 4 words
   copied from the narration or the source, and the point of that part in the image as x, y percentages
   (0, 0 top left; 100, 100 bottom right). Order them as the narration names them, and give the narration words that
   name each one.

Reply with JSON only: {"fits": true, "labels": [{"text": "cell membrane", "x": 30, "y": 45, "words": "membrane"}]}"""


def _percent(value):
    try:
        return max(0.0, min(100.0, float(value)))
    except (TypeError, ValueError):
        return 50.0


class _Spot(BaseModel):
    text: str = Field(max_length=60)
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)
    _clamp = field_validator("x", "y", mode="before")(lambda cls, v: _percent(v))
    words: str = Field(default="", max_length=80)
    _texts = field_validator("text", "words", mode="before")(lambda cls, v: _text(v))


class _Annotation(BaseModel):
    fits: bool = False
    labels: list[_Spot] = Field(default_factory=list, max_length=8)


def annotate(png: bytes, narration: str, source: str, ask) -> tuple[bool, list[_Spot], list[dict]]:
    """(fits, labels on the image, attempts): a vision call places the narration's parts on the image; code keeps a
    label only when its words are from the source. Never raises; a failed call means the image does not fit."""
    attempts = []
    try:
        from .llm import lifecycle
        result = ask(ANNOTATE, json.dumps({"narration": narration[:700], "source": source[:900]}, ensure_ascii=False),
                     {"mode": "video_annotate", "images": [png], "effort": "low"})
        attempts.append({"kind": "video_annotate", "input_tokens": result.input_tokens,
                         "output_tokens": result.output_tokens, "latency": result.latency, **lifecycle(result)})
        root, _ = replies.read_object(result.text)
        root = replies.unescape_literal(root)
        spots = root.get("labels") if isinstance(root, dict) else None
        if isinstance(spots, list):                    # pixels, not percentages (BMEN 610, run 713e4ced5ee2)
            xs = [float(sp.get("x", 0) or 0) for sp in spots if isinstance(sp, dict) and isinstance(sp.get("x"), (int, float))]
            ys = [float(sp.get("y", 0) or 0) for sp in spots if isinstance(sp, dict) and isinstance(sp.get("y"), (int, float))]
            width, height = _png_size(png)
            for sp in spots:
                if isinstance(sp, dict) and xs and ys and (max(xs) > 100 or max(ys) > 100) and width and height:
                    sx = 1000 if max(xs + ys) <= 1000 else width
                    sy = 1000 if max(xs + ys) <= 1000 else height
                    sp["x"], sp["y"] = 100 * float(sp.get("x", 0) or 0) / sx, 100 * float(sp.get("y", 0) or 0) / sy
        found = _Annotation.model_validate(root)
        return found.fits, [spot for spot in found.labels if label_ok(spot.text, source)], attempts
    except Exception as error:                     # the image is simply not used
        attempts.append({"kind": "video_annotate", "error": f"{type(error).__name__}: {str(error)[:200]}"})
        return False, [], attempts


def _png_size(png: bytes) -> tuple[int, int]:
    if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) >= 24:
        return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    return 0, 0


def explain_image(visual: Visual, image: Part, spots: list[_Spot]) -> Visual:
    """The visual with the image's labels laid out by code: a label on the left or right margin, at its point's
    height, pointing at its point; each label revealed when the narration names it."""
    parts, steps = list(visual.parts), list(visual.steps)
    used_y = {"left": [], "right": []}
    for k, spot in enumerate(sorted(spots, key=lambda s: s.y)):
        side = "left" if spot.x < 50 else "right"
        y = max(8.0, min(92.0, spot.y * .8 + 10))
        while any(abs(y - other) < 9 for other in used_y[side]):
            y += 9
        used_y[side].append(y)
        label_id = f"{image.id}_l{k + 1}"
        parts.append(Part(id=label_id, kind="label", text=spot.text, to=image.id, point=[spot.x, spot.y],
                          x=8 if side == "left" else 92, y=min(95.0, y)))
        steps.append(Step(words=spot.words or spot.text, show=[label_id]))
    return visual.model_copy(update={"parts": parts, "steps": steps[:MAX_STEPS + 8]})
