"""Phase 2.0: Centralized, validated GenerationConfig architecture and AI Recommendation Engine.

Provides:
- PresentationControl (smart_auto | ai_assisted_custom | manual + mode, audience, detail, pacing)
- VisualizationControl (smart_auto | custom | source_only | none + 11 categories + 4 density levels)
- OutputDesignControl (institutional_branding=False default, editable_equations, speaker_notes, etc.)
- ProposedPlan + recommend_plan() (zero extra LLM calls: deterministic analysis & preview)
- resolve_config() separating user_config, ai_decisions, and effective_config while keeping
  mandatory scientific integrity gates strictly enforced across every mode.
"""
from __future__ import annotations

import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from . import subject_classifier
from .schemas import Deck

ControlMode = Literal["smart_auto", "ai_assisted_custom", "manual"]
PresentationMode = Literal[
    "smart_auto",
    "academic_lecture",
    "problem_solving",
    "concept_explainer",
    "exam_revision",
    "visual_learning",
    "storytelling",
    "interactive_learning",
]
AudienceLevel = Literal["auto", "school", "undergraduate", "graduate", "general"]
DetailLevel = Literal["auto", "concise", "balanced", "comprehensive"]

VisualMode = Literal["smart_auto", "custom", "source_only", "none"]
VisualDensity = Literal["adaptive", "minimal", "balanced", "visual_rich"]
VisualCategory = Literal[
    "scientific_diagrams",
    "charts",
    "anatomical_illustrations",
    "mathematical_geometry",
    "flowcharts",
    "timelines",
    "comparisons",
    "concept_maps",
    "educational_illustrations",
    "progressive_explanations",
    "structured_tables",
]
ExportFormat = Literal["both", "pptx", "pdf"]
ExportProfile = Literal["universal", "native_powerpoint", "perfect_fidelity"]
VerificationLevel = Literal["source_only", "smart_academic", "deep_scientific"]


class AcademicVerificationControl(BaseModel):
    """Academic & Scientific Equation Verification configuration (propagated from Wizard -> API -> Worker)."""
    verification_level: VerificationLevel = "smart_academic"
    scientific_factual_verification: bool = True
    mathematical_equation_verification: bool = True
    scientific_constants_units: bool = True
    scientific_illustration_verification: bool = True
    outdated_information_detection: bool = True
    external_evidence_retrieval: bool = True
    manual_evidence_retrieval: bool = False
    supplementary_explanations: bool = False
    additional_examples: bool = False
    research_enrichment: bool = False

ALL_VISUAL_CATEGORIES: tuple[VisualCategory, ...] = (
    "scientific_diagrams",
    "charts",
    "anatomical_illustrations",
    "mathematical_geometry",
    "flowcharts",
    "timelines",
    "comparisons",
    "concept_maps",
    "educational_illustrations",
    "progressive_explanations",
    "structured_tables",
)

# Canonical mapping from semantic visual types emitted by edu_visuals.py -> user-facing VisualCategory.
SEMANTIC_TO_CATEGORY: dict[str, VisualCategory] = {
    "sample_space": "educational_illustrations",
    "quantitative_region": "mathematical_geometry",
    "quantitative_dist": "charts",
    "domain_partition": "progressive_explanations",
    "spatial_coordinates": "mathematical_geometry",
    "process_mechanism": "flowcharts",
    "structure_function": "concept_maps",
    "scientific_diagram": "scientific_diagrams",
    "anatomical": "anatomical_illustrations",
    "timeline": "timelines",
    "comparison": "comparisons",
    "table": "structured_tables",
    "mathematical_diagram": "mathematical_geometry",
    "quantitative_graph": "charts",
    "function_chart": "charts",
    "anatomical_illustration": "anatomical_illustrations",
    "state_comparison": "comparisons",
    "scientific_mechanism": "flowcharts",
    "architecture_flowchart": "flowcharts",
    "engineering_schematic": "scientific_diagrams",
    "matrix_grid": "structured_tables",
    "code_trace": "progressive_explanations",
    "progressive_explanation": "progressive_explanations",
}


class PresentationControl(BaseModel):
    model_config = ConfigDict(extra="ignore")

    control_mode: ControlMode = "smart_auto"
    presentation_mode: PresentationMode = "smart_auto"
    audience_level: AudienceLevel = "auto"
    detail_level: DetailLevel = "auto"
    target_slide_count: int | None = Field(default=None, ge=1, le=200)
    teaching_sequence: list[str] = Field(default_factory=list, max_length=25)


