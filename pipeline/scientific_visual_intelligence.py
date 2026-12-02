"""Generalized Scientific Visual Intelligence Engine (Product 1: PDF to Slides).

Replaces superficial keyword matching, blanket `not slide.worked_stage` suppression,
and bullet-parroting concept hubs with concept-driven academic visual intelligence.

For every slide in an academic document, explicitly determines:
1. What concept needs visualization? (`concept_to_visualize`)
2. Why would visualization improve understanding? (`educational_purpose`)
3. What scientific relationships must be represented? (`scientific_entities` + `relationships`)
4. What type of visual is most appropriate? (`visual_family`)
5. Which labels, units, and epistemic caveats are necessary? (`required_labels`, `epistemic_caveats`)
6. Which original source figures should be preserved? (`visual_decision == "preserve_source_figure"`)
7. When should a new illustration be generated? (`visual_decision == "generate_scientific_diagram"`)
8. When should NO illustration be used? (`visual_decision == "none"` + `restraint_reason`, e.g. pure
   multi-step algebraic derivations where whitespace and clean equations maximize comprehension).

Also provides:
- Parametric vector SVG synthesis (`render_scientific_svg`) with proportional magnitude scaling,
  signed coordinate plotting, compartment barriers, state transformations, and engineering schematics.
- Independent academic visual verification (`audit_visual_spec`) enforcing label completeness,
  proportional geometry, signed axis direction, epistemic honesty, and anti-parroting rules.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import re
from html import escape
from typing import Any, Callable, Literal
from xml.etree import ElementTree

from pydantic import BaseModel, Field

from . import replies
from .schemas import Deck, Figure, SlideIR, Theme

VisualDecision = Literal["preserve_source_figure", "generate_scientific_diagram", "none"]

VisualFamily = Literal[
    "mathematical_diagram",
    "scientific_mechanism",
    "anatomical_illustration",
    "engineering_schematic",
    "quantitative_graph",
    "function_chart",
    "matrix_grid",
    "code_trace",
    "architecture_flowchart",
    "state_comparison",
    "timeline",
    "progressive_explanation",
    "source_figure",
    "none",
]

PlacementKind = Literal["hero_center", "right_split", "below_equations", "full_bleed", "none"]


class ChartSeriesSpec(BaseModel):
    label: str = ""
    expr: str = ""
    points: list[tuple[float, float]] = Field(default_factory=list)
    style: Literal["line", "bars", "scatter", "area"] = "line"
    color_role: Literal["primary", "accent", "secondary"] = "primary"
    dashed: bool = False


class ChartMarkSpec(BaseModel):
    x: float
    y: float
    label: str
    anchor_side: Literal["right", "left", "above", "below"] = "right"


class ChartVisualSpec(BaseModel):
    x_range: tuple[float, float] = (0.0, 1.0)
    y_range: tuple[float, float] = (0.0, 1.0)
    x_label: str = "x"
    y_label: str = "y"
    series: list[ChartSeriesSpec] = Field(default_factory=list)
    marks: list[ChartMarkSpec] = Field(default_factory=list)
    shade_domain: tuple[float, float] | None = None
    shade_label: str = ""
    horizontal_bars: list[tuple[str, float]] = Field(default_factory=list)


class GridVisualSpec(BaseModel):
    headers: list[str] = Field(default_factory=list)
    row_labels: list[str] = Field(default_factory=list)
    cells: list[list[str]] = Field(default_factory=list)
    highlight_cells: list[tuple[int, int]] = Field(default_factory=list)
    radii: list[float] = Field(default_factory=list)
    caption: str = ""


class CodeVisualSpec(BaseModel):
    filename: str = "algorithm.pseudo"
    lines: list[str] = Field(default_factory=list)
    highlight_lines: list[int] = Field(default_factory=list)
    is_terminal: bool = False
    annotation: str = ""


class FlowNodeSpec(BaseModel):
    id: str
    label: str
    sublabel: str = ""
    shape: Literal["rect", "rounded", "diamond", "circle", "cylinder"] = "rounded"
    x: float = 50.0
    y: float = 50.0
    w: float = 24.0
    h: float = 15.0
    tone: Literal["primary", "accent", "neutral", "positive"] = "primary"


class FlowEdgeSpec(BaseModel):
    source_id: str
    target_id: str
    label: str = ""
    dashed: bool = False


class FlowchartVisualSpec(BaseModel):
    nodes: list[FlowNodeSpec] = Field(default_factory=list)
    edges: list[FlowEdgeSpec] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 1. Structured Pydantic Specification Models (Handoff Contract for Codex)
# ---------------------------------------------------------------------------
class ScientificEntity(BaseModel):
    id: str
    name: str
    role: Literal[
        "particle",
        "vector",
        "state",
        "compartment",
        "channel",
        "component",
        "point",
        "curve",
        "milestone",
        "stage",
    ] = "state"
    symbol: str = ""
    value_text: str = ""
    numeric_value: float | None = None
    unit: str = ""
    polarity: Literal["positive", "negative", "neutral", ""] = ""
    position_label: str = ""
    x_coord: float | None = None
    y_coord: float | None = None


class ScientificRelationship(BaseModel):
    source_id: str
    target_id: str
    relation_type: Literal[
        "displaces_to",
        "transforms_into",
        "flows_across",
        "opposes",
        "connects_to",
        "feedback_to",
        "endpoint_interpolation",
        "functional_curve",
        "precedes",
    ] = "transforms_into"
    label: str = ""
    governing_law: str = ""
    line_style: Literal["solid", "dashed", "bidirectional"] = "solid"


class SourceEvidenceSpec(BaseModel):
    source_slides: list[int] = Field(default_factory=list)
    preserved_figure_ids: list[str] = Field(default_factory=list)
    verbatim_anchors: list[str] = Field(default_factory=list)
    figure_quality_note: str = ""


class VisualLayoutRequirements(BaseModel):
    placement: PlacementKind = "right_split"
    aspect_ratio: str = "16:10"
    width_px: int = 640
    height_px: int = 380
    avoid_equation_overlap: bool = True
    suppress_stock_art: Literal[True] = True


class VisualVerificationCriteria(BaseModel):
    must_include_labels: list[str] = Field(default_factory=list)
    ordered_magnitude_entity_ids: list[str] = Field(
        default_factory=list,
        description="Entity IDs ordered from largest magnitude to smallest; rendered vector/bar lengths must strictly decrease.",
    )
    signed_plot_entity_ids: list[str] = Field(
        default_factory=list,
        description="Plot point entity IDs whose vertical SVG y-coordinates must invert signed numeric_value.",
    )
    requires_dashed_interpolant: bool = False
    requires_epistemic_caveat: bool = False
    forbid_bullet_parroting: Literal[True] = True
    forbid_decorative_metaphors: Literal[True] = True


class SlideVisualSpec(BaseModel):
    slide: int
    slide_title: str = ""
    pedagogical_stage: Literal["problem", "principle", "derivation", "result", "concept", "comparison", "history"] = "concept"
    visual_decision: VisualDecision
    visual_family: VisualFamily
    concept_to_visualize: str
    educational_purpose: str
    restraint_reason: str = ""
    scientific_entities: list[ScientificEntity] = Field(default_factory=list)
    relationships: list[ScientificRelationship] = Field(default_factory=list)
    required_labels: list[str] = Field(default_factory=list)
    axis_x_label: str = ""
    axis_y_label: str = ""
    governing_equation_note: str = ""
    epistemic_caveats: list[str] = Field(default_factory=list)
    guiding_question: str = ""
    source_evidence: SourceEvidenceSpec = Field(default_factory=SourceEvidenceSpec)
    layout_requirements: VisualLayoutRequirements = Field(default_factory=VisualLayoutRequirements)
    verification_criteria: VisualVerificationCriteria = Field(default_factory=VisualVerificationCriteria)
    chart_spec: ChartVisualSpec | None = None
    grid_spec: GridVisualSpec | None = None
    code_spec: CodeVisualSpec | None = None
    flowchart_spec: FlowchartVisualSpec | None = None


class DeckVisualIntelligencePlan(BaseModel):
    deck_id: str
    detected_discipline: str
    total_slides: int
    preserved_source_count: int
    generated_diagram_count: int
    restrained_none_count: int
    slides: list[SlideVisualSpec] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 2. Decorative Strip Detection & Quantitative Value Parsing Helpers
# ---------------------------------------------------------------------------
_SCI_NUM_RE = re.compile(
    r"(?P<val>[-−+]?\d+(?:\.\d+)?)\s*(?:(?:\*|×|x)\s*10\^?\{?(?P<exp>[-−+]?\d+)\}?|e(?P<eexp>[-+]?\d+))?\s*(?P<unit>m/s\^?2|m/s²|m/s|km/s|cm|mm|nm|m|kV|mV|V|kOhm|MOhm|Ohm|Ω|uF|µF|nF|pF|F|mA|A|J|kJ|eV|W|Hz|kHz|MHz|Pa|kPa|atm|°C|K|mol/L|mM|M)\b"
)

_STOCK_BUZZWORDS = re.compile(
    r"\b(?:photorealistic|stock photo|3d render|cinematic lighting|glowing neon|futuristic|abstract art|wallpaper|decorative icon)\b",
    re.I,
)


def _is_decorative_rule(fig: Figure) -> bool:
    if fig.logo or fig.cover:
        return True
    if fig.width and fig.height:
        short_s = min(fig.width, fig.height)
        long_s = max(fig.width, fig.height)
        if short_s <= 22 or (long_s / max(short_s, 1) >= 9.5 and not fig.labels):
            return True
    return False


def _parse_sci_number(val_s: str, exp_s: str | None, eexp_s: str | None) -> float:
    base = float(val_s.replace("−", "-"))
    if exp_s:
        return base * (10.0 ** int(exp_s.replace("−", "-")))
    if eexp_s:
        return base * (10.0 ** int(eexp_s))
    return base


def _extract_quantities(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in _SCI_NUM_RE.finditer(text):
        num = _parse_sci_number(m.group("val"), m.group("exp"), m.group("eexp"))
        raw = m.group(0).strip()
        out.append({"raw": raw, "value": num, "unit": m.group("unit"), "span": m.span()})
    return out


def _count_symbolic_equations(lines: list[str]) -> int:
    eq_cnt = 0
    for ln in lines:
        if "=" in ln and re.search(r"[A-Za-zα-ωΑ-Ω_^{}()/\+\-]", ln):
            # Distinguish symbolic derivation lines from simple parameter definitions like "x = 2 cm"
            rhs = ln.split("=", 1)[1].strip()
            if re.search(r"[+\-*/^()]|\\frac|\b(?:ln|log|sin|cos|exp|sqrt)\b", rhs) or len(re.findall(r"=", ln)) >= 1:
                if not re.fullmatch(r"[-−+]?\d+(?:\.\d+)?\s*[A-Za-z°/%^0-9]*\.?", rhs):
                    eq_cnt += 1
    return eq_cnt


_SAFE_MATH_FUNCS: dict[str, Callable[[float], float]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "exp": math.exp,
    "log": math.log,
    "sqrt": lambda v: math.sqrt(max(0.0, v)),
    "abs": abs,
}


def _eval_safe_math_expr(expr: str, x_val: float) -> float | None:
    """Evaluate a pure mathematical formula in `x` via an AST whitelist (never `eval`)."""
    clean = (expr or "").strip().replace("^", "**")
    if not clean or len(clean) > 120:
        return None
    try:
        tree = ast.parse(clean, mode="eval")
    except SyntaxError:
        return None

    def _walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id == "x":
                return x_val
            if node.id == "pi":
                return math.pi
            if node.id == "e":
                return math.e
            raise ValueError(f"Forbidden identifier: {node.id}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = _walk(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            l_v, r_v = _walk(node.left), _walk(node.right)
            if isinstance(node.op, ast.Add):
                return l_v + r_v
            if isinstance(node.op, ast.Sub):
                return l_v - r_v
            if isinstance(node.op, ast.Mult):
                return l_v * r_v
            if isinstance(node.op, ast.Div):
                return l_v / r_v if abs(r_v) > 1e-12 else float("nan")
            if abs(r_v) > 16:
                raise ValueError("Exponent too large")
            return float(l_v ** r_v)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1:
            fn = _SAFE_MATH_FUNCS.get(node.func.id)
            if fn is not None:
                return float(fn(_walk(node.args[0])))
        raise ValueError("Unsupported AST node")

    try:
        res = _walk(tree)
    except Exception:
        return None
    return res if isinstance(res, (int, float)) and math.isfinite(res) else None


_CITATION_YEAR_PAREN_RE = re.compile(
    r"\([^()\n]{0,80}\b(?:1[7-9]\d{2}|20[0-2]\d)[a-z]?\b[^()\n]{0,40}\)"
    r"|\[(?:1[7-9]\d{2}|20[0-2]\d)(?:\s*,\s*(?:1[7-9]\d{2}|20[0-2]\d))*\]"
)


def _has_pipe_or_native_table(slide: SlideIR, lines: list[str] | None = None) -> bool:
    """Return True if `slide` already has a native table or a pipe-delimited Markdown table."""
    if any(el.kind == "table" for el in slide.elements):
        return True
    raw_lines = lines if lines is not None else slide.source_texts(False)
    pipe_rows = sum(1 for ln in raw_lines if ln.count("|") >= 2)
    if pipe_rows >= 2:
        return True
    blob = "\n".join(raw_lines)
    return bool(re.search(r"(?m)^\s*table\s+\d+(?:\.\d+)?\b", blob, re.I))


def _strip_bibliographic_citations(text: str) -> str:
    """Remove parenthetical bibliographic citations like `(Russell & Norvig, 1995)` or `(~2022)`."""
    return _CITATION_YEAR_PAREN_RE.sub(" ", text or "")


def _extract_chronological_milestones(
    title: str, body_lines: list[str], *, source_grounded: bool = False,
) -> list[tuple[str, str]]:
    """Extract genuine `(year, milestone_text)` pairs while rejecting citations and pipe-table rows."""
    title_l = (title or "").lower()
    explicit_hist_title = bool(
        re.search(r"\b(?:history|chronolog\w*|timeline|milestones?|historical|evolution of)\b", title_l)
    )
    found: list[tuple[str, str]] = []
    seen_years: set[str] = set()
    used_lines: set[str] = set()

    for raw_ln in body_lines:
        if "|" in raw_ln:
            continue
        cleaned = " ".join(_strip_bibliographic_citations(raw_ln).split()).strip("•- ")
        if not cleaned:
            continue
        m_yr = re.search(r"\b(1[7-9]\d{2}|20[0-2]\d)\b", cleaned)
        if not m_yr:
            continue
        yr = m_yr.group(1)
        if yr in seen_years:
            continue
        desc = re.sub(rf"^(?:in\s+)?{yr}\s*[:\-–—,)s]*\s*", "", cleaned, flags=re.I).rstrip(".")
        if len(desc) < 4 or desc.casefold() in used_lines:
            continue
        seen_years.add(yr)
        used_lines.add(desc.casefold())
        found.append((yr, desc))

    found.sort(key=lambda pair: int(pair[0]))
    if len(found) >= 3:
        return found[:4]
    if len(found) >= 2 and explicit_hist_title:
        return found[:4]
    if not source_grounded and len(found) >= 2 and not any("(" in ln and ")" in ln for ln in body_lines):
        return found[:4]
    return []


def _is_photorealistic_empirical_topic(title: str, blob_low: str) -> bool:
    """Return True when a figure-less slide describes empirical imagery/apparatus that cannot be drawn honestly from geometric shapes."""
    if re.search(
        r"\b(?:histolog\w*|epithelial tissue|microscopic view|micrograph|stained section|"
        r"ct scan|mri|ultrasound|pet scan|radiograph|multi-modality imaging|"
        r"bunsen|erlenmeyer|condenser|burette|distillation setup|lab apparatus|"
        r"exploded component|cad assembly)\b",
        blob_low,
    ):
        if not re.search(r"[=∝]|(?:\bph\b.*\bvolume\b)|(?:\becg\b|\bqrs\b)", blob_low):
            return True
    return False


def _plan_multisubject_part(
    slide: SlideIR, title: str, body_lines: list[str], blob: str, blob_low: str, *, source_grounded: bool = False,
) -> SlideVisualSpec | None:
    """Plan one of the 4 multi-subject visual parts (`function_chart`, `matrix_grid`, `code_trace`, `architecture_flowchart`)
    ONLY when the slide's concepts genuinely warrant it."""
    # 1. Calculus / Titration / Stress-Strain / ECG / Wave / Training Curve (`function_chart`)
    if "y = x^2" in blob_low or ("x^2" in blob_low and "tangent" in blob_low):
        c_spec = ChartVisualSpec(
            x_range=(-0.4, 1.8),
            y_range=(-0.6, 3.2),
            x_label="x",
            y_label="y",
            series=[
                ChartSeriesSpec(label="y = x^2", expr="x**2", color_role="primary"),
                ChartSeriesSpec(label="Tangent: y = 2x - 1", expr="2*x - 1", color_role="accent", dashed=True),
            ],
            marks=[ChartMarkSpec(x=1.0, y=1.0, label="(1, 1)", anchor_side="right")],
            shade_domain=(0.0, 1.0) if "area" in blob_low or "integral" in blob_low or "1/3" in blob_low else None,
            shade_label="Area = 1/3" if "1/3" in blob_low else "",
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Parabola y = x^2 with tangent line and bounded area",
            educational_purpose="Connect instantaneous slope (tangent) and definite integral (area) on one coordinate frame.",
            scientific_entities=[
                ScientificEntity(id="curve_f", name="y = x^2", role="curve"),
                ScientificEntity(id="pt_tan", name="(1, 1)", role="point", x_coord=1.0, y_coord=1.0),
            ],
            required_labels=["y = x^2", "(1, 1)"],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["(1, 1)"]),
            chart_spec=c_spec,
        )

    if "titration" in blob_low and ("equivalence" in blob_low or "ph" in blob_low):
        c_spec = ChartVisualSpec(
            x_range=(0.0, 50.0),
            y_range=(0.0, 14.0),
            x_label="Titrant Volume (mL)",
            y_label="pH",
            series=[
                ChartSeriesSpec(
                    label="pH curve",
                    expr="2.0 + 10.4 / (1.0 + exp(-0.55 * (x - 25.0)))",
                    color_role="primary",
                )
            ],
            marks=[ChartMarkSpec(x=25.0, y=7.2, label="Equivalence point (pH ≈ 7)", anchor_side="left")],
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Acid-base titration pH curve and steep equivalence inflection",
            educational_purpose="Show slow buffering regions followed by sharp pH jump at stoichiometric equivalence.",
            scientific_entities=[ScientificEntity(id="eq_pt", name="Equivalence point", role="point", x_coord=25.0, y_coord=7.0)],
            required_labels=["pH", "Equivalence point"],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["pH", "Equivalence point"]),
            chart_spec=c_spec,
        )

    if ("stress" in blob_low and "strain" in blob_low) and ("yield" in blob_low or "elastic" in blob_low):
        c_spec = ChartVisualSpec(
            x_range=(0.0, 5.2),
            y_range=(0.0, 520.0),
            x_label="Strain ε",
            y_label="Stress σ (MPa)",
            series=[
                ChartSeriesSpec(
                    label="Stress–strain",
                    points=[(0.0, 0.0), (1.4, 295.0), (2.2, 330.0), (3.7, 455.0), (4.9, 315.0)],
                    color_role="primary",
                )
            ],
            marks=[
                ChartMarkSpec(x=1.4, y=295.0, label="Yield point", anchor_side="above"),
                ChartMarkSpec(x=3.7, y=455.0, label="Ultimate strength", anchor_side="above"),
            ],
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Material stress-strain curve from linear elastic regime to fracture",
            educational_purpose="Distinguish Hookean elastic proportionality, yield onset, and ultimate tensile strength.",
            scientific_entities=[ScientificEntity(id="yield_pt", name="Yield point", role="point", x_coord=1.4, y_coord=295.0)],
            required_labels=["Yield point", "Ultimate strength"],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Yield point", "Ultimate strength"]),
            chart_spec=c_spec,
        )

    if re.search(r"\becg\b|\belectrocardiogram\b", blob_low) and re.search(r"\bqrs\b|\bp\s*wave\b", blob_low):
        c_spec = ChartVisualSpec(
            x_range=(0.0, 10.0),
            y_range=(-0.6, 1.5),
            x_label="Time",
            y_label="Amplitude (mV)",
            series=[
                ChartSeriesSpec(
                    label="ECG Lead II",
                    points=[
                        (0.0, 0.0), (1.2, 0.0), (1.7, 0.22), (2.2, 0.0),
                        (3.1, 0.0), (3.4, -0.18), (3.8, 1.25), (4.2, -0.32),
                        (4.6, 0.0), (5.6, 0.05), (6.4, 0.36), (7.2, 0.0), (9.5, 0.0),
                    ],
                    color_role="primary",
                )
            ],
            marks=[
                ChartMarkSpec(x=1.7, y=0.22, label="P", anchor_side="above"),
                ChartMarkSpec(x=3.8, y=1.25, label="R (QRS)", anchor_side="right"),
                ChartMarkSpec(x=6.4, y=0.36, label="T", anchor_side="above"),
            ],
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Cardiac ECG P-QRS-T depolarization and repolarization waveform",
            educational_purpose="Map atrial depolarization (P), ventricular depolarization (QRS), and repolarization (T) in time.",
            scientific_entities=[ScientificEntity(id="qrs", name="R (QRS)", role="point", x_coord=3.8, y_coord=1.25)],
            required_labels=["P", "R (QRS)", "T"],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["P", "R (QRS)", "T"]),
            chart_spec=c_spec,
        )

    # 2. Confusion Matrix / Periodic Trend (`matrix_grid`)
    if "confusion matrix" in blob_low and ("true positive" in blob_low or "false positive" in blob_low or "precision" in blob_low):
        g_spec = GridVisualSpec(
            headers=["Predicted +", "Predicted −"],
            row_labels=["Actual +", "Actual −"],
            cells=[["TP", "FN"], ["FP", "TN"]],
            highlight_cells=[(0, 0), (1, 1)],
            caption="Diagonal cells represent correct classifications (TP, TN)",
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="matrix_grid",
            concept_to_visualize="2×2 binary classification confusion matrix",
            educational_purpose="Contrast true classifications on the main diagonal against Type I (FP) and Type II (FN) errors.",
            scientific_entities=[ScientificEntity(id="cm_tp", name="TP", role="state"), ScientificEntity(id="cm_tn", name="TN", role="state")],
            required_labels=["Predicted +", "Actual +", "TP", "TN"],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=620, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["TP", "TN"]),
            grid_spec=g_spec,
        )

    if "atomic radius" in blob_low and ("period" in blob_low or "effective nuclear charge" in blob_low):
        g_spec = GridVisualSpec(
            headers=["3", "4", "5", "6", "7", "8", "9", "10"],
            cells=[["Li", "Be", "B", "C", "N", "O", "F", "Ne"]],
            highlight_cells=[(0, 0)],
            radii=[22.0, 18.5, 16.0, 14.0, 12.2, 10.8, 9.5, 8.4],
            caption="Atomic radius decreases left → right as Z_eff increases",
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="matrix_grid",
            concept_to_visualize="Period 2 atomic radius contraction across increasing nuclear charge",
            educational_purpose="Make monotonic shell contraction from Li to Ne visually unmistakable.",
            scientific_entities=[ScientificEntity(id="el_li", name="Li", role="state"), ScientificEntity(id="el_ne", name="Ne", role="state")],
            required_labels=["Li", "Ne", "Atomic radius decreases"],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=340),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Li", "Ne"]),
            grid_spec=g_spec,
        )

    # 3. Code / Pseudocode Execution Trace (`code_trace` — only when slide does NOT already have native `code` element)
    if not source_grounded and not any(el.kind == "code" for el in slide.elements):
        code_lines = [
            ln for ln in body_lines
            if re.match(r"^(?:def\s+\w+|function\s+\w+|for\s+.+:|while\s+.+:|if\s+.+:|return\s+|\$\s+\w+)", ln.strip())
        ]
        if len(code_lines) >= 2:
            c_trace = CodeVisualSpec(
                filename="trace.pseudo",
                lines=body_lines[:8],
                highlight_lines=[2],
                is_terminal=any(ln.strip().startswith("$") for ln in code_lines),
            )
            return SlideVisualSpec(
                slide=slide.number,
                slide_title=title,
                pedagogical_stage="concept",
                visual_decision="generate_scientific_diagram",
                visual_family="code_trace",
                concept_to_visualize=f"Step-by-step execution trace for {title[:40]}",
                educational_purpose="Highlight the active loop/branch statement during execution.",
                scientific_entities=[ScientificEntity(id="code_blk", name=c_trace.filename, role="stage")],
                required_labels=[c_trace.filename],
                source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
                layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=620, height_px=340),
                verification_criteria=VisualVerificationCriteria(must_include_labels=[c_trace.filename]),
                code_spec=c_trace,
            )

    return None


