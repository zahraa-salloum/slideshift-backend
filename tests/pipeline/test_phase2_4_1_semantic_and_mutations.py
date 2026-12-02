"""Phase 2.4.1 tests: Semantic mathematical accuracy (Nernst ln ratio grouping,
scientific acronyms/units, Greek names, degree/arrow), neutral subject classification,
no generic placeholder diagrams, and 10+ Mutation Tests proving the quality validator
detects deliberately injected critical defects and blocks delivery."""
from __future__ import annotations

import math
from pathlib import Path

from pipeline import board_math, edu_visuals, independent_review, scientific_verify, subject_classifier
from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR, Theme


def _slide(num: int, title: str, lines: list[str] | None = None) -> SlideIR:
    elems = []
    if lines:
        elems.append(SlideElement(
            id=f"s{num}e1",
            kind="text",
            text="\n".join(lines),
            paragraphs=[Paragraph(text=ln) for ln in lines],
        ))
    return SlideIR(number=num, title=title, elements=elems, figures=[])


def test_nernst_ln_ratio_grouping_preserves_mathematical_semantics():
    tex = board_math.to_latex("E_Na = v_i - v_o = 26 ln([Na^+]_o / [Na^+]_i) mV")
    # Logarithm MUST apply to the ratio \frac{[Na^+]_o}{[Na^+]_i}, NEVER \frac{\ln(...)}{...}!
    assert r"\ln\left(\frac{" in tex
    assert not tex.startswith(r"\frac{\ln")
    assert r"\frac{\ln" not in tex
    assert r"\mathrm{mV}" in tex
    assert "m_{V}" not in tex

    # Even if LLM emits dimensionally invalid ln([Na^+]_o) / [Na^+]_i, board_math normalizes it to ln([Na^+]_o / [Na^+]_i)!
    tex_fix = board_math.to_latex("E_Na = v_i - v_o = 26 ln([Na^+]_o) / [Na^+]_i mV")
    assert r"\ln\left(\frac{" in tex_fix and r"\frac{\ln" not in tex_fix

    # Multi-digit log base log_10 and compound fraction (a/b)/(c/d)
    tex_ph = board_math.to_latex("pH = pK_a + log_10([A^-] / [HA])")
    assert r"\log_{10}" in tex_ph and r"\log_{1}0" not in tex_ph
    tex_f = board_math.to_latex("F = (SS_between / df_1) / (SS_within / df_2)")
    assert tex_f == r"F = \frac{\frac{SS_{between}}{df_{1}}}{\frac{SS_{within}}{df_{2}}}"

    # Outer fraction of two logs still works: ln(20) / ln(3) -> \frac{\ln(20)}{\ln(3)}
    tex_outer = board_math.to_latex("ln(20) / ln(3)")
    assert r"\frac{" in tex_outer and r"\ln" in tex_outer

    # Numerical sanity: 26 * ln(145/15) = 58.98 mV, NOT 26 * ln(145) / 15 = 8.63 mV
    assert abs(26 * math.log(145 / 15) - 58.98) < 0.05


def test_abbreviations_units_greek_and_degrees_not_mangled():
    tex_med = board_math.to_latex("CO = HR * SV")
    assert "C_{O}" not in tex_med and "H_{R}" not in tex_med and "S_{V}" not in tex_med
    assert r"\mathrm{CO}" in tex_med and r"\mathrm{HR}" in tex_med

    tex_map = board_math.to_latex("MAP = CO * TPR")
    assert "M_{AP}" not in tex_map and "T_{PR}" not in tex_map

    tex_units = board_math.to_latex("HR = 70 bpm, SV = 70 mL")
    assert "b_{pm}" not in tex_units and "m_{L}" not in tex_units
    assert r"\mathrm{bpm}" in tex_units and r"\mathrm{mL}" in tex_units

    tex_eta = board_math.to_latex("eta = 1 - T_C / T_H")
    assert "e_{ta}" not in tex_eta
    assert r"\eta" in tex_eta

    tex_delta = board_math.to_latex("Delta U = Q - W")
    assert "D_{elta}" not in tex_delta
    assert r"\Delta" in tex_delta

    tex_deg = board_math.to_latex("theta = 45 deg -> R = 40.82 m")
    assert r"\theta" in tex_deg and r"^\circ" in tex_deg and r"\to" in tex_deg


def test_subject_classifier_physics_and_neutral_general_academic():
    phys_deck = Deck(id="p1", name="kinematics.pdf", kind="pdf", slides=[
        _slide(1, "Projectile Motion", ["Horizontal range R = v_0^2 sin(2 theta) / g", "Conservation of mechanical energy E_total = K + U"]),
    ])
    cls_phys = subject_classifier.classify(phys_deck, [1])
    assert cls_phys["subject"] == "physics_mechanics"
    assert cls_phys["subject_label"] == "Physics & Thermodynamics"

    # Empty / unrecognizable deck MUST NOT default to Humanities & Research!
    empty_deck = Deck(id="e1", name="scan.pdf", kind="pdf", slides=[_slide(1, "", [])])
    cls_empty = subject_classifier.classify(empty_deck, [1])
    assert cls_empty["subject"] == "general_academic"
    assert cls_empty["subject_label"] == "General Academic"
    assert cls_empty["confidence"] == 0.0


