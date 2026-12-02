"""Tests for Phase 2.1 Universal Semantic Visuals, Math Leak Fixes, Educational Quality Gates,
and Phase 4 Native PowerPoint OMML + Speaker Notes."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation

from pipeline import board_math, edu_visuals, omml, render, scientific_verify
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, SlideSpec, Theme


def test_eval_bar_preserves_balanced_braces_in_s16_integral():
    """Slide 16 regression: '[ −k e^{-x} ]_0^2 + [ x^2 / 2 ]_2^3 = 1' must keep '}' of e^{-x} and render MathML."""
    board_math.start_render_log()
    expr = "[ −k e^{-x} ]_0^2 + [ x^2 / 2 ]_2^3 = 1"
    ml = board_math.mathml(expr)
    failures = board_math.pop_render_log()
    assert ml is not None and "<math" in ml
    assert failures == []
    # Also verify stray unmatched '}' right before ']' IS still stripped cleanly.
    stray_ml = board_math.mathml("[ -k e^{-x} }]_0^2 = 1")
    assert stray_ml is not None and "<math" in stray_ml


def test_title_inline_latex_renders_without_raw_dollar_leaks():
    """Titles like 'Constant $k$ Derivation' and 'Marginal Distributions $g(x)$ and $h(y)$' must not leak raw $...$."""
    theme = Theme(primary="#0F4C81", accent="#D97706", background="#FFFFFF", text="#1E293B")
    spec = SlideSpec(
        layout="bullets",
        title="Marginal Distributions $g(x)$ and $h(y)$ for Constant $k$",
        items=[{"text": "Compute $g(x)$ by integrating over $y$.", "bullet": True}],
    )
    html = render.render_slide(spec, theme, 1, 5)
    assert "$k$" not in html
    assert "$g(x)$" not in html
    assert "$h(y)$" not in html
    assert "<math" in html
    assert board_math.detect_raw_math_syntax(html) == []
    # And verify detector DOES flag raw $k$ if it ever leaks outside <math>.
    leaks = board_math.detect_raw_math_syntax("<h1>Constant $k$ Derivation</h1>")
    assert leaks and "$k$" in leaks[0]


def test_universal_edu_visuals_multidisciplinary(tmp_path: Path, monkeypatch):
    """edu_visuals must generate structured semantic visuals across Probability, Vector Algebra, and Biology."""
    from pipeline import config
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    deck_dir = tmp_path / "decks" / "multi01"
    deck_dir.mkdir(parents=True)
    theme = Theme(primary="#0F4C81", accent="#D97706", background="#FFFFFF", text="#1E293B")

    # 1. Vector Algebra slide (Cartesian vector decomposition)
    vec_slide = SlideIR(
        number=1,
        title="Cartesian Coordinate System & Position Vector",
        elements=[
            SlideElement(id="v1", kind="text", text="Position vector r = r_x a_x + r_y a_y + r_z a_z"),
            SlideElement(id="v2", kind="text", text="Unit vectors a_x, a_y, a_z along orthogonal x, y, z axes."),
        ],
    )
    vec_deck = Deck(id="multi01", name="vectors.pdf", kind="pdf", slides=[vec_slide])
    out_vec, meta_vec = edu_visuals.attach_educational_visuals(
        vec_deck, theme, pedagogy={"subject": "physics_engineering"}
    )
    assert meta_vec["attached"] == 1
    assert any(s["semantic_type"] == "spatial_coordinates" for s in meta_vec["specs"])
    assert len(out_vec.slides[0].figures) == 1

    # 2. Biology slide WITH an existing source figure (must still generate process visual on conceptual mechanism!)
    bio_slide = SlideIR(
        number=1,
        title="Pulmonary Gas Exchange & Ventilation Mechanism",
        elements=[
            SlideElement(id="b1", kind="text", text="Alveolar gas exchange: O2 diffuses into pulmonary capillaries while CO2 moves into alveoli."),
            SlideElement(id="b2", kind="text", text="Diaphragm contraction lowers intrapulmonary pressure and drives inspiration."),
        ],
        figures=[Figure(id="src_f1", file="fig_1.png", width=400, height=300)],
    )
    bio_deck = Deck(id="multi01", name="bio.pdf", kind="pdf", slides=[bio_slide])
    out_bio, meta_bio = edu_visuals.attach_educational_visuals(
        bio_deck, theme, pedagogy={"subject": "biology_medicine"}
    )
    assert meta_bio["attached"] == 1
    assert meta_bio["preserved_source_figures"] == 1
    assert any(s["semantic_type"] == "process_mechanism" for s in meta_bio["specs"])
    assert len(out_bio.slides[0].figures) == 2

    # 3. Probability slide (sample space + combinatorics)
    prob_slide = SlideIR(
        number=1,
        title="Exercise 1: Coin Selection Problem",
        elements=[
            SlideElement(id="p1", kind="text", text="A box contains 4 blue balls, 2 red balls, and 3 green balls. Three balls are drawn at random."),
            SlideElement(id="p2", kind="text", text="Compute P(X=1, Y=1) = C_4^1 C_2^1 C_3^1 / C_9^3."),
        ],
    )
    prob_deck = Deck(id="multi01", name="proba.pdf", kind="pdf", slides=[prob_slide])
    out_prob, meta_prob = edu_visuals.attach_educational_visuals(
        prob_deck, theme, pedagogy={"subject": "probability_statistics"}
    )
    assert meta_prob["attached"] == 1
    assert any(s["semantic_type"] == "sample_space" for s in meta_prob["specs"])


def test_omml_conversion_and_pptx_roundtrip_with_speaker_notes():
    """MathML equations (fraction, integral, piecewise, vector) must convert to valid OMML <m:oMath> in PPTX,
    and speaker notes must be written to ppt/notesSlides/notesSlide1.xml."""
    samples = [
        "P(X=1, Y=1) = C_4^1 C_2^1 C_3^1 / C_9^3 = 24 / 84",
        "∫_0^1 x^2 dx = 1 / 3",
        "f(x) = { k e^{-x}, for 0 < x < 2 ; x, for 2 <= x <= 3 ; 0, elsewhere }",
    ]
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for idx, expr in enumerate(samples):
        ml = board_math.mathml(expr)
        assert ml is not None
        ok = omml.add_omml_textbox(
            slide,
            [60.0, 60.0 + idx * 120.0, 600.0, 80.0],
            (1280.0, 720.0),
            ml,
            font_px=24.0,
            color_hex="0F172A",
        )
        assert ok is True

    slide.notes_slide.notes_text_frame.text = "Slide 1: Instructor guide\nLearning Objective: Verify native OMML."
    buf = io.BytesIO()
    prs.save(buf)

    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zf:
        slide_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        assert "<m:oMath" in slide_xml
        assert "<m:f>" in slide_xml       # native fraction
        assert "<m:nary>" in slide_xml    # native integral
        assert "<m:m>" in slide_xml       # native piecewise matrix
        assert "ppt/notesSlides/notesSlide1.xml" in zf.namelist()
        notes_xml = zf.read("ppt/notesSlides/notesSlide1.xml").decode("utf-8")
        assert "Verify native OMML" in notes_xml
        # Verify XML is strictly well-formed.
        etree.fromstring(slide_xml.encode("utf-8"))
        etree.fromstring(notes_xml.encode("utf-8"))


def test_educational_quality_gates_separate_from_integrity():
    """evaluate_educational_quality must score visual coverage, semantic relevance, readability, pedagogy, and source figures."""
    results = [
        {"slide": 1, "spec": {"title": "Overview", "figures": ["edu_v1"]}},
        {"slide": 2, "spec": {"title": "Worked Example", "figures": []}},
    ]
    edu_vis = {
        "subject": "physics_engineering",
        "preserved_source_figures": 0,
        "visual_specs": [
            {
                "visual_id": "edu_v1",
                "slide": 1,
                "semantic_type": "spatial_coordinates",
                "learning_objective": "Visualize 3D vector decomposition.",
                "labels": ["x-axis", "y-axis", "z-axis"],
                "rendering_strategy": "programmatic_svg",
                "provenance": "educational_addition",
                "status": "generated",
            }
        ],
    }
    eq = scientific_verify.evaluate_educational_quality(results, edu_visuals=edu_vis)
    assert eq["passed"] is True
    assert eq["generated_visuals_count"] == 1
    assert eq["gates"]["visualization_opportunity_coverage"] is True
    assert eq["gates"]["visual_semantic_relevance"] is True
    assert eq["gates"]["visual_readability"] is True
