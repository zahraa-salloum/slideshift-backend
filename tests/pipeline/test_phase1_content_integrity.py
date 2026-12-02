"""Regression tests for Phase 1 Content Integrity:
- Vision-first math/piecewise/table detection without deleting valid piecewise branches or tables
- Piecewise MathML rendering and verbatim preservation of ambiguous slash-conditional notation
- Hybrid deterministic (SymPy/rules) + multimodal scientific verification & 5-class provenance
- Duplicate equation/table screenshot suppression while keeping genuine circuits/diagrams/photos
"""
from __future__ import annotations

import json

from pipeline import board_math, math_detect, pipeline as pipe, scientific_verify
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR, SlideSpec


def test_corrupted_math_row_preserves_piecewise_and_tables_while_catching_fragments():
    # Valid piecewise branch and table header MUST NEVER be deleted as corrupted.
    assert not math_detect.is_corrupted_math_row("𝑥 𝑖𝑓 2 ≤𝑥≤3")
    assert not math_detect.is_corrupted_math_row("x if 2 ≤ x ≤ 3")
    assert not math_detect.is_corrupted_math_row("0 elsewhere")
    assert not math_detect.is_corrupted_math_row("X | 0 | 1 | 2 | 3")

    # Broken PyMuPDF script soup & bare numeric fragments MUST be detected.
    for bad in ("_3 ^{+ 𝑦}²", "_2^{(x}^2", "_3^{=0.011}", "0.008", "0.5³", "0.2³", "0.5 + 0.2", "= 0.99"):
        assert math_detect.is_corrupted_math_row(bad), f"Expected corrupted for {bad!r}"


def test_needs_math_vision_triggers_on_drawn_equation_crops_like_page1():
    slide = SlideIR(
        number=1,
        title="Exercise 1",
        elements=[SlideElement(
            id="s1e1",
            kind="text",
            text="a) Construct a joint probability distribution table for X and Y\nb) Determine P(X+Y ≤ 1)",
            paragraphs=[
                Paragraph(text="a) Construct a joint probability distribution table for X and Y"),
                Paragraph(text="b) Determine P(X+Y ≤ 1)"),
            ],
        )],
        figures=[Figure(id="s1f1", file="figure_s1f1.png", width=868, height=144, drawn=True)],
    )
    assert math_detect.needs_math_vision(slide)


def test_board_math_renders_piecewise_cases_and_preserves_ambiguous_slash_notation():
    pw = "Let X be the random variable with density function f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"
    html = board_math.inline_html(pw)
    assert "<math" in html and "<mtable" in html
    assert "elsewhere" in html and "2" in html and "3" in html

    # Ambiguous slash-conditional notation P(X/Y = 1) must NOT be turned into \frac{X}{Y}.
    tex = board_math.to_latex("P(X/Y = 1) = f(x, 1) / h(1) = 0.99")
    assert "X/Y" in tex and r"\frac{X}{Y}" not in tex
    assert r"\frac{f(x, 1)}{h(1)}" in tex