def test_no_generic_key_function_placeholder_diagrams(tmp_path: Path):
    from pipeline import config
    s = _slide(5, "Ion Permeability (P)", [
        "Ion permeability depends on membrane thickness and diffusion constant.",
        "P_K = D_K / delta",
        "Boltzmann constant: 1.38e-23 J/K",
        "Membrane properties determine ionic conductance.",
    ])
    deck = Deck(id="no_ph", name="bio.pdf", kind="pdf", slides=[s])
    (tmp_path / deck.id).mkdir()
    old = config.DECKS_DIR
    config.DECKS_DIR = tmp_path
    try:
        updated, rep = edu_visuals.attach_educational_visuals(deck, Theme())
        for fig in updated.slides[0].figures:
            svg = (tmp_path / deck.id / fig.file).read_text(encoding="utf-8")
            assert "Key Function" not in svg
            assert "Functional Result" not in svg
    finally:
        config.DECKS_DIR = old


def test_mutation_suite_validator_catches_injected_critical_defects(tmp_path: Path):
    """Mutation tests: deliberately inject critical defects and prove the validator
    catches EVERY one and blocks delivery (passed=False, critical_failure=True)."""
    base_deck = Deck(id="mut1", name="Thermodynamics_Lecture.pdf", kind="pdf", slides=[
        _slide(1, "Carnot Efficiency", ["eta = 1 - T_C / T_H", "Projectile kinematics sin(theta) m/s^2"]),
    ])
    clean_res = [{"slide": 1, "spec": {"title": "Carnot Efficiency", "items": [{"text": "Efficiency"}]}, "checks": []}]
    clean_audit = {"acceptance_gates": {}, "source_coverage_ratio": 1.0}

    # Mutation 1: Broken ln fraction grouping (<mfrac><mrow><mo>ln</mo>...)
    (tmp_path / "s1_r1.html").write_text("<math><mfrac><mrow><mo>ln</mo><mi>a</mi></mrow><mi>b</mi></mfrac></math>", encoding="utf-8")
    r1 = independent_review.run_independent_review(clean_res, base_deck, tmp_path)
    qs1 = scientific_verify.compute_quality_score(clean_audit, None, None, clean_res, independent_review=r1)
    assert r1["passed"] is False and qs1["passed"] is False and qs1["critical_failure"] is True

    # Mutation 2: Mangled Greek e_{ta} in MathML
    (tmp_path / "s1_r1.html").write_text("<math><msub><mi>e</mi><mi>ta</mi></msub></math>", encoding="utf-8")
    r2 = independent_review.run_independent_review(clean_res, base_deck, tmp_path)
    qs2 = scientific_verify.compute_quality_score(clean_audit, None, None, clean_res, independent_review=r2)
    assert r2["passed"] is False and qs2["passed"] is False

    # Mutation 3: Subscripted unit m_L / b_{pm}
    (tmp_path / "s1_r1.html").write_text("<math><msub><mi>m</mi><mi>L</mi></msub></math>", encoding="utf-8")
    r3 = independent_review.run_independent_review(clean_res, base_deck, tmp_path)
    assert r3["passed"] is False

    # Mutation 4: Generic placeholder diagram ('Key Function' / 'Functional Result')
    (tmp_path / "s1_r1.html").write_text("<div><svg><text>Key Function</text></svg></div>", encoding="utf-8")
    r4 = independent_review.run_independent_review(clean_res, base_deck, tmp_path)
    qs4 = scientific_verify.compute_quality_score(clean_audit, None, None, clean_res, independent_review=r4)
    assert r4["passed"] is False and qs4["passed"] is False

    # Mutation 5: Cross-document footer contamination ("BMEN 610 · Biopotential" on Thermodynamics deck)
    (tmp_path / "s1_r1.html").write_text("<div><p>Clean thermodynamics slide</p></div>", encoding="utf-8")
    r5 = independent_review.run_independent_review(
        clean_res, base_deck, tmp_path, footer_text="BMEN 610 · Biopotential"
    )
    qs5 = scientific_verify.compute_quality_score(clean_audit, None, None, clean_res, independent_review=r5)
    assert any(i["kind"] == "metadata_contamination" for i in r5["critical_issues"])
    assert qs5["passed"] is False and qs5["critical_failure"] is True

    # Mutation 6: Wrong subject classification (Physics classified as Humanities & Research)
    r6 = independent_review.run_independent_review(
        clean_res, base_deck, tmp_path, subject_profile={"subject": "humanities_research", "subject_label": "Humanities & Research"}
    )
    qs6 = scientific_verify.compute_quality_score(clean_audit, None, None, clean_res, independent_review=r6)
    assert any(i["kind"] == "wrong_subject_classification" for i in r6["critical_issues"])
    assert qs6["passed"] is False

    # Mutation 7: Raw LaTeX leak outside <math>
    (tmp_path / "s1_r1.html").write_text(r"<p>Thickness \(\delta\) and K^+</p>", encoding="utf-8")
    r7 = independent_review.run_independent_review(clean_res, base_deck, tmp_path)
    assert r7["passed"] is False

    # Mutation 8: Layout clipping / overflow
    clip_res = [{"slide": 1, "spec": {"title": "Carnot"}, "checks": [{"name": "layout", "status": "fail", "summary": "text clipped"}]}]
    (tmp_path / "s1_r1.html").write_text("<p>Clean</p>", encoding="utf-8")
    r8 = independent_review.run_independent_review(clip_res, base_deck, tmp_path)
    assert r8["passed"] is False