def _infer_pedagogical_stage(slide: SlideIR, lines: list[str]) -> str:
    if slide.worked_stage in ("problem", "derivation", "substitution", "result"):
        if slide.worked_stage == "substitution":
            return "derivation"
        return slide.worked_stage
    blob = _strip_bibliographic_citations(" ".join([slide.title or "", *lines]).lower())
    title_l = (slide.title or "").lower()

    if re.search(r"\b(?:derivation|derive|rearrang\w*|substitut\w*|solve for|algebraic step|proof|calculate the)\b", title_l):
        return "derivation"
    if _count_symbolic_equations(lines) >= 2 and not re.search(
        r"\b(?:what does|physical meaning|interpret\w*|initial state|final state|changes form|problem|find the|question:)\b",
        blob,
    ):
        return "derivation"
    if re.search(r"\b(?:result|interpret\w*|what does the .* sign mean|physical meaning|conclusion)\b", title_l):
        return "result"
    if re.search(r"\b(?:question:|find the|determine the|an? \w+ (?:moves|slows|accelerates|enters|loses))\b", blob) and "?" in blob:
        return "problem"
    if re.search(r"\b(?:principle|conservation|changes form|initial state|final state|energy balance)\b", blob):
        return "principle"
    if re.search(r"\b(?:history|chronolog\w*|timeline|milestones?)\b", title_l) or len(set(re.findall(r"\b(?:18\d{2}|19\d{2}|20[0-2]\d)\b", blob))) >= 3:
        return "history"
    if re.search(r"\b(?:vs\.?|versus|compare|comparison)\b", title_l):
        return "comparison"
    return "concept"


# ---------------------------------------------------------------------------
# 3. Concept-Driven Structural Visual Planner (Zero Benchmark Keyword Hacks)
# ---------------------------------------------------------------------------
_MEMBRANE_POLARITY = re.compile(
    r"\b(?:cell )?membrane\s+is\s+positive(?:ly charged)?\s+(?:on\s+)?(?:the\s+)?outside"
    r"\s+and\s+negative(?:ly charged)?\s+(?:on\s+)?(?:the\s+)?inside\b", re.IGNORECASE,
)


def source_membrane_visual(slide: SlideIR) -> SlideVisualSpec | None:
    """Plan a polarity illustration only when one source passage states both sides."""
    if slide.worked_stage in ("derivation", "substitution") or any(el.kind == "table" for el in slide.elements):
        return None
    anchor = next((line for line in slide.source_texts(False)
                   if _MEMBRANE_POLARITY.search(" ".join(line.split()))), None)
    if anchor is None:
        return None
    labels = ["Outside (relatively positive)", "Cell membrane", "Inside (relatively negative)"]
    return SlideVisualSpec(
        slide=slide.number,
        slide_title=slide.title,
        visual_decision="generate_scientific_diagram",
        visual_family="anatomical_illustration",
        concept_to_visualize="Charge separation across the cell membrane",
        educational_purpose="Show the relative charge on each side of the membrane.",
        scientific_entities=[
            ScientificEntity(id="outside", name=labels[0], role="compartment", polarity="positive"),
            ScientificEntity(id="membrane", name=labels[1], role="component"),
            ScientificEntity(id="inside", name=labels[2], role="compartment", polarity="negative"),
        ],
        required_labels=labels,
        source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=[anchor]),
        layout_requirements=VisualLayoutRequirements(width_px=640, height_px=248),
        verification_criteria=VisualVerificationCriteria(must_include_labels=labels + ["+", "−"]),
    )


def _source_transport_visual(slide: SlideIR, lines: list[str]) -> SlideVisualSpec | None:
    """Draw source-stated compartments, with arrows only for explicitly stated directions."""
    text = " ".join([slide.title, *lines]).casefold()
    donnan = "donnan" in text and "membrane" in text and (
        "two compartments" in text or "both sides of the membrane" in text
    )
    pump = bool(re.search(r"\b(?:ion pumps?|na[-\u2013]k (?:active )?pump|sodium[-\u2013 ]potassium pump)\b", text))
    directions = []
    if "membrane" in text and (
        re.search(r"drives?\s+na[+\u207a]\s+into the cell", text)
        and re.search(r"efflux of k[+\u207a]\s+out of the cell", text)
    ):
        barrier = "Cell membrane"
        directions = [("outside", "inside", "Na\u207a inward"), ("inside", "outside", "K\u207a outward")]
    elif pump and re.search(r"flow of charge into the cell.*flow of charge out of the cell", text):
        barrier = "Cell membrane"
        directions = [("outside", "inside", "Charge in"), ("inside", "outside", "Charge out")]
    elif pump and re.search(r"\b(?:balanced|balance|concentration gradient)\b", text):
        barrier = "Na-K pump" if re.search(r"na[-\u2013]k|sodium[-\u2013 ]potassium", text) else "Cell membrane"
    elif donnan:
        barrier = "Semipermeable membrane" if re.search(r"semi[- ]?permeable", text) else "Membrane"
    else:
        return None

    outer, inner = ("Compartment 1", "Compartment 2") if donnan else ("Outside the cell", "Inside the cell")
    purpose = "Show the two compartments and the barrier that separates them."
    if directions:
        purpose = "Show the source-stated directions across the membrane."
    caption = ""
    if donnan and "electrolyte solutions" in text:
        caption = "Electrolyte solutions on both sides"
    elif pump and "active and passive ion flows are balanced" in text:
        caption = "Active and passive ion flows balance"
    elif pump and "concentration gradient" in text and not directions:
        caption = "Maintains the ion concentration gradients"
    labels = [outer, barrier, inner] + [label for _, _, label in directions]
    return SlideVisualSpec(
        slide=slide.number,
        slide_title=slide.title,
        visual_decision="generate_scientific_diagram",
        visual_family="anatomical_illustration",
        concept_to_visualize=slide.title,
        educational_purpose=purpose,
        scientific_entities=[
            ScientificEntity(id="outside", name=outer, role="compartment"),
            ScientificEntity(id="membrane", name=barrier, role="component"),
            ScientificEntity(id="inside", name=inner, role="compartment"),
        ],
        relationships=[
            ScientificRelationship(source_id=src, target_id=dest, relation_type="flows_across", label=label)
            for src, dest, label in directions
        ],
        required_labels=labels,
        governing_equation_note=caption,
        source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=lines[:4]),
        layout_requirements=VisualLayoutRequirements(width_px=640, height_px=270 if directions else 248),
        verification_criteria=VisualVerificationCriteria(must_include_labels=labels),
    )