def test_deterministic_scientific_audit_catches_all_proba_issues():
    deck = Deck(
        id="proba-test",
        name="extra -proba.pdf",
        kind="pdf",
        slides=[
            SlideIR(
                number=1,
                title="Exercise 1",
                elements=[SlideElement(
                    id="s1e1",
                    kind="text",
                    text="",
                    paragraphs=[
                        Paragraph(text="Exercise 1"),
                        Paragraph(text="b) Determine P(X+Y ≤ 1): P(0,0)+P(0,1)+P(0,1)= 0.02777+0.222+0.16666=0.42"),
                        Paragraph(text="g(0) = P(0,0)+P(0,1)+P(0,2) = 0.02777+0.1666+0.083333="),
                        Paragraph(text="d) Calculate P(X/Y = 1)"),
                    ],
                )],
            ),
            SlideIR(
                number=2,
                title="Exercise 2",
                elements=[SlideElement(
                    id="s2e1",
                    kind="text",
                    text="",
                    paragraphs=[
                        Paragraph(text="Exercise 2"),
                        Paragraph(text="Let f(x, y) = k(x^2 + y^2) for 0 ≤ x ≤ 1, 0 ≤ y ≤ 1"),
                        Paragraph(text="e) Find the expression of f(X/Y = 3)"),
                    ],
                )],
            ),
            SlideIR(
                number=3,
                title="Exercise 3 & 4",
                elements=[
                    SlideElement(
                        id="s3t1",
                        kind="table",
                        text="X | 0 | 1 | 2 | 3\nf(x) | 0.238 | 0.535 | 0.214 | 0.011",
                    ),
                    SlideElement(
                        id="s3e2",
                        kind="text",
                        text="",
                        paragraphs=[
                            Paragraph(text="Exercise 3"),
                            Paragraph(text="Using f: f(1) + f(2) = 0.535 + 0.214 = 0.773"),
                            Paragraph(text="Exercise 4"),
                            Paragraph(text="f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"),
                        ],
                    ),
                ],
            ),
        ],
    )
    audit = scientific_verify.deterministic_audit(deck, [1, 2, 3])
    findings = audit["findings"]
    summaries = "\n".join(f"[{f['provenance']}] {f['summary']}" for f in findings)

    # 1. Exercise 3 SymPy arithmetic mismatch (0.535 + 0.214 = 0.749 != 0.773).
    assert any(f["provenance"] == "source_issue" and "0.749" in f["summary"] and "0.773" in f["summary"] for f in findings), summaries
    # 2. Exercise 2 out-of-domain Y = 3 (support 0 <= y <= 1).
    assert any(f["provenance"] == "source_issue" and "Y = 3" in f["summary"] and "support" in f["summary"] for f in findings), summaries
    # 3. Exercise 1 unfinished g(0) calculation with computed sum ~0.277703.
    assert any(f["provenance"] == "unresolved" and "Unfinished" in f["summary"] and "0.2777" in f["summary"] for f in findings), summaries
    # 4. Ambiguous slash notation preserved & flagged as unresolved.
    assert any(f["provenance"] == "unresolved" and "P(X/Y = 1)" in f["summary"] for f in findings), summaries
    # 5. Repeated probability term P(0,1) + P(0,1).
    assert any(f["provenance"] == "source_issue" and "P(0,1)" in f["summary"] for f in findings), summaries
    # 6. Probability table deterministically validated as source_verified.
    assert any(f["provenance"] == "source_verified" and "table validated" in f["summary"].lower() for f in findings), summaries
    # 7. All 3 piecewise branches captured as completeness requirements.
    assert len(audit["piecewise_requirements"]) == 1
    assert len(audit["piecewise_requirements"][0]["branches"]) == 3


def test_post_generation_completeness_gate_flags_soup_and_missing_piecewise_branch():
    audit = {
        "exercises": ["Exercise 4"],
        "piecewise_requirements": [{
            "page": 4,
            "exercise": "Exercise 4",
            "branches": ["k e^(-x) if 0 ≤ x ≤ 2", "x if 2 ≤ x ≤ 3", "0 elsewhere"],
        }],
        "findings": [],
    }
    bad_results = [
        {"slide": 6, "spec": {"title": "Exercise 2", "items": ["0.2", "0.5", "0.008", "0.5³", "3", "2"]}},
        {"slide": 11, "spec": {"title": "Exercise 4", "items": ["f(x) = { k e^(-x) if 0 ≤ x ≤ 2; 0 elsewhere }"]}},
    ]
    checked_bad = scientific_verify.verify_generated_slides(bad_results, audit)
    assert not checked_bad["passed"]
    kinds = {f["kind"] for f in checked_bad["hard_failures"]}
    assert "fragmented_math_bullets" in kinds
    assert "missing_piecewise_branch" in kinds

    good_results = [
        {"slide": 6, "spec": {"title": "Exercise 2", "items": ["P(0.5 ≤ x ≤ 1, 0.2 ≤ y ≤ 1) = ∫_{0.5}^{1} ∫_{0.2}^{1} (3/2)(x^2 + y^2) dx dy"]}},
        {"slide": 11, "spec": {"title": "Exercise 4", "items": ["f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"]}},
    ]
    checked_good = scientific_verify.verify_generated_slides(good_results, audit)
    assert checked_good["passed"] and checked_good["hard_failures"] == []


def test_duplicate_table_and_equation_screenshots_suppressed_while_circuits_kept():
    slide = SlideIR(
        number=4,
        title="Probability Distribution Table",
        figures=[
            Figure(id="s4f2", file="f2.png", width=744, height=222, drawn=True, vision_kind="chart",
                   vision_name="Probability distribution table", labels=["X", "0", "1", "2", "3", "0.238", "0.535"]),
            Figure(id="s4f3", file="f3.png", width=600, height=400, drawn=True, vision_kind="circuit",
                   vision_name="Amplifier schematic"),
        ],
    )
    spec = SlideSpec(
        layout="table",
        title="Probability Distribution Table",
        headers=["X", "0", "1", "2", "3"],
        rows=[["f(x)", "0.238", "0.535", "0.214", "0.011"]],
        figures=["s4f2", "s4f3"],
    )
    suppressed = pipe._suppress_duplicate_figures(spec, slide)
    assert suppressed == {"s4f2"}
    assert spec.figures == ["s4f3"]


