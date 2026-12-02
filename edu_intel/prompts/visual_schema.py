"""Prompt 5 (visualize) with a strict, flat response schema, and its conversion to a VisualComposition spec.

The first held-out run asked for a scene without a schema. Gemini then invented its own structure (a
"scene.primitives" wrapper, members nested inline without ids), and every timeline pointed at ids that did not
exist. A flat list of typed elements, each with an id, removes that freedom. Maps are lists of {name, value}
pairs, which structured output handles reliably; to_spec() turns them back.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from edu_intel.prompts import library as L

PrimitiveName = Literal["entity", "container", "connector", "label", "annotation", "flow", "particles", "plot", "quantity",
                        "expression", "frame", "vector", "point", "segment", "polygon", "sequence", "hierarchy",
                        "network", "state_machine", "array", "comparison", "table"]
RoleName = Literal["a", "b", "c", "d", "positive", "negative", "highlight", "muted", "ink"]


class Named(BaseModel):
    id: str
    label: str
    role: RoleName | None = None


class Axis(BaseModel):
    label: str
    unit: str = ""
    min: float
    max: float


class Series(BaseModel):
    expr: str = ""
    points: list[list[float]] = Field(default_factory=list)
    kind: Literal["line", "bars", "points"] = "line"
    role: RoleName = "a"
    label: str = ""
    follow_clock: bool = False


class Mark(BaseModel):
    id: str
    x: float
    y: float
    label: str


class MathStep(BaseModel):
    math: str
    note: str = ""


class Edge(BaseModel):
    source: str
    target: str
    label: str = ""


class Layer(BaseModel):
    label: str = ""
    nodes: list[Named]


class Side(BaseModel):
    title: str
    items: list[str]


class TreeNode(BaseModel):
    id: str
    label: str
    parent: str = ""


class Element(BaseModel):
    id: str
    type: PrimitiveName
    label: str = ""
    text: str = ""
    role: RoleName | None = None
    region: Literal["main", "side", "left", "right", "top", "bottom", "full"] | None = None
    within: str = ""
    shape: Literal["circle", "box", "block", "pill", "cell", "ring", "particle"] | None = None
    symbol: Literal["resistor", "capacitor", "battery", "switch", "lamp", "charge+", "charge-", "charge0"] | None = None
    layout: Literal["row", "column", "grid", "ring", "loop", "orbit", "cluster", "split", "stack"] | None = None
    style: Literal["arrow", "line", "dashed", "bond", "spring", "region", "membrane", "none"] | None = None
    source: str = ""
    target: str = ""
    kind: str = ""
    var: str = ""
    unit: str = ""
    path: list[str] = Field(default_factory=list)
    x_axis: Axis | None = None
    y_axis: Axis | None = None
    series: list[Series] = Field(default_factory=list)
    marks: list[Mark] = Field(default_factory=list)
    steps: list[MathStep] = Field(default_factory=list)
    items: list[Named] = Field(default_factory=list)
    transitions: list[Edge] = Field(default_factory=list)
    layers: list[Layer] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    tree: list[TreeNode] = Field(default_factory=list)
    left: Side | None = None
    right: Side | None = None
    header: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    coords: list[float] = Field(default_factory=list)
    start: list[float] = Field(default_factory=list)
    frame: str = ""


class NameValue(BaseModel):
    name: str
    value: float


class NameExpr(BaseModel):
    name: str
    expr: str


class Visual(BaseModel):
    title: str
    objective: str
    elements: list[Element]
    params: list[NameValue] = Field(default_factory=list)
    vars: list[NameExpr] = Field(default_factory=list)
    clock_to: float | None = None
    approximations: list[str] = Field(default_factory=list)


SYSTEM = L.VISUALIZE + """
Answer with the Visual schema: a flat list of elements, each with a unique id.
- Put an element inside a container with 'within' (the container id); a container lists nothing itself.
- Connector: 'source' and 'target' are element ids. Label and annotation: 'target' is the element they name.
- Sequence and state_machine nodes go in 'items' (state_machine moves go in 'transitions'); network nodes in 'layers'
  with 'edges'; a tree in 'tree' with each node's 'parent'; a plot uses 'x_axis', 'y_axis', 'series' and 'marks'.