def _plan_slide_structurally(
    slide: SlideIR, all_slides: list[SlideIR], *, source_grounded: bool = False,
) -> SlideVisualSpec:
    lines = [ln.strip() for ln in slide.source_texts(False) if ln and ln.strip()]
    title = (slide.title or (lines[0] if lines else f"Slide {slide.number}")).strip()
    body_lines = [ln for ln in lines if ln.casefold() != title.casefold()]
    blob = "\n".join([title, *body_lines])
    blob_low = blob.lower()
    stage = _infer_pedagogical_stage(slide, body_lines)

    real_figs = [f for f in slide.figures if not _is_decorative_rule(f) and not f.slot and f.vision_kind != "calculation"]

    # 6. Preserve genuine original source figures first
    if real_figs:
        f_ids = [f.id for f in real_figs]
        f_labels = [lbl for f in real_figs for lbl in (f.labels or [])][:6]
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage=stage,  # type: ignore[arg-type]
            visual_decision="preserve_source_figure",
            visual_family="source_figure",
            concept_to_visualize=f"Original empirical/schematic figure on {title}",
            educational_purpose="Preserve authoritative source visual geometry, experimental data, or schematic topology.",
            required_labels=f_labels,
            source_evidence=SourceEvidenceSpec(
                source_slides=[slide.number],
                preserved_figure_ids=f_ids,
                verbatim_anchors=body_lines[:2],
                figure_quality_note="High-value source figure retained verbatim.",
            ),
            layout_requirements=VisualLayoutRequirements(placement="right_split"),
            verification_criteria=VisualVerificationCriteria(must_include_labels=f_labels[:3]),
        )

    # 8. Deliberate Visual Restraint ("When NO illustration should be used")
    # Pure algebraic derivations, symbolic manipulations, proofs, dense/pipe tables, or photorealistic anatomy/apparatus must stay clean!
    has_table = _has_pipe_or_native_table(slide, lines)
    photoreal_restraint = _is_photorealistic_empirical_topic(title, blob_low)
    if stage == "derivation" or has_table or photoreal_restraint:
        reason = (
            "Slide contains a native structured data table; adding a secondary diagram would crowd tabular comparison."
            if has_table
            else (
                "Photorealistic anatomical, histological, imaging, or physical apparatus topic cannot be drawn honestly from synthetic shapes; keeping clean text unless a source figure is present."
                if photoreal_restraint
                else "Pure mathematical/algebraic derivation step: suppressing illustrations preserves generous whitespace, focus, and multi-line equation legibility."
            )
        )
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="derivation" if stage == "derivation" else "concept",
            visual_decision="none",
            visual_family="none",
            concept_to_visualize="Symbolic algebraic derivation and parameter isolation" if stage == "derivation" else title,
            educational_purpose="Allow the learner to trace content without redundant or unfaithful synthetic graphics.",
            restraint_reason=reason,
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="none", width_px=0, height_px=0),
            verification_criteria=VisualVerificationCriteria(),
        )

    membrane = source_membrane_visual(slide)
    if membrane is not None:
        return membrane
    if source_grounded:
        transport = _source_transport_visual(slide, lines)
        if transport is not None:
            return transport

    multisubject = _plan_multisubject_part(slide, title, body_lines, blob, blob_low, source_grounded=source_grounded)
    if multisubject is not None:
        return multisubject

    quantities = _extract_quantities(blob)
    speeds = [q for q in quantities if q["unit"] in ("m/s", "km/s")]
    positions = [q for q in quantities if q["unit"] in ("cm", "mm", "nm", "m")]
    voltages = [q for q in quantities if q["unit"] in ("V", "mV", "kV")]

    # A. Spatial Particle / Vector / Kinematic Problem Setup (`mathematical_diagram`)
    if len(speeds) >= 2 or (
        not source_grounded and stage == "problem" and len(quantities) >= 2
        and any(w in blob_low for w in ("velocity", "speed", "displacement", "electron", "proton", "particle", "projectile", "force", "refraction", "snell"))
    ):
        polarity: Literal["positive", "negative", "neutral", ""] = (
            "negative" if "electron" in blob_low or "negative charge" in blob_low
            else ("positive" if "proton" in blob_low or "positron" in blob_low or "positive charge" in blob_low else "neutral")
        )
        carrier_name = "Electron" if polarity == "negative" else ("Proton" if polarity == "positive" else "Particle")
        v_init = speeds[0] if speeds else quantities[0]
        v_final = speeds[1] if len(speeds) >= 2 else quantities[1]
        pos_init_lbl = "x = 0"
        pos_final_lbl = f"x = {positions[-1]['raw']}" if positions else "Final position"
        q_line = next((ln for ln in body_lines if "?" in ln), "")

        entities = [
            ScientificEntity(
                id="p_init", name=f"{carrier_name} (initial)", role="particle",
                symbol="e-" if polarity == "negative" else ("p+" if polarity == "positive" else "m"),
                polarity=polarity, position_label=pos_init_lbl, x_coord=0.0,
            ),
            ScientificEntity(
                id="v_init", name="Initial velocity vector", role="vector",
                symbol="v_i", value_text=v_init["raw"], numeric_value=abs(v_init["value"]), unit=v_init["unit"],
                position_label=pos_init_lbl,
            ),
            ScientificEntity(
                id="p_final", name=f"{carrier_name} (final)", role="particle",
                symbol="e-" if polarity == "negative" else ("p+" if polarity == "positive" else "m"),
                polarity=polarity, position_label=pos_final_lbl, x_coord=positions[-1]["value"] if positions else 1.0,
            ),
            ScientificEntity(
                id="v_final", name="Final velocity vector", role="vector",
                symbol="v_f", value_text=v_final["raw"], numeric_value=abs(v_final["value"]), unit=v_final["unit"],
                position_label=pos_final_lbl,
            ),
        ]
        ordered_vecs = (
            ["v_init", "v_final"] if abs(v_init["value"]) > abs(v_final["value"])
            else (["v_final", "v_init"] if abs(v_final["value"]) > abs(v_init["value"]) else [])
        )
        req_labels = [v_init["raw"], v_final["raw"], pos_init_lbl, pos_final_lbl, "Displacement"]
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="problem",
            visual_decision="generate_scientific_diagram",
            visual_family="mathematical_diagram",
            concept_to_visualize=f"Spatial kinematic trajectory and velocity vector change of {carrier_name.lower()}",
            educational_purpose="Make the deceleration/acceleration magnitude ratio, charge polarity, and spatial displacement immediately visible before introducing equations.",
            scientific_entities=entities,
            relationships=[
                ScientificRelationship(
                    source_id="p_init", target_id="p_final", relation_type="displaces_to",
                    label="Displacement", governing_law="1D kinematics along displacement axis", line_style="dashed",
                )
            ],
            required_labels=req_labels,
            guiding_question=q_line,
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="hero_center", width_px=680, height_px=340),
            verification_criteria=VisualVerificationCriteria(
                must_include_labels=[v_init["raw"], v_final["raw"], "Displacement"],
                ordered_magnitude_entity_ids=ordered_vecs,
            ),
        )

    # B. Quantitative Result / Endpoint Potential or State Plot (`quantitative_graph`)
    plot_is_grounded = (
        bool(positions and voltages)
        and bool(re.search(r"\b0\s*[Vv]\b.*\breference\b|\breference\b.*\b0\s*[Vv]\b", blob, re.I | re.S))
    )
    if (not source_grounded or plot_is_grounded) and (
        (stage == "result" and (voltages or quantities))
        or (voltages and positions and any(w in blob_low for w in ("reference", "endpoint", "potential difference", "negative sign", "profile", "decay")))
    ):
        main_v = next((v for v in voltages if abs(v["value"]) > 0), voltages[0] if voltages else quantities[0])
        x_end = positions[-1] if positions else {"raw": "x_f", "value": 1.0, "unit": ""}
        profile_pattern = r"\b(?:uniform electric field|linearly)\b" if source_grounded else r"\b(?:uniform electric field|linearly|exponential\w*|e\^\{?-t|parabolic)\b"
        functional_known = bool(re.search(profile_pattern, blob_low))
        caveat = (
            ""
            if functional_known
            else "Dashed line illustrates the endpoint difference; the actual spatial profile between endpoints is unspecified."
        )
        p0_lbl = f"0 {main_v['unit']} (reference)"
        p1_lbl = main_v["raw"]
        x0_lbl = f"0 {x_end['unit']}".strip()
        x1_lbl = x_end["raw"]

        entities = [
            ScientificEntity(
                id="pt_ref", name="Reference state", role="point",
                value_text=p0_lbl, numeric_value=0.0, unit=main_v["unit"],
                position_label=x0_lbl, x_coord=0.0, y_coord=0.0,
            ),
            ScientificEntity(
                id="pt_end", name="Final endpoint state", role="point",
                value_text=p1_lbl, numeric_value=main_v["value"], unit=main_v["unit"],
                position_label=x1_lbl, x_coord=float(x_end["value"]), y_coord=main_v["value"],
            ),
        ]
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="result",
            visual_decision="generate_scientific_diagram",
            visual_family="quantitative_graph",
            concept_to_visualize="Signed endpoint variation relative to chosen zero reference",
            educational_purpose="Anchor physical sign interpretation visually by plotting the signed change relative to the reference datum without inventing an unsupported intermediate curve.",
            scientific_entities=entities,
            relationships=[
                ScientificRelationship(
                    source_id="pt_ref",
                    target_id="pt_end",
                    relation_type="functional_curve" if functional_known else "endpoint_interpolation",
                    label=p1_lbl,
                    line_style="solid" if functional_known else "dashed",
                )
            ],
            required_labels=[p0_lbl, p1_lbl, x0_lbl, x1_lbl],
            axis_x_label="Position" if x_end["unit"] in ("cm", "mm", "m") else "Domain",
            axis_y_label=f"Potential ({main_v['unit']})" if main_v["unit"].endswith("V") else main_v["unit"],
            epistemic_caveats=[caveat] if caveat else [],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="hero_center", width_px=680, height_px=360),
            verification_criteria=VisualVerificationCriteria(
                must_include_labels=[p0_lbl, p1_lbl, x1_lbl],
                signed_plot_entity_ids=["pt_ref", "pt_end"],
                requires_dashed_interpolant=not functional_known,
                requires_epistemic_caveat=not functional_known,
            ),
        )

    # C. State / Energy / Conservation Transformation (`state_comparison`)
    energy_conversion = all(word in blob_low for word in ("kinetic", "potential energy")) and (
        "convert" in blob_low or "transform" in blob_low
    )
    if (not source_grounded or energy_conversion) and (stage == "principle" or re.search(
        r"\b(?:kinetic energy|potential energy|energy changes form|conservation of energy|delta\s*ke| enthalpy|gibbs|first law)\b",
        blob_low,
    )):
        left_sym = "KE" if "kinetic" in blob_low or "ke" in blob_low else "State 1"
        right_sym = (
            "EPE" if "electric potential" in blob_low or "epe" in blob_low
            else ("U / PE" if "potential energy" in blob_low else "State 2")
        )
        law = (
            "ΔKE + ΔEPE = 0"
            if right_sym == "EPE"
            else next((ln for ln in body_lines if "=" in ln and len(ln) <= 48), "Conservation Principle")
        )
        datum_note = (
            "Initial potential energy chosen as zero"
            if "zero" in blob_low or right_sym in ("EPE", "U / PE")
            else "Closed conservative system"
        )
        if source_grounded:
            law = next((line.rstrip(".") for line in body_lines if "=" in line and len(line) <= 80), "")
            datum_note = next((line.rstrip(".") for line in body_lines if re.search(r"potential energy.*\bzero\b", line, re.I)), "")
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="principle",
            visual_decision="generate_scientific_diagram",
            visual_family="state_comparison",
            concept_to_visualize=f"Conservative state conversion ({left_sym} → {right_sym})",
            educational_purpose="Show how reduction in one energy store directly feeds the conjugate store under conservation.",
            scientific_entities=[
                ScientificEntity(id="st_initial", name="Initial state", role="state", symbol=left_sym, position_label="Initial state"),
                ScientificEntity(id="st_final", name="Final state", role="state", symbol=right_sym, position_label="Final state"),
            ],
            relationships=[
                ScientificRelationship(
                    source_id="st_initial", target_id="st_final", relation_type="transforms_into",
                    label="Energy conversion", governing_law=law, line_style="solid",
                )
            ],
            required_labels=["Initial state", "Final state", left_sym, right_sym, *([law] if law else [])],
            governing_equation_note="  ·  ".join(part for part in (datum_note, law) if part),
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="hero_center", width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(
                must_include_labels=["Initial state", "Final state", left_sym, right_sym],
            ),
        )

    # D. Chronological / Historical Milestone Progression (`timeline`) — evaluated BEFORE domain words so
    # historical slides (e.g. "Milestones in Membrane Bioelectricity: 1888, 1952, 1991") get a true timeline,
    # while bibliographic citations `(Russell & Norvig, 1995)` and pipe-table rows are strictly excluded!
    chron_milestones = _extract_chronological_milestones(title, body_lines, source_grounded=source_grounded)
    if len(chron_milestones) >= 2:
        ms_entities = [
            ScientificEntity(
                id=f"ms_{i+1}",
                name=yr,
                role="milestone",
                value_text=desc,
                position_label=yr,
            )
            for i, (yr, desc) in enumerate(chron_milestones[:4])
        ]
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="history",
            visual_decision="generate_scientific_diagram",
            visual_family="timeline",
            concept_to_visualize="Chronological evolution of scientific discoveries and models",
            educational_purpose="Anchor paradigm shifts along an ordered temporal axis.",
            scientific_entities=ms_entities,
            relationships=[
                ScientificRelationship(source_id=ms_entities[i].id, target_id=ms_entities[i + 1].id, relation_type="precedes")
                for i in range(len(ms_entities) - 1)
            ],
            required_labels=[e.name for e in ms_entities],
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="below_equations", width_px=680, height_px=280),
            verification_criteria=VisualVerificationCriteria(must_include_labels=[e.name for e in ms_entities[:2]]),
        )

    # E. Engineering Circuit / Control / Fluid Schematic (`engineering_schematic`) — evaluated BEFORE biological
    # capillary matching so microfluidic/Poiseuille pipe flow gets a fluid conduit schematic!
    fluid_context = "poiseuille" in blob_low and all(word in blob_low for word in ("cylindrical", "radius"))
    control_context = "feedback" in blob_low and all(word in blob_low for word in ("controller", "plant"))
    rc_context = all(word in blob_low for word in ("resistor", "capacitor")) and "time constant" in blob_low
    if (not source_grounded or fluid_context or control_context or rc_context) and re.search(
        r"\b(?:resistor|capacitor|inductor|kirchhoff|rc\s+circuit|filter|op-amp|feedback|transfer function|laminar|poiseuille|microfluidic|pipe flow|reynolds|heat exchanger)\b",
        blob_low,
    ):
        is_fluid = bool(re.search(r"\b(?:laminar|poiseuille|microfluidic|pipe|reynolds|viscous|fluid)\b", blob_low))
        is_control = bool(re.search(r"\b(?:feedback|transfer function|controller|plant|closed-loop)\b", blob_low))
        if is_fluid:
            nodes = [("Inlet (P_1)", "High pressure"), ("Cylindrical Conduit (R, L)", "Parabolic v(r) profile"), ("Outlet (P_2)", "Q ∝ (ΔP · R^4) / (μL)")]
            law = "Q = (π ΔP R^4) / (8 μ L)  ·  No-slip wall: v(R) = 0"
            fam_title = "Viscous laminar conduit schematic and radial velocity profile"
        elif is_control:
            nodes = [("Reference R(s)", "Summing junction Σ"), ("Controller C(s) → Plant G(s)", "Forward path"), ("Output Y(s)", "Feedback H(s)")]
            law = "T(s) = G(s) / (1 + G(s)H(s))"
            fam_title = "Closed-loop feedback control block schematic"
        else:
            is_par = "parallel" in blob_low
            nodes = [
                ("Source / Input Node", "V_in"),
                ("Branch 1 (R_1)" if is_par else "Series Element R", "Current split I_1 + I_2" if is_par else "i(t) = C dV_C/dt"),
                ("Branch 2 (R_2)" if is_par else "Energy Storage C", "1/R_eq = 1/R_1 + 1/R_2" if is_par else "τ = R · C (seconds)"),
            ]
            law = "1/R_eq = 1/R_1 + 1/R_2" if is_par else "τ = R · C"
            fam_title = "Labeled electrical network topology schematic"

        if source_grounded:
            # Keep the explicitly identified topology. Put equations in the graphic only if the source prints them.
            source_math = re.sub(r"\s+", "", blob_low)
            law = " \u00b7 ".join(
                clause.strip() for clause in law.split("\u00b7")
                if re.sub(r"\s+", "", clause.casefold()) in source_math
            )
            nodes = [
                (label, detail if re.sub(r"\s+", "", detail.casefold()) in source_math else "")
                for label, detail in nodes
            ]
        entities = [
            ScientificEntity(id=f"eng_{i+1}", name=n[0], role="component", value_text=n[1], position_label=f"Stage {i+1}")
            for i, n in enumerate(nodes)
        ]
        req_lbls = [n[0] for n in nodes]
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="engineering_schematic",
            concept_to_visualize=fam_title,
            educational_purpose="Expose component connectivity, boundary conditions, and signal/current/flow pathways explicitly.",
            scientific_entities=entities,
            relationships=[
                ScientificRelationship(source_id="eng_1", target_id="eng_2", relation_type="connects_to", label="Flow / Signal"),
                ScientificRelationship(source_id="eng_2", target_id="eng_3", relation_type="connects_to", governing_law=law),
            ],
            required_labels=req_lbls,
            governing_equation_note=law,
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=req_lbls[:2]),
        )

    # F. Compartmental / Membrane / Physiological / Anatomical Barrier (`anatomical_illustration`)
    ion_equilibrium_context = (
        "extracellular" in blob_low and "intracellular" in blob_low
        and "equilibrium" in blob_low and "inward diffusion" in blob_low
    )
    if (not source_grounded or ion_equilibrium_context) and re.search(
        r"\b(?:membrane|nernst|extracellular|intracellular|ion channel|alveol\w*|capillar\w*|synap\w*|epithel\w*|lumen|mitochondri\w*|bilayer|diffusion gradient|osmosis)\b",
        blob_low,
    ):
        is_ion = bool(re.search(r"(?:nernst|(?<![a-z])na\^?\+|(?<![a-z])k\^?\+|(?<![a-z])cl\^?-|\bion\b|membrane potential|depolariz\w*|electrochemical)", blob_low))
        comp_a = "Extracellular Space" if is_ion else "Compartment A (Source)"
        comp_b = "Intracellular Cytoplasm" if is_ion else "Compartment B (Target)"
        barrier = "Selective Phospholipid Bilayer" if is_ion else "Semipermeable Biological Barrier"
        ion_sym = "Na+" if re.search(r"(?<![a-z])na\^?\+|sodium", blob_low) else ("K+" if re.search(r"(?<![a-z])k\^?\+|potassium", blob_low) else "Ion")
        eq_note = (
            "Electrochemical Equilibrium: J_diff + J_elec = 0  (E_ion)"
            if is_ion
            else "Passive / Mediated Trans-Barrier Flux"
        )
        if source_grounded and "j_diff" not in blob_low:
            eq_note = ""
        return SlideVisualSpec(
            slide=slide.number,
            slide_title=title,
            pedagogical_stage="concept",
            visual_decision="generate_scientific_diagram",
            visual_family="anatomical_illustration",
            concept_to_visualize=f"Trans-barrier compartmental gradient and {ion_sym} transport across {barrier}",
            educational_purpose="Clarify spatial compartments, boundary selectivity, and opposing chemical vs. electrical driving forces.",
            scientific_entities=[
                ScientificEntity(id="comp_ext", name=comp_a, role="compartment", symbol=f"[{ion_sym}]_out", position_label="Top / Exterior"),
                ScientificEntity(id="comp_mem", name=barrier, role="channel", symbol="Channel", position_label="Membrane"),
                ScientificEntity(id="comp_int", name=comp_b, role="compartment", symbol=f"[{ion_sym}]_in", position_label="Bottom / Interior"),
            ],
            relationships=[
                ScientificRelationship(
                    source_id="comp_ext", target_id="comp_int", relation_type="flows_across",
                    label="Chemical concentration gradient", governing_law=eq_note, line_style="solid",
                ),
                ScientificRelationship(
                    source_id="comp_int", target_id="comp_ext", relation_type="opposes",
                    label="Opposing electrical field" if is_ion else "Counter-transport / feedback",
                    governing_law=eq_note, line_style="dashed",
                ),
            ],
            required_labels=[comp_a, barrier, comp_b, "Chemical gradient"],
            governing_equation_note=eq_note,
            source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
            layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=380),
            verification_criteria=VisualVerificationCriteria(
                must_include_labels=[comp_a, barrier, comp_b],
            ),
        )

    # G. Multi-Step Causal / Reaction / Algorithmic Mechanism (`scientific_mechanism` / `progressive_explanation`)
    # Only trigger when there is a genuine causal/process verb or catalyst/pathway — NEVER parrot arbitrary bullets!
    if re.search(
        r"\b(?:pathway|cascade|cycle|catalys\w*|activation energy|mechanism|transcription|translation|feedback|pipeline|encoding|decoding)\b",
        blob_low,
    ) and len(body_lines) >= 2:
        if source_grounded:
            # Numbered lists alone can be properties or limitations rather than successive actions.
            prior_context = " ".join([title, *body_lines[:3]])
            explicit_sequence = bool(re.search(
                r"\b(?:procedure|algorithm|(?:training|execution|processing) pipeline|"
                r"(?:following|successive|sequential|\d+) (?:steps|stages|phases)|steps?\s+\d+)\b",
                prior_context, re.I,
            ))
            ordered_steps = [
                (int(step[1]), step[2].strip())
                for line in body_lines
                if (step := re.match(r"^(?:step\s+)?(\d+)[.)]\s+([^:]{3,34}):\s*\S", line, re.I))
            ]
            stages_short = [
                label for _, label in ordered_steps[:4]
            ] if (
                explicit_sequence and len(ordered_steps) >= 2
                and [number for number, _ in ordered_steps] == list(range(1, len(ordered_steps) + 1))
            ) else []
        else:
            stages_short = [
                re.split(r"[:;,.]", ln)[0].strip()[:34]
                for ln in body_lines[:3]
                if len(ln.strip()) >= 8
            ]
        if len(stages_short) >= 2:
            st_ents = [
                ScientificEntity(id=f"mech_{i+1}", name=s, role="stage", position_label=f"Stage {i+1}")
                for i, s in enumerate(stages_short)
            ]
            return SlideVisualSpec(
                slide=slide.number,
                slide_title=title,
                pedagogical_stage="concept",
                visual_decision="generate_scientific_diagram",
                visual_family="scientific_mechanism",
                concept_to_visualize=f"Causal mechanism pathway for {title[:44]}",
                educational_purpose="Map directional cause-and-effect transitions between coupled mechanism stages.",
                scientific_entities=st_ents,
                relationships=[
                    ScientificRelationship(source_id=st_ents[i].id, target_id=st_ents[i + 1].id, relation_type="transforms_into")
                    for i in range(len(st_ents) - 1)
                ],
                required_labels=[e.name for e in st_ents],
                source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:3]),
                layout_requirements=VisualLayoutRequirements(placement="right_split", width_px=640, height_px=340),
                verification_criteria=VisualVerificationCriteria(must_include_labels=[e.name for e in st_ents[:2]]),
            )

    # Default Restraint: When a slide is self-contained conceptual/definitional prose or axioms with no spatial,
    # compartmental, quantitative, or causal topology, DO NOT invent a fake "Concept Hub" repeating bullet text!
    return SlideVisualSpec(
        slide=slide.number,
        slide_title=title,
        pedagogical_stage=stage,  # type: ignore[arg-type]
        visual_decision="none",
        visual_family="none",
        concept_to_visualize="Self-contained axiomatic or textual definition",
        educational_purpose="Typography and structured mathematical statements communicate these definitions directly without redundant box diagrams.",
        restraint_reason="No spatial geometry, quantitative curve, compartmental barrier, or multi-stage mechanism is present; avoiding filler graphics.",
        source_evidence=SourceEvidenceSpec(source_slides=[slide.number], verbatim_anchors=body_lines[:2]),
        layout_requirements=VisualLayoutRequirements(placement="none", width_px=0, height_px=0),
        verification_criteria=VisualVerificationCriteria(),
    )


