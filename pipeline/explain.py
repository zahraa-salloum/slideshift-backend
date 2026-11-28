"""Explain with an animation: one slide becomes a short animated explanation, as a looping GIF.

The model decides what to show, code decides how it looks (the project rule):
* The run's model sees the slide (its picture and its text) and returns a STRUCTURE only: a list, a comparison,
  a cycle, levels, a chart, a tree or a graph to search, an op amp circuit, or formulas. Never positions, sizes
  or colours.
* Code checks it: every word, label and number must be on the slide; a tree must be a tree; edges must join real
  nodes; values must be written on the slide.
* Code lays it out to fill the frame, with no limit on how many items a slide has (rows wrap, text shrinks to
  a readable size, a long cycle becomes steps), runs any algorithm itself (depth first, breadth first and
  uniform cost search, the fringe step by step), and computes circuit outputs.
* The renderer (renderer/, Remotion with the installed Edge) draws it; a frame drawn with the text only and one
  with the drawing only must not overlap. One repair with the findings; otherwise a plain list of the slide's
  points, made by code.

The result is kept as a new version of the slide's figure (or of a new picture place on a slide with no
figure), like a new picture: it is shown only when the lecturer chooses it. Prototype and measurements:
slideshift-lab docs/video_reference/model_scenes/ and docs/GUARDRAILS_VIDEO.md.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from . import config, pipeline, readable, replies

RENDERER = Path(__file__).resolve().parent.parent / "renderer"
MODEL_NAME = "explanation drawn by code"
# The frame of a slide's explanation (1920 x 1080, drawn at half size into the GIF). No title band: the
# slide shows its own title.
FULL = (70, 60, 1850, 1020)
LEFT = (70, 60, 1130, 1020)
SIDE = (1190, 70, 1850, 1020)
STEP = 1.0          # seconds between two parts appearing
SEARCH_STEP = 0.9   # seconds between two expansions of a search
HOLD = 3.0          # the whole explanation stays this long before the GIF loops
OVERLAP_PIXELS = 60
KINDS = ("progression", "map", "list", "compare", "cycle", "stack", "chart", "tree", "graph", "circuit", "formulas")
ITEMS = ("list", "stack", "cycle", "progression", "map")
CIRCUITS = ("inverting", "noninverting", "follower", "integrator", "differentiator", "bjt_ce")
# A label of one or two words may name what a point is about with one of these words even when the slide does
# not write it ("Size" over "about 10^-10 m across"): they add no fact. Bodies, notes and numbers stay strict.
GENERIC = set("size type types role example examples definition meaning cause causes effect effects part parts "
              "property properties value values charge mass location position kind kinds name names result results "
              "reason reasons idea ideas point points summary overview structure function functions feature features "
              "advantage advantages disadvantage disadvantages limitation limitations goal goals input inputs output "
              "outputs process stage stages level levels step steps rule rules unit units model models "
              "symbol symbols formula formulas".split())
FALLBACK_MAX = 7    # the slide's own points are drawn as a list only when that list is readable
STOP = set("the a an of and or to in on at for with is are was were be this that these those it its as by from "
           "we our you your they their here there which what how when has have had can will also into than then "
           "about more most some each one two three such other only very".split())

SYSTEM = """You plan ONE short silent animation that explains one lecture slide better than the slide does. You
see the slide (its picture and its text). Give the STRUCTURE of what to show; code lays it out, draws it in the
course colours and runs any algorithm. Never give positions, sizes or colours. Parts appear in the order you list
them, so list them in the order a student should see them.

Reply with one JSON object and nothing else: {"visual": {...}, "notes": [...], "formulas": [...]}

visual: exactly one of
- {"kind": "progression", "items": [{"title", "body"}]} ideas that build on each other in order (a history, an
  evolution, stages, from simple to advanced): drawn as a staircase climbed step by step, the first step lowest.
- {"kind": "map", "center": "the one idea (max 6 words)", "items": [{"title", "body"}]} the parts, needs,
  properties, types or reasons of ONE idea: drawn around it, each joined to it.
- {"kind": "list", "style": "cards" | "steps" | "bullets", "items": [{"title", "body"}]} separate ideas (cards),
  ideas in order (steps), or points (bullets). As many items as the slide has.
- {"kind": "compare", "left": "...", "right": "...", "rows": [{"left", "right"}]} two things side by side.
- {"kind": "cycle", "center": "", "items": [{"label"}]} steps that repeat.
- {"kind": "stack", "items": [{"title", "body"}]} levels, the basic one FIRST.
- {"kind": "chart", "bars": [{"label", "value": "<a number written on the slide>"}]}
- {"kind": "tree", "nodes": [{"id", "label"}], "edges": [["parent", "child", "cost (optional)"]], "root": "id",
  "goal": "id or null", "run": "dfs" | "bfs" | "ucs" | "none"} copy the tree EXACTLY as the slide draws it,
  children left to right. If the slide is about a search algorithm, set run: code runs it and shows the fringe.
- {"kind": "graph", "nodes": [...], "edges": [["from", "to", "cost (optional)"]], "start": "id", "goal": "id or
  null", "run": "dfs" | "bfs" | "ucs" | "none"} a state space graph, copied exactly from the slide.
- {"kind": "circuit", "circuit": "inverting" | "noninverting" | "follower" | "integrator" | "differentiator" | "bjt_ce",
  "r1": "", "r2": "", "rc": "", "re": "", "c": "", "vcc": "", "vin": "", "beta": ""} an op amp or BJT common-emitter
  circuit ("bjt_ce"); values exactly as written on the slide (like "27k", "10k", "15V", "0.5"), empty when not written.
  Code draws the circuit, places computed node voltages on it, and draws its scope.
- {"kind": "formulas", "lines": [{"tex": "LaTeX"}]} equations of the slide.
notes (optional, at most 3): [{"text": "max 8 words"}] short points the visual does not already show. Never
  the slide title (the slide shows it).
formulas (optional, at most 3): [{"tex": "LaTeX from the slide"}]

Rules: every title, label, body, note and number comes from the slide (its words, its numbers, or its drawing).
No new facts. Choose the visual that shows the idea WORKING (run the search on the slide's tree, build the circuit,
go round the cycle). Pick by what the slide SAYS, in this order:
1. a tree, a graph, a circuit or numbers to compare -> tree, graph, circuit or chart
2. ideas in order, stages, an evolution -> progression
3. two things set against each other (old vs new, A vs B) -> compare
4. steps that repeat -> cycle; levels built on each other -> stack
5. parts, needs, properties or types of one idea -> map
6. a list ONLY when none of these fits."""


class ExplainError(ValueError):
    """The explanation can not be made. The message is shown to the lecturer."""


# ---------------------------------------------------------------- what is on the slide
def words_of(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{4,}", str(text).lower()) if w not in STOP]


def on_slide(text: str, material: str, share: float = 0.6) -> bool:
    """Most of its words (cut to 5 letters) are on the slide. Text with no long word passes (a node S, a label
    R_1): its numbers are checked separately."""
    ws = words_of(text)
    known = material.lower()
    return not ws or sum(w[:5] in known for w in ws) / len(ws) >= share


def tex_words(tex: str) -> str:
    return re.sub(r"\\[a-zA-Z]+|[{}_^\\$&]", " ", str(tex))


def number(text):
    text = str(text).strip().replace("−", "-").rstrip("%")
    m = re.fullmatch(r"-?\d+(?:\.\d+)?(?:/\d+)?", text)
    if not m:
        return None
    if "/" in text:
        a, b = text.split("/")
        return float(a) / float(b) if float(b) else None
    return float(text)


def value(text):
    """'100k', '10 kΩ', '0.25' -> a number; None when it is not a value."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*([kKMmuµn]?)\s*(?:Ω|ohms?|V|F)?\s*", str(text or ""))
    if not m:
        return None
    return float(m.group(1)) * {"": 1, "k": 1e3, "K": 1e3, "M": 1e6, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "n": 1e-9}[m.group(2)]