def test_multimodal_repair_adds_conversion_fixed_provenance():
    deck = Deck(
        id="missing-branch",
        name="test.pdf",
        kind="pdf",
        slides=[SlideIR(number=4, title="Exercise 4", elements=[
            SlideElement(id="s4e1", kind="text", text="Exercise 4", paragraphs=[Paragraph(text="Exercise 4")])
        ])],
    )

    def fake_ask(system, user, images):
        return LLMResult(
            text=json.dumps({
                "repairs": [{
                    "page": 4,
                    "reason": "Restored dropped piecewise density function",
                    "add_lines": ["f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"],
                }],
                "findings": [],
            }),
            input_tokens=100,
            output_tokens=50,
        )

    updated, audit = scientific_verify.verify_deck(deck, [4], fake_ask, lambda _: b"png", model="mock")
    assert audit["repairs_applied"] == 1
    assert audit["counts_by_provenance"]["conversion_fixed"] == 1
    assert any("2 ≤ x ≤ 3" in line for line in updated.slides[0].source_texts(False))


def test_equation_registry_catches_and_repairs_combinatorics_ocr_misreads_and_locks():
    from pipeline import equation_registry

    deck = Deck(
        id="comb-ocr",
        name="proba.pdf",
        kind="pdf",
        slides=[
            SlideIR(
                number=1,
                title="Exercise 1",
                elements=[SlideElement(
                    id="s1e1",
                    kind="text",
                    text="",
                    paragraphs=[
                        Paragraph(text="Exercise 1"),
                        Paragraph(text="f(0,0) = (C_2^2)/(C_9^2) = 0.02777, f(1,0) = (C_4^1 C_3^1)/(C_9^2) = 0.2222 f(2,0) = (C_4^2)/(C_9^2) = 0.16666,"),
                        Paragraph(text="f(0,1) = (C_3^1 C_2^1)/(C_9^2) = 0.16666 f(0,2) = (C_3^2)/(C_9^2) = 0.0833333, f(1,1) = (C_4^1 C_3^1)/(C_9^2) = 0.33333"),
                        Paragraph(text="Then construct a table"),
                    ],
                )],
            ),
            SlideIR(
                number=3,
                title="Exercise 3",
                elements=[SlideElement(
                    id="s3e1",
                    kind="text",
                    text="",
                    paragraphs=[
                        Paragraph(text="Exercise 3"),
                        Paragraph(text="P(X=0) = C_3^3 / C_9^3 = 0.23809"),
                        Paragraph(text="P(X=1) = (C_3^1 C_6^2) / C_9^3 = 0.535"),
                        Paragraph(text="P(X=2) = (C_3^2 C_6^1) / C_9^3 = 0.214"),
                        Paragraph(text="P(X=3) = C_3^3 / C_9^3 = 0.011"),
                    ],
                )],
            ),
        ],
    )
    updated, reg = equation_registry.build_registry(deck, [1, 3])
    p1_text = "\n".join(updated.slides[0].source_texts(False))
    p3_text = "\n".join(updated.slides[1].source_texts(False))

    # 1. Slide 2 bug: C_4^1 C_3^1 -> C_4^1 C_2^1 (8/36 = 0.2222) deterministically repaired!
    assert "C_4^1 C_2^1" in p1_text and "f(1,0) = (C_4^1 C_3^1)" not in p1_text
    # 2. Slide 9 bug: P(X=0) = C_3^3 / C_9^3 -> C_6^3 / C_9^3 (20/84 = 0.238095) deterministically repaired!
    assert "P(X=0) = C_6^3 / C_9^3 = 0.23809" in p3_text
    # 3. Exact rational tables computed cleanly: Exercise 1 joint table (total=1, g(0)=10/36, P(X+Y<=1)=15/36)
    #    and Exercise 3 PMF/CDF table (exact P(0<X<=2) = 3/4 = 0.75)!
    tables = equation_registry.compute_exact_tables(reg)
    joint = next(t for t in tables if t["kind"] == "joint_probability_table")
    pmf = next(t for t in tables if t["kind"] == "discrete_pmf_cdf_table")
    assert joint["total"] == "1"
    assert "5/18" in joint["exact_g0"] or "10/36" in joint["exact_g0"]
    assert "5/12" in joint["exact_p_x_plus_y_le_1"]
    assert pmf["exact_p_0_lt_x_le_2"] == "3/4"

    # 4. Post-planning lock guard restores any LLM-mutated operand on a locked equation!
    mutated_spec = SlideSpec(
        layout="bullets",
        title="Exercise 3",
        items=["P(X=0) = C_3^3 / C_9^3 = 0.23809"],
    )
    fixed_spec, violations = equation_registry.enforce_locked_equations(mutated_spec, reg)
    assert len(violations) == 1
    assert "C_6^3" in fixed_spec.items[0].text

    # 5. Missing-differential normalizer must NOT inject dx inside '(x^2 + y^2) dx dy',
    #    while properly adding missing dx to '∫_0^2 k e^{-x} + ∫_2^3 x dx + ∫_3^∞ 0 = 1'.
    ok_line, ch1 = equation_registry._normalize_missing_differentials("∫_0^1 ∫_0^1 k (x^2 + y^2) dx dy = 1")
    assert not ch1 and ok_line == "∫_0^1 ∫_0^1 k (x^2 + y^2) dx dy = 1"
    fixed_int, ch2 = equation_registry._normalize_missing_differentials("∫_{-∞}^{+∞} f(x) dx = ∫_0^2 k e^{-x} + ∫_2^3 x dx + ∫_3^∞ 0 = 1")
    assert ch2 and "k e^{-x} dx +" in fixed_int and "0 dx =" in fixed_int

    # 6. verify_generated_slides handles two_column dict left/right cleanly.
    tc_res = [{"slide": 1, "spec": {"layout": "two_column", "title": "Marginals",
                                    "left": {"heading": "g(x)", "items": ["g(x) = 3/2 x^2 + 1/2"]},
                                    "right": {"heading": "h(y)", "items": ["h(y) = 1/2 + 3/2 y^2"]}}}]
    assert scientific_verify.verify_generated_slides(tc_res, {"findings": []})["passed"]


