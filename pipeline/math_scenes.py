"""Maths scenes of a video, drawn by code (Razan, 29 November 2026). A probability video showed a strip of equations
for 32 scenes and nothing of what the maths is about: the box of 4 white, 2 red and 3 black balls, the two balls drawn
out, the table of the joint distribution. The model only names a scene from a fixed set and fills it with the
section's own numbers; code checks it (every number from the book, a colour only where the book names it for that
object) and draws it exactly, built step by step while the voice explains, the section's equations beside it.

Scenes: urn (a box of balls, some drawn out), coins, dice, tree (a probability tree), table (a two way table, cells
lit up), bars (a distribution), venn (two sets), curve (a single-variable density), and printed density intervals.
Colours: the theme's, plus a named colour only when the book names it ("4 white balls"), allowed by the colours
check for that chapter (a deliberate exception, failure matrix R85).
"""
from __future__ import annotations

from copy import deepcopy
import re
import unicodedata

from .checks.closeness import number_set, numbers

SCENES = ("urn", "coins", "dice", "tree", "table", "bars", "venn", "curve")
NAMED = {"white": "#ffffff", "red": "#d62828", "black": "#222222", "blue": "#1d6fd1", "green": "#2a9d4b",
         "yellow": "#f2c418", "orange": "#f28c28", "purple": "#7b3fa0", "pink": "#e85d9a", "grey": "#8a8a8a",
         "gray": "#8a8a8a", "brown": "#8b5a2b"}
CURVES = ("bell", "decay", "uniform", "rising")
SHADES = ("a", "b", "both", "union", "a_only", "b_only")

PROMPT = """
For a maths or statistics section, you may give "visual" a maths scene instead, drawn exactly by code from the
section's own numbers. Choose the one that SHOWS the idea of this beat, the way a teacher would draw it:
{"kind": "math", "scene": "urn", "groups": [{"label": "white", "count": 4, "color": "white"}], "draw": 2, "replace": false}
{"kind": "math", "scene": "coins", "count": 3}          {"kind": "math", "scene": "dice", "count": 2}
{"kind": "math", "scene": "tree", "levels": [[{"label": "W", "p": "4/9"}, {"label": "not W", "p": "5/9"}]]}
{"kind": "math", "scene": "table", "row_label": "X", "col_label": "Y", "rows": ["0", "1"], "cols": ["0", "1"],
 "cells": [["0.02777", "0.16666"], ["0.2222", "0.33333"]], "highlight": [[0, 0], [0, 1]]}
{"kind": "math", "scene": "bars", "label": "g(x)", "x": ["0", "1", "2"], "p": ["0.27", "0.555", "0.16666"]}
{"kind": "math", "scene": "venn", "a": "A", "b": "B", "shade": "both"}
{"kind": "math", "scene": "curve", "shape": "bell", "label": "f(x)", "from": "0.5", "to": "1"}
Every number must be one the section writes. "color" only when the section names the colour of those objects.
shade: a, b, both (the overlap), union, a_only, b_only. shape: bell, decay, uniform, rising.
Keep a scene across beats while they explain the same idea. Change it when the narration moves to another concept.
Use "curve" only for a single supported one-variable curve. Leave compound or multivariable formulas to the equation board."""


SYSTEM = """You choose which mathematical picture helps explain each numbered narration beat. The section provides
context. The beat tells you what is happening on screen. Use the options below, drawn by code.
""" + PROMPT.split("Choose the one that SHOWS the idea of this beat, the way a teacher would draw it:", 1)[1] + """

Return JSON only: {"beats": {"1": {"scene": "urn", ...}, "2": null, ...}}. Use the beat numbers and null for a
beat that should only show its source equation, or where none of the scenes matches. Do not carry a section's
chart into a derivation for a different exercise. Do not fill uncertain chart values or reuse the examples above."""


def looks_mathematical(text: str) -> bool:
    """A chapter worth maths scenes: probabilities, counts, a distribution or a density in its text."""
    return bool(re.search(r"\bP\s*\(|probabilit|distribution|density|\bdice\b|\bcoins?\b|\bballs?\b|\burn\b|"
                          r"random variable|expected value|variance|venn|\bevents?\b", text, re.I))