class VisualizationControl(BaseModel):
    model_config = ConfigDict(extra="ignore")

    visual_mode: VisualMode = "smart_auto"
    # Selected categories represent permitted or preferred visual types, never mandatory quotas.
    allowed_categories: list[VisualCategory] = Field(default_factory=lambda: list(ALL_VISUAL_CATEGORIES))
    visual_density: VisualDensity = "adaptive"


class OutputDesignControl(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Never automatically insert institutional branding into external documents unless opted in.
    institutional_branding: bool = False
    export_format: ExportFormat = "both"
    export_profile: ExportProfile = "universal"
    editable_equations: bool = False
    editable_charts_diagrams: bool = True
    speaker_notes: bool = True
    knowledge_checks: bool = False
    progressive_reveals: bool = False


class GenerationConfig(BaseModel):
    """Centralized, validated generation configuration shared by planner, visuals, renderer, exporter & validators."""
    model_config = ConfigDict(extra="ignore")

    presentation: PresentationControl = Field(default_factory=PresentationControl)
    visualization: VisualizationControl = Field(default_factory=VisualizationControl)
    output: OutputDesignControl = Field(default_factory=OutputDesignControl)
    academic: AcademicVerificationControl = Field(default_factory=AcademicVerificationControl)
    plan_action: Literal["accept", "edit", "bypass"] = "accept"


class VisualOpportunity(BaseModel):
    slide: int
    title: str
    semantic_type: str
    category: VisualCategory
    reason: str


class ProposedPlan(BaseModel):
    detected_subject: str
    subject_label: str
    document_archetype: str
    recommended_mode: PresentationMode
    recommended_mode_label: str
    suggested_audience: AudienceLevel
    suggested_detail: DetailLevel
    estimated_slide_count: int
    proposed_teaching_sequence: list[str]
    visualization_opportunities: list[VisualOpportunity]
    recommended_visual_types: list[VisualCategory]
    preserved_source_figures_count: int = 0


class ResolvedGenerationConfig(BaseModel):
    """Persisted in run artifacts: preserves user input, AI recommendations, and final effective decisions."""
    user_config: GenerationConfig
    ai_decisions: ProposedPlan
    effective_config: GenerationConfig
    # Mandatory integrity guardrails: ALWAYS True, cannot be disabled by any generation mode.
    scientific_integrity_enforced: Literal[True] = True
    source_preservation_enforced: Literal[True] = True
    render_validation_enforced: Literal[True] = True


def category_for_semantic_type(semantic_type: str) -> VisualCategory:
    return SEMANTIC_TO_CATEGORY.get(semantic_type, "scientific_diagrams")


def max_visuals_for_density(density: VisualDensity, slide_count: int, subject: str = "general") -> int:
    """Upper bound on supplementary generated visuals for a density setting (never a mandatory quota)."""
    n = max(slide_count, 1)
    if density == "minimal":
        return max(1, math.ceil(n / 4))
    if density == "balanced":
        return max(1, math.ceil(n / 2))
    if density == "visual_rich":
        return n * 2
    # adaptive: visual-heavy STEM/bio gets generous room, text-heavy gets balanced.
    # The planner names biology "medicine_biology" (subject_classifier): both spellings get the generous budget.
    if subject in ("biology_medicine", "medicine_biology", "physics_engineering", "engineering_circuits",
                   "probability_statistics", "chemistry"):
        return max(2, n)
    return max(1, math.ceil(n * 0.6))


def _detect_visual_opportunities(deck: Deck, numbers: list[int], subject: str) -> tuple[list[VisualOpportunity], int]:
    """Zero-LLM scan of selected pages to identify semantic visualization opportunities."""
    selected = [s for s in deck.slides if s.number in set(numbers)] if numbers else list(deck.slides)
    opps: list[VisualOpportunity] = []
    preserved = 0
    for slide in selected:
        src_figs = [f for f in slide.figures if not f.logo and not f.cover and not f.slot]
        preserved += len(src_figs)
        lines = slide.source_texts(False)
        blob = "\n".join(lines).casefold()
        title = slide.title or f"Slide {slide.number}"

        if re.search(r"\b(?:box|urn|bag|contains)\b", blob) and re.search(r"\b(?:draw|select|random|choose)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="sample_space",
                category="educational_illustrations",
                reason="Object-count selection problem benefits from a sample space setup diagram.",
            ))
        if re.search(r"p\(\s*[-0-9.]+\s*(?:≤|<=)\s*x\s*(?:≤|<=)", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="quantitative_region",
                category="mathematical_geometry",
                reason="2D probability bounds benefit from a shaded integration region plot.",
            ))
        if re.search(r"\b(?:cumulative|pmf|cdf|f\(x\))\b", blob) and re.search(r"\b(?:table|distribution|probability)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="quantitative_dist",
                category="charts",
                reason="Discrete probability distribution benefits from a PMF bar + CDF step chart.",
            ))
        if "elsewhere" in blob or "piecewise" in blob:
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="domain_partition",
                category="progressive_explanations",
                reason="Piecewise function benefits from a domain interval partition visual.",
            ))
        if re.search(r"\b(?:unit vector|position vector|amplitude|cartesian|orthogonal|a_x|a_y|a_z)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="spatial_coordinates",
                category="mathematical_geometry",
                reason="3D vector equation benefits from an orthogonal coordinate decomposition diagram.",
            ))
        if re.search(r"\b(?:ventilation|external respiration|internal respiration|gas exchange|alveolar|pathway|cycle)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="process_mechanism",
                category="flowcharts",
                reason="Sequential physiological/process stages benefit from a directional mechanism flowchart.",
            ))
        if re.search(r"\b(?:requirements|characteristics|surface area|diffusion|properties)\b", blob) and len(lines) >= 3:
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="structure_function",
                category="concept_maps",
                reason="Multiple structural factors driving an outcome benefit from a structure-function map.",
            ))
        if re.search(r"\b(?:atom|nucleus|proton|neutron|electron|atomic number|mass number|bohr|isotope)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="scientific_diagram",
                category="scientific_diagrams",
                reason="Atomic structure concepts benefit from a labeled nuclear/electron shell diagram.",
            ))
        if re.search(r"\b(?:dalton|thomson|rutherford|bohr|history|timeline|1[6-9]\d{2})\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="timeline",
                category="timelines",
                reason="Chronological model progression benefits from a milestone timeline.",
            ))
        if re.search(r"\b(?:common error|not true that|vs\.?|versus|difference between|compare|chemical and nuclear)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="comparison",
                category="comparisons",
                reason="Contrasting rules or common pitfalls benefits from a side-by-side comparison visual.",
            ))
        if re.search(r"\b(?:power|powers|index|indices|exponent|square root|cube root|radical)\b", blob):
            opps.append(VisualOpportunity(
                slide=slide.number, title=title, semantic_type="sample_space",
                category="educational_illustrations",
                reason="Core mathematical notation benefits from a labeled formula anatomy diagram.",
            ))
    return opps, preserved