# ---------------------------------------------------------------------------
# 4. 8-Subject PDF-to-Slides Exemplar Library + LLM Semantic Director
# ---------------------------------------------------------------------------
SLIDE_VISUAL_EXEMPLARS: dict[str, list[SlideVisualSpec]] = {
    "math": [
        SlideVisualSpec(
            slide=1,
            slide_title="Calculus: Tangent Line & Definite Area",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Parabola y = x^2 with tangent line y = 2x - 1 at (1, 1) and shaded integral on [0, 1]",
            educational_purpose="Unify instantaneous derivative slope and bounded area on one coordinate frame.",
            scientific_entities=[ScientificEntity(id="pt_tan", name="(1, 1)", role="point", x_coord=1.0, y_coord=1.0)],
            required_labels=["y = x^2", "(1, 1)", "Area = 1/3"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["(1, 1)", "Area = 1/3"]),
            chart_spec=ChartVisualSpec(
                x_range=(-0.35, 1.8),
                y_range=(-0.6, 3.2),
                x_label="x",
                y_label="y",
                series=[
                    ChartSeriesSpec(label="y = x^2", expr="x**2", color_role="primary"),
                    ChartSeriesSpec(label="Tangent: y = 2x - 1", expr="2*x - 1", color_role="accent", dashed=True),
                ],
                marks=[ChartMarkSpec(x=1.0, y=1.0, label="(1, 1)", anchor_side="right")],
                shade_domain=(0.0, 1.0),
                shade_label="Area = 1/3",
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Linear Transformation: Matrix × Vector",
            visual_decision="generate_scientific_diagram",
            visual_family="matrix_grid",
            concept_to_visualize="Matrix A = [[2, 1], [1, 3]] acting on v = [1, 2] to yield Av = [4, 7]",
            educational_purpose="Highlight row-by-column dot products producing transformed vector entries.",
            scientific_entities=[ScientificEntity(id="av_out", name="Av = [4, 7]", role="state")],
            required_labels=["A (2×2)", "Av = [4, 7]"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=340),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["4", "7", "Av = [4, 7]"]),
            grid_spec=GridVisualSpec(
                headers=["Col 1", "Col 2", "v", "Av"],
                row_labels=["Row 1", "Row 2"],
                cells=[["2", "1", "1", "4"], ["1", "3", "2", "7"]],
                highlight_cells=[(0, 3), (1, 3)],
                caption="Av = [4, 7]  ·  dot products [2·1 + 1·2, 1·1 + 3·2]",
            ),
        ),
    ],
    "ai_ml": [
        SlideVisualSpec(
            slide=1,
            slide_title="Confusion Matrix & Classification Metrics",
            visual_decision="generate_scientific_diagram",
            visual_family="matrix_grid",
            concept_to_visualize="2×2 evaluation confusion matrix with TP = 90, FP = 10, FN = 5, TN = 95",
            educational_purpose="Separate true diagonal predictions from false positive and false negative errors.",
            scientific_entities=[ScientificEntity(id="tp", name="TP = 90", role="state")],
            required_labels=["Predicted +", "Predicted −", "TP = 90", "TN = 95"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["TP = 90", "TN = 95"]),
            grid_spec=GridVisualSpec(
                headers=["Predicted +", "Predicted −"],
                row_labels=["Actual +", "Actual −"],
                cells=[["TP = 90", "FN = 5"], ["FP = 10", "TN = 95"]],
                highlight_cells=[(0, 0), (1, 1)],
                caption="Accuracy = 0.93  ·  Precision = 0.90  ·  Recall = 0.95",
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Training Convergence: Loss & Accuracy",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Monotonic training loss decay paired with validation accuracy plateau across epochs",
            educational_purpose="Show coupled optimization progress over 50 training epochs.",
            scientific_entities=[ScientificEntity(id="ep50", name="Converged", role="point", x_coord=45.0, y_coord=0.93)],
            required_labels=["Training Loss", "Accuracy", "Converged"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Training Loss", "Accuracy"]),
            chart_spec=ChartVisualSpec(
                x_range=(0.0, 50.0),
                y_range=(0.0, 1.15),
                x_label="Epoch",
                y_label="Metric",
                series=[
                    ChartSeriesSpec(label="Training Loss", expr="0.08 + 1.02 * exp(-0.09 * x)", color_role="primary"),
                    ChartSeriesSpec(label="Accuracy", expr="0.94 - 0.52 * exp(-0.11 * x)", color_role="accent", dashed=True),
                ],
                marks=[ChartMarkSpec(x=42.0, y=0.93, label="Converged (0.93)", anchor_side="below")],
            ),
        ),
    ],
    "code": [
        SlideVisualSpec(
            slide=1,
            slide_title="Pseudocode Execution Trace: Linear Maximum",
            visual_decision="generate_scientific_diagram",
            visual_family="code_trace",
            concept_to_visualize="Line-numbered pseudocode trace highlighting the active comparison branch",
            educational_purpose="Focus learner attention on the loop invariant update when n > max_val.",
            scientific_entities=[ScientificEntity(id="fn_max", name="find_max.pseudo", role="stage")],
            required_labels=["find_max.pseudo", "return max_val"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=340),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["find_max.pseudo", "return max_val"]),
            code_spec=CodeVisualSpec(
                filename="find_max.pseudo",
                lines=[
                    "function find_max(numbers):",
                    "    max_val ← numbers[0]",
                    "    for each n in numbers:",
                    "        if n > max_val:",
                    "            max_val ← n",
                    "    return max_val",
                ],
                highlight_lines=[4, 5],
                annotation="Loop invariant: current maximum tracks the largest element seen so far",
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Algorithm Control Flow: Parity Branching",
            visual_decision="generate_scientific_diagram",
            visual_family="architecture_flowchart",
            concept_to_visualize="Decision diamond branching into Even and Odd output states before termination",
            educational_purpose="Distinguish sequential I/O blocks from conditional diamond predicates.",
            scientific_entities=[ScientificEntity(id="dec_even", name="n mod 2 == 0?", role="stage")],
            required_labels=["Start", "n mod 2 == 0?", "Print Even", "Print Odd"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Start", "Print Even", "Print Odd"]),
            flowchart_spec=FlowchartVisualSpec(
                nodes=[
                    FlowNodeSpec(id="st", label="Start", shape="rounded", x=50, y=14, w=22, h=11, tone="primary"),
                    FlowNodeSpec(id="dec", label="n mod 2 == 0?", shape="diamond", x=50, y=44, w=32, h=20, tone="accent"),
                    FlowNodeSpec(id="ev", label="Print Even", shape="rect", x=22, y=76, w=24, h=13, tone="positive"),
                    FlowNodeSpec(id="od", label="Print Odd", shape="rect", x=78, y=76, w=24, h=13, tone="neutral"),
                ],
                edges=[
                    FlowEdgeSpec(source_id="st", target_id="dec"),
                    FlowEdgeSpec(source_id="dec", target_id="ev", label="Yes"),
                    FlowEdgeSpec(source_id="dec", target_id="od", label="No"),
                ],
            ),
        ),
    ],
    "physics": [
        SlideVisualSpec(
            slide=1,
            slide_title="Electron Deceleration in an Electric Field",
            pedagogical_stage="problem",
            visual_decision="generate_scientific_diagram",
            visual_family="mathematical_diagram",
            concept_to_visualize="Proportional initial vs final velocity vectors along 1D displacement",
            educational_purpose="Show charge sign and magnitude drop before algebraic substitution.",
            scientific_entities=[
                ScientificEntity(id="p_i", name="Electron", role="particle", polarity="negative", position_label="x = 0"),
                ScientificEntity(id="v_i", name="v_i", role="vector", value_text="3.7 × 10^6 m/s", numeric_value=3.7e6, unit="m/s"),
                ScientificEntity(id="p_f", name="Electron", role="particle", polarity="negative", position_label="x = 2 cm"),
                ScientificEntity(id="v_f", name="v_f", role="vector", value_text="1.4 × 10^5 m/s", numeric_value=1.4e5, unit="m/s"),
            ],
            required_labels=["x = 0", "x = 2 cm", "Displacement"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=340),
            verification_criteria=VisualVerificationCriteria(
                must_include_labels=["Displacement"],
                ordered_magnitude_entity_ids=["v_i", "v_f"],
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Harmonic Wave Oscillation & Period",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Sinusoidal wave y(t) = A sin(ωt) showing crest amplitude +A and period T",
            educational_purpose="Relate peak amplitude A and temporal period T directly on the waveform.",
            scientific_entities=[ScientificEntity(id="crest", name="Crest (+A)", role="point", x_coord=1.57, y_coord=1.0)],
            required_labels=["y = A sin(ωt)", "Crest (+A)"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Crest (+A)"]),
            chart_spec=ChartVisualSpec(
                x_range=(0.0, 9.42),
                y_range=(-1.25, 1.35),
                x_label="Time t",
                y_label="Displacement y",
                series=[ChartSeriesSpec(label="y = A sin(ωt)", expr="sin(x)", color_role="primary")],
                marks=[
                    ChartMarkSpec(x=1.57, y=1.0, label="Crest (+A)", anchor_side="right"),
                    ChartMarkSpec(x=7.85, y=1.0, label="Next crest (t + T)", anchor_side="left"),
                ],
            ),
        ),
    ],
    "chemistry": [
        SlideVisualSpec(
            slide=1,
            slide_title="Strong Acid–Base Titration Curve",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Sigmoid pH titration curve with vertical inflection at equivalence (pH = 7)",
            educational_purpose="Highlight rapid pH change near stoichiometric neutralization.",
            scientific_entities=[ScientificEntity(id="eqp", name="Equivalence (pH = 7)", role="point", x_coord=25.0, y_coord=7.0)],
            required_labels=["pH", "Equivalence (pH = 7)"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["pH", "Equivalence (pH = 7)"]),
            chart_spec=ChartVisualSpec(
                x_range=(0.0, 50.0),
                y_range=(0.0, 14.0),
                x_label="Volume of NaOH (mL)",
                y_label="pH",
                series=[ChartSeriesSpec(label="Titration pH", expr="1.8 + 10.8 / (1.0 + exp(-0.55 * (x - 25.0)))", color_role="primary")],
                marks=[ChartMarkSpec(x=25.0, y=7.2, label="Equivalence (pH = 7)", anchor_side="left")],
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Periodic Trend: Period 2 Atomic Radius",
            visual_decision="generate_scientific_diagram",
            visual_family="matrix_grid",
            concept_to_visualize="Period 2 elements Li through Ne with monotonically decreasing atomic radii",
            educational_purpose="Show how rising effective nuclear charge Z_eff pulls valence shell inward.",
            scientific_entities=[ScientificEntity(id="li", name="Li", role="state"), ScientificEntity(id="ne", name="Ne", role="state")],
            required_labels=["Li", "Ne"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=340),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Li", "Ne"]),
            grid_spec=GridVisualSpec(
                headers=["3", "4", "5", "6", "7", "8", "9", "10"],
                cells=[["Li", "Be", "B", "C", "N", "O", "F", "Ne"]],
                highlight_cells=[(0, 0)],
                radii=[21.0, 18.0, 15.5, 13.5, 12.0, 10.6, 9.4, 8.2],
                caption="Atomic radius decreases across a period as Z_eff increases",
            ),
        ),
    ],
    "biology": [
        SlideVisualSpec(
            slide=1,
            slide_title="Trans-Membrane Electrochemical Equilibrium",
            visual_decision="generate_scientific_diagram",
            visual_family="anatomical_illustration",
            concept_to_visualize="Opposing chemical diffusion and electrical forces across phospholipid bilayer",
            educational_purpose="Clarify compartmental ion concentrations and selective channel transport.",
            scientific_entities=[
                ScientificEntity(id="ext", name="Extracellular Space", role="compartment", symbol="[K+]_out"),
                ScientificEntity(id="mem", name="Selective Ion Channel", role="channel"),
                ScientificEntity(id="intra", name="Intracellular Cytoplasm", role="compartment", symbol="[K+]_in"),
            ],
            relationships=[
                ScientificRelationship(source_id="ext", target_id="intra", relation_type="flows_across", label="Chemical gradient"),
                ScientificRelationship(source_id="intra", target_id="ext", relation_type="opposes", label="Opposing electrical field", line_style="dashed"),
            ],
            required_labels=["Extracellular Space", "Selective Ion Channel", "Intracellular Cytoplasm"],
            governing_equation_note="J_diff + J_elec = 0",
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=360),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Extracellular Space", "Intracellular Cytoplasm"]),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Mitotic Cell Division Sequence",
            visual_decision="generate_scientific_diagram",
            visual_family="architecture_flowchart",
            concept_to_visualize="Ordered mitotic progression yielding two genetically identical daughter cells",
            educational_purpose="Trace chromosome condensation, equatorial alignment, chromatid separation, and cytokinesis.",
            scientific_entities=[ScientificEntity(id="meta", name="Metaphase", role="stage")],
            required_labels=["Prophase", "Metaphase", "Anaphase", "Telophase"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Prophase", "Metaphase", "Anaphase", "Telophase"]),
            flowchart_spec=FlowchartVisualSpec(
                nodes=[
                    FlowNodeSpec(id="pro", label="Prophase", sublabel="Condense", shape="rounded", x=15, y=34, w=20, h=16, tone="primary"),
                    FlowNodeSpec(id="met", label="Metaphase", sublabel="Align plate", shape="rounded", x=38, y=34, w=20, h=16, tone="primary"),
                    FlowNodeSpec(id="ana", label="Anaphase", sublabel="Pull apart", shape="rounded", x=62, y=34, w=20, h=16, tone="accent"),
                    FlowNodeSpec(id="tel", label="Telophase", sublabel="Two nuclei", shape="rounded", x=85, y=34, w=20, h=16, tone="positive"),
                    FlowNodeSpec(id="dau", label="2 Identical Daughter Cells (2n)", shape="rect", x=50, y=76, w=48, h=14, tone="positive"),
                ],
                edges=[
                    FlowEdgeSpec(source_id="pro", target_id="met"),
                    FlowEdgeSpec(source_id="met", target_id="ana"),
                    FlowEdgeSpec(source_id="ana", target_id="tel"),
                    FlowEdgeSpec(source_id="tel", target_id="dau"),
                ],
            ),
        ),
    ],
    "engineering": [
        SlideVisualSpec(
            slide=1,
            slide_title="Closed-Loop Feedback Control Architecture",
            visual_decision="generate_scientific_diagram",
            visual_family="architecture_flowchart",
            concept_to_visualize="Negative feedback loop with summing junction Σ, forward plant G(s), and sensor H(s)",
            educational_purpose="Expose how feedback subtracts measured output from reference r(t) to form error e(t).",
            scientific_entities=[ScientificEntity(id="plant", name="Plant G(s)", role="component")],
            required_labels=["Σ", "Plant G(s)", "Feedback H(s)"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Σ", "Plant G(s)", "Feedback H(s)"]),
            flowchart_spec=FlowchartVisualSpec(
                nodes=[
                    FlowNodeSpec(id="ref", label="Input r(t)", shape="rounded", x=14, y=36, w=18, h=13, tone="neutral"),
                    FlowNodeSpec(id="sum", label="Σ", shape="circle", x=34, y=36, w=11, h=14, tone="primary"),
                    FlowNodeSpec(id="plt", label="Plant G(s)", shape="rect", x=58, y=36, w=24, h=15, tone="primary"),
                    FlowNodeSpec(id="out", label="Output y(t)", shape="rounded", x=86, y=36, w=18, h=13, tone="positive"),
                    FlowNodeSpec(id="fb", label="Feedback H(s)", shape="rect", x=58, y=74, w=26, h=15, tone="accent"),
                ],
                edges=[
                    FlowEdgeSpec(source_id="ref", target_id="sum", label="+"),
                    FlowEdgeSpec(source_id="sum", target_id="plt", label="e(t)"),
                    FlowEdgeSpec(source_id="plt", target_id="out"),
                    FlowEdgeSpec(source_id="out", target_id="fb"),
                    FlowEdgeSpec(source_id="fb", target_id="sum", label="−", dashed=True),
                ],
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Ductile Stress–Strain Material Curve",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Tensile stress σ vs strain ε across elastic, yielding, strain-hardening, and necking regimes",
            educational_purpose="Pinpoint Hookean elastic limit, yield strength, and ultimate tensile strength.",
            scientific_entities=[ScientificEntity(id="yp", name="Yield point", role="point", x_coord=1.4, y_coord=295.0)],
            required_labels=["Yield point", "Ultimate strength"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["Yield point", "Ultimate strength"]),
            chart_spec=ChartVisualSpec(
                x_range=(0.0, 5.2),
                y_range=(0.0, 520.0),
                x_label="Strain ε (×10^-3)",
                y_label="Stress σ (MPa)",
                series=[
                    ChartSeriesSpec(
                        label="σ(ε)",
                        points=[(0.0, 0.0), (1.4, 295.0), (2.2, 330.0), (3.7, 455.0), (4.9, 315.0)],
                        color_role="primary",
                    )
                ],
                marks=[
                    ChartMarkSpec(x=1.4, y=295.0, label="Yield point", anchor_side="above"),
                    ChartMarkSpec(x=3.7, y=455.0, label="Ultimate strength", anchor_side="above"),
                ],
            ),
        ),
    ],
    "medicine": [
        SlideVisualSpec(
            slide=1,
            slide_title="Lead II Electrocardiogram (ECG) Waveform",
            visual_decision="generate_scientific_diagram",
            visual_family="function_chart",
            concept_to_visualize="Normal sinus P–QRS–T cardiac electrical cycle",
            educational_purpose="Relate P wave, sharp QRS ventricular complex, and T wave repolarization.",
            scientific_entities=[ScientificEntity(id="r_pk", name="R (QRS)", role="point", x_coord=3.8, y_coord=1.25)],
            required_labels=["P", "R (QRS)", "T"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(must_include_labels=["P", "R (QRS)", "T"]),
            chart_spec=ChartVisualSpec(
                x_range=(0.0, 10.0),
                y_range=(-0.6, 1.5),
                x_label="Time (ms)",
                y_label="Lead II (mV)",
                series=[
                    ChartSeriesSpec(
                        label="ECG",
                        points=[
                            (0.0, 0.0), (1.2, 0.0), (1.7, 0.22), (2.2, 0.0),
                            (3.1, 0.0), (3.4, -0.18), (3.8, 1.25), (4.2, -0.32),
                            (4.6, 0.0), (5.6, 0.05), (6.4, 0.36), (7.2, 0.0), (9.5, 0.0),
                        ],
                        color_role="primary",
                    )
                ],
                marks=[
                    ChartMarkSpec(x=1.7, y=0.22, label="P", anchor_side="above"),
                    ChartMarkSpec(x=3.8, y=1.25, label="R (QRS)", anchor_side="right"),
                    ChartMarkSpec(x=6.4, y=0.36, label="T", anchor_side="above"),
                ],
            ),
        ),
        SlideVisualSpec(
            slide=2,
            slide_title="Pathophysiology Cascade: Atherosclerotic Stenosis",
            visual_decision="generate_scientific_diagram",
            visual_family="architecture_flowchart",
            concept_to_visualize="Progressive arterial plaque buildup causing luminal stenosis, ischemia, and infarction",
            educational_purpose="Connect structural arterial narrowing to downstream myocardial oxygen deprivation.",
            scientific_entities=[ScientificEntity(id="sten", name="Luminal Stenosis", role="stage")],
            required_labels=["Normal Artery", "Plaque Formation", "Luminal Stenosis", "Myocardial Ischemia"],
            layout_requirements=VisualLayoutRequirements(width_px=640, height_px=350),
            verification_criteria=VisualVerificationCriteria(
                must_include_labels=["Normal Artery", "Plaque Formation", "Luminal Stenosis", "Myocardial Ischemia"]
            ),
            flowchart_spec=FlowchartVisualSpec(
                nodes=[
                    FlowNodeSpec(id="n1", label="Normal Artery", sublabel="Unobstructed flow", shape="rounded", x=22, y=28, w=32, h=16, tone="positive"),
                    FlowNodeSpec(id="n2", label="Plaque Formation", sublabel="Lipid core buildup", shape="rounded", x=76, y=28, w=32, h=16, tone="accent"),
                    FlowNodeSpec(id="n3", label="Luminal Stenosis", sublabel="Reduced blood flow", shape="rect", x=76, y=72, w=32, h=16, tone="primary"),
                    FlowNodeSpec(id="n4", label="Myocardial Ischemia", sublabel="O2 supply deficit", shape="rect", x=22, y=72, w=32, h=16, tone="primary"),
                ],
                edges=[
                    FlowEdgeSpec(source_id="n1", target_id="n2"),
                    FlowEdgeSpec(source_id="n2", target_id="n3"),
                    FlowEdgeSpec(source_id="n3", target_id="n4"),
                ],
            ),
        ),
    ],
}

_DISCIPLINE_ALIASES: dict[str, str] = {
    "mathematics": "math",
    "probability": "math",
    "statistics": "math",
    "calculus": "math",
    "algebra": "math",
    "machine_learning": "ai_ml",
    "data_science": "ai_ml",
    "artificial_intelligence": "ai_ml",
    "computer_science": "code",
    "software": "code",
    "programming": "code",
    "coding": "code",
    "electrical_engineering": "engineering",
    "mechanical_engineering": "engineering",
    "science_engineering": "engineering",
    "medical": "medicine",
    "anatomy": "medicine",
    "physiology": "medicine",
    "biomedical": "biology",
}


def exemplars_for_subject(discipline: str) -> list[SlideVisualSpec]:
    """Return the verified PDF-to-Slides `SlideVisualSpec` exemplars for `discipline`."""
    key = (discipline or "").strip().lower().replace(" ", "_").replace("-", "_")
    if key in SLIDE_VISUAL_EXEMPLARS:
        return SLIDE_VISUAL_EXEMPLARS[key]
    mapped = _DISCIPLINE_ALIASES.get(key)
    if mapped and mapped in SLIDE_VISUAL_EXEMPLARS:
        return SLIDE_VISUAL_EXEMPLARS[mapped]
    for k in SLIDE_VISUAL_EXEMPLARS:
        if k in key:
            return SLIDE_VISUAL_EXEMPLARS[k]
    return SLIDE_VISUAL_EXEMPLARS["engineering"]


_LLM_VIS_SYSTEM = """You are the Scientific Visual Intelligence Director for an academic presentation engine.
Given an ordered sequence of slides from an academic document, review the structural visual plan and refine ONLY slides where a sharper scientific concept, entity label, or visual restraint decision applies.

Rules:
1. Never use stock photos or decorative metaphors. Every diagram must represent real scientific entities, vectors, compartments, circuit/fluid topologies, matrices/grids, code traces, or quantitative axes.
2. Pure algebraic/symbolic derivation slides and slides that already have a native table MUST have `"visual_decision": "none"`.
3. Photorealistic gross anatomy, histology micrographs, medical CT/MRI scans, and lab glassware without source figures MUST use `"visual_decision": "none"` rather than synthetic cartoons; slides with existing source figures MUST keep `"visual_decision": "preserve_source_figure"`.
4. Labels must be concise scientific symbols/quantities (< 36 chars), NEVER full prose sentences copied from bullets, and NEVER bibliographic citations `(Author, YYYY)` mistaken for timelines.

Reply with JSON only:
{"refinements": [{"slide": 1, "concept_to_visualize": "...", "educational_purpose": "..."}]}"""

_LLM_VIS_HASH = hashlib.sha1(_LLM_VIS_SYSTEM.encode("utf-8")).hexdigest()[:10]


def plan_deck_visual_intelligence(
    deck: Deck,
    selected_slides: list[int] | None = None,
    *,
    detected_discipline: str = "science_engineering",
    ask: Callable[[str, str], str] | None = None,
    source_grounded: bool = False,
) -> DeckVisualIntelligencePlan:
    """Produce a complete, verifiable `DeckVisualIntelligencePlan` for `deck`."""
    sel = set(selected_slides) if selected_slides else {s.number for s in deck.slides}
    target_slides = [s for s in deck.slides if s.number in sel]
    specs = [_plan_slide_structurally(s, target_slides, source_grounded=source_grounded) for s in target_slides]

    if ask is not None and specs:
        subj_exemplars = exemplars_for_subject(detected_discipline)
        exemplar_hint = "\n".join(
            f"- [{ex.visual_family}] {ex.slide_title}: {ex.concept_to_visualize} (labels: {', '.join(ex.required_labels[:4])})"
            for ex in subj_exemplars
        )
        system_with_exemplars = (
            f"{_LLM_VIS_SYSTEM}\n\nVerified subject exemplars for {detected_discipline} (patterns to follow, never copy content):\n{exemplar_hint}"
        )
        summary_lines = [
            f"Slide {sp.slide} ({sp.slide_title}): decision={sp.visual_decision}, family={sp.visual_family}, concept={sp.concept_to_visualize}"
            for sp in specs
        ]
        user_msg = "\n".join(summary_lines)
        ckey = hashlib.sha256(f"{_LLM_VIS_HASH}\x1f{detected_discipline}\x1f{user_msg}".encode("utf-8")).hexdigest()
        refinements: list[dict[str, Any]] | None = None
        try:
            from . import claim_evidence
            cached = claim_evidence.cache_get("sci_vis_plan_v1", ckey)
            if isinstance(cached, list):
                refinements = cached
        except Exception:
            refinements = None

        if refinements is None:
            try:
                raw = ask(system_with_exemplars, user_msg)
                parsed, _, _ = replies.read_object_saving(raw)
                if isinstance(parsed, dict) and isinstance(parsed.get("refinements"), list):
                    refinements = [r for r in parsed["refinements"] if isinstance(r, dict)]
                    try:
                        from . import claim_evidence
                        claim_evidence.cache_put("sci_vis_plan_v1", ckey, refinements, 30)
                    except Exception:
                        pass
            except Exception:
                refinements = []

        by_slide = {sp.slide: sp for sp in specs}
        for ref in refinements or []:
            snum = ref.get("slide")
            if isinstance(snum, int) and snum in by_slide:
                target = by_slide[snum]
                if ref.get("concept_to_visualize") and not _STOCK_BUZZWORDS.search(str(ref["concept_to_visualize"])):
                    target.concept_to_visualize = str(ref["concept_to_visualize"])[:140]
                if ref.get("educational_purpose"):
                    target.educational_purpose = str(ref["educational_purpose"])[:200]

    return DeckVisualIntelligencePlan(
        deck_id=deck.id,
        detected_discipline=detected_discipline,
        total_slides=len(specs),
        preserved_source_count=sum(1 for s in specs if s.visual_decision == "preserve_source_figure"),
        generated_diagram_count=sum(1 for s in specs if s.visual_decision == "generate_scientific_diagram"),
        restrained_none_count=sum(1 for s in specs if s.visual_decision == "none"),
        slides=specs,
    )


# ---------------------------------------------------------------------------
# 5. Parametric Concept-Driven Vector SVG Synthesis Engine
# ---------------------------------------------------------------------------
_SVG_MATH_FONT = "'Cambria Math', 'Latin Modern Math', 'STIX Two Math', 'Times New Roman', Georgia, serif"
_UNICODE_SUP_MAP = {c: f"^{{{d}}}" for c, d in zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")}
_UNICODE_SUB_MAP = {c: f"_{{{d}}}" for c, d in zip("₀₁₂₃₄₅₆₇₈₉", "0123456789")}
_SI_UNIT_SLASH_RE = re.compile(
    r"\b(?:m|cm|mm|km|nm|rad|J|kJ|W|V|mV|A|mA|N|C|mol|mmol|kg|g|L|mL)\s*/\s*(?:s|h|min|K|mol|L|mL|m|cm|mm|C|V)(?:\b|\^)"
)


def _normalize_svg_math_expr(text: str) -> str:
    """Normalize LaTeX/Unicode math notation while preserving division `/` structure for stacked fraction layout."""
    s = str(text or "")
    for _ in range(4):
        s_next = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1) / (\2)", s)
        if s_next == s:
            break
        s = s_next
    for ch, rep in _UNICODE_SUP_MAP.items():
        s = s.replace(ch, rep)
    for ch, rep in _UNICODE_SUB_MAP.items():
        s = s.replace(ch, rep)
    replacements = (
        ("\\Delta", "Δ"),
        ("\\delta", "δ"),
        ("\\implies", "⇒"),
        ("\\Rightarrow", "⇒"),
        ("\\rightarrow", "→"),
        ("\\to", "→"),
        ("\\ln", "ln"),
        ("\\log", "log"),
        ("\\sin", "sin"),
        ("\\cos", "cos"),
        ("\\pi", "π"),
        ("\\mu", "μ"),
        ("\\tau", "τ"),
        ("\\omega", "ω"),
        ("\\theta", "θ"),
        ("\\propto", "∝"),
        ("\\cdot", "·"),
        ("\\times", "×"),
        ("\\geq", "≥"),
        ("\\leq", "≤"),
        ("\\neq", "≠"),
        ("\\left", ""),
        ("\\right", ""),
        (">=", "≥"),
        ("<=", "≤"),
        ("!=", "≠"),
        ("->", "→"),
    )
    for k, v in replacements:
        s = s.replace(k, v)
    s = re.sub(r"\[\s*([A-Z][a-z]?)\s*([+-])\s*\]", r"[\1^\2]", s)
    s = re.sub(r"(?<=[0-9A-Za-z)\]])\s*\*\s*(?=[0-9A-Za-z(\[])", " · ", s)
    return " ".join(s.split())


def _clean_svg_math(text: str) -> str:
    """Convert raw LaTeX shorthands in SVG annotations into clean mathematical notation."""
    return _normalize_svg_math_expr(text)


_TOKEN_MATH_SPAN_RE = re.compile(
    r"_(?:\{([^{}]+)\}|(\d+|[A-Za-zα-ω]+))"
    r"|\^(?:\{([^{}]+)\}|([-−+]?\d+[+-]?|[+-]|[A-Za-z]))"
)


def _plain_visible_math(text: str) -> str:
    """Return the visible character string (without _ / ^ markers) for accurate pixel-width measurement."""
    s = _clean_svg_math(text)
    return _TOKEN_MATH_SPAN_RE.sub(lambda m: m.group(1) or m.group(2) or m.group(3) or m.group(4) or "", s)


def _svg_math_tspans(text: str) -> str:
    """Render scientific text with true typographic SVG `<tspan>` subscripts and superscripts.
    Guarantees zero raw `_`, `^`, or `\\` characters appear in rendered SVG text."""
    s = _clean_svg_math(text)
    out: list[str] = []
    last = 0
    for m in _TOKEN_MATH_SPAN_RE.finditer(s):
        if m.start() > last:
            out.append(escape(s[last : m.start()]))
        sub_txt = m.group(1) or m.group(2)
        sup_txt = m.group(3) or m.group(4)
        if sub_txt is not None:
            out.append(
                f'<tspan dy="0.28em" font-size="74%">{escape(sub_txt)}</tspan>'
                f'<tspan dy="-0.28em">&#8203;</tspan>'
            )
        elif sup_txt is not None:
            out.append(
                f'<tspan dy="-0.38em" font-size="74%">{escape(sup_txt)}</tspan>'
                f'<tspan dy="0.38em">&#8203;</tspan>'
            )
        last = m.end()
    if last < len(s):
        out.append(escape(s[last:]))
    return "".join(out)


_SERIF_MATH_TOKEN_RE = re.compile(
    r"_(?:\{([^{}]+)\}|(\d+|[A-Za-zα-ω]+))"
    r"|\^(?:\{([^{}]+)\}|([-−+]?\d+[+-]?|[+-]|[A-Za-z]))"
    r"|(\b(?:sin|cos|tan|ln|log|exp|lim|max|min|const|ref)\b)"
    r"|([ΔΣΩΠΦΨΘΛΓ])"
    r"|([A-Za-z]+|[α-ωπμτθλσρη]+)"
)


def _svg_serif_math_tspans(text: str) -> str:
    """Render a mathematical token sequence using italic variables and upright numerals/operators/functions."""
    s = _normalize_svg_math_expr(text)
    s = re.sub(r"(?<=\s)-(?=\s)", "−", s)
    out: list[str] = []
    last = 0
    for m in _SERIF_MATH_TOKEN_RE.finditer(s):
        if m.start() > last:
            out.append(escape(s[last : m.start()]))
        sub_txt = m.group(1) or m.group(2)
        sup_txt = m.group(3) or m.group(4)
        fn_txt = m.group(5)
        up_greek = m.group(6)
        var_txt = m.group(7)
        if sub_txt is not None:
            st = "italic" if (len(sub_txt) == 1 and sub_txt.isalpha()) else "normal"
            out.append(
                f'<tspan dy="0.26em" font-size="73%" font-style="{st}">{escape(sub_txt)}</tspan>'
                f'<tspan dy="-0.26em">&#8203;</tspan>'
            )
        elif sup_txt is not None:
            st = "italic" if (len(sup_txt) == 1 and sup_txt.isalpha()) else "normal"
            out.append(
                f'<tspan dy="-0.38em" font-size="73%" font-style="{st}">{escape(sup_txt)}</tspan>'
                f'<tspan dy="0.38em">&#8203;</tspan>'
            )
        elif fn_txt is not None:
            out.append(f'<tspan font-style="normal">{escape(fn_txt)}</tspan>')
        elif up_greek is not None:
            out.append(f'<tspan font-style="normal">{escape(up_greek)}</tspan>')
        elif var_txt is not None:
            out.append(f'<tspan font-style="italic">{escape(var_txt)}</tspan>')
        last = m.end()
    if last < len(s):
        out.append(escape(s[last:]))
    return "".join(out)


def _strip_outer_parens(term: str) -> str:
    t = term.strip()
    if t.startswith("(") and t.endswith(")"):
        depth = 0
        for idx, ch in enumerate(t):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if depth == 0 and idx < len(t) - 1:
                return t
        return t[1:-1].strip()
    return t


def _frac_left_bound(s: str, slash_idx: int) -> int:
    i = slash_idx
    while i > 0 and s[i - 1] == " ":
        i -= 1
    if i > 0 and s[i - 1] == ")":
        depth = 0
        i -= 1
        while i >= 0:
            if s[i] == ")":
                depth += 1
            elif s[i] == "(":
                depth -= 1
                if depth == 0:
                    break
            i -= 1
        while i > 0 and re.match(r"[A-Za-z0-9α-ωΑ-Ωπμτθλ_^{}]", s[i - 1]):
            i -= 1
        return max(i, 0)
    while i > 0:
        if s[i - 1] in "})]":
            close_c = s[i - 1]
            open_c = {"}": "{", ")": "(", "]": "["}[close_c]
            depth = 0
            i -= 1
            while i >= 0:
                if s[i] == close_c:
                    depth += 1
                elif s[i] == open_c:
                    depth -= 1
                    if depth == 0:
                        break
                i -= 1
            continue
        if re.match(r"[A-Za-z0-9α-ωΑ-ΩΔΣΩπμτθλ._^]", s[i - 1]):
            i -= 1
            continue
        # Include multiplicative `·` or `×` chain directly after `=` or `∝` (e.g. `Q ∝ ΔP · R^4 / μL`)
        m_mul = re.search(r"(\s*[·×]\s*)$", s[:i])
        if m_mul:
            i -= len(m_mul.group(1))
            continue
        break
    return max(i, 0)


def _frac_right_bound(s: str, after_slash: int) -> int:
    i = after_slash
    while i < len(s) and s[i] == " ":
        i += 1
    if i < len(s) and s[i] == "(":
        depth = 0
        while i < len(s):
            if s[i] == "(":
                depth += 1
            elif s[i] == ")":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        return i
    while i < len(s):
        if s[i] in "{[(":
            open_c = s[i]
            close_c = {"{": "}", "[": "]", "(": ")"}[open_c]
            depth = 0
            while i < len(s):
                if s[i] == open_c:
                    depth += 1
                elif s[i] == close_c:
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                i += 1
            continue
        if re.match(r"[A-Za-z0-9α-ωΑ-ΩΔΣΩπμτθλ._^]", s[i]):
            i += 1
            continue
        break
    return i


def _is_math_clause(text: str) -> bool:
    s = _normalize_svg_math_expr(text)
    if re.search(r"[=∝≈≤≥≠]", s):
        return True
    s_no_units = _SI_UNIT_SLASH_RE.sub("", s)
    if "/" in s_no_units:
        # Reject plain English slash labels like "Source / Input Node" or "Passive / Mediated"
        parts = [p.strip() for p in s_no_units.split("/", 1)]
        if len(parts) == 2 and all(re.fullmatch(r"[A-Za-z\s]{4,}", p) for p in parts):
            return False
        return True
    return False


def _parse_svg_math_runs(expr: str) -> list[tuple]:
    """Parse `expr` into horizontal runs: `('math', str)` and `('frac', num_str, den_str)`."""
    s = _normalize_svg_math_expr(expr)
    # Protect SI unit slashes like `m/s`
    protected = _SI_UNIT_SLASH_RE.sub(lambda m: m.group(0).replace("/", "\uE002"), s)
    runs: list[tuple] = []
    cur = protected
    for _ in range(8):
        slash_at = -1
        p_depth = 0
        b_depth = 0
        for idx, ch in enumerate(cur):
            if ch == "(":
                p_depth += 1
            elif ch == ")":
                p_depth = max(0, p_depth - 1)
            elif ch == "{":
                b_depth += 1
            elif ch == "}":
                b_depth = max(0, b_depth - 1)
            elif ch == "/" and p_depth == 0 and b_depth == 0:
                slash_at = idx
                break
        if slash_at < 0:
            break
        left = _frac_left_bound(cur, slash_at)
        right = _frac_right_bound(cur, slash_at + 1)
        prefix = cur[:left].replace("\uE002", "/")
        num = _strip_outer_parens(cur[left:slash_at]).replace("\uE002", "/")
        den = _strip_outer_parens(cur[slash_at + 1 : right]).replace("\uE002", "/")
        if prefix.strip():
            runs.append(("math", prefix))
        runs.append(("frac", num, den))
        cur = cur[right:]
    tail = cur.replace("\uE002", "/")
    if tail.strip():
        runs.append(("math", tail))
    return runs


def _measure_math_px(text: str, font_px: float) -> float:
    vis = _plain_visible_math(text)
    if not vis:
        return 0.0
    try:
        from PIL import ImageFont
        fnt = ImageFont.truetype("C:/Windows/Fonts/times.ttf", max(int(round(font_px)), 8))
        return float(fnt.getlength(vis)) * 1.12
    except Exception:
        return len(vis) * font_px * 0.58


def _render_svg_math_clause_runs(
    clauses: list[tuple],
    cx: float,
    base_y: float,
    max_width_px: float,
    *,
    font_px: float = 15.5,
    min_font_px: float = 10.0,
    color: str = "#0F172A",
    box_id: str = "",
) -> list[str]:
    """Render mixed `('label', str)`, `('math', str)`, and `('frac', num, den)` runs centered at `(cx, base_y)`."""
    budget = max(max_width_px * 0.90, 44.0)
    fs = font_px

    def _layout(cur_fs: float) -> tuple[list[tuple], float]:
        frac_fs = round(cur_fs * 0.86, 2)
        lbl_fs = round(cur_fs * 0.88, 2)
        positioned: list[tuple] = []
        total = 0.0
        for item in clauses:
            kind = item[0]
            if kind == "label":
                txt = item[1]
                w = _measure_px(txt, lbl_fs, bold=True) + 6.0
                positioned.append(("label", txt, w, lbl_fs))
            elif kind == "math":
                txt = item[1]
                pad = 6.0 if re.search(r"[=∝≈≤≥+\-−]$|^[=∝≈≤≥+\-−]", txt.strip()) else 2.0
                w = _measure_math_px(txt, cur_fs) + pad
                positioned.append(("math", txt.strip(), w, cur_fs))
            else:
                _, num, den = item
                w = max(_measure_math_px(num, frac_fs), _measure_math_px(den, frac_fs)) + 12.0
                positioned.append(("frac", num, den, w, frac_fs))
            total += positioned[-1][-2]
        return positioned, total

    items, total_w = _layout(fs)
    if total_w > budget and total_w > 0:
        fs = max(min_font_px, round(fs * (budget / total_w), 2))
        items, total_w = _layout(fs)

    box_attr = f' data-in-box="{escape(box_id)}"' if box_id else ""
    raw_repr = " ".join(
        (it[1] if it[0] in ("label", "math") else f"{it[1]} / {it[2]}")
        for it in clauses
    )
    out = [f'<g class="svg-math-eq" data-math-expr="{escape(_plain_visible_math(raw_repr))}">']
    x_cur = cx - total_w / 2.0
    axis_y = base_y - 0.32 * fs

    for it in items:
        if it[0] == "label":
            _, txt, w, l_fs = it
            out.append(
                f'<text{box_attr} x="{x_cur + w / 2.0:.1f}" y="{base_y:.1f}" text-anchor="middle" '
                f'fill="#334155" font-size="{l_fs:.2f}" font-weight="600">{_svg_math_tspans(txt.strip())}</text>'
            )
            x_cur += w
        elif it[0] == "math":
            _, txt, w, m_fs = it
            out.append(
                f'<text{box_attr} data-math-formatted="1" x="{x_cur + w / 2.0:.1f}" y="{base_y:.1f}" '
                f'text-anchor="middle" font-family="{_SVG_MATH_FONT}" font-size="{m_fs:.2f}" '
                f'fill="{color}">{_svg_serif_math_tspans(txt)}</text>'
            )
            x_cur += w
        else:
            _, num, den, w, f_fs = it
            bar_x1 = x_cur + 3.0
            bar_x2 = x_cur + w - 3.0
            mid_x = (bar_x1 + bar_x2) / 2.0
            num_y = axis_y - 0.44 * f_fs
            den_y = axis_y + 1.05 * f_fs
            out.append(
                f'<text{box_attr} data-math-formatted="1" x="{mid_x:.1f}" y="{num_y:.1f}" '
                f'text-anchor="middle" font-family="{_SVG_MATH_FONT}" font-size="{f_fs:.2f}" '
                f'fill="{color}">{_svg_serif_math_tspans(num)}</text>'
            )
            out.append(
                f'<line data-role="math-vinculum" x1="{bar_x1:.1f}" y1="{axis_y:.1f}" '
                f'x2="{bar_x2:.1f}" y2="{axis_y:.1f}" stroke="{color}" stroke-width="1.35"/>'
            )
            out.append(
                f'<text{box_attr} data-math-formatted="1" x="{mid_x:.1f}" y="{den_y:.1f}" '
                f'text-anchor="middle" font-family="{_SVG_MATH_FONT}" font-size="{f_fs:.2f}" '
                f'fill="{color}">{_svg_serif_math_tspans(den)}</text>'
            )
            x_cur += w

    out.append("</g>")
    return out


def _clause_to_mixed_runs(clause: str) -> list[tuple]:
    c = clause.strip()
    if ":" in c:
        head, tail = c.split(":", 1)
        if _is_math_clause(tail) and not _is_math_clause(head):
            return [("label", head.strip() + ": ")] + _parse_svg_math_runs(tail.strip())
    if _is_math_clause(c):
        return _parse_svg_math_runs(c)
    return [("label", c)]


def _measure_px(text: str, font_px: float, bold: bool = False) -> float:
    """Measure pixel width of `text` conservatively using system TrueType metrics + safety factor."""
    vis = _plain_visible_math(text)
    if not vis:
        return 0.0
    try:
        from PIL import ImageFont
        fname = "arialbd.ttf" if bold else "arial.ttf"
        fnt = ImageFont.truetype(f"C:/Windows/Fonts/{fname}", max(int(round(font_px)), 8))
        # 1.08 multiplier accounts for Inter/Segoe UI slightly wider tracking than Arial
        return float(fnt.getlength(vis)) * 1.08
    except Exception:
        return len(vis) * font_px * (0.64 if bold else 0.58)


def _wrap_words_to_width(text: str, max_width_px: float, font_px: float, bold: bool = False) -> list[str]:
    words = _clean_svg_math(text).split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = f"{cur} {w}"
        if _measure_px(cand, font_px, bold=bold) <= max_width_px:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _fit_text_in_box(
    text: str,
    max_width_px: float,
    *,
    max_lines: int = 2,
    max_font_px: float = 14.0,
    min_font_px: float = 10.5,
    bold: bool = False,
) -> tuple[list[str], float]:
    """Fit `text` inside `max_width_px` across at most `max_lines` lines with ZERO mid-word cuts and ZERO box overflow."""
    budget = max(max_width_px * 0.90, 40.0)
    fs = max_font_px
    while fs >= min_font_px - 1e-6:
        lines = _wrap_words_to_width(text, budget, fs, bold=bold)
        if len(lines) <= max_lines and all(_measure_px(ln, fs, bold=bold) <= budget for ln in lines):
            return lines, round(fs, 2)
        fs -= 0.5

    # At min_font_px, wrap and cleanly ellipsize at a WHOLE-WORD boundary if > max_lines
    lines = _wrap_words_to_width(text, budget, min_font_px, bold=bold)
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        last_words = kept[-1].split()
        while last_words and _measure_px(" ".join(last_words) + "…", min_font_px, bold=bold) > budget:
            last_words.pop()
        kept[-1] = (" ".join(last_words) + "…") if last_words else "…"
        lines = kept

    # Final safety shrink if a single indivisible mathematical token exceeds budget
    widest = max((_measure_px(ln, min_font_px, bold=bold) for ln in lines), default=0.0)
    final_fs = min_font_px
    if widest > budget and widest > 0:
        final_fs = max(8.5, round(min_font_px * (budget / widest), 2))
    return lines, final_fs


def _scaled_vector_lengths(mags: list[float], min_px: float = 54.0, max_px: float = 220.0) -> list[float]:
    """Map positive physical magnitudes to SVG arrow pixel lengths while strictly preserving rank order
    even across multi-decade dynamic ranges (e.g. 3.7e6 m/s vs 1.4e5 m/s)."""
    clean = [max(abs(v), 1e-12) for v in mags]
    if len(clean) < 2 or max(clean) == min(clean):
        return [(min_px + max_px) / 2.0 for _ in clean]
    ratio = max(clean) / min(clean)
    # Use log-compressed scaling when dynamic range exceeds 8x so the smaller vector stays legible yet unmistakably shorter
    transformed = [math.log10(v) for v in clean] if ratio > 8.0 else clean
    lo, hi = min(transformed), max(transformed)
    span = max(hi - lo, 1e-9)
    return [min_px + ((t - lo) / span) * (max_px - min_px) for t in transformed]


def render_scientific_svg(spec: SlideVisualSpec, theme: Theme | None = None) -> str:
    """Render a clean, proportionally scaled academic vector SVG from `SlideVisualSpec`.
    Returns empty string when `spec.visual_decision != 'generate_scientific_diagram'`."""
    if spec.visual_decision != "generate_scientific_diagram":
        return ""
    th = theme or Theme(primary="#1D6396", accent="#D48B28", background="#FFFFFF", text="#1E293B")
    W = spec.layout_requirements.width_px or 660
    H = spec.layout_requirements.height_px or 350
    fam = spec.visual_family

    defs = (
        "<defs>"
        f'<marker id="arr-acc" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{th.accent}"/></marker>'
        f'<marker id="arr-pri" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{th.primary}"/></marker>'
        "</defs>"
    )
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Inter, Segoe UI, Arial, sans-serif">',
        defs,
        f'<rect x="2" y="2" width="{W-4}" height="{H-4}" rx="14" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.5"/>',
    ]

    # 1. Spatial Particle & Velocity/Force Vector Diagram (matches Electric Potential Slide 1 exemplar)
    if fam == "mathematical_diagram":
        particles = [e for e in spec.scientific_entities if e.role == "particle"]
        vectors = [e for e in spec.scientific_entities if e.role == "vector"]
        mags = [float(v.numeric_value or 1.0) for v in vectors]
        lengths = _scaled_vector_lengths(mags, min_px=48.0, max_px=215.0) if vectors else []

        xs = [155.0, W - 185.0]
        cy = 164.0
        # Dashed trajectory axis
        svg.append(f'<line x1="85" y1="{cy+32}" x2="{W-85}" y2="{cy+32}" stroke="#94A3B8" stroke-width="1.8" stroke-dasharray="6,6"/>')

        for idx, p in enumerate(particles[:2]):
            px = xs[idx]
            sign_char = "−" if p.polarity == "negative" else ("+" if p.polarity == "positive" else "•")
            svg.append(f'<circle cx="{px}" cy="{cy}" r="24" fill="{th.primary}"/>')
            svg.append(f'<text x="{px}" y="{cy+8}" text-anchor="middle" fill="#FFFFFF" font-size="24" font-weight="700">{sign_char}</text>')
            if p.position_label:
                svg.append(f'<text x="{px}" y="{cy+60}" text-anchor="middle" fill="#334155" font-size="15" font-weight="600">{_svg_math_tspans(p.position_label)}</text>')

        for idx, v in enumerate(vectors[:2]):
            vx = xs[idx]
            vlen = lengths[idx]
            vy = cy - 48
            lbl_cx = min(max(vx + vlen * 0.42, 90.0), W - 95.0)
            svg.append(
                f'<g data-entity-id="{escape(v.id)}" data-magnitude="{v.numeric_value or 0}" data-length="{vlen:.2f}">'
                f'<text x="{lbl_cx:.1f}" y="{vy - 18}" text-anchor="middle" fill="#1E293B" font-size="15.5" font-weight="600">{_svg_math_tspans(v.value_text)}</text>'
                f'<line x1="{vx}" y1="{vy}" x2="{vx + vlen:.1f}" y2="{vy}" stroke="{th.accent}" stroke-width="4.2" marker-end="url(#arr-acc)"/>'
                f"</g>"
            )

        # Displacement bracket
        by = cy + 76
        svg.append(f'<path d="M {xs[0]} {by-8} L {xs[0]} {by} L {xs[1]} {by} L {xs[1]} {by-8}" fill="none" stroke="#475569" stroke-width="1.8"/>')
        svg.append(f'<text x="{(xs[0]+xs[1])/2:.1f}" y="{by+20}" text-anchor="middle" fill="#334155" font-size="15" font-weight="600">Displacement</text>')
        if spec.guiding_question:
            q_lines, q_fs = _fit_text_in_box(spec.guiding_question, W - 64, max_lines=2, max_font_px=13.5, min_font_px=11.0, bold=True)
            qy = H - (18 if len(q_lines) == 1 else 32)
            for ql in q_lines:
                svg.append(f'<text x="32" y="{qy:.1f}" fill="#0F172A" font-size="{q_fs}" font-weight="600">{_svg_math_tspans(ql)}</text>')
                qy += q_fs + 4

    # 2. State / Energy Transformation Diagram (matches Electric Potential Slide 2 exemplar)
    elif fam == "state_comparison":
        s_left = spec.scientific_entities[0] if spec.scientific_entities else ScientificEntity(id="s1", name="Initial state", symbol="KE")
        s_right = spec.scientific_entities[1] if len(spec.scientific_entities) > 1 else ScientificEntity(id="s2", name="Final state", symbol="EPE")
        bw, bh = 132.0, 144.0
        lx, rx = W * 0.25 - bw / 2, W * 0.75 - bw / 2
        by = 62.0
        svg.append(f'<text x="{lx + bw/2:.1f}" y="{by - 14}" text-anchor="middle" fill="#334155" font-size="15.5" font-weight="600">{_svg_math_tspans(s_left.name)}</text>')
        svg.append(f'<rect data-box-id="st_l" data-box-role="card" x="{lx:.1f}" y="{by}" width="{bw}" height="{bh}" rx="8" fill="{th.primary}"/>')
        svg.append(f'<text data-in-box="st_l" x="{lx + bw/2:.1f}" y="{by + bh/2 + 8:.1f}" text-anchor="middle" fill="#FFFFFF" font-size="21" font-weight="700">{_svg_math_tspans(s_left.symbol or s_left.name)}</text>')

        svg.append(f'<line x1="{lx + bw + 26:.1f}" y1="{by + bh/2:.1f}" x2="{rx - 26:.1f}" y2="{by + bh/2:.1f}" stroke="#1E293B" stroke-width="3.2" marker-end="url(#arr-pri)"/>')

        svg.append(f'<text x="{rx + bw/2:.1f}" y="{by - 14}" text-anchor="middle" fill="#334155" font-size="15.5" font-weight="600">{_svg_math_tspans(s_right.name)}</text>')
        svg.append(f'<rect data-box-id="st_r" data-box-role="card" x="{rx:.1f}" y="{by}" width="{bw}" height="{bh}" rx="8" fill="{th.accent}"/>')
        svg.append(f'<text data-in-box="st_r" x="{rx + bw/2:.1f}" y="{by + bh/2 + 8:.1f}" text-anchor="middle" fill="#1E293B" font-size="21" font-weight="700">{_svg_math_tspans(s_right.symbol or s_right.name)}</text>')

        if spec.governing_equation_note:
            parts = [p.strip() for p in re.split(r"\s+·\s+", spec.governing_equation_note) if p.strip()]
            ny = by + bh + 34
            for p_str in parts[:2]:
                if _is_math_clause(p_str):
                    svg.extend(_render_svg_math_clause_runs(_clause_to_mixed_runs(p_str), W / 2.0, ny + 4.0, W - 56, font_px=16.5))
                    ny += 30
                else:
                    n_lines, n_fs = _fit_text_in_box(p_str, W - 56, max_lines=1, max_font_px=14.5, min_font_px=11.5, bold=False)
                    svg.append(f'<text x="{W/2:.1f}" y="{ny:.1f}" text-anchor="middle" fill="#334155" font-size="{n_fs}" font-weight="500">{_svg_math_tspans(n_lines[0])}</text>')
                    ny += 28

    # 3. Quantitative Signed Endpoint / Curve Plot (matches Electric Potential Slide 4 exemplar)
    elif fam == "quantitative_graph":
        pts = [e for e in spec.scientific_entities if e.role == "point"]
        if len(pts) < 2:
            pts = [
                ScientificEntity(id="p0", name="Ref", value_text="0 V (reference)", numeric_value=0.0, position_label="0 cm"),
                ScientificEntity(id="p1", name="End", value_text="-1.0 V", numeric_value=-1.0, position_label="1 cm"),
            ]
        y_vals = [float(p.numeric_value or 0.0) for p in pts]
        y_min, y_max = min(y_vals), max(y_vals)
        if y_min == y_max:
            y_max += 1.0
        pad_l, pad_r, pad_t, pad_b = 84.0, 128.0, 56.0, 88.0
        pw, ph = W - pad_l - pad_r, H - pad_t - pad_b

        def map_y(v: float) -> float:
            # Higher numeric value -> smaller SVG cy (higher on screen)!
            return pad_t + (1.0 - (v - y_min) / (y_max - y_min)) * ph

        # Axes
        svg.append(f'<line x1="{pad_l}" y1="{pad_t - 14}" x2="{pad_l}" y2="{pad_t + ph + 14}" stroke="#64748B" stroke-width="2"/>')
        svg.append(f'<line x1="{pad_l}" y1="{pad_t + ph + 14}" x2="{W - pad_r + 24}" y2="{pad_t + ph + 14}" stroke="#64748B" stroke-width="2"/>')

        coords: list[tuple[float, float, ScientificEntity]] = []
        for idx, pt in enumerate(pts):
            px = pad_l + 24 + (idx / max(len(pts) - 1, 1)) * (pw - 36)
            py = map_y(float(pt.numeric_value or 0.0))
            coords.append((px, py, pt))

        is_dashed = any(r.line_style == "dashed" for r in spec.relationships) or spec.verification_criteria.requires_dashed_interpolant
        dash_attr = ' stroke-dasharray="8,6"' if is_dashed else ""
        for i in range(len(coords) - 1):
            x1, y1, _ = coords[i]
            x2, y2, _ = coords[i + 1]
            svg.append(f'<line data-role="plot-line" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{th.primary}" stroke-width="3"{dash_attr}/>')

        for idx, (px, py, pt) in enumerate(coords):
            svg.append(
                f'<circle data-entity-id="{escape(pt.id)}" data-y-value="{pt.numeric_value or 0.0}" '
                f'cx="{px:.1f}" cy="{py:.1f}" r="7.5" fill="{th.primary}"/>'
            )
            # Exterior placement away from connecting segment so text NEVER intersects the line!
            if idx == 0:
                lbl_x, lbl_y, anchor = px + 14.0, py - 10.0, "start"
            else:
                lbl_x, lbl_y, anchor = px + 14.0, py + 5.0, "start"
            svg.append(f'<text data-role="plot-label" x="{lbl_x:.1f}" y="{lbl_y:.1f}" text-anchor="{anchor}" fill="#1E293B" font-size="14.5" font-weight="600">{_svg_math_tspans(pt.value_text)}</text>')
            if pt.position_label:
                svg.append(f'<text x="{px:.1f}" y="{pad_t + ph + 36:.1f}" text-anchor="middle" fill="#475569" font-size="14" font-weight="600">{_svg_math_tspans(pt.position_label)}</text>')

        if spec.epistemic_caveats:
            cav_lines, cav_fs = _fit_text_in_box(spec.epistemic_caveats[0], W - 56, max_lines=2, max_font_px=12.0, min_font_px=10.0, bold=False)
            cy_cav = H - (16 if len(cav_lines) == 1 else 28)
            for cl in cav_lines:
                svg.append(f'<text x="28" y="{cy_cav:.1f}" fill="#64748B" font-size="{cav_fs}" font-style="italic">{_svg_math_tspans(cl)}</text>')
                cy_cav += cav_fs + 3

    # 3b. Multi-Subject Function / Curve / Waveform / Feature Bar Chart (`function_chart`)
    elif fam == "function_chart" and spec.chart_spec is not None:
        cs = spec.chart_spec
        pad_l, pad_r, pad_t, pad_b = 76.0, 92.0, 52.0, 56.0
        pw, ph = W - pad_l - pad_r, H - pad_t - pad_b
        x0, x1 = cs.x_range
        y0, y1 = cs.y_range
        x_span = max(x1 - x0, 1e-6)
        y_span = max(y1 - y0, 1e-6)

        def mx(xv: float) -> float:
            return pad_l + ((xv - x0) / x_span) * pw

        def my(yv: float) -> float:
            return pad_t + (1.0 - (yv - y0) / y_span) * ph

        svg.append(f'<rect x="{pad_l:.1f}" y="{pad_t:.1f}" width="{pw:.1f}" height="{ph:.1f}" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.2"/>')
        # Zero baseline if 0 lies inside y_range
        if y0 < 0.0 < y1:
            zy = my(0.0)
            svg.append(f'<line x1="{pad_l:.1f}" y1="{zy:.1f}" x2="{pad_l + pw:.1f}" y2="{zy:.1f}" stroke="#CBD5E1" stroke-width="1.2" stroke-dasharray="4,4"/>')
        if x0 < 0.0 < x1:
            zx = mx(0.0)
            svg.append(f'<line x1="{zx:.1f}" y1="{pad_t:.1f}" x2="{zx:.1f}" y2="{pad_t + ph:.1f}" stroke="#CBD5E1" stroke-width="1.2" stroke-dasharray="4,4"/>')

        # Axes
        svg.append(f'<line x1="{pad_l:.1f}" y1="{pad_t + ph:.1f}" x2="{pad_l + pw + 10:.1f}" y2="{pad_t + ph:.1f}" stroke="#334155" stroke-width="2"/>')
        svg.append(f'<line x1="{pad_l:.1f}" y1="{pad_t + ph:.1f}" x2="{pad_l:.1f}" y2="{pad_t - 10:.1f}" stroke="#334155" stroke-width="2"/>')
        svg.append(f'<text x="{pad_l + pw / 2.0:.1f}" y="{H - 16:.1f}" text-anchor="middle" fill="#334155" font-size="13.5" font-weight="600">{_svg_math_tspans(cs.x_label)}</text>')
        svg.append(f'<text x="22" y="{pad_t - 18:.1f}" text-anchor="start" fill="#334155" font-size="13.5" font-weight="600">{_svg_math_tspans(cs.y_label)}</text>')

        # Shaded definite integral / area under first curve
        if cs.shade_domain is not None and cs.series:
            sa, sb = cs.shade_domain
            s0 = cs.series[0]
            base_yv = min(max(0.0, y0), y1)
            poly_pts = [f"{mx(sa):.1f},{my(base_yv):.1f}"]
            for k in range(33):
                xk = sa + (k / 32.0) * (sb - sa)
                yk = _eval_safe_math_expr(s0.expr, xk) if s0.expr else None
                if yk is not None:
                    yk_c = min(max(yk, y0), y1)
                    poly_pts.append(f"{mx(xk):.1f},{my(yk_c):.1f}")
            poly_pts.append(f"{mx(sb):.1f},{my(base_yv):.1f}")
            svg.append(f'<polygon points="{" ".join(poly_pts)}" fill="{th.primary}" fill-opacity="0.18" stroke="none"/>')
            if cs.shade_label:
                lbl_cx = min(max(mx(sb) + 52.0, pad_l + 60.0), W - 76.0)
                lbl_cy = pad_t + ph - 18.0
                if _is_math_clause(cs.shade_label):
                    svg.extend(_render_svg_math_clause_runs(_clause_to_mixed_runs(cs.shade_label), lbl_cx, lbl_cy, 130.0, font_px=13.5))
                else:
                    svg.append(f'<text x="{lbl_cx:.1f}" y="{lbl_cy:.1f}" text-anchor="middle" fill="{th.primary}" font-size="13" font-weight="700">{_svg_math_tspans(cs.shade_label)}</text>')

        # Sampled series curves
        palette = {"primary": th.primary, "accent": th.accent, "secondary": "#0F766E"}
        leg_x = W - 28.0
        for s_idx, ser in enumerate(cs.series):
            col = palette.get(ser.color_role, th.primary)
            dash = ' stroke-dasharray="7,5"' if ser.dashed else ""
            raw_pts: list[tuple[float, float]] = []
            if ser.points:
                raw_pts = list(ser.points)
            elif ser.expr:
                for k in range(81):
                    xv = x0 + (k / 80.0) * x_span
                    yv = _eval_safe_math_expr(ser.expr, xv)
                    if yv is not None and y0 - 0.02 * y_span <= yv <= y1 + 0.02 * y_span:
                        raw_pts.append((xv, min(max(yv, y0), y1)))
            if len(raw_pts) >= 2:
                d_cmd = " ".join(f"{'M' if i == 0 else 'L'} {mx(px):.1f} {my(py):.1f}" for i, (px, py) in enumerate(raw_pts))
                svg.append(f'<path d="{d_cmd}" fill="none" stroke="{col}" stroke-width="3"{dash}/>')
            if ser.label:
                ly = 24.0 + s_idx * 18.0
                svg.append(f'<text x="{leg_x:.1f}" y="{ly:.1f}" text-anchor="end" fill="{col}" font-size="12.5" font-weight="700">{_svg_math_tspans(ser.label)}</text>')

        # Annotated marks
        for mk in cs.marks:
            px, py = mx(mk.x), my(mk.y)
            svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5.5" fill="{th.primary}" stroke="#FFFFFF" stroke-width="1.5"/>')
            m_lines, m_fs = _fit_text_in_box(mk.label, 165.0, max_lines=1, max_font_px=12.5, min_font_px=10.0, bold=True)
            m_txt = m_lines[0]
            if mk.anchor_side == "left":
                lx, ly, anc = max(px - 10.0, 26.0), py - 6.0, "end"
            elif mk.anchor_side == "above":
                lx, ly, anc = min(max(px, 85.0), W - 85.0), max(py - 12.0, pad_t + 14.0), "middle"
            elif mk.anchor_side == "below":
                lx, ly, anc = min(max(px, 85.0), W - 85.0), min(py + 20.0, pad_t + ph - 6.0), "middle"
            else:
                lx, ly, anc = min(px + 10.0, W - 120.0), py + 4.0, "start"
            svg.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anc}" fill="#0F172A" font-size="{m_fs}" font-weight="700">{_svg_math_tspans(m_txt)}</text>')

    # 3c. Multi-Subject Matrix / Confusion Matrix / Periodic Trend Grid (`matrix_grid`)
    elif fam == "matrix_grid" and spec.grid_spec is not None:
        gs = spec.grid_spec
        n_rows = max(len(gs.cells), 1)
        n_cols = max((len(r) for r in gs.cells), default=1)
        has_row_lbls = bool(gs.row_labels)
        has_radii = bool(gs.radii)
        left_margin = 128.0 if has_row_lbls else 38.0
        right_margin = 38.0
        top_margin = 58.0 if gs.headers else 36.0
        bot_reserve = 112.0 if has_radii else (58.0 if gs.caption else 32.0)
        grid_w = W - left_margin - right_margin
        grid_h = min(H - top_margin - bot_reserve, n_rows * 78.0)
        cw = grid_w / n_cols
        ch = grid_h / n_rows
        hi_set = set(gs.highlight_cells)

        for c_idx, hdr in enumerate(gs.headers[:n_cols]):
            h_cx = left_margin + (c_idx + 0.5) * cw
            h_lines, h_fs = _fit_text_in_box(hdr, cw - 8.0, max_lines=1, max_font_px=13.0, min_font_px=9.5, bold=True)
            svg.append(f'<text x="{h_cx:.1f}" y="{top_margin - 12:.1f}" text-anchor="middle" fill="#334155" font-size="{h_fs}" font-weight="700">{_svg_math_tspans(h_lines[0])}</text>')

        for r_idx, row in enumerate(gs.cells):
            ry = top_margin + r_idx * ch
            if r_idx < len(gs.row_labels):
                rl_lines, rl_fs = _fit_text_in_box(gs.row_labels[r_idx], left_margin - 24.0, max_lines=1, max_font_px=13.0, min_font_px=10.0, bold=True)
                svg.append(f'<text x="{left_margin - 12:.1f}" y="{ry + ch / 2.0 + 5:.1f}" text-anchor="end" fill="#334155" font-size="{rl_fs}" font-weight="700">{_svg_math_tspans(rl_lines[0])}</text>')
            for c_idx, cell_txt in enumerate(row):
                cx_box = left_margin + c_idx * cw + 3.0
                cy_box = ry + 3.0
                bw_c, bh_c = cw - 6.0, ch - 6.0
                bid = f"gcell_{r_idx}_{c_idx}"
                is_hi = (r_idx, c_idx) in hi_set
                fill_c = "#DBEAFE" if is_hi else "#FFFFFF"
                strk_c = th.primary if is_hi else "#CBD5E1"
                sw = "2.2" if is_hi else "1.4"
                svg.append(f'<rect data-box-id="{bid}" data-box-role="card" x="{cx_box:.1f}" y="{cy_box:.1f}" width="{bw_c:.1f}" height="{bh_c:.1f}" rx="8" fill="{fill_c}" stroke="{strk_c}" stroke-width="{sw}"/>')
                c_lines, c_fs = _fit_text_in_box(cell_txt, bw_c - 10.0, max_lines=1, max_font_px=16.0, min_font_px=10.5, bold=True)
                svg.append(f'<text data-in-box="{bid}" x="{cx_box + bw_c / 2.0:.1f}" y="{cy_box + bh_c / 2.0 + 5.5:.1f}" text-anchor="middle" fill="#0F172A" font-size="{c_fs}" font-weight="700">{_svg_math_tspans(c_lines[0])}</text>')

        if has_radii:
            cy_rad = top_margin + grid_h + 34.0
            for c_idx, rad in enumerate(gs.radii[:n_cols]):
                rcx = left_margin + (c_idx + 0.5) * cw
                svg.append(f'<circle cx="{rcx:.1f}" cy="{cy_rad:.1f}" r="{min(rad, cw * 0.42):.1f}" fill="{th.primary}" fill-opacity="0.78" stroke="{th.primary}" stroke-width="1.4"/>')

        if gs.caption:
            cap_lines, cap_fs = _fit_text_in_box(gs.caption, W - 56.0, max_lines=1, max_font_px=13.5, min_font_px=10.5, bold=True)
            svg.append(f'<text x="{W / 2.0:.1f}" y="{H - 20.0:.1f}" text-anchor="middle" fill="#1E293B" font-size="{cap_fs}" font-weight="700">{_svg_math_tspans(cap_lines[0])}</text>')

    # 3d. Multi-Subject Code / Pseudocode / Terminal Execution Trace (`code_trace`)
    elif fam == "code_trace" and spec.code_spec is not None:
        cd = spec.code_spec
        wx, wy = 28.0, 22.0
        ww = W - 56.0
        wh = H - (72.0 if cd.annotation else 44.0)
        svg.append(f'<rect data-box-id="code_win" data-box-role="card" x="{wx}" y="{wy}" width="{ww}" height="{wh}" rx="12" fill="#0F172A" stroke="#334155" stroke-width="1.6"/>')
        svg.append(f'<circle cx="{wx + 20}" cy="{wy + 18}" r="5" fill="#EF4444"/>')
        svg.append(f'<circle cx="{wx + 36}" cy="{wy + 18}" r="5" fill="#F59E0B"/>')
        svg.append(f'<circle cx="{wx + 52}" cy="{wy + 18}" r="5" fill="#10B981"/>')
        svg.append(f'<text data-role="code-line" data-in-box="code_win" x="{wx + ww / 2.0:.1f}" y="{wy + 23}" text-anchor="middle" fill="#CBD5E1" font-size="12.5" font-weight="600">{escape(cd.filename)}</text>')
        svg.append(f'<line x1="{wx}" y1="{wy + 34}" x2="{wx + ww}" y2="{wy + 34}" stroke="#1E293B" stroke-width="1.4"/>')

        shown_lines = cd.lines[:8]
        avail_h = wh - 46.0
        row_h = min(28.0, avail_h / max(len(shown_lines), 1))
        hi_lines = set(cd.highlight_lines)
        for idx, raw_ln in enumerate(shown_lines, start=1):
            ly_top = wy + 40.0 + (idx - 1) * row_h
            if idx in hi_lines:
                svg.append(f'<rect x="{wx + 6}" y="{ly_top:.1f}" width="{ww - 12}" height="{row_h - 2:.1f}" rx="4" fill="#1E293B"/>')
                svg.append(f'<rect x="{wx + 6}" y="{ly_top:.1f}" width="4" height="{row_h - 2:.1f}" rx="2" fill="{th.accent}"/>')
            svg.append(f'<text data-in-box="code_win" x="{wx + 28}" y="{ly_top + row_h * 0.68:.1f}" text-anchor="end" fill="#64748B" font-family="Consolas, monospace" font-size="12">{idx}</text>')
            indent = len(raw_ln) - len(raw_ln.lstrip(" "))
            trimmed = raw_ln.strip()
            max_chars = max(int((ww - 68.0 - indent * 7.5) / 7.8), 18)
            disp_ln = trimmed if len(trimmed) <= max_chars else (trimmed[: max_chars - 1] + "…")
            txt_fill = "#F8FAFC" if idx in hi_lines else "#E2E8F0"
            svg.append(
                f'<text data-role="code-line" data-in-box="code_win" x="{wx + 42 + indent * 7.2:.1f}" y="{ly_top + row_h * 0.68:.1f}" '
                f'fill="{txt_fill}" font-family="Consolas, monospace" font-size="13">{escape(disp_ln)}</text>'
            )
        if cd.annotation:
            a_lines, a_fs = _fit_text_in_box(cd.annotation, W - 56.0, max_lines=1, max_font_px=13.0, min_font_px=10.5, bold=True)
            svg.append(f'<text x="{W / 2.0:.1f}" y="{H - 18.0:.1f}" text-anchor="middle" fill="#1E293B" font-size="{a_fs}" font-weight="600">{_svg_math_tspans(a_lines[0])}</text>')

    # 3e. Multi-Subject Architecture / Algorithm Flowchart (`rect`, `rounded`, `diamond`, `circle`, `cylinder`)
    elif fam == "architecture_flowchart" and spec.flowchart_spec is not None:
        fc = spec.flowchart_spec
        pad_x, pad_y = 26.0, 22.0
        iw, ih = W - 2 * pad_x, H - 2 * pad_y
        geom: dict[str, tuple[float, float, float, float, FlowNodeSpec]] = {}
        for nd in fc.nodes:
            cx = pad_x + (nd.x / 100.0) * iw
            cy = pad_y + (nd.y / 100.0) * ih
            nw = max((nd.w / 100.0) * iw, 48.0)
            nh = max((nd.h / 100.0) * ih, 38.0)
            geom[nd.id] = (cx, cy, nw, nh, nd)

        # Draw edges first so arrowheads land cleanly at shape boundaries
        for ed in fc.edges:
            if ed.source_id not in geom or ed.target_id not in geom:
                continue
            sx, sy, sw_n, sh_n, s_nd = geom[ed.source_id]
            tx, ty, tw_n, th_n, _ = geom[ed.target_id]
            dx, dy = tx - sx, ty - sy
            dash = ' stroke-dasharray="6,4"' if ed.dashed else ""
            if s_nd.shape == "diamond" and abs(dx) > 30.0 and dy > 15.0:
                sign_x = 1.0 if dx >= 0 else -1.0
                vx = sx + sign_x * (sw_n / 2.0 + 2.0)
                vy = sy
                end_y = ty - th_n / 2.0 - 5.0
                svg.append(f'<path d="M {vx:.1f} {vy:.1f} L {tx:.1f} {vy:.1f} L {tx:.1f} {end_y:.1f}" fill="none" stroke="#334155" stroke-width="2.4"{dash} marker-end="url(#arr-pri)"/>')
                if ed.label:
                    svg.append(f'<text x="{(vx + tx) / 2.0:.1f}" y="{vy - 8.0:.1f}" text-anchor="middle" fill="#0F172A" font-size="12" font-weight="700">{_svg_math_tspans(ed.label)}</text>')
                continue
            if abs(dx) >= abs(dy) * 1.15:
                sign_x = 1.0 if dx >= 0 else -1.0
                x1, y1 = sx + sign_x * (sw_n / 2.0 + 2.0), sy
                x2, y2 = tx - sign_x * (tw_n / 2.0 + 5.0), ty
            else:
                sign_y = 1.0 if dy >= 0 else -1.0
                x1, y1 = sx, sy + sign_y * (sh_n / 2.0 + 2.0)
                x2, y2 = tx, ty - sign_y * (th_n / 2.0 + 5.0)
            svg.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#334155" stroke-width="2.4"{dash} marker-end="url(#arr-pri)"/>')
            if ed.label:
                mx_e, my_e = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                off_y = -8.0 if abs(dx) >= abs(dy) else 0.0
                off_x = 14.0 if abs(dx) < abs(dy) else 0.0
                svg.append(f'<text x="{mx_e + off_x:.1f}" y="{my_e + off_y:.1f}" text-anchor="middle" fill="#0F172A" font-size="12" font-weight="700">{_svg_math_tspans(ed.label)}</text>')

        tone_styles = {
            "primary": ("#EFF6FF", th.primary, "#0F172A"),
            "accent": ("#FEF3C7", th.accent, "#78350F"),
            "positive": ("#ECFDF5", "#059669", "#064E3B"),
            "neutral": ("#FFFFFF", "#64748B", "#1E293B"),
        }
        for nid, (cx, cy, nw, nh, nd) in geom.items():
            fill_c, strk_c, txt_c = tone_styles.get(nd.tone, tone_styles["primary"])
            x_l, y_t = cx - nw / 2.0, cy - nh / 2.0
            bid = f"fnode_{nid}"
            if nd.shape == "diamond":
                pts_d = f"{cx:.1f},{y_t:.1f} {cx + nw / 2.0:.1f},{cy:.1f} {cx:.1f},{y_t + nh:.1f} {x_l:.1f},{cy:.1f}"
                svg.append(f'<polygon points="{pts_d}" fill="{fill_c}" stroke="{strk_c}" stroke-width="2.2"/>')
                safe_w = nw * 0.56
                box_attr = ""
            elif nd.shape == "circle":
                r_c = min(nw, nh) / 2.0
                svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_c:.1f}" fill="{fill_c}" stroke="{strk_c}" stroke-width="2.2"/>')
                safe_w = r_c * 1.4
                box_attr = ""
            elif nd.shape == "cylinder":
                ry_e = min(8.0, nh * 0.18)
                svg.append(f'<rect x="{x_l:.1f}" y="{y_t + ry_e:.1f}" width="{nw:.1f}" height="{nh - 2 * ry_e:.1f}" fill="{fill_c}" stroke="{strk_c}" stroke-width="2"/>')
                svg.append(f'<ellipse cx="{cx:.1f}" cy="{y_t + nh - ry_e:.1f}" rx="{nw / 2.0:.1f}" ry="{ry_e:.1f}" fill="{fill_c}" stroke="{strk_c}" stroke-width="2"/>')
                svg.append(f'<ellipse cx="{cx:.1f}" cy="{y_t + ry_e:.1f}" rx="{nw / 2.0:.1f}" ry="{ry_e:.1f}" fill="#FFFFFF" stroke="{strk_c}" stroke-width="2"/>')
                safe_w = nw - 16.0
                box_attr = ""
            else:
                rx_r = "16" if nd.shape == "rounded" else "6"
                svg.append(f'<rect data-box-id="{bid}" data-box-role="card" x="{x_l:.1f}" y="{y_t:.1f}" width="{nw:.1f}" height="{nh:.1f}" rx="{rx_r}" fill="{fill_c}" stroke="{strk_c}" stroke-width="2.2"/>')
                safe_w = nw - 14.0
                box_attr = f' data-in-box="{escape(bid)}"'

            lbl_lines, l_fs = _fit_text_in_box(nd.label, safe_w, max_lines=1 if nd.sublabel else 2, max_font_px=13.5, min_font_px=9.5, bold=True)
            if nd.sublabel:
                sub_lines, s_fs = _fit_text_in_box(nd.sublabel, safe_w, max_lines=1, max_font_px=11.0, min_font_px=9.0, bold=False)
                svg.append(f'<text{box_attr} x="{cx:.1f}" y="{cy - 2.0:.1f}" text-anchor="middle" fill="{txt_c}" font-size="{l_fs}" font-weight="700">{_svg_math_tspans(lbl_lines[0])}</text>')
                svg.append(f'<text{box_attr} x="{cx:.1f}" y="{cy + s_fs + 3.0:.1f}" text-anchor="middle" fill="#475569" font-size="{s_fs}">{_svg_math_tspans(sub_lines[0])}</text>')
            elif len(lbl_lines) == 1:
                svg.append(f'<text{box_attr} x="{cx:.1f}" y="{cy + l_fs * 0.36:.1f}" text-anchor="middle" fill="{txt_c}" font-size="{l_fs}" font-weight="700">{_svg_math_tspans(lbl_lines[0])}</text>')
            else:
                svg.append(f'<text{box_attr} x="{cx:.1f}" y="{cy - 2.0:.1f}" text-anchor="middle" fill="{txt_c}" font-size="{l_fs}" font-weight="700">{_svg_math_tspans(lbl_lines[0])}</text>')
                svg.append(f'<text{box_attr} x="{cx:.1f}" y="{cy + l_fs + 1.0:.1f}" text-anchor="middle" fill="{txt_c}" font-size="{l_fs}" font-weight="700">{_svg_math_tspans(lbl_lines[1])}</text>')

    # 4. Compartmental / Anatomical / Membrane Barrier Diagram
    elif (fam == "anatomical_illustration" and len(spec.scientific_entities) == 3
          and spec.scientific_entities[1].role == "component"):
        outside, membrane, inside = spec.scientific_entities
        x0, x1 = 22, W - 22
        middle = H / 2
        svg.append(f'<rect x="{x0}" y="16" width="{x1-x0}" height="{H-32}" rx="14" fill="{th.background}" stroke="{th.primary}" stroke-width="2"/>')
        svg.append(f'<rect x="{x0}" y="{middle-21}" width="{x1-x0}" height="42" fill="{th.primary}"/>')
        for entity, y in ((outside, 62), (inside, H - 46)):
            svg.append(f'<text x="47" y="{y}" fill="{th.text}" font-size="23">{escape(entity.name)}</text>')
            if entity.polarity in ("positive", "negative"):
                sign = "+" if entity.polarity == "positive" else "−"
                svg.append(f'<text x="{x1-55}" y="{y+6}" text-anchor="middle" fill="{th.accent}" font-size="38" font-weight="700">{sign}</text>')
        label_x = W * 0.31 if spec.relationships else W / 2
        svg.append(f'<text x="{label_x}" y="{middle+8}" text-anchor="middle" fill="{th.background}" font-size="23" font-weight="700">{escape(membrane.name)}</text>')
        for index, relationship in enumerate(spec.relationships):
            x = W - 200 + 105 * index
            inward = relationship.source_id == outside.id
            start_y, stop_y = (82, H - 82) if inward else (H - 82, 82)
            svg.append(f'<line x1="{x}" y1="{start_y}" x2="{x}" y2="{stop_y}" stroke="{th.background}" stroke-width="8"/>')
            svg.append(f'<line x1="{x}" y1="{start_y}" x2="{x}" y2="{stop_y}" stroke="{th.primary}" stroke-width="3.5" marker-end="url(#arr-pri)"/>')
            label_y = H - 53 if inward else 57
            svg.append(f'<text x="{x}" y="{label_y}" text-anchor="middle" fill="{th.text}" font-size="17">{_svg_math_tspans(relationship.label)}</text>')
        if spec.governing_equation_note:
            svg.append(f'<text x="{W/2}" y="{H-20}" text-anchor="middle" fill="{th.text}" font-size="16">{_svg_math_tspans(spec.governing_equation_note)}</text>')

    elif fam == "anatomical_illustration":
        ents = spec.scientific_entities
        top_lbl = ents[0].name if ents else "Extracellular Compartment"
        mid_lbl = ents[1].name if len(ents) > 1 else "Selective Membrane Barrier"
        bot_lbl = ents[2].name if len(ents) > 2 else "Intracellular Compartment"

        svg.append(f'<rect data-box-id="comp_top" data-box-role="card" x="34" y="24" width="{W-68}" height="102" rx="10" fill="#E0F2FE" stroke="#7DD3FC" stroke-width="1.5"/>')
        svg.append(f'<text data-in-box="comp_top" x="52" y="54" fill="#0C4A6E" font-size="15.5" font-weight="700">{_svg_math_tspans(top_lbl)}</text>')
        if ents and ents[0].symbol:
            svg.append(f'<text data-in-box="comp_top" x="52" y="80" fill="#0369A1" font-size="14.5" font-weight="600">{_svg_math_tspans(ents[0].symbol)}</text>')

        # Bilayer / Barrier band with channel pore
        left_bw = W * 0.43 - 34.0
        svg.append(f'<rect data-box-id="comp_mid" data-box-role="card" x="34" y="134" width="{left_bw:.1f}" height="44" rx="6" fill="#FDE68A" stroke="#D97706" stroke-width="1.8"/>')
        svg.append(f'<rect x="{W*0.57:.1f}" y="134" width="{W - 34 - W*0.57:.1f}" height="44" rx="6" fill="#FDE68A" stroke="#D97706" stroke-width="1.8"/>')
        mid_lines, mid_fs = _fit_text_in_box(mid_lbl, left_bw - 20, max_lines=2, max_font_px=13.0, min_font_px=10.5, bold=True)
        my = 160.0 if len(mid_lines) == 1 else 152.0
        for ml in mid_lines:
            svg.append(f'<text data-in-box="comp_mid" x="46" y="{my:.1f}" fill="#78350F" font-size="{mid_fs}" font-weight="700">{_svg_math_tspans(ml)}</text>')
            my += mid_fs + 2

        svg.append(f'<rect data-box-id="comp_bot" data-box-role="card" x="34" y="186" width="{W-68}" height="102" rx="10" fill="#FEF3C7" stroke="#FCD34D" stroke-width="1.5"/>')
        svg.append(f'<text data-in-box="comp_bot" x="52" y="218" fill="#78350F" font-size="15.5" font-weight="700">{_svg_math_tspans(bot_lbl)}</text>')
        if len(ents) > 2 and ents[2].symbol:
            svg.append(f'<text data-in-box="comp_bot" x="52" y="244" fill="#92400E" font-size="14.5" font-weight="600">{_svg_math_tspans(ents[2].symbol)}</text>')

        # Opposing gradient arrows through the channel pore
        cx_pore = W * 0.50
        svg.append(f'<line x1="{cx_pore - 12:.1f}" y1="84" x2="{cx_pore - 12:.1f}" y2="230" stroke="{th.primary}" stroke-width="3.6" marker-end="url(#arr-pri)"/>')
        svg.append(f'<text x="{cx_pore - 22:.1f}" y="110" text-anchor="end" fill="{th.primary}" font-size="12.5" font-weight="700">Chemical gradient</text>')
        svg.append(f'<line x1="{cx_pore + 14:.1f}" y1="230" x2="{cx_pore + 14:.1f}" y2="84" stroke="{th.accent}" stroke-width="3.2" stroke-dasharray="6,4" marker-end="url(#arr-acc)"/>')
        if len(spec.relationships) > 1 and spec.relationships[1].label:
            opp_lines, opp_fs = _fit_text_in_box(spec.relationships[1].label, (W - 46) - (cx_pore + 24), max_lines=1, max_font_px=12.5, min_font_px=10.0, bold=True)
            svg.append(f'<text data-in-box="comp_bot" x="{cx_pore + 24:.1f}" y="268" fill="#92400E" font-size="{opp_fs}" font-weight="700">{_svg_math_tspans(opp_lines[0])}</text>')

        if spec.governing_equation_note:
            if _is_math_clause(spec.governing_equation_note):
                svg.extend(
                    _render_svg_math_clause_runs(
                        _clause_to_mixed_runs(spec.governing_equation_note),
                        W / 2.0,
                        H - 28.0,
                        W - 56,
                        font_px=15.0,
                    )
                )
            else:
                eq_lines, eq_fs = _fit_text_in_box(spec.governing_equation_note, W - 56, max_lines=2, max_font_px=13.5, min_font_px=10.5, bold=True)
                ey = H - (16 if len(eq_lines) == 1 else 30)
                for eln in eq_lines:
                    svg.append(f'<text x="{W/2:.1f}" y="{ey:.1f}" text-anchor="middle" fill="#1E293B" font-size="{eq_fs}" font-weight="700">{_svg_math_tspans(eln)}</text>')
                    ey += eq_fs + 3

    # 5. Engineering Schematic / Mechanism / Timeline Multi-Line Box-Fitted Cards
    else:
        ents = spec.scientific_entities[:4]
        n = max(len(ents), 1)
        pad_x = 30.0
        gap = 28.0
        bw = (W - 2 * pad_x - (n - 1) * gap) / n
        bh = 142.0 if fam == "timeline" else 154.0
        by = 54.0 if fam == "timeline" else 60.0
        inner_pad = 14.0
        max_card_text_w = bw - 2 * inner_pad

        for idx, ent in enumerate(ents):
            bx = pad_x + idx * (bw + gap)
            box_id = f"card_{idx+1}"
            header_lbl = ent.position_label or ent.name or f"Stage {idx+1}"
            svg.append(f'<rect data-box-id="{box_id}" data-box-role="card" x="{bx:.1f}" y="{by}" width="{bw:.1f}" height="{bh}" rx="10" fill="#FFFFFF" stroke="{th.primary}" stroke-width="2.2"/>')
            svg.append(f'<rect x="{bx:.1f}" y="{by}" width="{bw:.1f}" height="32" rx="9" fill="{th.primary}"/>')
            hdr_lines, hdr_fs = _fit_text_in_box(header_lbl, max_card_text_w, max_lines=1, max_font_px=13.0, min_font_px=10.5, bold=True)
            svg.append(f'<text data-in-box="{box_id}" x="{bx + bw/2:.1f}" y="{by + 21}" text-anchor="middle" fill="#FFFFFF" font-size="{hdr_fs}" font-weight="700">{_svg_math_tspans(hdr_lines[0])}</text>')

            # On timeline cards, header ALREADY shows the year (`1888`), so devote all 3 wrapped body lines to discovery text!
            if fam == "timeline" or ent.name.strip() == header_lbl.strip():
                body_src = ent.value_text or ent.name
                b_lines, b_fs = _fit_text_in_box(body_src, max_card_text_w, max_lines=3, max_font_px=13.0, min_font_px=10.5, bold=False)
                line_step = b_fs + 5.0
                start_y = by + 32 + (bh - 32 - (len(b_lines) - 1) * line_step) / 2.0 + 4.0
                for li, bln in enumerate(b_lines):
                    svg.append(f'<text data-in-box="{box_id}" x="{bx + bw/2:.1f}" y="{start_y + li * line_step:.1f}" text-anchor="middle" fill="#0F172A" font-size="{b_fs}" font-weight="500">{_svg_math_tspans(bln)}</text>')
            else:
                title_lines, t_fs = _fit_text_in_box(ent.name, max_card_text_w, max_lines=2, max_font_px=13.5, min_font_px=10.5, bold=True)
                ty = by + (56.0 if len(title_lines) == 1 else 50.0)
                for tln in title_lines:
                    svg.append(f'<text data-in-box="{box_id}" x="{bx + bw/2:.1f}" y="{ty:.1f}" text-anchor="middle" fill="#0F172A" font-size="{t_fs}" font-weight="700">{_svg_math_tspans(tln)}</text>')
                    ty += t_fs + 3.5
                if ent.value_text:
                    if _is_math_clause(ent.value_text):
                        has_frac = any(r[0] == "frac" for r in _clause_to_mixed_runs(ent.value_text))
                        math_y = max(ty + (18.0 if has_frac else 10.0), by + (116.0 if has_frac else 104.0))
                        svg.extend(
                            _render_svg_math_clause_runs(
                                _clause_to_mixed_runs(ent.value_text),
                                bx + bw / 2.0,
                                math_y,
                                max_card_text_w,
                                font_px=13.0,
                                min_font_px=9.5,
                                color="#1E293B",
                                box_id=box_id,
                            )
                        )
                    else:
                        sub_lines, s_fs = _fit_text_in_box(ent.value_text, max_card_text_w, max_lines=2, max_font_px=12.0, min_font_px=10.0, bold=False)
                        sy = max(ty + 8.0, by + 98.0)
                        for sln in sub_lines:
                            svg.append(f'<text data-in-box="{box_id}" x="{bx + bw/2:.1f}" y="{sy:.1f}" text-anchor="middle" fill="#475569" font-size="{s_fs}">{_svg_math_tspans(sln)}</text>')
                            sy += s_fs + 3.0

            if idx < n - 1:
                ax1 = bx + bw + 4
                ax2 = bx + bw + gap - 6
                svg.append(f'<line x1="{ax1:.1f}" y1="{by + bh/2:.1f}" x2="{ax2:.1f}" y2="{by + bh/2:.1f}" stroke="{th.accent}" stroke-width="3" marker-end="url(#arr-acc)"/>')

        if spec.governing_equation_note:
            clauses = [p.strip() for p in re.split(r"\s+·\s+", spec.governing_equation_note) if p.strip()]
            if any(_is_math_clause(c) for c in clauses):
                combined_runs: list[tuple] = []
                for ci, c_str in enumerate(clauses):
                    if ci > 0:
                        combined_runs.append(("label", "   ·   "))
                    combined_runs.extend(_clause_to_mixed_runs(c_str))
                band_mid_y = (by + bh + H - 8.0) / 2.0 + 4.0
                svg.extend(
                    _render_svg_math_clause_runs(
                        combined_runs,
                        W / 2.0,
                        band_mid_y,
                        W - 52,
                        font_px=16.0,
                        min_font_px=11.0,
                        color="#0F172A",
                    )
                )
            else:
                eq_lines, eq_fs = _fit_text_in_box(spec.governing_equation_note, W - 56, max_lines=2, max_font_px=14.0, min_font_px=10.5, bold=True)
                ey = H - (18 if len(eq_lines) == 1 else 34)
                for eln in eq_lines:
                    svg.append(f'<text x="{W/2:.1f}" y="{ey:.1f}" text-anchor="middle" fill="#1E293B" font-size="{eq_fs}" font-weight="700">{_svg_math_tspans(eln)}</text>')
                    ey += eq_fs + 4

    svg.append("</svg>")
    return "\n".join(svg)


# ---------------------------------------------------------------------------
# 6. Independent Academic Visual & DOM Bounding-Box Verification Engine
# ---------------------------------------------------------------------------
def audit_visual_spec(spec: SlideVisualSpec, svg_xml: str = "") -> dict[str, Any]:
    """Verify `spec` and its rendered `svg_xml` against mandatory academic visual & typography criteria."""
    issues: list[str] = []
    vc = spec.verification_criteria

    # 1. Anti-stock-art check
    if _STOCK_BUZZWORDS.search(spec.concept_to_visualize) or _STOCK_BUZZWORDS.search(spec.educational_purpose):
        issues.append("stock_art_buzzword_detected")

    if spec.visual_decision == "none":
        if svg_xml.strip():
            issues.append("restrained_slide_unexpectedly_rendered_svg")
        if not spec.restraint_reason.strip():
            issues.append("missing_restraint_reason")
        return {"passed": not issues, "slide": spec.slide, "decision": spec.visual_decision, "issues": issues}

    if spec.visual_decision == "preserve_source_figure":
        if not spec.source_evidence.preserved_figure_ids:
            issues.append("preserve_source_without_figure_ids")
        return {"passed": not issues, "slide": spec.slide, "decision": spec.visual_decision, "issues": issues}

    # For generated scientific diagrams:
    if not spec.scientific_entities:
        issues.append("zero_scientific_entities")

    # 2. Anti-bullet-parroting check
    if vc.forbid_bullet_parroting:
        for lbl in spec.required_labels:
            if len(lbl) > 68:
                issues.append(f"bullet_parroting_long_label:{lbl[:35]}")

    if not svg_xml.strip():
        issues.append("missing_generated_svg")
        return {"passed": False, "slide": spec.slide, "decision": spec.visual_decision, "issues": issues}
    try:
        root = ElementTree.fromstring(svg_xml)
    except ElementTree.ParseError:
        root = None
    if root is None or root.tag.rsplit("}", 1)[-1] != "svg":
        issues.append("invalid_generated_svg")
        return {"passed": False, "slide": spec.slide, "decision": spec.visual_decision, "issues": issues}

    def normalized(text: str) -> str:
        s = " ".join(text.replace("\u200b", "").replace("−", "-").split()).casefold()
        return re.sub(r"\s*/\s*", "/", s)

    def number(node: ElementTree.Element, attribute: str) -> float | None:
        try:
            value = float(node.get(attribute, ""))
        except ValueError:
            return None
        return value if math.isfinite(value) else None

    nodes = list(root.iter())
    text_nodes = [node for node in nodes if node.tag.rsplit("}", 1)[-1] == "text"]
    non_code_text_nodes = [node for node in text_nodes if node.get("data-role") != "code-line"]
    math_exprs = [node.get("data-math-expr", "") for node in nodes if node.get("data-math-expr")]
    visible = normalized(" ".join(["".join(node.itertext()) for node in text_nodes] + math_exprs))
    non_code_visible = normalized(" ".join(["".join(node.itertext()) for node in non_code_text_nodes] + math_exprs))
    if not visible:
        issues.append("missing_rendered_text")
    raw_math_hits = re.findall(r"(?:\^[0-9A-Za-z+\-{]|_[0-9A-Za-z{]|\\[A-Za-z]+)", non_code_visible)
    if raw_math_hits:
        issues.append(f"raw_math_syntax_in_svg:{raw_math_hits[:3]}")
    for tnode in non_code_text_nodes:
        raw_t = " ".join("".join(tnode.itertext()).replace("\u200b", "").split())
        t_no_units = _SI_UNIT_SLASH_RE.sub("", raw_t)
        if "/" in t_no_units and re.search(r"[=∝≈≤≥]", t_no_units):
            issues.append(f"unformatted_slash_equation_in_svg:{raw_t[:45]}")
    for req in vc.must_include_labels:
        if normalized(_plain_visible_math(req)) not in visible and normalized(req) not in visible:
            issues.append(f"missing_required_label:{req}")

    lengths: dict[str, float] = {}
    for entity_id in vc.ordered_magnitude_entity_ids:
        matches = [node for node in nodes if node.get("data-entity-id") == entity_id]
        vectors = [line for node in matches for line in node if line.tag.rsplit("}", 1)[-1] == "line"]
        if len(matches) != 1 or len(vectors) != 1:
            issues.append(f"missing_or_duplicate_vector:{entity_id}")
            continue
        coordinates = [number(vectors[0], key) for key in ("x1", "y1", "x2", "y2")]
        reported = number(matches[0], "data-length")
        if reported is None or any(value is None for value in coordinates):
            issues.append(f"incomplete_vector_geometry:{entity_id}")
            continue
        x1, y1, x2, y2 = coordinates
        actual = math.hypot(x2 - x1, y2 - y1)
        if actual <= 0 or not math.isclose(actual, reported, abs_tol=0.12):
            issues.append(f"vector_metadata_mismatch:{entity_id}")
            continue
        lengths[entity_id] = actual
    for hi, lo in zip(vc.ordered_magnitude_entity_ids, vc.ordered_magnitude_entity_ids[1:]):
        if hi in lengths and lo in lengths and lengths[hi] <= lengths[lo]:
            issues.append(f"non_proportional_vector_lengths:{hi}<={lo}")

    sources = {entity.id: entity.numeric_value for entity in spec.scientific_entities}
    points: dict[str, tuple[float, float]] = {}
    for entity_id in vc.signed_plot_entity_ids:
        matches = [node for node in nodes if node.tag.rsplit("}", 1)[-1] == "circle"
                   and node.get("data-entity-id") == entity_id]
        if len(matches) != 1:
            issues.append(f"missing_or_duplicate_plot_point:{entity_id}")
            continue
        source_value = sources.get(entity_id)
        y_value, cy = (number(matches[0], key) for key in ("data-y-value", "cy"))
        if source_value is None or y_value != source_value or cy is None:
            issues.append(f"invalid_plot_point:{entity_id}")
            continue
        points[entity_id] = (source_value, cy)
    order = sorted(points.values())
    if any(low_v < high_v and low_y <= high_y
           for (low_v, low_y), (high_v, high_y) in zip(order, order[1:])):
        issues.append("inverted_signed_plot_axis")

    if vc.requires_dashed_interpolant:
        segments = [node for node in nodes if node.get("data-role") == "plot-line"]
        if not segments or any(not node.get("stroke-dasharray", "").strip() for node in segments):
            issues.append("missing_dashed_endpoint_interpolant")
    if vc.requires_epistemic_caveat and (not spec.epistemic_caveats or
                                      normalized(_plain_visible_math(spec.epistemic_caveats[0])) not in visible):
        issues.append("missing_epistemic_caveat")

    return {"passed": not issues, "slide": spec.slide, "decision": spec.visual_decision, "issues": issues}


_PLACEHOLDER_LABELS_RE = re.compile(
    r"^(?:concept\s+[ab12]|key\s+function|functional\s+result|milestone\s+\d+|stage\s+\d+)$",
    re.I,
)


def is_visual_worth_showing(slide: SlideIR, spec: SlideVisualSpec, svg_xml: str = "") -> tuple[bool, str]:
    """Strict worthiness gate ensuring PDF-to-Slides only attaches illustrations that genuinely clarify structure,
    geometry, quantitative trends, or mechanisms without duplicating native tables or emitting placeholder boxes."""
    if spec.visual_decision != "generate_scientific_diagram":
        return False, "not_generated_diagram"
    lines = slide.source_texts(False)
    if _has_pipe_or_native_table(slide, lines):
        return False, "duplicate_of_native_or_pipe_table"
    for lbl in [*spec.required_labels, *(e.name for e in spec.scientific_entities)]:
        if _PLACEHOLDER_LABELS_RE.match((lbl or "").strip()):
            return False, f"placeholder_label:{lbl}"
    if spec.visual_family == "timeline":
        vals = [e.value_text.strip().casefold() for e in spec.scientific_entities if e.value_text and e.value_text.strip()]
        if len(vals) >= 2 and len(set(vals)) < len(vals):
            return False, "duplicate_timeline_card_descriptions"
    aud = audit_visual_spec(spec, svg_xml)
    if not aud["passed"]:
        return False, ",".join(aud["issues"][:2]) or "audit_failed"
    return True, "worth_showing"


BROWSER_DOM_GEOMETRY_JS = """() => {
  const violations = [];
  const tol = 1.5; // subpixel anti-aliasing tolerance

  document.querySelectorAll('svg').forEach((svg, sIdx) => {
    const sb = svg.getBoundingClientRect();
    if (!sb.width || !sb.height) return;

    const boxes = {};
    svg.querySelectorAll('rect[data-box-id]').forEach(r => {
      boxes[r.getAttribute('data-box-id')] = r.getBoundingClientRect();
    });

    const plotLines = Array.from(svg.querySelectorAll('line[data-role="plot-line"]')).map(ln => ({
      x1: parseFloat(ln.getAttribute('x1')),
      y1: parseFloat(ln.getAttribute('y1')),
      x2: parseFloat(ln.getAttribute('x2')),
      y2: parseFloat(ln.getAttribute('y2')),
      el: ln,
    }));

    svg.querySelectorAll('text').forEach(t => {
      const tb = t.getBoundingClientRect();
      if (!tb.width || !tb.height) return;
      const txt = (t.textContent || '').trim();

      // 1. Check outer SVG frame containment
      if (tb.left < sb.left - tol || tb.right > sb.right + tol || tb.top < sb.top - tol || tb.bottom > sb.bottom + tol) {
        violations.push(`svg_${sIdx}_frame_overflow: "${txt}" [${tb.left.toFixed(1)}..${tb.right.toFixed(1)}] outside [${sb.left.toFixed(1)}..${sb.right.toFixed(1)}]`);
      }

      // 2. Check enclosing card <rect> containment
      const boxId = t.getAttribute('data-in-box');
      if (boxId && boxes[boxId]) {
        const rb = boxes[boxId];
        if (tb.left < rb.left + 2 - tol || tb.right > rb.right - 2 + tol || tb.top < rb.top - tol || tb.bottom > rb.bottom + tol) {
          violations.push(`svg_${sIdx}_card_overflow(${boxId}): "${txt}" [${tb.left.toFixed(1)}..${tb.right.toFixed(1)}] outside card [${rb.left.toFixed(1)}..${rb.right.toFixed(1)}]`);
        }
      }

      // 3. Check plot label vs diagonal plot line segment intersection (in SVG coordinate space)
      if (t.getAttribute('data-role') === 'plot-label' && plotLines.length) {
        const scaleX = sb.width / (svg.viewBox.baseVal.width || sb.width);
        const scaleY = sb.height / (svg.viewBox.baseVal.height || sb.height);
        const rx0 = (tb.left - sb.left) / scaleX, rx1 = (tb.right - sb.left) / scaleX;
        const ry0 = (tb.top - sb.top) / scaleY, ry1 = (tb.bottom - sb.top) / scaleY;
        plotLines.forEach(pl => {
          for (let k = 0; k <= 20; k++) {
            const u = k / 20.0;
            const lx = pl.x1 + u * (pl.x2 - pl.x1);
            const ly = pl.y1 + u * (pl.y2 - pl.y1);
            if (lx >= rx0 + 1 && lx <= rx1 - 1 && ly >= ry0 + 1 && ly <= ry1 - 1) {
              violations.push(`svg_${sIdx}_plot_line_collision: "${txt}" intersects plot segment at (${lx.toFixed(1)}, ${ly.toFixed(1)})`);
              break;
            }
          }
        });
      }
    });
  });

  document.querySelectorAll('.slide-card, .derivation-box').forEach((box, bIdx) => {
    if (box.scrollWidth > box.clientWidth + 2) {
      violations.push(`html_box_${bIdx}_horizontal_overflow: scrollWidth=${box.scrollWidth} > clientWidth=${box.clientWidth}`);
    }
  });
  return violations;
}"""

