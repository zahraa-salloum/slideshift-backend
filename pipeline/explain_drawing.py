"""Explain with an animation: an illustration of the slide's concept, drawn by code and built step by step
(Razan, 29 November 2026). "Transform slide" (explain_scene.py) rebuilds the slide's own lines as a diagram;
this draws what the slide is ABOUT, like a lecturer at the board: a decision tree grows from its root question
to its leaves, a network draws its layers and connections, a process draws as a flow chart.

The model gives the structure only (nodes, edges, short labels); code checks it (a tree is a tree, edges join
real nodes, numbers are the slide's), lays it out and draws it in the theme colours, each node and edge at its
own time (data-at: the page plays it, pptx_export animates it). The labels may be the model's own words (an
example tree needs "Outlook?"), so they are marked AI on the slide and listed for the lecturer's approval.
"""
from __future__ import annotations

import re
from html import escape

from . import readable
from .checks.closeness import number_set, numbers

KINDS = ("tree", "flow", "layers")
W, H = 640.0, 470.0           # the drawing's own space; it is drawn in percentages of its box
FIRST_AT, STEP_AT = 1.0, 0.9
MAX_NODES = 15

SYSTEM = """You draw ONE illustration that explains the concept of a lecture slide better than its text, as a
teacher would draw it on the board: for a decision tree, an example tree; for a neural network, its layers; for an
algorithm or a process, its flow chart. You see the slide before, this slide and the slide after. You give only the
structure; code draws it and builds it step by step.

Reply with one JSON object and nothing else, one of:
{"kind": "tree", "nodes": [{"id": "a", "label": "Outlook?", "leaf": false}], "edges": [["a", "b", "Sunny"]], "root": "a"}
{"kind": "flow", "nodes": [{"id": "a", "label": "Start"}], "edges": [["a", "b", ""]], "start": "a"}
{"kind": "layers", "layers": [{"label": "Input", "size": 3}, {"label": "Hidden", "size": 4}, {"label": "Output", "size": 2}]}

Rules: 3 to 15 nodes (2 to 5 layers of 1 to 6). Labels at most 4 words; use the slide's own terms where it has
them. Write no number the slide does not have. A tree: every node but the root has exactly one parent, children
in order left to right, leaves marked "leaf": true. Choose the kind that shows the idea working."""


def _short(text: str, words: int = 5) -> str:
    """A label of at most `words` words, never cut inside brackets: "Automated Systems (EEG & ECG)" cut at four words
    read "Automated Systems (EEG &" (ECG slide 2), so the bracket is left out instead."""
    short = " ".join(str(text or "").split()[:words])[:44]
    if short.count("(") > short.count(")"):
        short = short[:short.rfind("(")].rstrip(" ,;:-&")
    return short.rstrip(" ,;:-&")