def recommend_plan(deck: Deck, numbers: list[int] | None = None) -> ProposedPlan:
    """Analyze selected pages with 0 extra LLM calls and produce a ProposedPlan for user preview/editing."""
    sel_nums = sorted(set(numbers)) if numbers else [s.number for s in deck.slides]
    profile = subject_classifier.classify(deck, sel_nums)
    subj = profile.get("subject") or "general"
    subj_label = profile.get("subject_label") or "General Academic"
    archetype = profile.get("archetype") or "conceptual_lecture"
    raw_rec = profile.get("recommended_mode") or "academic_lecture"
    mode_alias: dict[str, PresentationMode] = {
        "problem_solving_workshop": "problem_solving",
        "teach_from_scratch": "concept_explainer",
        "faithful_conversion": "academic_lecture",
    }
    rec_mode: PresentationMode = mode_alias.get(raw_rec, raw_rec) if raw_rec in (
        "smart_auto", "academic_lecture", "problem_solving", "concept_explainer",
        "exam_revision", "visual_learning", "storytelling", "interactive_learning",
        *mode_alias.keys(),
    ) else "academic_lecture"
    rec_mode_label = profile.get("resolved_mode_label") or "Academic Lecture"

    # Estimate slide count (dense PDF pages with >160 words typically split into 2-4 teaching slides).
    selected_slides = [s for s in deck.slides if s.number in set(sel_nums)]
    est = 0
    for s in selected_slides:
        words = len(" ".join(s.source_texts(False)).split())
        est += max(1, min(5, math.ceil(words / 110))) if words > 140 else 1
    est = max(len(selected_slides), est)

    # Suggest audience & detail level from content density and archetype.
    avg_words = sum(len(" ".join(s.source_texts(False)).split()) for s in selected_slides) / max(len(selected_slides), 1)
    suggested_audience: AudienceLevel = "graduate" if avg_words > 260 else "undergraduate"
    suggested_detail: DetailLevel = "comprehensive" if archetype == "worked_exercises" else "balanced"

    if archetype == "worked_exercises":
        seq = [
            "Problem Statement & Given Parameters",
            "Conceptual Setup & Visual Model",
            "Step-by-Step Mathematical Derivation",
            "Verified Numerical Solution & Tables",
            "Edge Cases & Source Verification Notes",
        ]
    elif subj in ("medicine_biology", "biology_medicine"):
        seq = [
            "Anatomical & Functional Overview",
            "Core Physiological Mechanisms",
            "Structure-Function Relationships",
            "Integrated System Summary",
        ]
    else:
        seq = [
            "Concept Motivation & Definitions",
            "Formal Equations & Coordinate Representation",
            "Worked Examples & Applications",
            "Key Takeaways & Summary",
        ]

    opps, preserved = _detect_visual_opportunities(deck, sel_nums, subj)
    rec_types: list[VisualCategory] = []
    for o in opps:
        if o.category not in rec_types:
            rec_types.append(o.category)
    if preserved > 0 and subj == "biology_medicine" and "anatomical_illustrations" not in rec_types:
        rec_types.append("anatomical_illustrations")
    if not rec_types:
        rec_types = ["scientific_diagrams", "structured_tables"]

    return ProposedPlan(
        detected_subject=subj,
        subject_label=subj_label,
        document_archetype=archetype,
        recommended_mode=rec_mode,
        recommended_mode_label=rec_mode_label,
        suggested_audience=suggested_audience,
        suggested_detail=suggested_detail,
        estimated_slide_count=est,
        proposed_teaching_sequence=seq,
        visualization_opportunities=opps,
        recommended_visual_types=rec_types,
        preserved_source_figures_count=preserved,
    )


