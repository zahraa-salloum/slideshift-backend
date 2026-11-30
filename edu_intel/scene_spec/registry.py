"""Visual primitive registry and validator for VisualComposition specs (version 0.1).

A spec describes WHAT is shown and how it relates: entities, relations, layouts, a quantitative model,
narration cues and the operations each cue triggers. It never carries stage coordinates, sizes in pixels,
colours or markup: the renderer (prototypes/runtime/compose.js, later the production renderer) owns those.

    from edu_intel.scene_spec.registry import validate
    issues = validate(spec)          # list of Issue, empty when the spec is valid

Every issue carries a code, the JSON path, a reason and a suggested fix, so a repair prompt or a person can act
on it. Nothing here calls a model.
"""
from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field
from typing import Any

VERSION = "0.1"

# ---------------------------------------------------------------------------------------------- vocabulary
ROLES = {"a", "b", "c", "d", "primary", "secondary", "positive", "negative", "highlight", "muted", "faint",
         "ink", "neutral"}
REGIONS = {"main", "side", "left", "right", "top", "bottom", "full"}
LEVELS = {"beginner", "intermediate", "university", "advanced", "professional"}
DISCIPLINES = {"engineering", "mathematics", "medicine", "biology", "physics", "chemistry", "computer science",
               "economics", "humanities", "other"}