- Vectors, points and segments use 'coords' (end or position) and 'start', in data units of their 'frame'.
- Model parameters go in 'params' and changing quantities in 'vars' (expressions of t), with 'clock_to' the end time.
- Use the 'text' field only for a label or annotation; there is no free text primitive."""


def to_spec(v: dict) -> dict:
    out = []
    for e in v["elements"]:
        t = e["type"]
        el: dict = {"id": e["id"], "type": t}
        for k in ("label", "role", "region", "shape", "symbol", "var", "unit", "frame"):
            if e.get(k):
                el[k] = e[k]
        if e.get("within"):
            el["in"] = e["within"]
        if t == "container":
            if e.get("layout"):
                el["layout"] = {"type": e["layout"]}
            if e.get("style") in {"region", "membrane", "none"}:
                el["style"] = e["style"]
        elif t == "connector":
            el.update({"from": e["source"], "to": e["target"]})
            if e.get("style") in {"arrow", "line", "dashed", "bond", "spring"}:
                el["style"] = e["style"]
        elif t in {"label", "annotation"}:
            el["target"] = e.get("target", "")
            el["text"] = e.get("text") or e.get("label") or ""
            el.pop("label", None)
            if t == "annotation":
                el["kind"] = e.get("kind") if e.get("kind") in {"callout", "highlight", "brace", "dimension", "cross"} else "callout"
        elif t == "quantity":
            el["kind"] = e.get("kind") if e.get("kind") in {"gauge", "bar", "level", "counter"} else "counter"
        elif t == "frame":
            el["kind"] = e.get("kind") if e.get("kind") in {"2d", "3d"} else "2d"
        elif t == "flow":
            el["path"] = e.get("path", [])
        elif t == "plot":
            el["x"] = e.get("x_axis") or {"label": "", "min": 0, "max": 1}
            el["y"] = e.get("y_axis") or {"label": "", "min": 0, "max": 1}
            el["series"] = [{k: s[k] for k in ("expr", "points", "role", "label", "follow_clock") if s.get(k)}
                            | ({"kind": "bars", "data": s["points"]} if s.get("kind") == "bars" and s.get("points") else {})
                            for s in e.get("series", [])]
            el["marks"] = e.get("marks", [])
        elif t == "expression":
            el["steps"] = e.get("steps", [])
        elif t == "sequence":
            el["items"] = e.get("items", [])
        elif t == "state_machine":
            el["states"] = e.get("items", [])
            el["transitions"] = [{"from": x["source"], "to": x["target"], "label": x.get("label", "")} for x in e.get("transitions", [])]
        elif t == "network":
            el["layers"] = e.get("layers", [])
            el["edges"] = [[x["source"], x["target"]] for x in e.get("edges", [])]
        elif t == "hierarchy":
            nodes = {n["id"]: {"id": n["id"], "label": n["label"], "children": []} for n in e.get("tree", [])}
            roots = []
            for n in e.get("tree", []):
                (nodes[n["parent"]]["children"] if n.get("parent") in nodes else roots).append(nodes[n["id"]])
            el["root"] = roots[0] if roots else {"id": "root", "label": e.get("label") or "", "children": []}
        elif t == "comparison":
            el["left"] = e.get("left") or {"title": "", "items": []}
            el["right"] = e.get("right") or {"title": "", "items": []}
        elif t == "table":
            el["header"], el["rows"] = e.get("header", []), e.get("rows", [])
        elif t == "vector":
            el["to"] = e.get("coords") or [1, 1]
            if e.get("start"):
                el["from"] = e["start"]
        elif t == "point":
            el["at"] = e.get("coords") or [0, 0]
        elif t == "segment":
            el["from"], el["to"] = e.get("start") or [0, 0], e.get("coords") or [1, 1]
        elif t == "polygon":
            pts = e.get("coords") or []
            el["points"] = [pts[i:i + 2] for i in range(0, len(pts) - 1, 2)]
        elif t == "array":
            el["values"] = [i["label"] for i in e.get("items", [])]
            el["steps"] = [{"note": ""}]
        elif t == "particles":
            el["count"] = 20
            if e.get("source"):
                el["from"] = e["source"]
            if e.get("target"):
                el["to"] = e["target"]
        out.append(el)
    spec: dict = {"elements": out}
    if v.get("params") or v.get("vars"):
        spec["model"] = {"params": {p["name"]: p["value"] for p in v.get("params", [])},
                         "vars": {x["name"]: x["expr"] for x in v.get("vars", [])},
                         "clock": {"from": 0, "to": v.get("clock_to") or 1}}
    if v.get("approximations"):
        spec["approximations"] = v["approximations"]
    return spec


L.PROMPTS["visualize"] = (SYSTEM, Visual)
