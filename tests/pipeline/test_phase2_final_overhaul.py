"""Phase 2 Final Quality Overhaul tests:
- SymPy symbolic & numerical mathematical equivalence verifier (math_semantics.py)
- sin^2(theta) & v_0^2 rendering fixes in board_math.py
- Layer C actual rendered PPTX auditor (bounding-box overlap, raw LaTeX, empty slide, metadata)
- 16-case comprehensive Mutation Test Suite with sensitivity & false-positive metrics
"""
from __future__ import annotations

import io
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

from pipeline import board_math, independent_review, math_semantics, pptx_visual_audit, scientific_verify
from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR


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


def _make_pptx_bytes(*, add_overlap: bool = False, text: str = "Clean slide text", footer: str = "", empty: bool = False) -> bytes:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    if not empty:
        tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(2))
        tb.text_frame.text = text
        if add_overlap:
            # 1x1 PNG placed right on top of the text box!
            import base64
            png_1x1 = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
            slide.shapes.add_picture(io.BytesIO(png_1x1), Inches(1.2), Inches(1.2), Inches(4), Inches(1.5))
        if footer:
            ft = slide.shapes.add_textbox(Inches(0.5), Inches(7.0), Inches(5), Inches(0.4))
            ft.text_frame.text = footer
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_sympy_semantic_math_equivalence_and_trig_powers():
    # Equivalent forms PASS
    ok = math_semantics.verify_equation_equivalence(
        "E_Na = 26 * ln(Na_o / Na_i)",
        r"E_{Na} = 26 \ln\left(\frac{[Na^+]_o}{[Na^+]_i}\right)\,\mathrm{mV}",
    )
    assert ok["verifiable"] is True and ok["equivalent"] is True

    # Broken logarithm grouping FAILS (58.98 vs 8.63!)
    bad_ln = math_semantics.verify_equation_equivalence(
        "26 * ln(a / b)",
        r"26 \frac{\ln(a)}{b}",
    )
    assert bad_ln["verifiable"] is True and bad_ln["equivalent"] is False

    # Wrong sign FAILS
    bad_sign = math_semantics.verify_equation_equivalence("-26 * ln(a / b)", "26 * ln(a / b)")
    assert bad_sign["equivalent"] is False

    # Missing exponent FAILS
    bad_exp = math_semantics.verify_equation_equivalence("v_0^2 * sin(2*theta) / g", "v_0 * sin(2*theta) / g")
    assert bad_exp["equivalent"] is False

    # Wrong denominator FAILS
    bad_den = math_semantics.verify_equation_equivalence("v_0^2 * sin(theta)^2 / (2*g)", "v_0^2 * sin(theta)^2 / g")
    assert bad_den["equivalent"] is False

    # Wrong constant FAILS
    bad_const = math_semantics.verify_equation_equivalence("26 * ln(a / b)", "62 * ln(a / b)")
    assert bad_const["equivalent"] is False

    # board_math sin^2(theta) and v_0^2 clean rendering
    tex_h = board_math.to_latex("H = (v_0^2 sin^2(theta)) / (2 g)")
    assert r"\sin^{2}" in tex_h and "v_{0}^{2}" in tex_h


