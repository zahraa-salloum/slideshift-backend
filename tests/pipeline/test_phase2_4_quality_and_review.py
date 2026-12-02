"""Phase 2.4 tests: generalized multimodal input routing, LaTeX delimiter & ion rendering,
visual relevance guards, DocumentIR + mode separation, independent multimodal reviewer,
and bounded autonomous repair loop."""
from __future__ import annotations

from pathlib import Path

from pipeline import board_math, document_ir, edu_visuals, independent_review, pipeline as pl
from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR, Theme


def test_academic_delivery_never_passes_with_a_failed_visible_slide():
    from pipeline.scientific_verify import compute_quality_score

    passing = {"slide": 1, "status": "pass", "checks": [{"name": "layout", "status": "pass"}]}
    failed = {"slide": 2, "status": "fail", "checks": [
        {"name": "teaching_prose", "status": "fail", "summary": "Copied teaching prose."},
    ]}
    result = compute_quality_score({}, results=[passing, failed])
    assert result["total_score"] >= result["threshold"]
    assert result["critical_failure"] is True and result["passed"] is False
    assert result["slide_check_failures"] == [
        {"slide": 2, "check": "teaching_prose", "summary": "Copied teaching prose."},
    ]
    assert compute_quality_score({}, results=[passing])["passed"] is True


def test_academic_delivery_reports_a_slide_without_output_after_a_failed_call():
    from pipeline.scientific_verify import compute_quality_score

    result = compute_quality_score({}, results=[{"slide": 4, "status": "error", "has_html": False}])
    assert result["passed"] is False
    assert result["slide_check_failures"] == [
        {"slide": 4, "check": "generation", "summary": "The slide could not be generated."},
    ]


def _slide(num: int, title: str, lines: list[str] | None = None, figures: list[Figure] | None = None) -> SlideIR:
    elems = []
    if lines:
        elems.append(SlideElement(
            id=f"s{num}e1",
            kind="text",
            text="\n".join(lines),
            paragraphs=[Paragraph(text=ln) for ln in lines],
        ))
    return SlideIR(number=num, title=title, elements=elems, figures=figures or [])


def test_slide_input_auto_uses_multimodal_both_for_sparse_figure_and_garbled_math():
    fig = Figure(id="s42f1", file="s42f1.png", width=400, height=200)
    # Sparse text + figure (e.g., title + equation image) -> MUST send 'both'
    s_sparse = _slide(42, "Nernst Potential", lines=["Nernst Potential"], figures=[fig])
    assert pl.slide_input(s_sparse, "auto") == "both"

    # Garbled math-font extraction -> MUST send 'both'
    s_garbled = _slide(43, "Ion Permeability", lines=["Ion permeability (𝑃_{!\"#}) measures how easily an ion crosses a biological membrane with channels and pumps."])
    assert pl.slide_input(s_garbled, "auto") == "both"

    # Rich clean text without shapes/OCR -> stays 'text'
    s_clean = _slide(10, "Overview", lines=["This slide has plenty of clean extracted prose text describing historical experiments and biological context in detail without any corruption."])
    assert pl.slide_input(s_clean, "auto") == "text"

    # Scanned image-only page (picture_page=True, no extracted text) MUST NOT be filtered as a blank stopper!
    s_scanned = SlideIR(number=1, title="", elements=[], figures=[], picture_page=True, pictures=1)
    assert pl._is_non_educational_stopper(s_scanned) is False
    assert pl.slide_input(s_scanned, "auto") == "image"


def test_board_math_renders_paren_latex_ion_charges_and_physics_products():
    html1 = board_math.inline_html(r"Membrane thickness \(\delta\) and permeability \(P_K\) in \(\text{m/s}\).")
    assert r"\(" not in html1 and r"\)" not in html1
    assert "<math" in html1
    assert board_math.detect_raw_math_syntax(html1) == []

    html2 = board_math.inline_html("Permeable to K^+, Na^+, and Cl^- ions.")
    assert "K^+" not in html2 and "Cl^-" not in html2
    assert board_math.detect_raw_math_syntax(html2) == []

    # Physics product RT should not become R_T
    tex = board_math.to_latex("V_m = RT / F")
    assert "R_{T}" not in tex

    # Raw leak detector catches leaked \(...\) and K^+
    leaks = board_math.detect_raw_math_syntax(r"<p>Thickness \(\delta\) for K^+</p>")
    assert len(leaks) >= 2


