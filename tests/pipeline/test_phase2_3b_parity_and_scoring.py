"""Phase 2.3B tests: production pipeline parity, empty/STOP/repetition gates,
prioritized multimodal audit across 50+ slide decks, and calibrated 100-point Quality Score."""
from __future__ import annotations

from pipeline import pipeline as pl
from pipeline import scientific_verify
from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR


def _slide(num: int, title: str = "", lines: list[str] | None = None, figures: list[Figure] | None = None) -> SlideIR:
    elems = []
    if lines:
        elems.append(SlideElement(
            id=f"s{num}e1",
            kind="text",
            text="\n".join(lines),
            paragraphs=[Paragraph(text=ln) for ln in lines],
        ))
    return SlideIR(number=num, title=title, elements=elems, figures=figures or [])


def test_is_non_educational_stopper_filters_blank_and_stop_slides():
    blank = _slide(51, title="", lines=[])
    stop_title = _slide(57, title="STOP……..", lines=["STOP…….."])
    stop_body = _slide(58, title="", lines=["STOP..."])
    pause_slide = _slide(59, title="Pause!", lines=["Pause!"])
    substantive = _slide(42, title="Nernst Equation", lines=["E = (RT/zF) ln([C]_o / [C]_i)"])
    stop_with_content = _slide(60, title="STOP", lines=[
        "STOP",
        "Review the Goldman-Hodgkin-Katz permeability equation for sodium, potassium, and chloride ions before proceeding.",
        "Calculate the resting membrane potential at 37 C.",
    ])

    assert pl._is_non_educational_stopper(blank) is True
    assert pl._is_non_educational_stopper(stop_title) is True
    assert pl._is_non_educational_stopper(stop_body) is True
    assert pl._is_non_educational_stopper(pause_slide) is True
    assert pl._is_non_educational_stopper(substantive) is False
    assert pl._is_non_educational_stopper(stop_with_content) is False


def test_verify_generated_slides_catches_empty_stopper_and_repetition_clusters():
    results = [
        {"slide": 1, "spec": {"layout": "bullets", "title": "Origin of Biopotential", "items": [{"text": "Membrane transport"}]}},
        {"slide": 2, "spec": {"layout": "bullets", "title": "Cell Membrane Transport Overview", "items": [{"text": "Passive diffusion"}]}},
        {"slide": 3, "spec": {"layout": "bullets", "title": "Cell Membrane Transport Overview", "items": [{"text": "Active pumps"}]}},
        {"slide": 4, "spec": {"layout": "bullets", "title": "Cell Membrane Transport Overview", "items": [{"text": "Ion channels"}]}},
        {"slide": 5, "spec": {"layout": "bullets", "title": "Cell Membrane Transport Overview", "items": [{"text": "Carrier proteins"}]}},
        {"slide": 51, "spec": {"layout": "title", "title": "", "subtitle": "", "text": "", "items": [], "figures": []}},
        {"slide": 57, "spec": {"layout": "title", "title": "STOP……..", "subtitle": "", "text": "", "items": [], "figures": []}},
    ]
    audit = {"findings": [], "piecewise_requirements": [], "essential_blocks": [], "equation_registry": {"mismatch_count": 0}}
    out = scientific_verify.verify_generated_slides(results, audit)

    assert out["empty_slides"] == [51]
    assert out["stopper_slides"] == [57]
    assert len(out["repetition_clusters"]) == 1
    assert out["repetition_clusters"][0]["from_slide"] == 2
    assert out["repetition_clusters"][0]["to_slide"] == 5
    assert out["repetition_clusters"][0]["count"] == 4
    assert out["acceptance_gates"]["zero_empty_slides"] is False
    assert out["acceptance_gates"]["zero_non_educational_stoppers"] is False
    assert out["passed"] is False
    assert out["needs_review"] is True