# Family groups primitives by what they explain; the director chooses a family, then a primitive.
PRIMITIVES: dict[str, dict[str, Any]] = {
    "entity": {"family": "objects", "required": [], "optional": ["shape", "symbol", "label", "label_side", "role", "size",
               "in", "region", "ring", "motion", "initial", "weight"],
               "explains": "a thing that exists: a component, a particle, an organ, a server"},
    "container": {"family": "boundaries", "required": [], "optional": ["label", "layout", "members", "style", "role",
                  "region", "in", "weight", "initial"],
                  "explains": "a boundary or region that holds things: a cell, a loop, a box of balls, a subsystem"},
    "connector": {"family": "connections", "required": ["from", "to"], "optional": ["style", "label", "role", "arrow",
                  "dynamic", "initial"], "explains": "a relation between two things: a wire, a bond, a spring, a dependency"},
    "label": {"family": "annotations", "required": ["target", "text"], "optional": ["side", "role", "size", "initial"],
              "explains": "a name attached to one element (labels are never free floating)"},
    "annotation": {"family": "annotations", "required": ["kind"], "optional": ["target", "targets", "text", "role", "side",
                   "initial"], "explains": "a callout, brace, dimension, highlight ring or cross on existing elements"},
    "flow": {"family": "movement", "required": [], "optional": ["along", "path", "carriers", "role", "speed", "size",
             "change", "use_clock", "reverse", "initial"],
             "explains": "something moving along a path: current, blood, requests, records; may change state on the way"},
    "particles": {"family": "movement", "required": ["count"], "optional": ["from", "to", "in", "role", "cross",
                  "crossed_role", "decay", "decayed_role", "size", "initial"],
                  "explains": "many small entities: diffusion across a boundary, random decay"},
    "trajectory": {"family": "movement", "required": ["frame", "law", "params", "impact", "x0"],
                   "optional": ["steps", "role", "use_clock", "show_angles", "initial"],
                   "explains": "paths computed from a force law (no hand drawn curves)"},
    "plot": {"family": "quantitative", "required": ["x", "y"], "optional": ["series", "cursor", "marks", "region",
             "weight", "in", "initial"], "explains": "a relationship between quantities: model curves, data, bars, steps"},
    "quantity": {"family": "quantitative", "required": ["kind", "var"], "optional": ["min", "max", "label", "unit",
                 "role", "region", "weight", "in", "integer", "initial"],
                 "explains": "one model value shown as a gauge, bar, level or counter"},
    "expression": {"family": "mathematics", "required": ["steps"], "optional": ["region", "weight", "size", "in", "initial"],
                   "explains": "a derivation or equation, one line per step, each step revealed by a cue"},
    "frame": {"family": "space", "required": ["kind"], "optional": ["range", "range_x", "range_y", "axes", "axis_labels",
              "region", "weight", "in", "initial"], "explains": "a coordinate frame (2d or 3d) for data coordinates"},
    "vector": {"family": "space", "required": ["frame", "to"], "optional": ["from", "components", "label", "point_label",
               "role", "initial"], "explains": "an arrow in a frame, optionally built from its components"},
    "point": {"family": "space", "required": ["frame", "at"], "optional": ["role", "size", "text", "initial"],
              "explains": "a located object in a frame: an atom, a nucleus, a point P"},
    "segment": {"family": "space", "required": ["frame", "from", "to"], "optional": ["role", "width", "style", "label",
                "initial"], "explains": "a line between data coordinates: a bond, a surface, an edge"},
    "polygon": {"family": "space", "required": ["frame", "points"], "optional": ["rotate", "scale", "ghost", "role",
                "vertex_labels", "initial"], "explains": "a shape whose transformation is driven by the model"},
    "sequence": {"family": "structure", "required": ["items"], "optional": ["orientation", "region", "weight", "reveal",
                 "in", "initial"], "explains": "ordered steps: a procedure, a pipeline, a timeline"},
    "hierarchy": {"family": "structure", "required": ["root"], "optional": ["region", "weight", "reveal", "in", "initial"],
                  "explains": "a tree: branching anatomy, a taxonomy, a call tree"},
    "network": {"family": "structure", "required": ["layers", "edges"], "optional": ["region", "weight", "in", "initial"],
                "explains": "layered nodes and edges: an architecture, a neural network, a pathway"},
    "state_machine": {"family": "structure", "required": ["states", "transitions"], "optional": ["layout", "region",
                      "weight", "in", "initial"], "explains": "states and the events that move between them"},
    "array": {"family": "structure", "required": ["values", "steps"], "optional": ["pointers", "region", "weight", "in",
              "initial"], "explains": "an indexed sequence whose state changes step by step: algorithm traces, buffers"},
    "comparison": {"family": "comparison", "required": ["left", "right"], "optional": ["region", "weight", "in", "initial"],
                   "explains": "two things side by side with their differing points"},
    "table": {"family": "quantitative", "required": ["header", "rows"], "optional": ["region", "weight", "reveal", "in",
              "initial"], "explains": "source values in rows; rows can be highlighted by annotations"},
}
LAYOUTS = {"row", "column", "grid", "ring", "loop", "orbit", "cluster", "split", "stack"}
SHAPES = {"circle", "box", "block", "pill", "cell", "ring", "particle"}
SYMBOLS = {"resistor", "capacitor", "battery", "switch", "lamp", "charge+", "charge-", "charge0"}
OPS: dict[str, dict[str, Any]] = {
    "show": {"explanatory": False, "needs": []}, "hide": {"explanatory": False, "needs": []},
    "draw": {"explanatory": True, "needs": []}, "highlight": {"explanatory": True, "needs": []},
    "set_role": {"explanatory": True, "needs": ["role"]}, "step": {"explanatory": True, "needs": []},
    "emit": {"explanatory": True, "needs": []}, "stop": {"explanatory": False, "needs": []},
    "move": {"explanatory": True, "needs": ["to"]}, "run_clock": {"explanatory": True, "needs": ["to"]},
    "focus": {"explanatory": True, "needs": []}, "unfocus": {"explanatory": False, "needs": []},
}
TOP_KEYS = {"version", "id", "discipline", "level", "title", "objective", "source", "approximations", "model",
            "elements", "narration", "timeline", "stack"}