def plan_beats(sections: list[dict], beats: list[dict], ask, items_of) -> tuple[dict[int, dict], object | None]:
    """One model call per maths chapter, with narration scoped to each picture."""
    from . import replies

    narration = {}
    by_section = {}
    for number, beat in enumerate(beats, start=1):
        section = beat["section"]
        if 0 < section <= len(sections) and sections[section - 1].get("component") != "quiz":
            narration[number] = re.sub(r"\[\[[^\]]+\]\]", "", beat["say"])
            by_section.setdefault(section, []).append(number)
    if not by_section:
        return {}, None
    lines = []
    for section, beat_numbers in by_section.items():
        data = sections[section - 1]
        lines.append(f"Section {section}: {data.get('heading', '')}. {' '.join(items_of(data))[:900]}")
        lines.extend(f"Beat {number}: {narration[number]}" for number in beat_numbers)
    result = ask(SYSTEM, "\n".join(lines), {"mode": "video_math_scenes", "effort": "low"})
    reply, _ = replies.read_object(result.text)
    options = reply.get("beats") if isinstance(reply, dict) else None
    found = {}
    for number, say in narration.items():
        value = options.get(str(number)) if isinstance(options, dict) else None
        if isinstance(value, dict) and (scene := parse({**value, "kind": "math"})) and applies_to_beat(scene, say):
            found[number] = scene
    return found, result


_DENSITY_DERIVATION = re.compile(r"\bintegrals?\b|\bintegrat\w*|\bdensity\b|\u222b", re.I)
_DISCRETE_SUBJECT = re.compile(r"\b(?:cumulative distribution|point probability|probability mass)\b", re.I)


def density_derivations(beats: list[dict]) -> set[int]:
    """Carry an announced derivation through follow-up algebra until the subject changes."""
    current = None
    density = False
    found = set()
    for number, beat in enumerate(beats, 1):
        if beat["section"] != current:
            current, density = beat["section"], False
        elif _DISCRETE_SUBJECT.search(beat["say"]):
            density = False
        if _DENSITY_DERIVATION.search(beat["say"]):
            density = True
        if density:
            found.add(number)
    return found


_PIECE = re.compile(r"(.{1,70}?)\s+if\s+(-?\d+(?:\.\d+)?)\s*[\u2264<]\s*([a-z])\s*[\u2264<]\s*(-?\d+(?:\.\d+)?)\s*$", re.I)


def piecewise_density(source: list[str]) -> dict:
    """Use the source's printed piecewise rules as an interval diagram, without guessing a function's shape."""
    ranges = []
    variable = ""
    elsewhere = ""
    for line in source:
        normalized = unicodedata.normalize("NFKC", line).strip()
        if re.fullmatch(r"0\s+elsewhere", normalized, re.I):
            elsewhere = normalized
        if match := _PIECE.fullmatch(normalized):
            expression, left, name, right = match.groups()
            if variable and variable != name:
                return {}
            if float(left) >= float(right) or (ranges and float(left) != float(ranges[-1]["to"])):
                return {}
            ranges.append({"from": left, "to": right, "expression": expression})
            variable = name
    if 2 <= len(ranges) <= 4:
        return {"kind": "math", "scene": "intervals", "variable": variable, "ranges": ranges, "elsewhere": elsewhere}
    return {}


def applies_to_beat(scene: dict, narration: str) -> bool:
    """Exclude discrete charts during density derivations and avoid drawing made-up single curves."""
    if scene["scene"] == "bars":
        if _DENSITY_DERIVATION.search(narration):
            return False
        label = re.match(r"([fFgGhH])\s*\(", scene["label"])
        symbols = re.findall(r"\b([fFgGhH])\s*\(", narration)
        return not label or not symbols or label[1] in symbols
    if scene["scene"] == "curve":
        return not re.search(r"\b(?:joint density|piecewise)\b|\bf\s*\(\s*x\s*,\s*y\s*\)|"
                             r"\bfor\b[^.;]{0,35}[≤<>][^.;]{0,35}\band\b[^.;]{0,35}\bfor\b",
                             narration, re.I)
    return True


def _str(value, limit: int = 24) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _num(value, low: int, high: int) -> int | None:
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if low <= number <= high else None


def _list(value) -> list:
    return value if isinstance(value, list) else []