def test_compute_quality_score_passes_clean_deck_and_fails_critical_errors():
    clean_audit = {
        "source_coverage_ratio": 0.98,
        "empty_slides": [],
        "stopper_slides": [],
        "repetition_clusters": [],
        "render_failures": [],
        "raw_math_leaks": [],
        "acceptance_gates": {
            "zero_conversion_errors": True,
            "invalid_solution_suppression": True,
            "question_solution_association": True,
            "zero_missing_piecewise_branches": True,
            "zero_unfinished_calculations": True,
            "zero_empty_slides": True,
            "zero_raw_math_leaks": True,
            "zero_render_failures": True,
        },
    }
    clean_edu = {
        "metrics": {
            "source_figure_fidelity": 1.0,
            "scientific_visual_accuracy": 1.0,
            "opportunity_coverage": 0.9,
        },
        "gates": {"pedagogical_sequencing": True},
    }
    clean_export = {"passed": True}
    clean_results = [{"slide": i, "checks": [{"name": "layout", "status": "pass"}]} for i in range(1, 6)]

    qs = scientific_verify.compute_quality_score(clean_audit, clean_edu, clean_export, clean_results)
    assert qs["total_score"] >= 85.0
    assert qs["critical_failure"] is False
    assert qs["passed"] is True
    assert set(qs["breakdown"].keys()) == {
        "scientific_accuracy",
        "source_fidelity",
        "educational_clarity",
        "mathematical_accuracy",
        "visual_relevance",
        "layout_quality",
        "export_compatibility",
    }

    # Critical failure: empty slide forces passed=False even when aggregate score >= 85
    bad_empty = {**clean_audit, "empty_slides": [51], "acceptance_gates": {**clean_audit["acceptance_gates"], "zero_empty_slides": False}}
    qs_empty = scientific_verify.compute_quality_score(bad_empty, clean_edu, clean_export, clean_results)
    assert qs_empty["critical_failure"] is True
    assert qs_empty["passed"] is False

    # Critical failure: raw math leak forces passed=False
    bad_math = {**clean_audit, "raw_math_leaks": [{"slide": 42}], "acceptance_gates": {**clean_audit["acceptance_gates"], "zero_raw_math_leaks": False}}
    qs_math = scientific_verify.compute_quality_score(bad_math, clean_edu, clean_export, clean_results)
    assert qs_math["critical_failure"] is True
    assert qs_math["passed"] is False

    # Critical failure: export validation failure forces passed=False even though export weight is only 5%
    qs_exp = scientific_verify.compute_quality_score(clean_audit, clean_edu, {"passed": False}, clean_results)
    assert qs_exp["total_score"] >= 85.0
    assert qs_exp["critical_failure"] is True
    assert qs_exp["passed"] is False


def test_multimodal_audit_prioritizes_late_equation_pages_beyond_page_8():
    slides = [_slide(i, title=f"Intro Slide {i}", lines=[f"Overview text on slide {i}"]) for i in range(1, 35)]
    # Late equation slides (like Fick's law s32, Nernst s42, Goldman s45 in Biopotential)
    slides.append(_slide(42, title="Nernst Equation", lines=["E_K = (RT / zF) * ln([K]_o / [K]_i)", "V_m = -61.5 log10(140/4)"]))
    slides.append(_slide(45, title="Goldman Equation", lines=["V_m = (RT/F) ln((P_K[K]_o + P_Na[Na]_o) / (P_K[K]_i + P_Na[Na]_i))"]))
    deck = Deck(id="test_long_bio", name="bio.pdf", kind="pdf", slides=slides)

    audited_pages: list[int] = []

    def fake_image(slide: SlideIR) -> bytes:
        audited_pages.append(slide.number)
        return b"\x89PNG\r\n\x1a\nfakepng"

    class _Res:
        text = '{"repairs": [], "findings": []}'
        input_tokens = 10
        output_tokens = 10

    def fake_ask(system, user, images):
        return _Res()

    scientific_verify.verify_deck(deck, [s.number for s in slides], ask=fake_ask, image=fake_image, model="test")
    assert 42 in audited_pages
    assert 45 in audited_pages
    assert len(audited_pages) <= 12