def test_edu_visuals_does_not_attach_lung_or_3d_box_to_biophysics_diffusion(tmp_path: Path):
    s_fick = _slide(32, "Fick's Law", lines=[
        "Fick's Law of diffusion involves a first-order differential equation describing concentration over time.",
        "J = -D d[I]/dx",
        "Diffusion across a cell membrane depends on concentration gradient.",
        "Steady state flux is constant across membrane thickness.",
    ])
    deck = Deck(id="test_bio_diff", name="bio.pdf", kind="pdf", slides=[s_fick])
    deck_dir = tmp_path / deck.id
    deck_dir.mkdir(parents=True)
    # Monkeypatch DECKS_DIR temporarily via config
    from pipeline import config
    old_dir = config.DECKS_DIR
    config.DECKS_DIR = tmp_path
    try:
        updated, rep = edu_visuals.attach_educational_visuals(deck, Theme())
        for sp in rep.get("specs") or []:
            assert "alveolar" not in (sp.get("learning_objective") or "").lower()
            assert "cartesian" not in (sp.get("learning_objective") or "").lower()
    finally:
        config.DECKS_DIR = old_dir


def test_document_ir_captures_confidence_multimodal_and_modes():
    fig = Figure(id="s42f1", file="s42f1.png", width=400, height=200)
    slides = [
        _slide(1, "Fick's Law", lines=["J = -D d[I]/dx", "Diffusion flux is defined as net ion movement per unit area."]),
        _slide(42, "Nernst Potential", lines=["Nernst Potential"], figures=[fig]),
        _slide(43, "Ion Permeability", lines=["Ion permeability 𝑃_{!\"#} depends on membrane thickness."]),
    ]
    deck = Deck(id="doc1", name="lecture.pdf", kind="pdf", slides=slides)

    ir_redesign = document_ir.build_document_ir(deck, enhancement="pdf_enhance")
    assert ir_redesign.strategy.mode == "educational_redesign"
    assert ir_redesign.strategy.allow_reorganization is True
    assert 42 in ir_redesign.strategy.multimodal_pages
    assert 43 in ir_redesign.strategy.multimodal_pages
    assert len(ir_redesign.concepts) == 3
    assert len(ir_redesign.mathematical_expressions) >= 2
    assert len(ir_redesign.scientific_claims) >= 1

    ir_faithful = document_ir.build_document_ir(deck, enhancement="faithful")
    assert ir_faithful.strategy.mode == "faithful_reconstruction"
    assert ir_faithful.strategy.preserve_sequence is True
    assert ir_faithful.strategy.allow_reorganization is False


def test_independent_review_and_bounded_repair_loop(tmp_path: Path):
    (tmp_path / "s43_r1.html").write_text(r"<html><body><p>Thickness \(\delta\) for K^+</p></body></html>", encoding="utf-8")
    deck = Deck(id="rev1", name="rev.pdf", kind="pdf", slides=[_slide(43, "Ion Permeability", lines=["P_K = D_K/delta"])])
    results = [{"slide": 43, "spec": {"title": "Ion Permeability", "items": [{"text": r"\(\delta\)"}]}, "checks": []}]

    rev = independent_review.run_independent_review(results, deck, tmp_path)
    assert rev["passed"] is False
    assert rev["needs_review"] is True
    assert rev["delivery_status"] == "degraded"
    assert any(i["kind"] == "raw_latex_or_broken_symbols" for i in rev["critical_issues"])

    # Bounded repair: caps at 3 attempts and flags unresolved when repair cannot fix
    calls = []
    def failing_repair(snum, issues, attempt):
        calls.append((snum, attempt))
        return {"resolved": False, "remaining_issues": issues, "regressed": False}

    rep_fail = independent_review.bounded_repair_loop(rev["critical_issues"], failing_repair)
    assert calls == [(43, 1), (43, 2), (43, 3)]
    assert rep_fail["all_resolved"] is False
    assert rep_fail["needs_review"] is True
    assert len(rep_fail["actionable_errors"]) >= 1

    # Bounded repair: succeeds on attempt 2
    def fixing_repair(snum, issues, attempt):
        return {"resolved": attempt == 2, "remaining_issues": [] if attempt == 2 else issues, "regressed": False}

    rep_ok = independent_review.bounded_repair_loop(rev["critical_issues"], fixing_repair)
    assert rep_ok["all_resolved"] is True
    assert rep_ok["total_repair_attempts"] == 2