def parse(value: dict) -> dict:
    """The model's maths scene in its shape, or {} (unknown scene, wrong shape). Numbers are checked by check()."""
    scene = value.get("scene")
    if scene not in SCENES:
        return {}
    out: dict = {"kind": "math", "scene": scene}
    if scene == "urn":
        groups = []
        for group in _list(value.get("groups"))[:5]:
            if not isinstance(group, dict):
                continue
            count = _num(group.get("count"), 1, 15)
            if count:
                color = str(group.get("color") or "").lower().strip()
                groups.append({"label": _str(group.get("label")), "count": count,
                               "color": color if color in NAMED else ""})
        if not groups:
            return {}
        out.update(groups=groups, draw=_num(value.get("draw"), 0, 6) or 0, replace=value.get("replace") is True)
    elif scene in ("coins", "dice"):
        count = _num(value.get("count"), 1, 6)
        if not count:
            return {}
        out["count"] = count
    elif scene == "tree":
        levels = []
        for level in _list(value.get("levels"))[:3]:
            branches = [{"label": _str(b.get("label"), 14), "p": _str(b.get("p"), 10)}
                        for b in _list(level)[:4] if isinstance(b, dict) and _str(b.get("label"))]
            if branches:
                levels.append(branches)
        if not levels:
            return {}
        out["levels"] = levels
    elif scene == "table":
        rows = [_str(r, 10) for r in _list(value.get("rows"))[:6]]
        cols = [_str(c, 10) for c in _list(value.get("cols"))[:6]]
        cells = [[_str(c, 12) for c in _list(row)[:len(cols)]] for row in _list(value.get("cells"))[:len(rows)]]
        if not rows or not cols:
            return {}
        cells = [row + [""] * (len(cols) - len(row)) for row in cells] + [[""] * len(cols)] * (len(rows) - len(cells))
        light = []
        for pair in _list(value.get("highlight"))[:12]:
            if isinstance(pair, list) and len(pair) == 2:
                r, c = pair
                if type(r) is int and type(c) is int and 0 <= r < len(rows) and 0 <= c < len(cols):
                    light.append(pair)
        out.update(row_label=_str(value.get("row_label"), 10), col_label=_str(value.get("col_label"), 10),
                   rows=rows, cols=cols, cells=cells, highlight=light)
    elif scene == "bars":
        xs = [_str(x, 8) for x in _list(value.get("x"))[:8]]
        ps = [_str(p, 10) for p in _list(value.get("p"))[:len(xs)]]
        if not xs or len(ps) != len(xs):
            return {}
        out.update(x=xs, p=ps, label=_str(value.get("label"), 12))
    elif scene == "venn":
        out.update(a=_str(value.get("a"), 12) or "A", b=_str(value.get("b"), 12) or "B",
                   shade=value.get("shade") if value.get("shade") in SHADES else "both")
    elif scene == "curve":
        out.update(shape=value.get("shape") if value.get("shape") in CURVES else "bell",
                   label=_str(value.get("label"), 12), **{"from": _str(value.get("from"), 8), "to": _str(value.get("to"), 8)})
    return out


COUNT_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
               "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen")


def _count_pattern(count: int) -> str:
    return rf"\b(?:{count}|{COUNT_WORDS[count]})\b"


def _text_numbers(scene: dict) -> list[str]:
    """Every piece of text the scene draws that may hold a number."""
    pieces = []
    if scene["scene"] == "urn":
        pieces += [str(g["count"]) for g in scene["groups"]] + ([str(scene["draw"])] if scene["draw"] else [])
    elif scene["scene"] == "tree":
        pieces += [b["p"] for level in scene["levels"] for b in level] + [b["label"] for level in scene["levels"] for b in level]
    elif scene["scene"] == "table":
        pieces += scene["rows"] + scene["cols"] + [c for row in scene["cells"] for c in row]
    elif scene["scene"] == "bars":
        pieces += scene["x"] + scene["p"]
    elif scene["scene"] == "curve":
        pieces += [scene["from"], scene["to"]]
    return pieces