# The design rule: a spec never sets screen geometry, colours or markup.
# Element fields that would set screen geometry; a primitive may still declare a field of the same name as data
# (a plot's x axis, a comparison's left panel), and then it is allowed.
GEOMETRY_KEYS = {"x", "y", "left", "top", "width", "height", "px", "transform", "font_size", "stroke_width"}
# Never allowed at any depth: colours and markup belong to the renderer.
FORBIDDEN_KEYS = {"color", "colour", "fill", "stroke", "css", "html", "svg", "style_css", "font", "px"}
FUNCTIONS = {"exp", "ln", "log", "sqrt", "sin", "cos", "tan", "abs", "min", "max", "pow", "atan2", "floor", "comb", "fact"}
CONSTANTS = {"pi", "e"}
WORDS_PER_SECOND = 2.4


@dataclass
class Issue:
    severity: str            # "error" (spec can not render faithfully) or "warn" (renders, teaches worse)
    code: str
    path: str
    reason: str
    fix: str

    def __str__(self) -> str:
        return f"[{self.severity}] {self.code} at {self.path}: {self.reason} Fix: {self.fix}"


@dataclass
class _Ctx:
    spec: dict
    issues: list[Issue] = field(default_factory=list)

    def add(self, severity: str, code: str, path: str, reason: str, fix: str) -> None:
        self.issues.append(Issue(severity, code, path, reason, fix))


# ---------------------------------------------------------------------------------------------- expressions
def expression_names(expr: str) -> set[str]:
    """Names an expression uses. Raises ValueError for anything but arithmetic on names and numbers."""
    tree = ast.parse(expr.replace("^", "**"), mode="eval")
    names: set[str] = set()
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Load, ast.operator,
                             ast.unaryop, ast.Tuple)):
            continue
        if isinstance(node, ast.Name):
            if node.id not in called:
                names.add(node.id)
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                raise ValueError(f"only the functions {sorted(FUNCTIONS)} may be called")
        else:
            raise ValueError(f"{type(node).__name__} is not allowed in an expression")
    return names


def evaluate(expr: str | float, scope: dict[str, float]) -> float:
    if isinstance(expr, (int, float)):
        return float(expr)
    env = {"exp": math.exp, "ln": math.log, "log": math.log10, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos,
           "tan": math.tan, "abs": abs, "min": min, "max": max, "pow": pow, "atan2": math.atan2, "floor": math.floor,
           "comb": math.comb, "fact": math.factorial, "pi": math.pi, "e": math.e}
    expression_names(expr)
    return float(eval(compile(expr.replace("^", "**"), "<expr>", "eval"), {"__builtins__": {}}, {**env, **scope}))  # noqa: S307


def model_scope(spec: dict, t: float) -> dict[str, float]:
    model = spec.get("model") or {}
    scope = {**(model.get("params") or {}), "t": t}
    for name, expr in (model.get("vars") or {}).items():
        scope[name] = evaluate(expr, scope)
    return scope


# ---------------------------------------------------------------------------------------------- validation
def _check_design_rule(ctx: _Ctx, elements: list) -> None:
    for i, el in enumerate(elements):
        info = PRIMITIVES.get(el.get("type"), {"required": [], "optional": []})
        declared = {*info["required"], *info["optional"]}
        for key in el:
            if key in GEOMETRY_KEYS and key not in declared:
                ctx.add("error", "design_rule", f"elements[{i}].{key}", f"'{key}' sets screen geometry or styling.",
                        "Describe the relation (a container, a layout, a role) and let the renderer place and style it.")
        _walk_forbidden(ctx, el, f"elements[{i}]")