def test_unified_board_math_and_per_slide_note_routing_and_debug_artifacts(tmp_path):
    # Nested braces inside piecewise e^{-x}, calculus eval bars, and c) prefix render cleanly with 0 leaks.
    cases = [
        "Let X have density f(x) = { k e^{-x} if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }",
        "k ∫_0^1 ((x^3 / 3) + y^2 x) } x from 0 to 1 dy = k ∫_0^1 ((1 / 3) + y^2) dy = 1",
        "c) P(0.5 ≤ x ≤ 1, 0.2 ≤ y ≤ 1) = ∫_0.5^1 ∫_0.2^1 (3/2)(x^2 + y^2) dx dy =",
    ]
    board_math.start_render_log()
    for expr in cases:
        html = board_math.inline_html(expr)
        assert "<math" in html, expr
        assert board_math.detect_raw_math_syntax(html) == [], f"Raw leak in {html}"
    assert board_math.pop_render_log() == []
    assert "<mtable" in board_math.inline_html(cases[0])

    # Per-slide note routing attaches Exercise 3's 0.535+0.214 note ONLY to the slide containing 0.535+0.214,
    # NEVER duplicating it onto an unrelated slide!
    s9 = SlideIR(number=9, title="Exercise 3 PMF", elements=[SlideElement(id="e1", kind="text", text="P(X=0) = C_6^3 / C_9^3 = 0.23809")])
    s10 = SlideIR(number=10, title="Exercise 3 CDF", elements=[SlideElement(id="e2", kind="text", text="Using f: f(1) + f(2) = 0.535 + 0.214 = 0.773")])
    audit = {
        "findings": [{
            "issue_id": "ISS_P4_ARITH",
            "provenance": "source_issue",
            "page": 4,
            "exercise": "Exercise 3",
            "summary": "Arithmetic mismatch: 0.535 + 0.214 = 0.749 != 0.773",
            "suggested_note": "[Source Note: 0.535 + 0.214 = 0.749, source states 0.773]",
            "teaching_directive": "Use 0.749 (exact 0.75) with Source Note.",
            "match_tokens": ["0.535 + 0.214", "0.773"],
        }],
    }
    routed = scientific_verify.notes_for_slides([s9, s10], audit)
    assert "SLIDE 10 ONLY" in routed and "SLIDE 9 ONLY" not in routed

    # Debug artifacts 01..09 persist cleanly.
    dummy = Deck(id="d1", name="t.pdf", kind="pdf", slides=[s9])
    scientific_verify.write_debug_artifacts(tmp_path, raw_deck=dummy, vision_deck=dummy, audit=audit, split_record={"pages": []}, results=[])
    dbg = tmp_path / "debug"
    for fname in (
        "01_raw_pdf_extraction.json", "02_vision_transcription.json", "03_normalized_equations.json",
        "04_scientific_audit.json", "05_verified_content.json", "06_slide_plan.json",
        "07_post_plan_validation.json", "08_math_render_failures.json", "09_final_integrity_report.json",
    ):
        assert (dbg / fname).is_file(), fname