def check(scene: dict, source: str) -> tuple[dict | None, list[str]]:
    """(the scene with what the book does not support removed, findings), or (None, why) when nothing is left.
    A number not in the section is blanked (a table cell, a branch's probability) or drops the scene (a count of
    balls, coins or dice: the drawing would be wrong). A colour is kept only when the book names it."""
    scene = deepcopy(scene)
    allowed = number_set([source])
    low = source.lower()
    findings: list[str] = []

    def ok(text: str) -> bool:
        return all(n in allowed for n in numbers(text))

    def ok_heading(text: str) -> bool:
        # Values of a variable (X = 0, 1, 2) head a table or a distribution; "P(0,1)" is read as "01" by
        # number_set, so a single digit is allowed there. Cells and probabilities stay strict.
        return all(n in allowed or (n.isdigit() and len(n) == 1) for n in numbers(text))

    kind = scene["scene"]
    if kind == "urn":
        for group in scene["groups"]:
            label = group["label"]
            count = _count_pattern(group["count"])
            if not label or not re.search(rf"{count}\s+{re.escape(label.lower())}\b", low):
                return None, [f"{group['count']} {label} is not in the section"]
            color = group["color"]
            if color and not re.search(rf"{count}\s+{re.escape(color)}\b", low):
                findings.append(f"the colour {color} is not named for this group in the section")
                group["color"] = ""
        if scene["draw"]:
            count = _count_pattern(scene["draw"])
            if not re.search(rf"{count}\s+(?:balls?|coins?|objects?|items?)\b", low):
                findings.append(f"drawing {scene['draw']} is not in the section")
                scene["draw"] = 0
            elif scene["replace"] and not re.search(r"\bwith replacement\b", low):
                findings.append("drawing with replacement is not in the section")
                scene["draw"] = 0
    elif kind in ("coins", "dice"):
        count = _count_pattern(scene["count"])
        objects = "coins?" if kind == "coins" else "dice|die"
        if not re.search(rf"{count}\s+(?:{objects})\b", low):
            return None, [f"{scene['count']} {kind} is not in the section"]
    elif kind == "tree":
        for level in scene["levels"]:
            for branch in level:
                if branch["p"] and not ok(branch["p"]):
                    findings.append(f"the probability {branch['p']} is not in the section")
                    branch["p"] = ""
    elif kind == "table":
        for row in scene["cells"]:
            for k, cell in enumerate(row):
                if cell and not ok(cell):
                    findings.append(f"the cell {cell} is not in the section")
                    row[k] = ""
        if not ok_heading(" ".join(scene["rows"] + scene["cols"])):
            return None, ["the table's headings are not in the section"]
    elif kind == "bars":
        if not ok_heading(" ".join(scene["x"])) or not ok(" ".join(scene["p"])):
            return None, ["the distribution's values are not in the section"]
    elif kind == "curve":
        for end in ("from", "to"):
            if scene[end] and not ok(scene[end]):
                findings.append(f"the bound {scene[end]} is not in the section")
                scene[end] = ""
    return scene, findings


def colors(scene: dict) -> set[str]:
    """The named colours the scene draws, for the chapter's colours check."""
    if scene.get("scene") != "urn":
        return set()
    return {NAMED[g["color"]] for g in scene["groups"] if g["color"]}


def stroke_colors() -> set[str]:
    return {NAMED[name] for name in NAMED}


def labels(scene: dict) -> list[str]:
    """The words the scene draws (for the stage's text check, which allows them as the section's own)."""
    return [p for p in _text_numbers(scene) if p] + [g["label"] for g in scene.get("groups") or []]