def _walk_forbidden(ctx: _Ctx, value: Any, path: str) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in FORBIDDEN_KEYS:
                ctx.add("error", "design_rule", f"{path}.{key}", f"'{key}' sets screen geometry, colour or markup.",
                        "Describe the relation (a container, a layout, a role) and let the renderer place and colour it.")
            _walk_forbidden(ctx, item, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _walk_forbidden(ctx, item, f"{path}[{i}]")


def _sub_ids(el: dict) -> set[str]:
    """Addressable parts of a block: nodes, rows, steps, marks."""
    t, out = el.get("type"), set()
    if t == "sequence":
        out = {i["id"] for i in el.get("items", [])}
    elif t == "state_machine":
        out = {s["id"] for s in el.get("states", [])}
    elif t == "network":
        out = {n["id"] for layer in el.get("layers", []) for n in layer.get("nodes", [])}
    elif t == "hierarchy":
        def walk(n):
            out.add(n["id"])
            for c in n.get("children", []):
                walk(c)
        if el.get("root"):
            walk(el["root"])
    elif t == "table":
        out = {f"r{i + 1}" for i in range(len(el.get("rows", [])))}
    elif t == "expression":
        out = {str(i + 1) for i in range(len(el.get("steps", [])))}
    elif t == "plot":
        out = {m["id"] for m in el.get("marks", []) if "id" in m}
    elif t == "comparison":
        out = {"left", "right"}
    return out


def validate(spec: dict) -> list[Issue]:
    """Issues of a spec. Malformed input (a model reply of the wrong shape) is reported, never raised."""
    try:
        return _validate(spec)
    except (AttributeError, TypeError, KeyError, IndexError, ValueError) as exc:
        return [Issue("error", "malformed", "spec", f"The spec has the wrong shape: {exc}.",
                      "Return the documented structure: objects with ids, lists of objects.")]


def _validate(spec: dict) -> list[Issue]:
    ctx = _Ctx(spec)
    for key in spec:
        if key not in TOP_KEYS:
            ctx.add("error", "unknown_key", key, f"'{key}' is not part of the scene spec.", f"Remove it; allowed: {sorted(TOP_KEYS)}.")
    for key in ("version", "id", "title", "objective", "elements", "narration", "timeline"):
        if key not in spec:
            ctx.add("error", "missing", key, f"The spec has no '{key}'.", f"Add '{key}'.")
    if ctx.issues and any(i.code == "missing" for i in ctx.issues):
        return ctx.issues
    if spec["version"] != VERSION:
        ctx.add("error", "version", "version", f"Version {spec['version']} is not supported.", f"Use '{VERSION}'.")
    if spec.get("level") and spec["level"] not in LEVELS:
        ctx.add("warn", "level", "level", f"Unknown level '{spec['level']}'.", f"Use one of {sorted(LEVELS)}.")
    for key in ("elements", "narration", "timeline"):
        if not isinstance(spec[key], list) or not all(isinstance(x, dict) for x in spec[key]):
            ctx.add("error", "malformed", key, f"'{key}' must be a list of objects.", "Return each item as a JSON object.")
            return ctx.issues
    _check_design_rule(ctx, spec.get("elements", []))

    elements = spec["elements"]
    by_id: dict[str, dict] = {}
    for i, el in enumerate(elements):
        path = f"elements[{i}]"
        eid, etype = el.get("id"), el.get("type")
        if not eid:
            ctx.add("error", "missing_id", path, "An element has no id.", "Give every element a unique id.")
            continue
        if eid in by_id:
            ctx.add("error", "duplicate_id", path, f"The id '{eid}' is used twice.", "Rename one of them.")
        by_id[eid] = el
        if etype not in PRIMITIVES:
            ctx.add("error", "unknown_primitive", path, f"'{etype}' is not a registered primitive.",
                    f"Compose it from {sorted(PRIMITIVES)}; ask for a new primitive only if no composition explains it.")
            continue
        info = PRIMITIVES[etype]
        allowed = {"id", "type", *info["required"], *info["optional"]}
        for key in el:
            if key not in allowed and key not in FORBIDDEN_KEYS and key not in GEOMETRY_KEYS:
                ctx.add("warn", "unknown_field", f"{path}.{key}", f"'{key}' is not a field of {etype}.", f"Allowed: {sorted(allowed)}.")
        for key in info["required"]:
            if key not in el:
                ctx.add("error", "missing_field", f"{path}.{key}", f"{etype} '{eid}' needs '{key}'.", f"Add '{key}'.")
        if el.get("role") and el["role"] not in ROLES:
            ctx.add("error", "role", f"{path}.role", f"Unknown role '{el['role']}'.", f"Use a semantic role from {sorted(ROLES)}.")
        if el.get("region") and el["region"] not in REGIONS:
            ctx.add("error", "region", f"{path}.region", f"Unknown region '{el['region']}'.", f"Use one of {sorted(REGIONS)}.")
        if etype == "entity":
            if el.get("shape") and el["shape"] not in SHAPES:
                ctx.add("error", "shape", f"{path}.shape", f"Unknown shape '{el['shape']}'.", f"Use one of {sorted(SHAPES)}.")
            if el.get("symbol") and el["symbol"] not in SYMBOLS:
                ctx.add("error", "symbol", f"{path}.symbol", f"Unknown symbol '{el['symbol']}'.", f"Use one of {sorted(SYMBOLS)}.")
        layout = el.get("layout")
        if etype == "container" and layout is not None:
            if not isinstance(layout, dict):
                ctx.add("error", "malformed", f"{path}.layout", "The layout must be an object.", "Set its type to a supported layout.")
            elif layout.get("type") not in LAYOUTS:
                ctx.add("error", "layout", f"{path}.layout", f"Unknown layout '{layout.get('type')}'.", f"Use one of {sorted(LAYOUTS)}.")

    def exists(ref: str, path: str, what: str) -> None:
        base, _, sub = ref.partition(".")
        if base not in by_id:
            ctx.add("error", "dangling_reference", path, f"{what} '{ref}' does not exist.", "Point to an existing element id.")
        elif sub and sub not in _sub_ids(by_id[base]):
            ctx.add("error", "dangling_reference", path, f"'{base}' has no part '{sub}'.",
                    f"Use one of {sorted(_sub_ids(by_id[base]))}.")

    for i, el in enumerate(elements):
        path = f"elements[{i}]"
        for key in ("in", "frame", "along", "from", "to", "target"):
            val = el.get(key)
            if isinstance(val, str) and not (el.get("type") in {"segment", "vector"} and key in {"from", "to"}):
                exists(val, f"{path}.{key}", key)
        for key in ("members", "targets", "path"):
            for j, ref in enumerate(el.get(key) or []):
                exists(ref, f"{path}.{key}[{j}]", key)
        if el.get("type") == "label" and not el.get("target"):
            ctx.add("error", "floating_label", path, "A label has no target.", "Attach every label to the element it names.")
        if el.get("type") == "state_machine":
            states = {s["id"] for s in el.get("states", [])}
            for j, tr in enumerate(el.get("transitions", [])):
                for end in ("from", "to"):
                    if tr.get(end) not in states:
                        ctx.add("error", "dangling_reference", f"{path}.transitions[{j}].{end}", f"State '{tr.get(end)}' does not exist.", "Use a declared state id.")
        if el.get("type") == "network" and isinstance(el.get("edges"), list):
            nodes = _sub_ids(el)
            for j, (a, b) in enumerate(el["edges"]):
                if a not in nodes or b not in nodes:
                    ctx.add("error", "dangling_reference", f"{path}.edges[{j}]", f"Edge {a} → {b} names a missing node.", "Use declared node ids.")
        if el.get("type") == "array":
            n = len(el.get("values", []))
            for j, step in enumerate(el.get("steps", [])):
                for name, idx in (step.get("pointers") or {}).items():
                    if not 0 <= idx < n:
                        ctx.add("error", "index", f"{path}.steps[{j}].pointers.{name}", f"Index {idx} is outside 0..{n - 1}.", "Fix the trace.")

    # Model: names, safety, finite values over the clock range.
    model = spec.get("model") or {}
    params = model.get("params") or {}
    import keyword
    for name in list(params) + list(model.get("vars") or {}):
        if keyword.iskeyword(name) or name in {"null", "undefined", "this", "new", "var", "let", "const", "function"}:
            ctx.add("error", "reserved_name", f"model.{name}", f"'{name}' is a reserved word in Python or JavaScript.",
                    "Rename it (e.g. lambda → decay_rate), so both the renderer and the checks can evaluate it.")
    for name in params:
        if name in FUNCTIONS or name in CONSTANTS:
            ctx.add("error", "name_clash", f"model.params.{name}", f"The parameter '{name}' has the name of a built-in function or constant.",
                    "Rename the parameter (e.g. C → Cap); otherwise expressions call the function instead.")
    known = set(params) | {"t"} | CONSTANTS
    for name, expr in (model.get("vars") or {}).items():
        try:
            unknown = expression_names(str(expr)) - known
            if unknown:
                ctx.add("error", "unknown_name", f"model.vars.{name}", f"Uses undefined names {sorted(unknown)}.", "Define them as params or earlier vars.")
        except (ValueError, SyntaxError) as exc:
            ctx.add("error", "unsafe_expression", f"model.vars.{name}", str(exc), "Use arithmetic, the listed functions, params and earlier vars only.")
        known.add(name)
    clock = model.get("clock") or {}
    if model.get("vars"):
        for t in (clock.get("from", 0), clock.get("to", 1)):
            try:
                scope = model_scope(spec, t)
                bad = [k for k, v in scope.items() if not math.isfinite(v)]
                if bad:
                    ctx.add("error", "non_finite", "model", f"{bad} are not finite at t = {t}.", "Check divisions and logarithms.")
            except Exception as exc:  # noqa: BLE001 - any evaluation failure is a spec error
                ctx.add("error", "model_error", "model", f"The model fails at t = {t}: {exc}.", "Fix the expression.")
    for i, el in enumerate(elements):
        for key in ("var", "speed", "cross", "decay", "rotate", "scale"):
            val = el.get(key)
            if isinstance(val, str):
                try:
                    unknown = expression_names(val) - known
                    if unknown:
                        ctx.add("error", "unknown_name", f"elements[{i}].{key}", f"Uses undefined names {sorted(unknown)}.", "Use model params or vars.")
                except (ValueError, SyntaxError) as exc:
                    ctx.add("error", "unsafe_expression", f"elements[{i}].{key}", str(exc), "Use plain arithmetic.")
        if el.get("type") in {"particles", "trajectory"} and not spec.get("approximations"):
            ctx.add("warn", "approximation_missing", f"elements[{i}]", f"A {el['type']} simulation is shown without stating its approximation.",
                    "Add an 'approximations' entry that says what is simplified.")

    # Source claims, narration and timeline.
    claims = {c["id"] for c in (spec.get("source") or {}).get("claims", [])}
    if not claims:
        ctx.add("warn", "no_claims", "source.claims", "The spec cites no source claims.", "List the claims the scene teaches, with their source.")
    cue_ids, used_claims = [], set()
    for i, n in enumerate(spec["narration"]):
        path = f"narration[{i}]"
        if n.get("id") in cue_ids:
            ctx.add("error", "duplicate_id", path, f"Cue '{n.get('id')}' is used twice.", "Rename it.")
        cue_ids.append(n.get("id"))
        cited = n.get("claims") or []
        if not cited:
            ctx.add("warn", "uncited_cue", path, "This cue cites no claim.", "Cite the claim it explains, or drop the cue.")
        for c in cited:
            if c not in claims:
                ctx.add("error", "unknown_claim", f"{path}.claims", f"Claim '{c}' is not in source.claims.", "Cite an existing claim.")
            used_claims.add(c)
        levels = n.get("levels", {})
        if not isinstance(levels, dict) or not all(isinstance(text, str) for text in levels.values()):
            ctx.add("error", "malformed", f"{path}.levels", "Cue levels must map level names to narration text.", "Use an object such as {'beginner': '...'} or omit levels.")
            continue
        for level in levels:
            if level not in LEVELS:
                ctx.add("warn", "level", f"{path}.levels.{level}", f"Unknown level '{level}'.", f"Use one of {sorted(LEVELS)}.")
    for c in sorted(claims - used_claims):
        ctx.add("warn", "claim_not_taught", "source.claims", f"Claim '{c}' is listed but no cue teaches it.", "Teach it or remove it from the scene.")

    ops_per_cue = {c: [] for c in cue_ids}
    for i, op in enumerate(spec["timeline"]):
        path = f"timeline[{i}]"
        if op.get("cue") not in ops_per_cue:
            ctx.add("error", "unknown_cue", f"{path}.cue", f"Cue '{op.get('cue')}' does not exist.", "Use a narration id.")
            continue
        kind = op.get("op")
        if kind not in OPS:
            ctx.add("error", "unknown_op", f"{path}.op", f"'{kind}' is not an operation.", f"Use one of {sorted(OPS)}.")
            continue
        ops_per_cue[op["cue"]].append(kind)
        for need in OPS[kind]["needs"]:
            if need not in op:
                ctx.add("error", "missing_field", f"{path}.{need}", f"'{kind}' needs '{need}'.", f"Add '{need}'.")
        if kind == "set_role" and op.get("role") not in ROLES:
            ctx.add("error", "role", f"{path}.role", f"Unknown role '{op.get('role')}'.", f"Use one of {sorted(ROLES)}.")
        targets = op.get("targets") or ([op["target"]] if op.get("target") else [])
        if kind != "run_clock" and not targets:
            ctx.add("error", "missing_target", path, f"'{kind}' has no target.", "Name the element it acts on.")
        for j, ref in enumerate(targets):
            exists(ref, f"{path}.targets[{j}]", "target")
        if kind == "step" and op.get("state") and targets:
            el = by_id.get(targets[0].split(".")[0])
            if el and op["state"] not in _sub_ids(el):
                ctx.add("error", "dangling_reference", f"{path}.state", f"State '{op['state']}' does not exist.", "Use a declared state id.")
        if kind == "run_clock" and not spec.get("model"):
            ctx.add("error", "no_model", path, "run_clock needs a model.", "Add a model with a clock, or use a step.")
    for index, (cue, kinds) in enumerate(ops_per_cue.items()):
        if not kinds:
            ctx.add("warn", "static_cue", f"narration[{cue}]", f"Nothing on screen changes during cue '{cue}'.",
                    "Tie the cue to an operation that shows what it says (draw, step, highlight, run_clock).")
        elif index > 0 and not any(OPS[k]["explanatory"] for k in kinds):
            ctx.add("warn", "decorative_only", f"narration[{cue}]", f"Cue '{cue}' only shows or hides things.",
                    "Make the visual demonstrate the point: build it, highlight the part, or run the model.")
    shown_initially = {e["id"] for e in elements if e.get("initial") == "shown" or e.get("in") or e.get("type") in {"label"}}
    revealed = {t.split(".")[0] for op in spec["timeline"] for t in (op.get("targets") or [op.get("target")]) if t}
    for el in elements:
        if el.get("type") == "container" and (el.get("style") == "none" or set(el.get("members") or []) & revealed):
            continue
        if el["id"] not in revealed and el["id"] not in shown_initially and not el.get("in") and el.get("type") not in {"label"}:
            members = {m for e in elements for m in (e.get("members") or [])}
            if el["id"] not in members:
                ctx.add("warn", "never_shown", el["id"], f"'{el['id']}' is never revealed.", "Reveal it in a cue or remove it.")
    return ctx.issues


def summary(issues: list[Issue]) -> dict[str, int]:
    return {"errors": sum(i.severity == "error" for i in issues), "warnings": sum(i.severity == "warn" for i in issues)}


def narration_times(spec: dict, level: str | None = None) -> list[float]:
    """Seconds per cue, estimated the same way as the prototype runtime (2.4 words per second, 3 s minimum)."""
    out = []
    for n in spec["narration"]:
        text = (n.get("levels") or {}).get(level or "", n["text"])
        out.append(max(n.get("min_seconds", 3), len(text.split()) / WORDS_PER_SECOND) + n.get("pause", 0.7))
    return out