def same_words(a: str, b: str) -> bool:
    """`a` says nothing that `b` does not (the slide title repeated as a note)."""
    wa, wb = set(words_of(a)), set(words_of(b))
    return bool(wa) and wa <= wb


def check(spec: dict, material: str, title: str = "") -> list[str]:
    """Findings about the model's structure, before anything is drawn."""
    numbers = set(re.findall(r"\d+(?:\.\d+)?", material))
    found: list[str] = []
    if not isinstance(spec, dict) or not isinstance(spec.get("visual"), dict):
        return ['The reply must be {"visual": {...}, "notes": [...], "formulas": [...]}.']
    v = spec["visual"]
    kind = v.get("kind")

    def words(s, where, limit=None, is_tex=False, label=False):
        s = str(s or "")
        if limit and len(s.split()) > limit:
            found.append(f"{where}: {len(s.split())} words, at most {limit}.")
        plain = tex_words(s) if is_tex else s
        known = material.lower()
        generic = label and len(plain.split()) <= 2 and all(w in GENERIC for w in words_of(plain) if w[:5] not in known)
        if plain.strip() and not generic and not on_slide(plain, material):
            found.append(f"{where}: {s[:40]!r} is not on the slide.")
        for n in re.findall(r"\d+(?:\.\d+)?", plain):
            if n not in numbers and not (is_tex and len(n) == 1):
                found.append(f"{where}: the number {n} is not on the slide.")

    if kind not in KINDS:
        return [f"unknown visual {kind!r}."]
    if kind in ITEMS:
        items = v.get("items") or []
        if len(items) < (3 if kind in ("stack", "cycle") else 2):
            found.append(f"{kind}: too few items.")
        for k, i in enumerate(items):
            words(i.get("title") or i.get("label"), f"item {k + 1}", 8, label=True)
            words(i.get("body"), f"item {k + 1} body", 20)
        if v.get("center"):
            words(v["center"], "center", 6, label=True)
        if kind == "map" and not str(v.get("center") or "").strip():
            found.append("map: give its center, the one idea the items belong to.")
    elif kind == "compare":
        words(v.get("left"), "left", 5, label=True)
        words(v.get("right"), "right", 5, label=True)
        rows = v.get("rows") or []
        if not rows:
            found.append("compare: no rows.")
        for k, r in enumerate(rows):
            words(r.get("left"), f"row {k + 1} left", 12)
            words(r.get("right"), f"row {k + 1} right", 12)
    elif kind == "chart":
        bars = v.get("bars") or []
        if len(bars) < 2:
            found.append("chart: at least 2 bars.")
        for k, b in enumerate(bars):
            words(b.get("label"), f"bar {k + 1} label", 5, label=True)
            raw = str(b.get("value", "")).strip()
            if raw.lstrip("-") not in numbers or number(raw) is None:
                found.append(f"bar {k + 1}: the value {raw!r} is not on the slide.")
            else:
                b["valueNumber"] = number(raw)
    elif kind in ("tree", "graph"):
        ids = [str(n.get("id")) for n in v.get("nodes") or [] if isinstance(n, dict)]
        if not 2 <= len(ids) <= 40 or len(ids) != len(set(ids)):
            found.append(f"{kind}: 2 to 40 nodes with different ids.")
        for n in v.get("nodes") or []:
            words(n.get("label"), f"node {n.get('id')}", 3)
        parents: dict[str, str] = {}
        kids: dict[str, list[str]] = {}
        for e in v.get("edges") or []:
            if not isinstance(e, list) or len(e) < 2 or e[0] not in ids or e[1] not in ids:
                found.append(f"edge {e}: both ends must be node ids.")
                continue
            if len(e) > 2 and e[2] not in (None, "") and str(e[2]) not in numbers:
                found.append(f"edge {e[0]}-{e[1]}: the cost {e[2]} is not on the slide.")
            kids.setdefault(e[0], []).append(e[1])
            if kind == "tree":
                if e[1] in parents:
                    found.append(f"tree: {e[1]} has two parents (use a graph).")
                parents[e[1]] = e[0]
        start = v.get("root") if kind == "tree" else v.get("start")
        if start not in ids:
            found.append(f"{kind}: its {'root' if kind == 'tree' else 'start'} must be a node id.")
        if v.get("goal") in ("", "null"):
            v["goal"] = None
        if v.get("goal") is not None and v.get("goal") not in ids:
            found.append(f"{kind}: the goal must be a node id or null.")
        if (v.get("run") or "none") not in ("dfs", "bfs", "ucs", "none"):
            found.append("run must be dfs, bfs, ucs or none.")
        if v.get("run") == "ucs" and any(len(e) < 3 or e[2] in (None, "") for e in v.get("edges") or [] if isinstance(e, list)):
            found.append("ucs needs a cost written on the slide on every edge.")
        if kind == "tree" and start in ids:
            reach, todo, cycle = {start}, [start], False
            while todo and not cycle:
                for c in kids.get(todo.pop(), []):
                    if c in reach:
                        cycle = True
                        break
                    reach.add(c)
                    todo.append(c)
            if cycle:
                found.append("tree: it has a cycle.")
            elif len(reach) < len(ids):
                found.append(f"tree: {len(ids) - len(reach)} node(s) can not be reached from the root.")
    elif kind == "circuit":
        if v.get("circuit") not in CIRCUITS:
            found.append(f"circuit {v.get('circuit')!r} can not be drawn.")
        for key in ("r1", "r2", "rc", "re", "c", "vcc", "vin", "beta"):
            raw = str(v.get(key) or "").strip()
            if raw:
                d = re.match(r"-?\d+(?:\.\d+)?", raw)
                if not d or d.group(0).lstrip("-") not in numbers or value(raw) is None:
                    found.append(f"circuit {key}: {raw!r} is not a value written on the slide.")
    elif kind == "formulas":
        lines = v.get("lines") or []
        if not lines:
            found.append("formulas: no lines.")
        for k, line in enumerate(lines):
            words(line.get("tex"), f"formula {k + 1}", is_tex=True)
    for k, n in enumerate((spec.get("notes") or [])[:3]):
        words(n.get("text"), f"note {k + 1}", 8)
        if title and same_words(str(n.get("text") or ""), title):
            found.append(f"note {k + 1}: it repeats the slide title; leave it out.")
    for k, f in enumerate((spec.get("formulas") or [])[:3]):
        words(f.get("tex"), f"formula {k + 1}", is_tex=True)
    return found


# ---------------------------------------------------------------- layout, by code: everything fits
def est_lines(text: str, width: float, size: float) -> int:
    return max(1, math.ceil(len(str(text)) * size * 0.52 / max(40.0, width)))


def soft(text: str) -> str:
    """A break point after each slash, so "Action/Decision-making" wraps like the width it was sized for."""
    return str(text or "").replace("/", "/\u200b")


def word_fits(text: str, width: float, size: float) -> bool:
    """The longest word of `text` fits on one line of a box `width` wide."""
    longest = max((len(w) for w in re.split(r"[\s/-]+", str(text))), default=0)     # it wraps at / and -
    return longest * size * 0.56 <= width - 40


def box_height(title: str, body: str, width: float, ts: float, bs: float) -> float:
    h = 30 + est_lines(title, width - 40, ts) * ts * 1.28
    if body:
        h += 8 + est_lines(body, width - 40, bs) * bs * 1.35
    return h + 22