def check(reply: dict, slide_text: str) -> tuple[dict | None, list[str]]:
    """(the structure, cleaned) or (None, why it can not be drawn)."""
    allowed = number_set([slide_text])
    findings: list[str] = []
    kind = reply.get("kind")
    if kind not in KINDS:
        return None, [f"unknown kind {kind!r}"]

    def label_ok(label: str, where: str) -> str:
        new = [n for n in numbers(label) if n not in allowed]
        if new:
            findings.append(f"{where}: the number(s) {', '.join(new)} are not on the slide")
            return re.sub(r"\d+(\.\d+)?", "", label).strip()
        return label

    if kind == "layers":
        layers = [{"label": label_ok(_short(l.get("label"), 3), "layer"), "size": max(1, min(6, int(l.get("size") or 1)))}
                  for l in reply.get("layers") or [] if isinstance(l, dict)]
        if not 2 <= len(layers) <= 5:
            return None, ["a network needs 2 to 5 layers"]
        return {"kind": "layers", "layers": layers}, findings
    nodes = {}
    for n in reply.get("nodes") or []:
        if isinstance(n, dict) and str(n.get("id") or "").strip():
            nodes[str(n["id"])] = {"id": str(n["id"]), "label": label_ok(_short(n.get("label")), f"node {n['id']}"),
                                   "leaf": bool(n.get("leaf"))}
    if not 3 <= len(nodes) <= MAX_NODES:
        return None, [f"3 to {MAX_NODES} nodes, not {len(nodes)}"]
    edges, parents = [], {}
    for e in reply.get("edges") or []:
        if not isinstance(e, list) or len(e) < 2 or str(e[0]) not in nodes or str(e[1]) not in nodes or e[0] == e[1]:
            findings.append(f"edge {e} does not join two nodes")
            continue
        a, b = str(e[0]), str(e[1])
        if kind == "tree" and b in parents:
            findings.append(f"{b} has two parents")
            continue
        parents[b] = a
        edges.append({"from": a, "to": b, "label": label_ok(_short(e[2] if len(e) > 2 else "", 3), "edge")})
    start = str(reply.get("root") if kind == "tree" else reply.get("start") or "")
    if start not in nodes:
        start = next((n for n in nodes if n not in parents), next(iter(nodes)))
    if kind == "tree":
        reach, todo = {start}, [start]
        while todo:
            here = todo.pop()
            for e in edges:
                if e["from"] == here and e["to"] not in reach:
                    reach.add(e["to"])
                    todo.append(e["to"])
        if len(reach) < len(nodes):
            findings.append(f"{len(nodes) - len(reach)} node(s) not joined to the root were left out")
            nodes = {k: v for k, v in nodes.items() if k in reach}
            edges = [e for e in edges if e["from"] in reach and e["to"] in reach]
    return {"kind": kind, "nodes": list(nodes.values()), "edges": edges, "start": start}, findings