def test_layer_c_pptx_auditor_and_16_case_mutation_sensitivity(tmp_path: Path):
    """Comprehensive 16-case Mutation Test Suite measuring detection sensitivity (100% required)
    and false-positive rate (0% on clean slides)."""
    # 1. Clean baseline check (must have 0% false positives)
    clean_pptx = _make_pptx_bytes(text="Thermodynamics: First Law Delta U = Q - W")
    clean_c = pptx_visual_audit.audit_pptx_artifact(clean_pptx, deck_name="Thermodynamics.pdf", expected_footer="")
    assert clean_c["passed"] is True and len(clean_c["critical_issues"]) == 0

    detected = 0
    total_mutations = 16

    missed = []
    def _chk(label: str, cond: bool):
        nonlocal detected
        if cond:
            detected += 1
        else:
            missed.append(label)

    # M1-M5: Mathematical semantic mutations (SymPy)
    for idx, (src, cand) in enumerate([
        ("26 * ln(a / b)", r"26 \frac{\ln(a)}{b}"),            # M1: incorrect logarithm grouping
        ("-26 * ln(a / b)", "26 * ln(a / b)"),                 # M2: incorrect sign
        ("a / (2 * b)", "a / b"),                              # M3: incorrect fraction denominator
        ("v_0^2 / g", "v_0 / g"),                              # M4: missing exponent
        ("1.38 * x", "3.18 * x"),                              # M5: incorrect numerical constant
    ], start=1):
        _chk(f"M{idx}", math_semantics.verify_equation_equivalence(src, cand)["equivalent"] is False)

    # M6-M11: Rendered HTML / Independent Reviewer mutations (Layers A & B)
    deck = Deck(id="m_deck", name="Physics_Kinematics.pdf", kind="pdf", slides=[
        _slide(1, "Projectile Motion", ["R = v_0^2 sin(2 theta) / g", "kinematics velocity m/s^2"]),
    ])
    res_ok = [{"slide": 1, "spec": {"title": "Projectile Motion", "items": [{"text": "Range"}]}, "checks": []}]

    # M6: Wrong scientific unit subscript (m_L)
    (tmp_path / "s1_r1.html").write_text("<math><msub><mi>m</mi><mi>L</mi></msub></math>", encoding="utf-8")
    _chk("M6", not independent_review.run_independent_review(res_ok, deck, tmp_path)["passed"])

    # M7: Missing Greek symbol (e_{ta} instead of \eta)
    (tmp_path / "s1_r1.html").write_text("<math><msub><mi>e</mi><mi>ta</mi></msub></math>", encoding="utf-8")
    _chk("M7", not independent_review.run_independent_review(res_ok, deck, tmp_path)["passed"])

    # M8: Incorrect subject classification (Physics -> Humanities)
    (tmp_path / "s1_r1.html").write_text("<p>Clean</p>", encoding="utf-8")
    _chk("M8", not independent_review.run_independent_review(res_ok, deck, tmp_path, subject_profile={"subject": "humanities_research"})["passed"])

    # M9: Generic placeholder diagram ('Key Function')
    (tmp_path / "s1_r1.html").write_text("<svg><text>Key Function</text></svg>", encoding="utf-8")
    _chk("M9", not independent_review.run_independent_review(res_ok, deck, tmp_path)["passed"])

    # M10: Wrong document footer in HTML review
    (tmp_path / "s1_r1.html").write_text("<p>Clean</p>", encoding="utf-8")
    _chk("M10", not independent_review.run_independent_review(res_ok, deck, tmp_path, footer_text="BMEN 610 · Biopotential")["passed"])

    # M11: Corrupted OCR / PUA characters
    (tmp_path / "s1_r1.html").write_text("<p>Value \uf020 corrupted</p>", encoding="utf-8")
    _chk("M11", not independent_review.run_independent_review(res_ok, deck, tmp_path)["passed"])

    # M12-M16: Layer C Actual Exported PPTX mutations!
    _chk("M12", not pptx_visual_audit.audit_pptx_artifact(_make_pptx_bytes(add_overlap=True))["passed"])
    _chk("M13", not pptx_visual_audit.audit_pptx_artifact(_make_pptx_bytes(empty=True))["passed"])
    _chk("M14", not pptx_visual_audit.audit_pptx_artifact(_make_pptx_bytes(text=r"Thickness \(\delta\) and \frac{a}{b}"))["passed"])
    _chk("M15", not pptx_visual_audit.audit_pptx_artifact(_make_pptx_bytes(footer="BMEN 610 · Biopotential"), deck_name="History_Gutenberg.pdf", expected_footer="")["passed"])
    _chk("M16", not pptx_visual_audit.audit_pptx_artifact(_make_pptx_bytes(text="Functional Result"))["passed"])

    sensitivity = detected / total_mutations
    assert detected == total_mutations, f"Mutation sensitivity {detected}/{total_mutations} ({sensitivity:.0%}), missed={missed}"

def test_powerpoint_places_list_label_and_adjacent_display_equation_in_distinct_boxes():
    from io import BytesIO

    import pytest
    from pptx import Presentation
    from pipeline.checks import LayoutChecker
    from pipeline.pptx_export import build
    from pipeline.pptx_visual_audit import audit_pptx_artifact

    html = """
    <body style="font: 28px Arial; padding: 40px">
      <h1>Ratio</h1>
      <ul>
        <li>Compare the ratio:
          <span class="math-eq block" style="display:inline-block; vertical-align:middle; padding: 12px 30px">
            <math display="block"><mfrac><mi>a</mi><mi>b</mi></mfrac></math>
          </span>
        </li>
        <li>Use the original values.</li>
      </ul>
    </body>"""
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data = build([html], browser, profile="universal")
    slide = Presentation(BytesIO(data)).slides[0]
    label = next(s for s in slide.shapes if s.has_text_frame and "Compare the ratio:" in s.text)
    equation = next(s for s in slide.shapes if s.shape_type == 13)
    assert label.left + label.width <= equation.left
    result = audit_pptx_artifact(data)
    assert result["passed"], result["critical_issues"]