def fit_sizes(items: list[dict], w: float, room: float, ts: float, bs: float) -> tuple[float, float]:
    """Title and body sizes for boxes `w` wide and at most `room` tall. Each starts large and only shrinks
    until its own longest word fits; then both shrink together until the tallest box fits."""
    while ts > 22 and not all(word_fits(i.get("title", ""), w, ts) for i in items):
        ts -= 2
    while bs > 18 and not all(word_fits(i.get("body", ""), w, bs) for i in items):
        bs -= 2
    bs = min(bs, ts * 0.8)
    while (ts > 22 or bs > 18) and max(box_height(i.get("title", ""), i.get("body", ""), w, ts, bs) for i in items) > room:
        ts, bs = max(22.0, ts - 2), max(18.0, bs - 2)
    return ts, bs


def grid(items: list[dict], region, arrows: bool, out: list[dict], order: list[int]) -> None:
    """Cards in as many rows as needed (at most 4 a row), steps in one row (more than 5 steps go down the
    frame). Text starts large and shrinks until every box fits and its longest word fits on a line; boxes fill
    the space."""
    if arrows and len(items) > 5:
        bullets(items, region, out, order, arrows=True)
        return
    x0, y0, x1, y1 = region
    n = len(items)
    rows = 1 if arrows else math.ceil(n / 4)
    cols = math.ceil(n / rows)
    gap_x, gap_y = (80 if arrows else 36), 30
    w = (x1 - x0 - gap_x * (cols - 1)) / cols
    room = (y1 - y0 - gap_y * (rows - 1)) / rows
    ts, bs = fit_sizes(items, w, room, 60.0, 42.0)
    h = min(room, max(box_height(i.get("title", ""), i.get("body", ""), w, ts, bs) for i in items))
    top = y0 + (y1 - y0 - (rows * h + gap_y * (rows - 1))) / 2
    for k, item in enumerate(items):
        r, c = divmod(k, cols)
        out.append(dict(id=f"i{k}", kind="box", x=round(x0 + c * (w + gap_x)), y=round(top + r * (h + gap_y)), w=round(w), h=round(h),
                        title=soft(item.get("title", "")), body=soft(item.get("body", "")), titleSize=ts, bodySize=bs,
                        style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
        if arrows and k:
            out.append(dict(id=f"a{k}", kind="arrow", **{"from": f"i{k - 1}", "to": f"i{k}"}, style="accent", order=order[0], src="ui"))
        order[0] += 1


def bullets(items: list[dict], region, out: list[dict], order: list[int], arrows: bool = False) -> None:
    """Points under each other (steps with arrows down), in two columns when there are many. Text starts large
    and shrinks until they fit."""
    x0, y0, x1, y1 = region
    cols = 1 if len(items) <= 6 else 2
    per = math.ceil(len(items) / cols)
    gap = 40 if arrows else 18
    w = (x1 - x0 - 60 * (cols - 1)) / cols
    ts, bs = 48.0, 34.0
    while ts > 18:
        heights = [box_height(i.get("title", ""), i.get("body", ""), w, ts, bs) for i in items]
        tallest = max(sum(heights[c * per:(c + 1) * per]) + gap * (per - 1) for c in range(cols))
        fits = all(word_fits(i.get("title", ""), w, ts) for i in items)
        if tallest <= y1 - y0 and fits:
            break
        ts, bs = ts - 2, max(15.0, bs - 2)
    for c in range(cols):
        column = list(range(c * per, min(len(items), (c + 1) * per)))
        total = sum(heights[k] for k in column) + gap * (len(column) - 1)
        y = y0 + max(0.0, (y1 - y0 - total) / 2)
        for k in column:
            item = items[k]
            out.append(dict(id=f"i{k}", kind="box", x=round(x0 + c * (w + 60)), y=round(y), w=round(w), h=round(heights[k]),
                            title=soft(item.get("title", "")), body=soft(item.get("body", "")), titleSize=ts, bodySize=bs,
                            style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
            if arrows and k and k - 1 in column:
                out.append(dict(id=f"a{k}", kind="arrow", **{"from": f"i{k - 1}", "to": f"i{k}"}, style="accent", order=order[0], src="ui"))
            order[0] += 1
            y += heights[k] + gap


def compare(v: dict, region, out: list[dict], order: list[int]) -> None:
    x0, y0, x1, y1 = region
    rows = v.get("rows") or []
    col = (x1 - x0 - 110) / 2
    out.append(dict(id="hl", kind="box", x=x0, y=y0, w=round(col), h=80, title=v.get("left", ""), style="primary", order=0, src="slide"))
    out.append(dict(id="hr", kind="box", x=round(x0 + col + 110), y=y0, w=round(col), h=80, title=v.get("right", ""), style="accent",
                    order=0, src="slide"))
    order[0] = 1
    space = y1 - y0 - 104
    h = max(56.0, min(150.0, (space - 16 * (len(rows) - 1)) / max(1, len(rows))))
    size = max(18.0, min(28.0, h * 0.3))
    for k, r in enumerate(rows):
        y = y0 + 104 + k * (h + 16)
        out.append(dict(id=f"l{k}", kind="box", x=x0, y=round(y), w=round(col), h=round(h), title=r.get("left", ""), titleSize=size,
                        style="primary", order=order[0], src="slide"))
        out.append(dict(id=f"r{k}", kind="box", x=round(x0 + col + 110), y=round(y), w=round(col), h=round(h), title=r.get("right", ""),
                        titleSize=size, style="accent", order=order[0], src="slide"))
        out.append(dict(id=f"c{k}", kind="arrow", **{"from": f"l{k}", "to": f"r{k}"}, style="accent", order=order[0], src="ui"))
        order[0] += 1


def cycle(v: dict, region, out: list[dict], order: list[int]) -> None:
    x0, y0, x1, y1 = region
    items = v.get("items") or []
    n = len(items)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    bw = min(320.0, (x1 - x0) / 3.2)
    bh = 104.0
    rx, ry = (x1 - x0) / 2 - bw / 2 - 10, (y1 - y0) / 2 - bh / 2 - 10
    for k, item in enumerate(items):
        a = -math.pi / 2 + 2 * math.pi * k / n
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        out.append(dict(id=f"i{k}", kind="box", x=round(x - bw / 2), y=round(y - bh / 2), w=round(bw), h=round(bh),
                        title=item.get("label", ""), titleSize=28, style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
        if k:
            out.append(dict(id=f"a{k}", kind="arrow", **{"from": f"i{k - 1}", "to": f"i{k}"}, style="soft", order=order[0], src="ui"))
        order[0] += 1
    out.append(dict(id=f"a{n}", kind="arrow", **{"from": f"i{n - 1}", "to": "i0"}, style="soft", order=order[0], src="ui"))
    if v.get("center"):
        out.append(dict(id="ctr", kind="text", x=round(cx), y=round(cy - 22), text=v["center"], size=36, align="center",
                        style="primary", order=0, src="slide"))
    # The dot goes round an inner ring, inside the boxes, so it never passes over their text.
    ring = [[round(cx + 0.55 * rx * math.cos(-math.pi / 2 + 2 * math.pi * j / 48)),
             round(cy + 0.55 * ry * math.sin(-math.pi / 2 + 2 * math.pi * j / 48))] for j in range(49)]
    out.append(dict(id="mv", kind="mover", path=ring, style="accent", order=order[0],
                    per=round(1.1 * n / 48, 3), loop=True, trail=False, src="ui"))
    order[0] += 1


def stack(v: dict, region, out: list[dict], order: list[int]) -> None:
    x0, y0, x1, y1 = region
    items = v.get("items") or []
    n = len(items)
    gap = 14
    h = (y1 - y0 - gap * (n - 1)) / n
    for k, item in enumerate(items):       # item 0 is the basic level, at the bottom
        indent = k * min(40.0, (x1 - x0) * 0.25 / max(1, n))
        out.append(dict(id=f"i{k}", kind="box", x=round(x0 + indent), y=round(y1 - (k + 1) * h - k * gap), w=round(x1 - x0 - 2 * indent),
                        h=round(h), title=item.get("title", ""), body=item.get("body", ""), titleSize=max(18.0, min(32.0, h * 0.32)),
                        bodySize=max(15.0, min(24.0, h * 0.22)), style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
        order[0] += 1


def progression(items: list[dict], region, out: list[dict], order: list[int]) -> list[dict]:
    """A staircase: step k is a column rising from the floor with its idea on top, each higher than the one
    before. The columns grow one by one, then a marker climbs the steps and each idea lights up in turn."""
    x0, y0, x1, y1 = region
    n = len(items)
    gap = 36 if n <= 5 else 22
    w = (x1 - x0 - gap * (n - 1)) / n
    rise_min = 50.0
    ts, bs = fit_sizes(items, w, (y1 - y0) - 110 - rise_min * (n - 1), 46.0, 32.0)
    h = max(box_height(i.get("title", ""), i.get("body", ""), w, ts, bs) for i in items)
    top = y0 + 50                                       # room for the marker above the highest step
    rise = max(0.0, (y1 - top - 60 - h) / max(1, n - 1))
    path = []
    for k, item in enumerate(items):
        x = x0 + k * (w + gap)
        y = y1 - 60 - h - k * rise                     # the first step lowest
        out.append(dict(id=f"p{k}", kind="pillar", x=round(x), y=round(y + h), w=round(w), floor=y1, style="soft",
                        order=order[0], src="ui"))
        out.append(dict(id=f"i{k}", kind="box", x=round(x), y=round(y), w=round(w), h=round(h), title=soft(item.get("title", "")),
                        body=soft(item.get("body", "")), titleSize=ts, bodySize=bs,
                        style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
        if path:                                        # up first, then across: the climb never crosses a box
            path.append([path[-1][0], round(y - 40)])
        path.append([round(x + w / 2), round(y - 40)])
        order[0] += 1
    out.append(dict(id="mv", kind="mover", path=path, legs=2, style="accent", step=0, src="ui"))
    walk = []
    for k in range(n):
        out.append(dict(id=f"h{k}", kind="highlight", target=f"i{k}", style="accent", step=k, until=k + 1, src="ui"))
        walk.append({"node": f"i{k}"})
    return walk


def concept_map(v: dict, region, out: list[dict], order: list[int]) -> list[dict]:
    """One idea in the middle, its parts around it, each joined to it by a line drawn out from the middle.
    Then each part lights up in turn. Boxes shrink until none touches another."""
    x0, y0, x1, y1 = region
    items = v.get("items") or []
    n = len(items)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    angles = [math.pi, 0.0] if n == 2 else [-math.pi / 2 + 2 * math.pi * k / n for k in range(n)]
    centre = {"title": str(v.get("center") or ""), "body": ""}
    bw = min(520.0, (x1 - x0) / (2.4 if n <= 4 else 3.1))
    for _ in range(40):
        cw = min(480.0, bw)
        cts, _ = fit_sizes([centre], cw, 220, 48.0, 20.0)
        ch = box_height(centre["title"], "", cw, cts, 20)
        ts, bs = fit_sizes(items, bw, (y1 - y0 - ch) / 2 - 30, 40.0, 30.0)
        bh = max(box_height(i.get("title", ""), i.get("body", ""), bw, ts, bs) for i in items)
        rx, ry = (x1 - x0 - bw) / 2, (y1 - y0 - bh) / 2
        boxes = [(cx - cw / 2, cy - ch / 2, cw, ch)] + [
            (cx + rx * math.cos(a) - bw / 2, cy + ry * math.sin(a) - bh / 2, bw, bh) for a in angles]
        clear = all(not (a[0] < b[0] + b[2] + 30 and b[0] < a[0] + a[2] + 30 and a[1] < b[1] + b[3] + 30 and b[1] < a[1] + a[3] + 30)
                    for i, a in enumerate(boxes) for b in boxes[i + 1:])
        if clear:
            break
        bw *= 0.94
    x, y, w, h = boxes[0]
    out.append(dict(id="ctr", kind="box", x=round(x), y=round(y), w=round(w), h=round(h), title=soft(centre["title"]), titleSize=cts,
                    style="primary", order=0, src="slide", strong=True))
    order[0] = 1
    for k, item in enumerate(items):
        x, y, w, h = boxes[k + 1]
        out.append(dict(id=f"i{k}", kind="box", x=round(x), y=round(y), w=round(w), h=round(h), title=soft(item.get("title", "")),
                        body=soft(item.get("body", "")), titleSize=ts, bodySize=bs,
                        style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
        out.append(dict(id=f"s{k}", kind="arrow", **{"from": "ctr", "to": f"i{k}"}, style="soft", order=order[0], src="ui"))
        order[0] += 1
    walk = []
    for k in range(n):
        out.append(dict(id=f"h{k}", kind="highlight", target=f"i{k}", style="accent", step=k, until=k + 1, src="ui"))
        out.append(dict(id=f"g{k}", kind="arrow", **{"from": "ctr", "to": f"i{k}"}, style="accent", step=k, until=k + 1, src="ui"))
        walk.append({"node": f"i{k}"})
    return walk


def tree_layout(children: dict, root: str, region):
    x0, y0, x1, y1 = region
    depth, leaves = {}, []

    def walk(n, d):
        depth[n] = d
        kids = children.get(n, [])
        if not kids:
            leaves.append(n)
        for c in kids:
            walk(c, d + 1)
    walk(root, 0)
    levels = max(depth.values()) + 1
    cw = (x1 - x0) / max(1, len(leaves))
    ch = (y1 - y0) / levels
    pos = {}

    def place(n):
        kids = children.get(n, [])
        if not kids:
            pos[n] = (x0 + (leaves.index(n) + 0.5) * cw, y0 + (depth[n] + 0.5) * ch)
            return
        for c in kids:
            place(c)
        pos[n] = (sum(pos[c][0] for c in kids) / len(kids), y0 + (depth[n] + 0.5) * ch)
    place(root)
    return pos, max(18.0, min(52.0, cw * 0.36, ch * 0.3))


def graph_layout(nodes: list[str], adj: dict, start: str, region):
    x0, y0, x1, y1 = region
    layer, frontier = {start: 0}, [start]
    while frontier:
        nxt = []
        for n in frontier:
            for m in adj.get(n, []):
                if m not in layer:
                    layer[m] = layer[n] + 1
                    nxt.append(m)
        frontier = nxt
    last = max(layer.values(), default=0)
    for n in nodes:
        layer.setdefault(n, last + 1)
    cols = max(layer.values()) + 1
    by: dict[int, list[str]] = {}
    for n in nodes:
        by.setdefault(layer[n], []).append(n)
    pos = {n: (x0 + (c + 0.5) * (x1 - x0) / cols, y0 + (k + 0.5) * (y1 - y0) / len(members))
           for c, members in by.items() for k, n in enumerate(members)}
    tallest = max(len(m) for m in by.values())
    return pos, max(18.0, min(50.0, (x1 - x0) / cols * 0.3, (y1 - y0) / tallest * 0.3))


def search(run: str, start: str, goal, adj: dict, cost: dict, tree: bool) -> list[dict]:
    """The order nodes are expanded and the fringe before each expansion, as the algorithm runs."""
    steps: list[dict] = []
    if run == "ucs":
        fringe = [(0.0, 0, start, (start,))]
        counter = 1
        while fringe and len(steps) < 40:
            g, _, n, path = heapq.heappop(fringe)
            if not tree and n in {s["node"] for s in steps}:
                continue
            steps.append({"node": n, "fringe": [p[-1] for _, _, _, p in sorted(fringe)], "g": g})
            if n == goal:
                break
            for m in adj.get(n, []):
                if tree or m not in path:
                    heapq.heappush(fringe, (g + cost.get((n, m), 1.0), counter, m, path + (m,)))
                    counter += 1
        return steps
    fringe, expanded = [start], set()
    while fringe and len(steps) < 40:
        n = fringe.pop() if run == "dfs" else fringe.pop(0)
        if not tree and n in expanded:
            continue
        steps.append({"node": n, "fringe": list(fringe)})
        expanded.add(n)
        if n == goal:
            break
        kids = [m for m in adj.get(n, []) if tree or m not in expanded]
        fringe.extend(reversed(kids) if run == "dfs" else kids)     # depth first: the leftmost child comes first
    return steps


def short(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def tree_or_graph(v: dict, out: list[dict], order: list[int], is_tree: bool) -> list[dict]:
    labels = {n["id"]: str(n.get("label") or n["id"]) for n in v.get("nodes") or []}
    adj: dict[str, list[str]] = {}
    cost: dict[tuple[str, str], float] = {}
    for e in v.get("edges") or []:
        adj.setdefault(e[0], []).append(e[1])
        if len(e) > 2 and e[2] not in (None, ""):
            cost[(e[0], e[1])] = float(e[2])
    start = v.get("root") if is_tree else v.get("start")
    run = v.get("run") or "none"
    main = LEFT if run != "none" else FULL
    pos, r = tree_layout(adj, start, main) if is_tree else graph_layout(list(labels), adj, start, main)
    for e in v.get("edges") or []:
        label = str(e[2]) if len(e) > 2 and e[2] not in (None, "") else None
        out.append(dict(id=f"e_{e[0]}_{e[1]}", kind="arrow", **{"from": f"n_{e[0]}", "to": f"n_{e[1]}"}, label=label, style="soft",
                        order=0, src="slide"))
    for n, label in labels.items():
        x, y = pos.get(n, (FULL[0], FULL[1]))
        out.append(dict(id=f"n_{n}", kind="node", x=round(x), y=round(y), r=round(r), label=label,
                        style="accent" if n == v.get("goal") else "primary", order=0, src="slide"))
    order[0] = 1
    if run == "none":
        return []
    steps = search(run, start, v.get("goal"), adj, cost, is_tree)
    for k, s in enumerate(steps):
        x, y = pos[s["node"]]
        out.append(dict(id=f"x{k}", kind="node", x=round(x), y=round(y), r=round(r), label=labels[s["node"]], filled=True,
                        style="accent" if s["node"] == v.get("goal") else "primary", step=k, src="code"))
    sx0, sy0, _, _ = SIDE
    name = {"dfs": "Fringe (a stack: last in, first out)", "bfs": "Fringe (a queue: first in, first out)",
            "ucs": "Fringe (cheapest path cost first)"}[run]
    out.append(dict(id="fh", kind="text", x=sx0, y=sy0, text=name, size=28, style="ink", order=1, src="ui"))
    out.append(dict(id="eh", kind="text", x=sx0, y=sy0 + 210, text="Expanded, in order", size=28, style="ink", order=1, src="ui"))
    for k, s in enumerate(steps):
        fringe = ", ".join(labels.get(m, m) for m in s["fringe"]) or "empty"
        last = k + 1 >= len(steps)
        out.append(dict(id=f"fr{k}", kind="text", x=sx0, y=sy0 + 52, text=short(fringe, 34), size=36, style="primary", step=k,
                        until=None if last else k + 1, src="code"))
        out.append(dict(id=f"ex{k}", kind="text", x=sx0, y=sy0 + 262, text=short(" ".join(labels[t["node"]] for t in steps[:k + 1]), 30),
                        size=36, style="accent", step=k, until=None if last else k + 1, src="code"))
    if steps and steps[-1]["node"] == v.get("goal"):
        cost_text = f", path cost {steps[-1]['g']:g}" if run == "ucs" else ""
        out.append(dict(id="gl", kind="text", x=sx0, y=sy0 + 420, text=f"Goal {labels[v['goal']]} reached after {len(steps)} expansions"
                        + cost_text, size=28, style="primary", step=len(steps) - 1, src="code"))
    return steps


def ohms(shown: str) -> str:
    return re.sub(r"^([\d.]+)\s*([kKM]?)$", lambda m: f"{m.group(1)}\\,\\text{{{m.group(2)}}}\\Omega", shown)


def _bjt_ce_circuit(v: dict, out: list[dict], order: list[int]) -> None:
    """Common-emitter BJT amplifier: persistent circuit with DC node voltages stepping onto its nodes."""
    ox, oy = 60, 120
    P = lambda x, y: [x + ox, y + oy]   # noqa: E731
    r1_s, r2_s, rc_s, re_s, vcc_s, vin_s, beta_s = (
        str(v.get(k) or "").strip() for k in ("r1", "r2", "rc", "re", "vcc", "vin", "beta")
    )
    lab = lambda name, raw: f"{name} = {ohms(raw)}" if raw else name
    def add(**kw):
        out.append({"order": 0, "src": "ui", **kw})

    # Persistent schematic drawn once at order 0: VCC rail, divider R1/R2, NPN BJT, RC, RE, coupling cap, output.
    add(id="vcc_rail", kind="wire", points=[P(280, 70), P(570, 70)])
    add(id="vcc_lbl", kind="tex", x=ox + 380, y=oy + 12,
        tex=f"V_{{CC}} = {vcc_s}" if vcc_s else "V_{CC}", size=34, style="primary")
    add(id="r1", kind="resistor", **{"from": P(280, 70), "to": P(280, 290)}, label=lab("R_1", r1_s))
    add(id="r2", kind="resistor", **{"from": P(280, 390), "to": P(280, 610)}, label=lab("R_2", r2_s))
    add(id="wb", kind="wire", points=[P(280, 290), P(280, 390)])
    add(id="wb2", kind="wire", points=[P(280, 340), P(490, 340)])
    add(id="src", kind="source", x=ox + 90, y=oy + 340, label="v_i")
    add(id="cin", kind="capacitor", **{"from": P(118, 340), "to": P(240, 340)}, label="C_1", labelBelow=True)
    add(id="wcin", kind="wire", points=[P(240, 340), P(280, 340)])
    add(id="q1", kind="bjt", x=ox + 544, y=oy + 340)
    add(id="rc", kind="resistor", **{"from": P(570, 70), "to": P(570, 296)}, label=lab("R_C", rc_s))
    add(id="re", kind="resistor", **{"from": P(570, 384), "to": P(570, 610)}, label=lab("R_E", re_s))
    add(id="wo", kind="wire", points=[P(570, 270), P(720, 270)])
    add(id="vo", kind="tex", x=ox + 735, y=oy + 248, tex="v_o", size=38, style="primary")
    add(id="g1", kind="ground", x=ox + 280, y=oy + 610)
    add(id="g2", kind="ground", x=ox + 570, y=oy + 610)
    add(id="g0", kind="ground", x=ox + 90, y=oy + 390)
    add(id="wg0", kind="wire", points=[P(90, 368), P(90, 390)])

    # Compute DC bias node values and place them progressively right next to their nodes on the circuit.
    r1_v, r2_v, rc_v, re_v, vcc_v = (value(x) for x in (r1_s, r2_s, rc_s, re_s, vcc_s))
    beta_v = value(beta_s) or 100.0
    step = 1
    vb = ve = ic = vout_dc = gain = None
    if vcc_v and r1_v and r2_v:
        vb = vcc_v * r2_v / (r1_v + r2_v)
        out.append(dict(id="n_vb", kind="tex", x=ox + 335, y=oy + 356,
                        tex=f"V_B \\approx {vb:.2f}\\,\\text{{V}}", size=28, style="primary", order=step, src="code"))
        step += 1
        ve = max(0.0, vb - 0.7)
        out.append(dict(id="n_ve", kind="tex", x=ox + 410, y=oy + 450,
                        tex=f"V_E \\approx {ve:.2f}\\,\\text{{V}}", size=28, style="accent", order=step, src="code"))
        step += 1
        if re_v and rc_v:
            ie = ve / re_v
            ic = ie * (beta_v / (beta_v + 1.0))
            vout_dc = vcc_v - ic * rc_v
            out.append(dict(id="n_vo", kind="tex", x=ox + 610, y=oy + 210,
                            tex=f"V_{{OUT}} \\approx {vout_dc:.2f}\\,\\text{{V}}", size=28, style="primary",
                            order=step, src="code"))
            step += 1
            re_small = 0.026 / ic if ic > 1e-6 else 0.0
            gain = -rc_v / (re_v + re_small) if (re_v + re_small) > 0 else -1.0
    else:
        out.append(dict(id="n_vb", kind="tex", x=ox + 345, y=oy + 356, tex="V_B", size=30, style="primary",
                        order=step, src="ui"))
        step += 1

    # Scope showing inverted amplified output beside the persistent schematic.
    g_mag = min(10.0, abs(gain)) if gain else 4.0
    out.append(dict(id="sc1", kind="scope", x=960, y=70, w=880, h=300,
                    traces=[{"label": "v_i", "wave": "sine", "gainValue": 1}], order=step, src="ui"))
    out.append(dict(id="sc2", kind="scope", x=960, y=400, w=880, h=300,
                    traces=[{"label": "v_o", "wave": "sine", "gainValue": g_mag, "invert": True, "color": "primary"}],
                    order=step + 1, src="code"))
    tex1 = (f"A_v \\approx -\\frac{{R_C}}{{R_E + r_e}} \\approx {gain:.2f}" if gain is not None
            else "A_v \\approx -\\frac{R_C}{R_E + r_e}")
    out.append(dict(id="eq1", kind="tex", x=960, y=740, tex=tex1, size=40, style="primary", order=step + 2, src="code"))
    if vout_dc is not None and ic is not None:
        out.append(dict(id="eq2", kind="tex", x=960, y=830,
                        tex=f"I_C \\approx {ic * 1e3:.2f}\\,\\text{{mA}},\\; V_{{OUT(DC)}} \\approx {vout_dc:.2f}\\,\\text{{V}}",
                        size=36, style="ink", order=step + 3, src="code"))
        step += 1
    order[0] = step + 3


def circuit(v: dict, out: list[dict], order: list[int]) -> None:
    """An op amp or BJT circuit drawn by code, with its input and output on a scope, the gain computed by code."""
    c = v.get("circuit")
    if c == "bjt_ce":
        _bjt_ce_circuit(v, out, order)
        return
    ox, oy = 80, 160
    P = lambda x, y: [x + ox, y + oy]   # noqa: E731
    r1, r2, vin = (str(v.get(k) or "").strip() for k in ("r1", "r2", "vin"))
    lab1 = f"R_1 = {ohms(r1)}" if r1 else ("C" if c == "differentiator" else "R_1")
    lab2 = f"R_2 = {ohms(r2)}" if r2 else ("C" if c == "integrator" else "R_2")

    def add(**kw):
        out.append({"order": 0, "src": "ui", **kw})
    add(id="op", kind="opamp", x=ox + 445, y=oy + 345)
    add(id="wo", kind="wire", points=[P(560, 345), P(690, 345)])
    add(id="vo", kind="tex", x=ox + 705, y=oy + 322, tex="v_o", size=40, style="primary")
    add(id="wf1", kind="wire", points=[P(330, 290), P(300, 290), P(300, 110), P(380, 110)])
    add(id="wf2", kind="wire", points=[P(520, 110), P(620, 110), P(620, 345)])
    if c == "follower":
        add(id="wf3", kind="wire", points=[P(380, 110), P(520, 110)])
    else:
        add(id="rf", kind="capacitor" if c == "integrator" else "resistor", **{"from": P(380, 110), "to": P(520, 110)}, label=lab2)
    if c in ("inverting", "integrator", "differentiator"):
        add(id="src", kind="source", x=ox + 80, y=oy + 380, label="v_i")
        add(id="ws", kind="wire", points=[P(80, 352), P(80, 290), P(160, 290)])
        add(id="r1", kind="capacitor" if c == "differentiator" else "resistor", **{"from": P(160, 290), "to": P(280, 290)}, label=lab1,
            labelBelow=True)
        add(id="wr", kind="wire", points=[P(280, 290), P(330, 290)])
        add(id="wp", kind="wire", points=[P(330, 400), P(290, 400), P(290, 470)])
        add(id="g1", kind="ground", x=ox + 290, y=oy + 470)
        add(id="wg", kind="wire", points=[P(80, 408), P(80, 470)])
        add(id="g2", kind="ground", x=ox + 80, y=oy + 470)
    else:
        if c == "noninverting":
            add(id="r1", kind="resistor", **{"from": P(160, 290), "to": P(280, 290)}, label=lab1, labelBelow=True)
            add(id="wr", kind="wire", points=[P(280, 290), P(330, 290)])
            add(id="wl", kind="wire", points=[P(160, 290), P(120, 290), P(120, 340)])
            add(id="g0", kind="ground", x=ox + 120, y=oy + 340)
        add(id="src", kind="source", x=ox + 200, y=oy + 470, label="v_i")
        add(id="ws", kind="wire", points=[P(200, 442), P(200, 400), P(330, 400)])
        add(id="wg", kind="wire", points=[P(200, 498), P(200, 530)])
        add(id="g2", kind="ground", x=ox + 200, y=oy + 530)
    g, tex1, tex2 = None, None, None
    a, b = value(r1), value(r2)
    if c == "follower":
        g, tex1 = 1.0, "A_v = 1"
    elif c in ("inverting", "noninverting") and a and b:
        g = -b / a if c == "inverting" else 1 + b / a
        tex1 = (f"A_v = -\\frac{{R_2}}{{R_1}} = -\\frac{{{ohms(r2)}}}{{{ohms(r1)}}} = {g:g}" if c == "inverting"
                else f"A_v = 1 + \\frac{{R_2}}{{R_1}} = 1 + \\frac{{{ohms(r2)}}}{{{ohms(r1)}}} = {g:g}")
    else:
        tex1 = {"inverting": "A_v = -\\frac{R_2}{R_1}", "noninverting": "A_v = 1 + \\frac{R_2}{R_1}",
                "integrator": "v_o = -\\frac{1}{RC}\\int v_i\\,dt"}.get(c, "v_o = -RC\\,\\frac{dv_i}{dt}")
    vin_value = value(vin)
    if g is not None and vin_value is not None:
        tex2 = f"v_o = A_v\\,v_i = {g:g} \\times {vin}\\,\\text{{V}} = {g * vin_value:g}\\,\\text{{V}}"
    wave_in = {"integrator": "square", "differentiator": "triangle"}.get(c, "sine")
    wave_out = {"integrator": "triangle", "differentiator": "square"}.get(c, "sine")
    invert = c in ("inverting", "integrator", "differentiator") and (g is None or g < 0)
    out.append(dict(id="sc1", kind="scope", x=960, y=70, w=880, h=300, traces=[{"label": "v_i", "wave": wave_in, "gainValue": 1}],
                    order=1, src="ui"))
    out.append(dict(id="sc2", kind="scope", x=960, y=400, w=880, h=300,
                    traces=[{"label": "v_o", "wave": wave_out, "gainValue": abs(g) if g else 1, "invert": invert, "color": "primary"}],
                    order=2, src="code"))
    out.append(dict(id="eq1", kind="tex", x=960, y=740, tex=tex1, size=42, style="primary", order=3, src="code"))
    if tex2:
        out.append(dict(id="eq2", kind="tex", x=960, y=830, tex=tex2, size=42, style="ink", order=4, src="code"))
    order[0] = 5


def compile_scene(spec: dict) -> tuple[list[dict], list[dict]]:
    """(drawing pieces, search steps). Positions, sizes and timing all come from here. How a structure is drawn
    is code's choice: ideas in order (steps) climb a staircase, and separate ideas of a slide (cards) are drawn
    around the slide's title, so a slide of ideas is not a row of boxes."""
    v = spec["visual"]
    kind = v["kind"]
    title = str(spec.get("title") or "")
    notes = [n for n in (spec.get("notes") or [])[:3] if not (title and same_words(str(n.get("text") or ""), title))]
    items = v.get("items") or []
    if kind == "list" and v.get("style") == "steps" and 2 <= len(items) <= 7:
        v, kind = {"kind": "progression", "items": items}, "progression"
    elif kind == "list" and v.get("style") == "cards" and 3 <= len(items) <= 8 and title and len(title.split()) <= 6:
        v, kind = {"kind": "map", "center": title, "items": items}, "map"
    elif kind == "progression" and len(items) > 7:
        v, kind = {"kind": "list", "style": "steps", "items": items}, "list"
    elif kind == "map" and len(items) > 8:
        v, kind = {"kind": "list", "style": "cards", "items": items}, "list"
    forms = (spec.get("formulas") or [])[:3]
    if kind == "cycle" and len(v.get("items") or []) > 8:          # too many for a ring: shown as steps
        v = {"kind": "list", "style": "steps", "items": [{"title": i.get("label", "")} for i in v["items"]]}
        kind = "list"
    if kind == "stack" and len(v.get("items") or []) > 8:
        v = {"kind": "list", "style": "bullets", "items": v["items"]}
        kind = "list"
    searching = kind in ("tree", "graph") and (v.get("run") or "none") != "none"
    band = bool(notes or forms) and kind != "circuit" and not searching
    main = (FULL[0], FULL[1], FULL[2], 790) if band else FULL
    out: list[dict] = []
    order = [0]
    steps: list[dict] = []
    if kind == "progression":
        steps = progression(items, main, out, order)
    elif kind == "map":
        steps = concept_map(v, main, out, order)
    elif kind == "list":
        if v.get("style") == "bullets":
            bullets(v.get("items") or [], main, out, order)
        else:
            grid(v.get("items") or [], main, v.get("style") == "steps", out, order)
    elif kind == "compare":
        compare(v, main, out, order)
    elif kind == "cycle":
        cycle(v, main, out, order)
    elif kind == "stack":
        stack(v, main, out, order)
    elif kind == "chart":
        bars = [{"label": b.get("label", ""), "value": float(b["valueNumber"])} for b in v.get("bars") or [] if "valueNumber" in b]
        out.append(dict(id="ch", kind="bars", x=main[0], y=main[1] + 30, w=main[2] - main[0], h=main[3] - main[1] - 60, items=bars,
                        style="primary", order=0, src="slide"))
        order[0] = 1
    elif kind == "formulas":
        lines = v.get("lines") or []
        size = max(30.0, min(60.0, (main[3] - main[1]) / max(1, len(lines)) * 0.4))
        step = (main[3] - main[1]) / max(1, len(lines))
        for k, line in enumerate(lines):
            out.append(dict(id=f"f{k}", kind="tex", x=main[0] + 30, y=round(main[1] + k * step + step / 2 - size), tex=line.get("tex", ""),
                            size=size, style="primary", order=k, src="slide"))
        order[0] = len(lines)
    elif kind in ("tree", "graph"):
        steps = tree_or_graph(v, out, order, kind == "tree")
    elif kind == "circuit":
        circuit(v, out, order)
    if searching:            # beside a search: under the fringe, in the side column
        sx0, sy, sx1, _ = SIDE
        sy += 500
        for k, n in enumerate(notes):
            h = box_height(n.get("text", ""), "", sx1 - sx0, 30, 20)
            out.append(dict(id=f"nt{k}", kind="box", x=sx0, y=round(sy), w=sx1 - sx0, h=round(h), title=n.get("text", ""), titleSize=30,
                            style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
            order[0] += 1
            sy += h + 16
    elif band:                # elsewhere: a band of notes and formulas across the bottom
        parts = [("note", n) for n in notes] + [("tex", f) for f in forms]
        w = (FULL[2] - FULL[0] - 30 * (len(parts) - 1)) / len(parts)
        for k, (what, part) in enumerate(parts):
            x = FULL[0] + k * (w + 30)
            if what == "note":
                size = 36.0
                while size > 22 and (box_height(part.get("text", ""), "", w, size, 20) > 200 or not word_fits(part.get("text", ""), w, size)):
                    size -= 2
                h = min(190.0, box_height(part.get("text", ""), "", w, size, 20))
                out.append(dict(id=f"nt{k}", kind="box", x=round(x), y=round(915 - h / 2), w=round(w), h=round(h),
                                title=soft(part.get("text", "")), titleSize=size,
                                style="primary" if k % 2 == 0 else "accent", order=order[0], src="slide"))
            else:
                out.append(dict(id=f"fm{k}", kind="tex", x=round(x + 20), y=870, tex=part.get("tex", ""), size=44, style="primary",
                                order=order[0], src="slide"))
            order[0] += 1
    return out, steps


def timing(elements: list[dict], steps: list[dict]) -> float:
    """Parts appear in their order, one every STEP seconds; a search then expands one node every SEARCH_STEP.
    Returns the length of the animation."""
    last = max([e.get("order", 0) for e in elements if "order" in e], default=0)
    start = 0.5 + (last + 1) * STEP
    for e in elements:
        if "step" in e:
            e["t"] = round(start + e["step"] * SEARCH_STEP, 2)
            e["tEnd"] = round(start + e["until"] * SEARCH_STEP, 2) if e.get("until") is not None else None
        else:
            e["t"] = round(0.5 + e.get("order", 0) * STEP, 2)
            e["tEnd"] = None
        if e["kind"] == "mover" and steps:
            e["per"] = SEARCH_STEP / e.get("legs", 1)      # a climb has two legs a step: up, then across
            e["loop"] = False
    for e in elements:
        if e["kind"] == "mover" and "step" not in e and steps:
            e["t"] = start
    end = max([e["t"] for e in elements], default=0) + (2.2 if steps else 0.8)
    return round(end + HOLD, 2)


# ---------------------------------------------------------------- the fallback, by code
def fallback(slide, material: str) -> dict:
    """The slide's own points as a list that builds point by point, with nothing cut."""
    lines = [re.sub(r"\s+", " ", re.sub(r"[\ue000-\uf8ff\u2022\u25aa\u25cf\uf0a7\uf0b7]", " ", t)).strip(" -")
             for t in slide.source_texts(False)]
    lines = [t for t in lines if len(t.split()) >= 2 and t.strip() != slide.title.strip()] or [slide.title or "This slide"]
    return {"visual": {"kind": "list", "style": "bullets", "items": [{"title": t} for t in lines]}}


def readable_fallback(slide, material: str, findings: list[str]) -> dict:
    """The slide's points as a list, only when they fit at a readable size. A page of 20 points drawn as 20
    tiny boxes explains nothing (the atom page): the slide is left as it is and the lecturer is told why."""
    spec = fallback(slide, material)
    count = len(spec["visual"]["items"])
    if count > FALLBACK_MAX:
        why = f" ({findings[0]})" if findings else ""
        raise ExplainError(f"This slide holds too much for one animation ({count} points), and the AI's plan did not "
                           f"pass the checks{why}. The slide is unchanged. Split it into smaller slides, or try again.")
    return spec


# ---------------------------------------------------------------- drawing
def node_executable() -> str:
    found = os.environ.get("SLIDESHIFT_NODE") or shutil.which("node")
    if not found:
        local = Path.home() / "tools" / "node"
        candidates = sorted(local.glob("node-*/node.exe")) if local.exists() else []
        found = str(candidates[-1]) if candidates else ""
    if not found:
        raise ExplainError("The explanation renderer needs Node.js on the server. Ask the administrator to install it.")
    return found


def browser_executable() -> str:
    found = os.environ.get("SLIDESHIFT_RENDER_BROWSER", "")
    for path in (found, r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if path and Path(path).exists():
            return path
    return ""     # Remotion downloads its own browser


def render(job: dict) -> None:
    """Runs the renderer once for a job (stills for the checks, and the GIF)."""
    if not (RENDERER / "node_modules").exists():
        raise ExplainError("The explanation renderer is not installed. Run npm install in the renderer folder.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "job.json"
        path.write_text(json.dumps({**job, "browser": browser_executable()}), encoding="utf-8")
        node = node_executable()
        env = {**os.environ, "PATH": str(Path(node).parent) + os.pathsep + os.environ.get("PATH", "")}
        done = subprocess.run([node, str(RENDERER / "render.mjs"), str(path)], cwd=RENDERER, env=env,
                              capture_output=True, text=True, timeout=600)
        if done.returncode != 0:
            raise ExplainError(f"The explanation could not be drawn ({done.stderr.strip()[-300:] or 'renderer error'}).")


def overlap(props: dict, seconds: float, folder: Path) -> int:
    """Pixels of text lying on lines or shapes, at the end of the animation."""
    import numpy as np
    from PIL import Image

    stills = [{"props": {**props, "layer": layer, "atTime": seconds - 0.5}, "out": str(folder / f"{layer}.png")}
              for layer in ("labels", "drawing")]
    render({"stills": stills})
    text = np.asarray(Image.open(stills[0]["out"]).convert("L")) < 200
    drawing = np.asarray(Image.open(stills[1]["out"]).convert("L")) < 215
    return int((text & drawing).sum())


# ---------------------------------------------------------------- the whole step
def part_of_page(run: dict, number: int) -> bool:
    """The slide is one of several made from one full PDF page (split.py)."""
    return any(number in made and len(made) > 1 for made in ((run.get("split") or {}).get("became") or {}).values())


def own_pictures(deck, slide) -> list[bytes]:
    """The slide's own figures (cropped at upload), for a slide that is only a part of its page."""
    out = []
    for figure in slide.figures:
        path = config.DECKS_DIR / deck.id / figure.file
        if not figure.slot and path.exists():
            out.append(path.read_bytes())
    return out[:2]


def slide_picture(deck, slide) -> list[bytes]:
    if slide.image:
        path = config.DECKS_DIR / deck.id / slide.image
        if path.exists():
            return [path.read_bytes()]
    return []


def ask(run: dict, slide, pictures: list[bytes], material: str, findings=None, last=None):
    """The model's structure, its findings fed back once. Returns (spec, tokens in, tokens out)."""
    provider = config.get_provider(run["provider"])
    if provider["type"] == "mock":
        return fallback(slide, material), 0, 0
    text = f"Slide title: {slide.title}\nSlide text:\n{material[:3000]}"
    if findings:
        text += ("\n\nYour plan was refused by these checks. Fix every one and send the whole plan again:\n- "
                 + "\n- ".join(findings[:20]) + "\nYour plan was:\n" + json.dumps(last, ensure_ascii=False)[:8000])
    result = pipeline.call_llm(provider, run["model"], SYSTEM, text, pictures, run["knobs"], {"mode": "explain"})
    try:
        spec, _ = replies.read_object(result.text)
    except ValueError:
        spec = {}
    return spec, result.input_tokens, result.output_tokens


def slide_words(deck, slide) -> str:
    """Every word the slide shows: its text, the PDF text on its page, and the words inside its pictures read
    by OCR (local, no model). Many slides hold their labels in a picture; without OCR every label the model
    copies from the picture would be refused."""
    texts = [slide.title, *slide.source_texts(False)]
    try:
        import pymupdf

        from . import diagrams, ocr

        pdf = diagrams.source_pdf(config.DECKS_DIR / deck.id)
        index = next((i for i, s in enumerate(deck.slides) if s.number == slide.number), None)
        if pdf.exists() and index is not None:
            with pymupdf.open(pdf) as doc:
                if index < doc.page_count:
                    page = doc[index]
                    texts.append(page.get_text())
                    texts += [line.text for line in ocr.read(page, page.rect)]
    except Exception:  # noqa: BLE001 - no OCR: the slide's own text is still checked
        pass
    return " ".join(" ".join(texts).split())


def split_slide_words(deck, slide) -> str:
    """Grounded words for a slide split from a dense PDF page: its own text, its own figure labels/names,
    and local OCR of its own cropped figures (never the whole page, so other slides' content never leaks)."""
    texts = [slide.title, *slide.source_texts(False)]
    for fig in slide.figures:
        if fig.vision_caption:
            texts.append(fig.vision_caption)
        if fig.vision_name:
            texts.append(fig.vision_name)
        texts.extend(fig.labels or [])
    try:
        from . import ocr

        for png in own_pictures(deck, slide):
            texts.extend(ocr.read_bytes(png))
    except Exception:  # noqa: BLE001 - no OCR: slide text and stored figure labels still ground the slide
        pass
    return readable.clean(" ".join(str(t) for t in texts if t))


def make(run: dict, slide, deck, theme, figure_id: str, folder: Path) -> dict:
    """The explanation of one slide as a GIF in `folder`, and what is recorded about it."""
    if part_of_page(run, slide.number):
        # One slide of a split page: only its own lines and figures (including figure labels & OCR).
        # Never the whole page picture, which holds other slides' content ("Protons").
        material = split_slide_words(deck, slide)
        pictures = own_pictures(deck, slide)
    else:
        material = readable.clean(slide_words(deck, slide))
        pictures = slide_picture(deck, slide)
    tokens_in = tokens_out = 0
    spec, findings, attempts = None, [], []
    last = None
    for attempt in range(2):
        candidate, i, o = ask(run, slide, pictures, material, findings if attempt else None, last)
        tokens_in += i
        tokens_out += o
        last = candidate
        findings = check(candidate, material, slide.title)
        attempts.append(findings[:10])
        if not findings:
            spec = candidate
            break
        if config.get_provider(run["provider"])["type"] == "mock":
            break
    status = "first time" if spec is not None and len(attempts) == 1 else "repaired" if spec is not None else "fallback"
    if spec is None:
        spec = readable_fallback(slide, material, findings)
    spec["title"] = slide.title
    elements, steps = compile_scene(spec)
    seconds = timing(elements, steps)
    props = {"theme": {"primary": theme.primary, "accent": theme.accent},
             "scene": {"title": "", "seconds": seconds, "audio": "", "words": [], "elements": elements},
             "layer": "all", "atTime": None}
    with tempfile.TemporaryDirectory() as tmp:
        pixels = overlap(props, seconds, Path(tmp))
    if pixels > OVERLAP_PIXELS and status != "fallback":
        attempts.append([f"{pixels} pixels of text on lines or shapes"])
        status, spec = "fallback", {**readable_fallback(slide, material, [f"{pixels} pixels of text on lines"]),
                                    "title": slide.title}
        elements, steps = compile_scene(spec)
        seconds = timing(elements, steps)
        props["scene"].update(seconds=seconds, elements=elements)
    name = f"{figure_id}_{uuid.uuid4().hex[:8]}.gif"
    folder.mkdir(exist_ok=True)
    render({"gif": {"props": props, "out": str(folder / name)}})
    provider = config.get_provider(run["provider"])
    cost = pipeline.cost_fields(provider, run["model"], tokens_in, tokens_out, 0)["cost"] if tokens_in else 0.0
    drawn = ("progression" if any(e["kind"] == "pillar" for e in elements)
             else "map" if any(e["id"] == "ctr" and e["kind"] == "box" for e in elements) else spec["visual"]["kind"])
    return {"image": name, "visual": drawn, "run": spec["visual"].get("run"), "status": status,
            "findings": attempts, "seconds": seconds, "steps": len(steps), "input_tokens": tokens_in,
            "output_tokens": tokens_out, "cost": cost or 0.0, "model": run["model"]}