def test_validator_mutation_suite_rejects_every_critical_defect():
    """Validate the validator: intentionally inject every critical failure mode and verify rejection."""
    base_audit = {
        "exercises": ["Exercise 1", "Exercise 2"],
        "essential_blocks": [{
            "page": 1,
            "exercise": "Exercise 1",
            "text": "A box contains 4 white balls, 2 red balls and 3 black balls selected without replacement.",
        }],
        "piecewise_requirements": [{
            "page": 4,
            "exercise": "Exercise 4",
            "branches": ["k e^(-x) if 0 ≤ x ≤ 2", "x if 2 ≤ x ≤ 3", "0 elsewhere"],
        }],
        "findings": [
            {"provenance": "unresolved", "method": "deterministic_notation", "page": 1, "exercise": "Exercise 1", "summary": "Ambiguous P(X/Y=1)"},
            {"provenance": "source_issue", "method": "deterministic_domain", "page": 3, "exercise": "Exercise 2", "summary": "Y=3 out of domain"},
        ],
    }

    # Mutation 1: Title-only slide drops Exercise 1's entire problem statement -> MUST FAIL source_content_coverage!
    m1 = [
        {"slide": 1, "spec": {"layout": "title", "title": "Exercise 1", "subtitle": "Dr Lara", "items": ["A box contains 4 white balls..."]}},
        {"slide": 2, "spec": {"layout": "bullets", "title": "Exercise 2", "items": ["f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"]}},
    ]
    r1 = scientific_verify.verify_generated_slides(m1, base_audit)
    assert not r1["passed"] and not r1["acceptance_gates"]["source_content_coverage"]
    assert r1["needs_review"] is True

    # Mutation 2: Exercise 1's unverified 0.99 calculation leaks onto Exercise 2's slide -> MUST FAIL association!
    m2 = [
        {"slide": 1, "spec": {"layout": "bullets", "title": "Exercise 1", "items": ["A box contains 4 white balls, 2 red balls and 3 black balls selected without replacement."]}},
        {"slide": 2, "spec": {"layout": "bullets", "title": "Exercise 2", "items": ["P(X/Y=1) = 0.49996 = 0.99", "f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"]}},
    ]
    r2 = scientific_verify.verify_generated_slides(m2, base_audit)
    assert not r2["passed"] and not r2["acceptance_gates"]["question_solution_association"]

    # Mutation 3: Out-of-domain 9.5 presented without 'undefined' -> MUST FAIL invalid_solution_suppression!
    m3 = [
        {"slide": 1, "spec": {"layout": "bullets", "title": "Exercise 1", "items": ["A box contains 4 white balls, 2 red balls and 3 black balls selected without replacement."]}},
        {"slide": 2, "spec": {"layout": "bullets", "title": "Exercise 2", "items": ["f(X/Y=3) = (3/2(x^2+9)) / 9.5", "f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"]}},
    ]
    r3 = scientific_verify.verify_generated_slides(m3, base_audit)
    assert not r3["passed"] and not r3["acceptance_gates"]["invalid_solution_suppression"]

    # Mutation 4: Truncated contradiction '0.987 + 0.011 = 1' -> MUST FAIL invalid_solution_suppression!
    m4 = [
        {"slide": 1, "spec": {"layout": "bullets", "title": "Exercise 1", "items": ["A box contains 4 white balls, 2 red balls and 3 black balls selected without replacement."]}},
        {"slide": 2, "spec": {"layout": "bullets", "title": "Exercise 2", "items": ["F(3) = 0.987 + 0.011 = 1", "f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"]}},
    ]
    r4 = scientific_verify.verify_generated_slides(m4, base_audit)
    assert not r4["passed"] and not r4["acceptance_gates"]["invalid_solution_suppression"]

    # Clean deck with unresolved items -> passes all 10 gates, yet STILL sets needs_review = True!
    clean = [
        {"slide": 1, "spec": {"layout": "bullets", "title": "Exercise 1", "items": ["A box contains 4 white balls, 2 red balls and 3 black balls selected without replacement."]}},
        {"slide": 2, "spec": {"layout": "bullets", "title": "Exercise 2", "items": ["Conditional density at Y = 3 is undefined.", "f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"]}},
    ]
    rc = scientific_verify.verify_generated_slides(clean, base_audit)
    assert rc["passed"] and all(rc["acceptance_gates"].values())
    assert rc["needs_review"] is True  # because unresolved count > 0!