def layout(structure: dict) -> dict:
    """Positions (in the W x H drawing) and appear times, in the order a teacher draws: from the root or the start,
    level by level; an edge appears with the node it leads to."""
    if structure["kind"] == "layers":
        layers = structure["layers"]
        gap_x = W / len(layers)
        nodes, edges, at = [], [], FIRST_AT
        columns = []
        for k, layer in enumerate(layers):
            x = gap_x * (k + 0.5)
            ys = [H * (j + 1) / (layer["size"] + 1) for j in range(layer["size"])]
            columns.append([(x, y) for y in ys])
            if k:
                edges.append({"lines": [(a[0], a[1], b[0], b[1]) for a in columns[k - 1] for b in columns[k]], "at": at})
            for j, (cx, cy) in enumerate(columns[k]):
                nodes.append({"x": cx, "y": cy, "r": 18, "label": "", "at": at, "dot": True})
            nodes.append({"x": x, "y": H - 14, "label": layer["label"], "at": at, "caption": True})
            at = round(at + STEP_AT * 1.5, 2)
        return {"kind": "layers", "nodes": nodes, "edges": edges, "seconds": at + 1.0}
    children: dict[str, list[str]] = {}
    for e in structure["edges"]:
        children.setdefault(e["from"], []).append(e["to"])
    depth, order, todo = {structure["start"]: 0}, [], [structure["start"]]
    while todo:                                   # level by level
        here = todo.pop(0)
        order.append(here)
        for child in children.get(here, []):
            if child not in depth:
                depth[child] = depth[here] + 1
                todo.append(child)
    for node in structure["nodes"]:
        if node["id"] not in depth:
            depth[node["id"]] = max(depth.values()) + 1
            order.append(node["id"])
    levels = max(depth.values()) + 1
    by_level: dict[int, list[str]] = {}
    for nid in order:
        by_level.setdefault(depth[nid], []).append(nid)
    pos = {}
    if structure["kind"] == "tree":
        # Leaves spread evenly, each parent above the middle of its children (a tidy tree).
        leaves = [nid for nid in order if not children.get(nid)]
        slot = W / max(1, len(leaves))

        def place(nid: str) -> float:
            kids = children.get(nid, [])
            x = (sum(place(k) for k in kids) / len(kids)) if kids else slot * (leaves.index(nid) + 0.5)
            pos[nid] = (x, H * (depth[nid] + 0.5) / levels)
            return x
        place(structure["start"])
        for nid in order:
            pos.setdefault(nid, (W / 2, H * (depth[nid] + 0.5) / levels))
    else:                                          # a flow chart: top to bottom, steps side by side when it branches
        for level, ids in by_level.items():
            for j, nid in enumerate(ids):
                pos[nid] = (W * (j + 1) / (len(ids) + 1), H * (level + 0.5) / levels)
    widest = max(len(ids) for ids in by_level.values())
    width = min(170.0 if structure["kind"] == "flow" else 150.0, (W / widest) * 0.86)
    labels = {n["id"]: n for n in structure["nodes"]}
    times = {nid: round(FIRST_AT + k * STEP_AT, 2) for k, nid in enumerate(order)}
    nodes = [{"x": pos[nid][0], "y": pos[nid][1], "w": width, "h": 46, "label": labels[nid]["label"],
              "leaf": labels[nid]["leaf"] or not children.get(nid), "at": times[nid]} for nid in order]
    # An edge runs from the bottom of its box to the top of the next (they were drawn centre to centre, through
    # the boxes, ECG slide 2), and a flow's edge ends in an arrow head.
    half = 46 / 2

    def edge_lines(a: tuple, b: tuple) -> list[tuple]:
        down = b[1] > a[1]
        x0, y0 = a[0], a[1] + (half if down else -half)
        x1, y1 = b[0], b[1] - (half if down else -half)
        lines = [(x0, y0, x1, y1)]
        if structure["kind"] == "flow":
            import math
            angle = math.atan2(y1 - y0, x1 - x0)
            for turn in (2.6, -2.6):
                lines.append((x1, y1, x1 + 14 * math.cos(angle + turn), y1 + 14 * math.sin(angle + turn)))
        return lines

    edges = [{"lines": edge_lines(pos[e["from"]], pos[e["to"]]), "label": e["label"], "at": times[e["to"]]}
             for e in structure["edges"]]
    return {"kind": structure["kind"], "nodes": nodes, "edges": edges, "seconds": max(times.values()) + 1.5}


def plan(deck, slide, ask, shown_lines: list[str] | None = None) -> dict:
    """The illustration of one slide: the model's structure, checked and laid out. Raises ValueError with the
    reason when no drawing can be made (the lecturer can try again)."""
    from . import explain_scene, replies

    lines = [readable.clean(t) for t in (shown_lines or slide.source_texts(False)) if readable.clean(t)]
    text = " ".join([slide.title, *lines])
    user = (f"{explain_scene._context_of(deck, slide)}\n\nThis slide: {slide.title}\n" + "\n".join(f"- {l}" for l in lines))
    result = ask(SYSTEM, user, {"mode": "explain_drawing"})
    reply, _ = replies.read_object(result.text)
    structure, findings = check(reply if isinstance(reply, dict) else {}, text)
    if structure is None:
        raise ValueError("The illustration could not be drawn: " + "; ".join(findings[:2]))
    drawing = layout(structure)
    labels = [n["label"] for n in drawing["nodes"] if n.get("label")] + [e.get("label") for e in drawing["edges"] if e.get("label")]
    return {"drawing": drawing, "labels": list(dict.fromkeys(labels)), "findings": findings,
            "input_tokens": result.input_tokens, "output_tokens": result.output_tokens}