def resolve_config(
    user_config: GenerationConfig | dict[str, Any] | str | None,
    plan: ProposedPlan,
) -> ResolvedGenerationConfig:
    """Merge user preferences with AI recommendations. Explicit user preferences ALWAYS override AI defaults,
    and mandatory scientific integrity checks remain strictly enabled in every mode."""
    if isinstance(user_config, GenerationConfig):
        cfg = user_config
    elif isinstance(user_config, str):
        cfg = GenerationConfig.model_validate_json(user_config.strip() or "{}")
    else:
        cfg = GenerationConfig.model_validate(user_config or {})
    eff = cfg.model_copy(deep=True)
    mode = eff.presentation.control_mode

    # 1. Presentation Control resolution
    if mode == "smart_auto":
        # Smart Auto resolves all 'auto'/'smart_auto' presentation fields from AI analysis,
        # while STILL honoring any explicit non-auto user overrides!
        if eff.presentation.presentation_mode == "smart_auto":
            eff.presentation.presentation_mode = plan.recommended_mode
        if eff.presentation.audience_level == "auto":
            eff.presentation.audience_level = plan.suggested_audience
        if eff.presentation.detail_level == "auto":
            eff.presentation.detail_level = plan.suggested_detail
        if not eff.presentation.teaching_sequence:
            eff.presentation.teaching_sequence = list(plan.proposed_teaching_sequence)
    elif mode == "ai_assisted_custom":
        # Hybrid: user defines preferences; AI fills only unspecified ('auto'/'smart_auto'/empty) fields.
        if eff.presentation.presentation_mode == "smart_auto":
            eff.presentation.presentation_mode = plan.recommended_mode
        if eff.presentation.audience_level == "auto":
            eff.presentation.audience_level = plan.suggested_audience
        if eff.presentation.detail_level == "auto":
            eff.presentation.detail_level = plan.suggested_detail
        if not eff.presentation.teaching_sequence:
            eff.presentation.teaching_sequence = list(plan.proposed_teaching_sequence)
    else:
        # Manual Control: honor explicit user settings; only resolve literal 'auto'/'smart_auto' placeholders
        # to safe concrete defaults if user left them unset.
        if eff.presentation.presentation_mode == "smart_auto":
            eff.presentation.presentation_mode = "academic_lecture"
        if eff.presentation.audience_level == "auto":
            eff.presentation.audience_level = "undergraduate"
        if eff.presentation.detail_level == "auto":
            eff.presentation.detail_level = "balanced"

    # 2. Visualization Control resolution (independent of Presentation Control!)
    if eff.visualization.visual_mode == "smart_auto":
        if not eff.visualization.allowed_categories:
            eff.visualization.allowed_categories = list(ALL_VISUAL_CATEGORIES)

    # 3. Academic & Scientific Verification resolution (source_only strictly disables external search)
    if eff.academic.verification_level == "source_only":
        eff.academic.external_evidence_retrieval = False
        eff.academic.manual_evidence_retrieval = False
        eff.academic.research_enrichment = False
    # Independent of the verification level: it was an `elif`, so source-only verification kept every
    # visual category even with visuals set to source only or none.
    if eff.visualization.visual_mode in ("source_only", "none"):
        eff.visualization.allowed_categories = []

    # 3. Output & Design Control: explicit user preferences stay intact as chosen.
    return ResolvedGenerationConfig(
        user_config=cfg,
        ai_decisions=plan,
        effective_config=eff,
        scientific_integrity_enforced=True,
        source_preservation_enforced=True,
        render_validation_enforced=True,
    )
