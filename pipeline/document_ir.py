"""Phase 2.4 — Document-Level Intelligence (Structured Intermediate Document Representation).

Builds a validated, subject-agnostic DocumentIR from a Deck + optional Scientific Audit:
- Source page identifiers & extraction confidence
- Sections, concepts, and concept relationships
- Learning objectives & scientific claims with source provenance
- Mathematical expressions (including figure-embedded equation detection)
- Figures/captions & tables
- Content importance scoring
- Dynamic strategy selection separating `faithful_reconstruction` vs `educational_redesign`
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .schemas import Deck, SlideIR

_GARBLED_RE = re.compile(
    r"[\uf000-\uf8ff\ufffd]|[𝑃𝑝𝑉𝐼𝐽𝐾𝐶𝐹][_\^]?\{?[!\"#$%&'()*+,./:;<=>?@]{2,}\}?"
)
_EQ_RE = re.compile(
    r"(?:[A-Za-zα-ωΑ-Ω][A-Za-z0-9_^{}()\[\]]*\s*=\s*[^\n]{3,80}|[∫∑∂∇]\s*[^\n]{2,60})"
)
_CLAIM_RE = re.compile(
    r"\b(?:is defined as|represents|characterizes|states that|determines|describes|equals|proportional to|depends on|causes|results in|consists of)\b",
    re.IGNORECASE,
)


class PageExtractionRecord(BaseModel):
    page: int
    title: str = ""
    char_count: int = 0
    figure_count: int = 0
    table_count: int = 0
    garbled_tokens: list[str] = Field(default_factory=list)
    needs_multimodal_vision: bool = False
    extraction_confidence: float = 1.0
    importance: Literal["high", "medium", "low"] = "medium"


class ConceptNode(BaseModel):
    name: str
    source_pages: list[int] = Field(default_factory=list)
    importance: Literal["high", "medium", "low"] = "medium"


class ConceptRelationship(BaseModel):
    from_concept: str
    to_concept: str
    relation: str = "leads_to"
    source_pages: list[int] = Field(default_factory=list)


class ScientificClaim(BaseModel):
    text: str
    source_page: int
    provenance: str = "source_extracted"


class MathExpressionRef(BaseModel):
    expression: str
    source_page: int
    provenance: Literal["source_text", "equation_registry", "figure_embedded"] = "source_text"


class FigureCaptionRef(BaseModel):
    figure_id: str
    source_page: int
    caption: str = ""
    vision_kind: str = ""


class TableRef(BaseModel):
    table_id: str
    source_page: int
    row_count: int = 0
    preview: str = ""


class PresentationStrategy(BaseModel):
    mode: Literal["faithful_reconstruction", "educational_redesign"] = "educational_redesign"
    preserve_sequence: bool = False
    allow_reorganization: bool = True
    flag_proposed_corrections: bool = True
    multimodal_pages: list[int] = Field(default_factory=list)
    rationale: str = ""


class DocumentIR(BaseModel):
    deck_id: str
    source_name: str
    source_pages: list[PageExtractionRecord] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    concepts: list[ConceptNode] = Field(default_factory=list)
    learning_objectives: list[str] = Field(default_factory=list)
    scientific_claims: list[ScientificClaim] = Field(default_factory=list)
    mathematical_expressions: list[MathExpressionRef] = Field(default_factory=list)
    figures_and_captions: list[FigureCaptionRef] = Field(default_factory=list)
    tables: list[TableRef] = Field(default_factory=list)
    concept_relationships: list[ConceptRelationship] = Field(default_factory=list)
    mean_extraction_confidence: float = 1.0
    strategy: PresentationStrategy = Field(default_factory=PresentationStrategy)


def _page_confidence(slide: SlideIR, blob: str, garbled: list[str]) -> tuple[float, bool]:
    """Compute [0.0, 1.0] extraction confidence and whether multimodal vision input is required."""
    conf = 1.0
    needs_vision = False
    if not slide.elements:
        return 0.15, True
    if garbled:
        conf -= min(0.5, 0.25 * len(garbled))
        needs_vision = True
    if slide.figures and len(blob) < 120:
        # Sparse text paired with an embedded figure (common for equation/diagram slides in PDFs)
        conf -= 0.45
        needs_vision = True
    if slide.picture_page:
        conf -= 0.4
        needs_vision = True
    return round(max(0.05, min(1.0, conf)), 3), needs_vision


def build_document_ir(
    deck: Deck,
    selected_slides: list[int] | None = None,
    *,
    enhancement: str = "pdf_enhance",
    audit: dict[str, Any] | None = None,
) -> DocumentIR:
    """Build a structured, deterministic DocumentIR for the selected slides of a deck."""
    sel_set = set(selected_slides) if selected_slides else {s.number for s in deck.slides}
    slides = [s for s in deck.slides if s.number in sel_set]

    page_records: list[PageExtractionRecord] = []
    sections: list[dict[str, Any]] = []
    concept_map: dict[str, ConceptNode] = {}
    claims: list[ScientificClaim] = []
    math_refs: list[MathExpressionRef] = []
    fig_refs: list[FigureCaptionRef] = []
    table_refs: list[TableRef] = []
    objectives: list[str] = []
    multimodal_pages: list[int] = []

    current_section: dict[str, Any] | None = None

    for slide in slides:
        lines = [ln.strip() for ln in slide.source_texts(False) if ln.strip()]
        blob = " ".join(lines)
        title = (slide.title or "").strip()
        garbled = _GARBLED_RE.findall(blob)
        t_elems = [e for e in slide.elements if e.kind == "table"]
        conf, needs_vis = _page_confidence(slide, blob, garbled)
        if needs_vis:
            multimodal_pages.append(slide.number)

        # Mathematical expressions from extracted text or figure-embedded indicator
        page_eqs: list[str] = []
        for ln in lines:
            for m in _EQ_RE.finditer(ln):
                expr = m.group(0).strip()
                if len(expr) >= 5 and expr not in page_eqs:
                    page_eqs.append(expr)
                    math_refs.append(MathExpressionRef(expression=expr[:160], source_page=slide.number, provenance="source_text"))
        if not page_eqs and slide.figures and len(blob) < 120 and re.search(r"\b(?:law|equation|potential|formula|theorem|integral|function|matrix|vector)\b", title, re.I):
            math_refs.append(MathExpressionRef(expression=f"[Figure-embedded equation on page {slide.number}: {title}]", source_page=slide.number, provenance="figure_embedded"))

        # Figures and captions
        for fig in slide.figures:
            cap = (fig.vision_name or fig.vision_caption or title or "").strip()
            fig_refs.append(FigureCaptionRef(
                figure_id=fig.id,
                source_page=slide.number,
                caption=cap[:140],
                vision_kind=fig.vision_kind or "",
            ))

        # Tables
        for ti, te in enumerate(t_elems, start=1):
            rows = [r for r in (te.text or "").splitlines() if r.strip()]
            table_refs.append(TableRef(
                table_id=te.id or f"s{slide.number}t{ti}",
                source_page=slide.number,
                row_count=len(rows),
                preview=(rows[0][:120] if rows else ""),
            ))

        # Scientific claims
        for ln in lines:
            if len(ln) >= 25 and _CLAIM_RE.search(ln) and len(claims) < 40:
                claims.append(ScientificClaim(text=ln[:200], source_page=slide.number, provenance="source_extracted"))

        # Importance scoring
        if page_eqs or t_elems or (slide.figures and len(blob) >= 60):
            imp: Literal["high", "medium", "low"] = "high"
        elif len(blob) < 25 and not slide.figures:
            imp = "low"
        else:
            imp = "medium"

        page_records.append(PageExtractionRecord(
            page=slide.number,
            title=title,
            char_count=len(blob),
            figure_count=len(slide.figures),
            table_count=len(t_elems),
            garbled_tokens=garbled[:6],
            needs_multimodal_vision=needs_vis,
            extraction_confidence=conf,
            importance=imp,
        ))

        # Section & concept grouping
        if title:
            norm_key = re.sub(r"[^a-z0-9]+", " ", title.casefold()).strip()
            if norm_key:
                if norm_key not in concept_map:
                    concept_map[norm_key] = ConceptNode(name=title, source_pages=[slide.number], importance=imp)
                else:
                    if slide.number not in concept_map[norm_key].source_pages:
                        concept_map[norm_key].source_pages.append(slide.number)
            if current_section is None or current_section["norm"] != norm_key:
                current_section = {"title": title, "norm": norm_key, "pages": [slide.number]}
                sections.append(current_section)
            else:
                current_section["pages"].append(slide.number)

    # Include locked equations from equation_registry if audit ran
    for eq in ((audit or {}).get("equation_registry") or {}).get("equations") or []:
        if isinstance(eq, dict) and eq.get("canonical"):
            math_refs.append(MathExpressionRef(
                expression=str(eq["canonical"])[:160],
                source_page=int(eq.get("page") or 1),
                provenance="equation_registry",
            ))

    concepts = list(concept_map.values())
    relationships: list[ConceptRelationship] = []
    for i in range(len(concepts) - 1):
        relationships.append(ConceptRelationship(
            from_concept=concepts[i].name,
            to_concept=concepts[i + 1].name,
            relation="progresses_to",
            source_pages=sorted(set(concepts[i].source_pages[:1] + concepts[i + 1].source_pages[:1])),
        ))

    for c in concepts[:8]:
        if c.importance in ("high", "medium"):
            objectives.append(f"Explain and apply {c.name} based on source page(s) {', '.join(str(p) for p in c.source_pages[:3])}.")

    mean_conf = round(sum(p.extraction_confidence for p in page_records) / max(len(page_records), 1), 3)

    is_faithful = enhancement == "faithful"
    strategy = PresentationStrategy(
        mode="faithful_reconstruction" if is_faithful else "educational_redesign",
        preserve_sequence=is_faithful,
        allow_reorganization=not is_faithful,
        flag_proposed_corrections=not is_faithful,
        multimodal_pages=multimodal_pages,
        rationale=(
            "Faithful reconstruction mode: preserve original slide sequence and content verbatim."
            if is_faithful else
            f"Educational redesign mode: reorganize for clarity, preserve essential concepts, flag factual corrections; "
            f"{len(multimodal_pages)} page(s) flagged for mandatory multimodal vision input (mean extraction confidence {mean_conf:.2f})."
        ),
    )

    clean_sections = [{"title": s["title"], "pages": s["pages"]} for s in sections]
    return DocumentIR(
        deck_id=deck.id,
        source_name=deck.name,
        source_pages=page_records,
        sections=clean_sections,
        concepts=concepts,
        learning_objectives=objectives,
        scientific_claims=claims,
        mathematical_expressions=math_refs,
        figures_and_captions=fig_refs,
        tables=table_refs,
        concept_relationships=relationships,
        mean_extraction_confidence=mean_conf,
        strategy=strategy,
    )