def html(drawing: dict) -> str:
    """The drawing, every node and edge at its time. Labels are data-role="figure" (the model's words: listed for
    approval by edits, not read as slide text) and the drawing says it is an AI illustration."""
    def pct(v: float, of: float) -> str:
        return f"{100 * v / of:.2f}%"

    out = []
    for edge in drawing.get("edges") or []:
        at = float(edge["at"])
        xs = [p for line in edge["lines"] for p in (line[0], line[2])]
        ys = [p for line in edge["lines"] for p in (line[1], line[3])]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
        segs = "".join(f'<line x1="{a - x0:.1f}" y1="{b - y0:.1f}" x2="{c - x0:.1f}" y2="{d - y0:.1f}"/>'
                       for a, b, c, d in edge["lines"])
        out.append(f'<svg class="drw-edge build" data-at="{at:.2f}" aria-hidden="true" viewBox="0 0 {w:.1f} {h:.1f}" '
                   f'preserveAspectRatio="none" style="--at:{at:.2f}s;left:{pct(x0, W)};top:{pct(y0, H)};'
                   f'width:{pct(w, W)};height:{pct(h, H)}">{segs}</svg>')
        if edge.get("label"):
            a, b, c, d = edge["lines"][0]
            # Beside the line, never on it: right of a vertical line, above a sloping one.
            side = "drw-elabel side" if abs(a - c) < 4 else "drw-elabel"
            out.append(f'<span class="{side} build" data-role="figure" data-at="{at:.2f}" style="--at:{at:.2f}s;'
                       f'left:{pct((a + c) / 2, W)};top:{pct((b + d) / 2, H)}">{escape(edge["label"])}</span>')
    for node in drawing.get("nodes") or []:
        at = float(node["at"])
        if node.get("dot"):
            out.append(f'<span class="drw-dot build" data-at="{at:.2f}" style="--at:{at:.2f}s;left:{pct(node["x"], W)};'
                       f'top:{pct(node["y"], H)}"></span>')
            continue
        kind = "drw-caption" if node.get("caption") else ("drw-node leaf" if node.get("leaf") else "drw-node")
        size = "" if node.get("caption") else f'width:{pct(node["w"], W)};'
        out.append(f'<span class="{kind} build" data-role="figure" data-at="{at:.2f}" style="--at:{at:.2f}s;{size}'
                   f'left:{pct(node["x"], W)};top:{pct(node["y"], H)}">{escape(node["label"])}</span>')
    caption = '<span class="drw-ai">AI illustration</span>'
    # The whole drawing is a figure for the text checks: its labels were checked by check() (numbers from the
    # slide) and are listed for the lecturer's approval.
    return f'<div class="drw" data-role="figure">{"".join(out)}{caption}</div>'


CSS = """
.drw{position:relative;height:470px}
.drw-edge{position:absolute;overflow:visible;stroke:var(--primary-line);stroke-width:4;fill:none}
.drw-node{position:absolute;transform:translate(-50%,-50%);box-sizing:border-box;padding:6px 8px;border-radius:12px;
  background:var(--primary);color:var(--background);font-weight:700;font-size:.72em;text-align:center;line-height:1.15}
.drw-node.leaf{background:var(--accent-soft);color:var(--text);border:3px solid var(--accent)}
.drw-elabel{position:absolute;transform:translate(-50%,-50%);background:var(--background);color:var(--primary);
  font-size:.62em;font-weight:700;padding:1px 6px;white-space:nowrap;border-radius:8px}
.drw-dot{position:absolute;width:30px;height:30px;margin:-15px 0 0 -15px;border-radius:50%;background:var(--primary)}
.drw-caption{position:absolute;transform:translate(-50%,-50%);font-size:.66em;font-weight:700;color:var(--primary)}
.drw-ai{position:absolute;right:4px;top:-22px;font-size:14px;color:var(--muted)}
.drw .build{animation-name:xpl-fade}
.drw .drw-node,.drw .drw-elabel,.drw .drw-caption{transform:translate(-50%,-50%)!important}
.drw .drw-elabel.side{transform:translate(10px,-50%)!important}
"""