JS = r"""
function SS_MATH(p, s, D, box) {
  // A maths scene drawn exactly from its numbers, built step by step over the beat (math_scenes.py).
  const [bx, by, bw, bh] = box || [80, 170, 820, 640];
  const g = G(p), cx = bx + bw / 2, step = (k, n) => Math.min(D * .8, .3 + k * Math.max(.25, (D * .7) / Math.max(1, n)));
  const later = (at, dur = .3) => { const w = G(g, {o: 0}); show(w, at, dur); return w; };
  const ball = (parent, x, y, r, color, at) => {
    const w = G(parent, {o: 0});
    mk('circle', {cx: x, cy: y, r, fill: color || COL.task, stroke: COL.chalk, 'stroke-width': color === '#ffffff' ? 3 : 1.5}, w);
    show(w, at, .25); w._cx = x; w._cy = y; return w;
  };
  if (s.scene === 'urn') {
    const total = s.groups.reduce((a, group) => a + group.count, 0);
    const perRow = Math.min(9, Math.max(3, Math.ceil(Math.sqrt(total * 2))));
    const rows = Math.ceil(total / perRow), gap = 22;
    const boxW = bw * .56, boxH = bh * (s.draw ? .46 : .62);
    const left = bx + 20, top = by + bh * .10;
    const pitch = Math.min((boxW - gap * 2) / perRow, (boxH - gap * 2) / rows);
    const r = Math.min(43, pitch * .4);
    const bottom = top + boxH, right = left + boxW;
    const outline = path(g, `M${left} ${top} V${bottom} H${right} V${top}`,
                         {fill: 'none', stroke: COL.chalk, 'stroke-width': 6, 'stroke-linejoin': 'round'}, {d: 0});
    draw(outline, 0, .5);
    let k = 0;
    s.groups.forEach((group, gi) => {
      for (let i = 0; i < group.count; i++, k++) {
        const x = left + boxW / 2 + ((k % perRow) - (perRow - 1) / 2) * pitch;
        const y = bottom - gap - (Math.floor(k / perRow) + .5) * pitch;
        const coin = /\b(?:nickel|copper|gold|coins?)\b/i.test(group.label);
        const object = ball(g, x, y, r, group.color, .4 + k * .035);
        if (coin) {
          mk('circle', {cx: x, cy: y, r: r * .72, fill: 'none', stroke: COL.board, 'stroke-width': 2}, object);
          T(object, group.label.charAt(0).toUpperCase(), {x, y: y + r * .27, size: r * .82, fill: COL.board,
                                                       weight: 750, anchor: 'middle'});
        }
      }
      const legend = later(.5 + gi * .22), y = top + 20 + gi * Math.min(56, boxH / s.groups.length);
      mk('circle', {cx: right + 34, cy: y, r: 13, fill: group.color || COL.task, stroke: COL.chalk, 'stroke-width': 2}, legend);
      LINES(legend, `${group.count} ${group.label}`,
            {x: right + 58, y, w: bw - boxW - 84, h: 38, size: 28, middle: true, fill: COL.chalk, o: 1});
    });
    if (s.draw) {
      const ax = bx + bw * .62, ay = by + bh * .84, drawRadius = 28;
      const label = LINES(g, `Draw ${s.draw}${s.replace ? ' with replacement' : ''}`,
                          {x: bx + 24, y: ay - 30, w: bw * .33, h: 78, size: 30, weight: 700, fill: COL.task, o: 0});
      const at = step(1, 3);
      show(label, at, .3);
      const guide = path(g, `M${ax} ${bottom + 14} V${ay - 57}`, {fill: 'none', stroke: COL.task,
                         'stroke-width': 4, 'stroke-dasharray': '7 6'}, {d: 0});
      draw(guide, at, .4);
      const tip = path(g, `M${ax - 10} ${ay - 64} L${ax} ${ay - 53} L${ax + 10} ${ay - 64}`,
                       {fill: 'none', stroke: COL.task, 'stroke-width': 4}, {o: 0});
      show(tip, at + .28, .2);
      // Unknown outcomes belong in their own row, below the known inventory.
      for (let i = 0; i < s.draw; i++) {
        const x = ax + (i - (s.draw - 1) / 2) * 68, group = later(step(2 + i, 3 + s.draw));
        mk('circle', {cx: x, cy: ay, r: drawRadius, fill: COL.board, stroke: COL.task, 'stroke-width': 4,
                      'stroke-dasharray': '6 5'}, group);
        T(group, '?', {x, y: ay + 10, size: 31, weight: 800, fill: COL.task, anchor: 'middle'});
      }
    }
  } else if (s.scene === 'coins' || s.scene === 'dice') {
    const n = s.count, size = Math.min(160, (bw - 40) / n - 30);
    for (let i = 0; i < n; i++) {
      const x = cx - (n * (size + 30)) / 2 + i * (size + 30) + size / 2, y = by + bh / 2, at = .3 + i * .35;
      const one = G(g, {o: 0});
      if (s.scene === 'coins') {
        mk('circle', {cx: x, cy: y, r: size / 2, fill: COL.task}, one);
        mk('circle', {cx: x, cy: y, r: size / 2 - 10, fill: 'none', stroke: COL.board, 'stroke-width': 4}, one);
        T(one, i % 2 ? 'T' : 'H', {x, y: y + size * .17, size: size * .45, weight: 800, fill: COL.board, anchor: 'middle'});
      } else {
        mk('rect', {x: x - size / 2, y: y - size / 2, width: size, height: size, rx: size * .18, fill: COL.board, stroke: COL.task, 'stroke-width': 6}, one);
        const pips = [[0, 0], [-1, -1], [1, 1], [-1, 1], [1, -1], [-1, 0], [1, 0]].slice(0, 1 + (i % 6));
        pips.forEach(([u, v]) => mk('circle', {cx: x + u * size * .26, cy: y + v * size * .26, r: size * .08, fill: COL.task}, one));
      }
      show(one, at, .3); tw(one, {y: -24}, at, .25); tw(one, {y: 0}, at + .25, .25);
    }
  } else if (s.scene === 'tree') {
    const levels = s.levels, colW = bw / (levels.length + 1);
    let nodes = [[bx + 30, by + bh / 2]];
    levels.forEach((level, li) => {
      const next = [], x = bx + 30 + colW * (li + 1), count = nodes.length * level.length;
      let k = 0;
      nodes.forEach(([px, py]) => level.forEach((br) => {
        const y = by + bh * (k + .5) / count, at = step(li * 2 + (k / count), levels.length * 2 + 1);
        const line = path(g, `M${px + 10} ${py}L${x - 10} ${y}`, {fill: 'none', stroke: COL.task, 'stroke-width': 4}, {d: 0});
        draw(line, at, .4);
        mk('circle', {cx: x, cy: y, r: 9, fill: COL.task}, later(at + .3, .2));
        const last = li === levels.length - 1;
        const name = T(g, br.label, {x: last ? x + 18 : x, y: last ? y + 10 : y - 18, size: 28, weight: 700, fill: COL.chalk,
                                     anchor: last ? 'start' : 'middle', o: 0}); show(name, at + .3, .2);
        if (br.p) { const pr = T(g, br.p, {x: (px + x) / 2, y: (py + y) / 2 - 12, size: 24, fill: COL.task, anchor: 'middle', o: 0}); show(pr, at + .35, .2); }
        next.push([x, y]); k++;
      }));
      nodes = next;
    });
  } else if (s.scene === 'table') {
    const R = s.rows.length, C = s.cols.length, cw = Math.min(230, (bw - 120) / (C + 1)), ch = Math.min(80, (bh - 100) / (R + 1));
    // Every label fits its cell: long headers ("Intracellular") ran into the next one and the stage check showed a
    // page of text instead (BMEN 610 run 8f2b43c8f795).
    const fit = (text, base) => Math.max(13, Math.min(base, (cw - 14) / Math.max(1, String(text).length * .56)));
    const left = cx - (cw * (C + 1)) / 2, top = by + (bh - ch * (R + 1)) / 2;
    const head = T(g, `${s.row_label} \\ ${s.col_label}`, {x: left + cw / 2, y: top + ch * .62, size: fit(`${s.row_label} \ ${s.col_label}`, 26), weight: 700, fill: COL.task, anchor: 'middle', o: 0}); show(head, .2, .3);
    s.cols.forEach((c, j) => { const t = T(g, c, {x: left + cw * (j + 1.5), y: top + ch * .62, size: fit(c, 28), weight: 700, fill: COL.task, anchor: 'middle', o: 0}); show(t, .3, .3); });
    s.rows.forEach((r, i) => { const t = T(g, r, {x: left + cw / 2, y: top + ch * (i + 1.62), size: fit(r, 28), weight: 700, fill: COL.task, anchor: 'middle', o: 0}); show(t, .3, .3); });
    for (let i = 0; i <= R + 1; i++) mk('line', {x1: left, y1: top + i * ch, x2: left + cw * (C + 1), y2: top + i * ch, stroke: COL.faint, 'stroke-width': i === 1 ? 3 : 1.5}, g);
    for (let j = 0; j <= C + 1; j++) mk('line', {x1: left + j * cw, y1: top, x2: left + j * cw, y2: top + ch * (R + 1), stroke: COL.faint, 'stroke-width': j === 1 ? 3 : 1.5}, g);
    const lit = new Set(s.highlight.map(([i, j]) => i + ',' + j));
    let k = 0;
    s.cells.forEach((row, i) => row.forEach((cell, j) => {
      const at = step(k++, R * C + 2);
      if (lit.has(i + ',' + j)) mk('rect', {x: left + cw * (j + 1) + 3, y: top + ch * (i + 1) + 3, width: cw - 6, height: ch - 6, rx: 8, fill: COL.task, 'fill-opacity': .22}, later(step(R * C, R * C + 2)));
      if (cell) { const t = T(g, cell, {x: left + cw * (j + 1.5), y: top + ch * (i + 1.62), size: fit(cell, 26), fill: COL.chalk, anchor: 'middle', o: 0}); show(t, at, .25); }
    }));
  } else if (s.scene === 'bars') {
    const vals = s.p.map((v) => { const m = String(v).match(/-?\d+(\.\d+)?(\/\d+)?/); if (!m) return 0; const [a, b] = m[0].split('/'); return b ? parseFloat(a) / parseFloat(b) : parseFloat(a); });
    const top = Math.max(...vals, .0001), base = by + bh - 70, h = bh - 170, w = Math.min(120, (bw - 80) / vals.length - 30);
    mk('line', {x1: bx + 40, y1: base, x2: bx + bw - 20, y2: base, stroke: COL.chalk, 'stroke-width': 3}, g);
    vals.forEach((v, i) => {
      const x = bx + 70 + i * (w + 30), bar = mk('rect', {x, y: base, width: w, height: 0, rx: 6, fill: COL.task}, g), at = step(i, vals.length + 1);
      prog((q) => { const hh = h * (v / top) * q; bar.setAttribute('y', base - hh); bar.setAttribute('height', hh); }, at, .6);
      const xl = T(g, s.x[i], {x: x + w / 2, y: base + 36, size: 28, weight: 700, fill: COL.chalk, anchor: 'middle', o: 0}); show(xl, at, .3);
      const pl = T(g, s.p[i], {x: x + w / 2, y: base - h * (v / top) - 14, size: 24, fill: COL.task, anchor: 'middle', o: 0}); show(pl, at + .5, .3);
    });
    if (s.label) { const l = T(g, s.label, {x: bx + 40, y: by + 60, size: 32, weight: 700, fill: COL.task, o: 0}); show(l, .2, .3); }
  } else if (s.scene === 'venn') {
    const r = Math.min(bw, bh) * .3, ay = by + bh / 2, ax = cx - r * .55, bxx = cx + r * .55;
    const clipA = 'ssA' + Math.random().toString(36).slice(2, 7);
    const defs = mk('defs', {}, g), cp = mk('clipPath', {id: clipA}, defs); mk('circle', {cx: ax, cy: ay, r}, cp);
    const shadeAt = step(2, 3), sh = s.shade;
    const shade = later(shadeAt, .4);
    if (sh === 'a' || sh === 'union' || sh === 'a_only') mk('circle', {cx: ax, cy: ay, r, fill: COL.task, 'fill-opacity': .35}, shade);
    if (sh === 'b' || sh === 'union' || sh === 'b_only') mk('circle', {cx: bxx, cy: ay, r, fill: COL.task, 'fill-opacity': .35}, shade);
    if (sh === 'both') mk('circle', {cx: bxx, cy: ay, r, fill: COL.task, 'fill-opacity': .55, 'clip-path': `url(#${clipA})`}, shade);
    if (sh === 'a_only') { const cpB = 'ssB' + clipA; mk('circle', {cx: bxx, cy: ay, r}, mk('clipPath', {id: cpB}, defs)); mk('circle', {cx: ax, cy: ay, r, fill: COL.board, 'clip-path': `url(#${cpB})`}, shade); }
    if (sh === 'b_only') mk('circle', {cx: bxx, cy: ay, r, fill: COL.board, 'clip-path': `url(#${clipA})`}, shade);
    [[ax, s.a, .2], [bxx, s.b, .6]].forEach(([x, name, at]) => {
      mk('circle', {cx: x, cy: ay, r, fill: 'none', stroke: COL.chalk, 'stroke-width': 5}, later(at));
      const t = T(g, name, {x: x + (x < cx ? -r * .45 : r * .45), y: ay - r - 18, size: 34, weight: 700, fill: COL.chalk, anchor: 'middle', o: 0}); show(t, at, .3);
    });
  } else if (s.scene === 'intervals') {
    const first = Number(s.ranges[0].from), last = Number(s.ranges.at(-1).to);
    const y = by + bh * .57, start = bx + 80, width = bw - 160;
    const pos = (value) => start + width * (Number(value) - first) / (last - first);
    mk('line', {x1: start - 20, y1: y, x2: start + width + 20, y2: y, stroke: COL.chalk, 'stroke-width': 4}, g);
    T(g, s.variable, {x: start + width + 44, y: y + 12, size: 32, weight: 700});
    const ticks = [...s.ranges.map(segment => segment.from), s.ranges.at(-1).to];
    ticks.forEach(value => {
      const x = pos(value);
      mk('line', {x1: x, y1: y - 14, x2: x, y2: y + 14, stroke: COL.chalk, 'stroke-width': 4}, g);
      T(g, value, {x, y: y + 56, size: 34, weight: 700, anchor: 'middle'});
    });
    s.ranges.forEach((segment, index) => {
      const at = step(index + 1, s.ranges.length + 1), x = pos(segment.from), w = pos(segment.to) - x;
      const item = later(at, .34), labelW = Math.max(210, Math.min(w - 12, 360));
      mk('rect', {x: x + 3, y: y - 30, width: Math.max(0, w - 6), height: 24, rx: 8,
                  fill: COL.task, 'fill-opacity': index % 2 ? .42 : .82}, item);
      const mid = x + w / 2, row = by + 32 + (index % 2) * 86;
      mk('line', {x1: mid, y1: row + 76, x2: mid, y2: y - 33, stroke: COL.task, 'stroke-width': 2}, item);
      if (segment.math) {
        SS_RICH(item, segment.math, {x: mid - labelW / 2, y: row + 6, w: labelW, size: 42,
                                    weight: 650, fill: COL.task, align: 'center'});
      } else {
        LINES(item, segment.expression, {x: mid, y: row + 38, w: labelW, h: 70, size: 38, weight: 700,
                                         anchor: 'middle', middle: true, fill: COL.task, o: 1});
      }
    });
    if (s.elsewhere) {
      const note = later(step(s.ranges.length, s.ranges.length + 1), .4);
      T(note, s.elsewhere, {x: cx, y: y + 134, size: 32, anchor: 'middle'});
    }
  } else if (s.scene === 'curve') {
    const base = by + bh - 80, h = bh - 200, left = bx + 50, w = bw - 90, n = 60;
    const fx = (u) => s.shape === 'bell' ? Math.exp(-((u - .5) ** 2) / .03) : s.shape === 'decay' ? Math.exp(-3.2 * u) : s.shape === 'rising' ? u : 1;
    const pts = Array.from({length: n + 1}, (_, i) => [left + w * i / n, base - h * fx(i / n) * (s.shape === 'uniform' ? .6 : 1)]);
    mk('line', {x1: left - 10, y1: base, x2: left + w + 10, y2: base, stroke: COL.chalk, 'stroke-width': 3}, g);
    const a = .45, b = .75;
    const shade = pts.filter(([x]) => x >= left + w * a && x <= left + w * b);
    mk('path', {d: `M${shade[0][0]} ${base}` + shade.map(([x, y]) => `L${x} ${y}`).join('') + `L${shade[shade.length - 1][0]} ${base}Z`, fill: COL.task, 'fill-opacity': .3}, later(step(2, 3), .5));
    const line = path(g, 'M' + pts.map(([x, y]) => `${x} ${y}`).join('L'), {fill: 'none', stroke: COL.task, 'stroke-width': 5}, {d: 0}); draw(line, .3, Math.max(.6, D * .3));
    if (s.from) { const t = T(g, s.from, {x: left + w * a, y: base + 36, size: 26, fill: COL.chalk, anchor: 'middle', o: 0}); show(t, step(2, 3), .3); }
    if (s.to) { const t = T(g, s.to, {x: left + w * b, y: base + 36, size: 26, fill: COL.chalk, anchor: 'middle', o: 0}); show(t, step(2, 3), .3); }
    if (s.label) { const t = T(g, s.label, {x: left, y: by + 60, size: 32, weight: 700, fill: COL.task, o: 0}); show(t, .2, .3); }
  }
  return g;
}
"""
