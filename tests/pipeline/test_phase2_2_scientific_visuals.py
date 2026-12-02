"""Tests for Phase 2.0 Final Hardening + Phase 2.2 Hybrid Scientific Visualization Engine."""
from __future__ import annotations

from pathlib import Path

from pipeline import board_math, edu_visuals, export, sci_diagrams, scientific_verify, subject_classifier
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, Theme


def test_vector_algebra_subject_never_misclassifies_as_humanities():
    deck = Deck(
        id="va_subj",
        name="2- Vector Algebra.pdf",
        kind="pdf",
        slides=[
            SlideIR(
                number=7,
                title="Origin to Point",
                elements=[SlideElement(id="e1", kind="text", text="Position vector r = r_x a_x + r_y a_y + r_z a_z")],
            ),
            SlideIR(
                number=12,
                title="Amplitude",
                elements=[SlideElement(id="e2", kind="text", text="Amplitude |vecPQ| = sqrt(PQ_x^2 + PQ_y^2 + PQ_z^2)")],
            ),
        ],
    )
    prof = subject_classifier.classify(deck, [7, 12])
    assert prof["subject"] == "mathematics_statistics"
    assert "Humanities" not in prof["subject_label"]


def test_blue_divider_lines_stripped_and_metadata_concept_map_blocked(tmp_path: Path, monkeypatch):
    from pipeline import config

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    deck_dir = tmp_path / "decks" / "clean01"
    deck_dir.mkdir(parents=True)
    theme = Theme(primary="#0F4C81", accent="#D97706", background="#FFFFFF", text="#1E293B")

    # 1. Metadata slide (Extra sheet, lecturer, university, course) -> MUST NOT generate a concept map!
    meta_slide = SlideIR(
        number=1,
        title="Extra sheet",
        elements=[
            SlideElement(id="m1", kind="text", text="American University of Beirut"),
            SlideElement(id="m2", kind="text", text="Department of Mathematics"),
            SlideElement(id="m3", kind="text", text="Dr. Jane Smith — STAT 230"),
            SlideElement(id="m4", kind="text", text="Fall 2026 Extra Sheet"),
        ],
        # Thin horizontal blue divider rule (640x10) must be stripped, not counted as preserved figure!
        figures=[Figure(id="blue_bar", file="bar.png", width=640, height=10)],
    )
    deck = Deck(id="clean01", name="extra.pdf", kind="pdf", slides=[meta_slide])
    out_deck, report = edu_visuals.attach_educational_visuals(deck, theme)
    assert report["attached"] == 0
    assert report["preserved_source_figures"] == 0
    assert len(out_deck.slides[0].figures) == 0


def test_precision_engine_two_point_vector_and_differential_element():
    theme = Theme(primary="#0F4C81", accent="#D97706", background="#FFFFFF", text="#1E293B")
    pts = sci_diagrams.parse_two_points_3d("Find the unit vector from P1(1, -2, 3) directed toward P2(4, 3, 1).")
    assert pts == (("P1", 1.0, -2.0, 3.0), ("P2", 4.0, 3.0, 1.0))
    svg, w, h, labels = sci_diagrams.svg_two_point_vector_3d("Vector P1 to P2", pts[0], pts[1], theme)
    assert "3a_x + 5a_y - 2a_z" in svg
    assert "√38" in svg
    assert len(labels) >= 3

    svg_d, _, _, d_labels = sci_diagrams.svg_differential_element_3d("Differential Description", theme)
    assert "dV = dx dy dz" in svg_d
    assert "dl" in d_labels


def test_scientific_illustration_engine_alveolar_and_respiratory_pathway():
    theme = Theme(primary="#840031", accent="#A6476B", background="#FFFFFF", text="#1E293B")
    svg_alv, _, _, alv_labels = sci_diagrams.svg_alveolar_gas_exchange("Gas Exchange Surfaces", theme)
    assert "Alveolar Air Space" in svg_alv
    assert "Pulmonary" in svg_alv
    assert "RBC" in svg_alv
    assert len(alv_labels) >= 4

    svg_rp, _, _, rp_labels = sci_diagrams.svg_respiratory_pathway("Respiration", theme)
    assert "1. Ventilation" in svg_rp
    assert "2. External Respiration" in svg_rp
    assert "3. Internal Respiration" in svg_rp
    assert len(rp_labels) >= 3


def test_probability_area_vs_mass_and_vecpq_and_bounded_qa_metrics():
    theme = Theme(primary="#840031", accent="#A6476B", background="#FFFFFF", text="#1E293B")
    svg_reg, _, _ = edu_visuals._svg_integral_region((0.2, 1.0), (0.5, 1.0), (0.0, 1.0), (0.0, 1.0), "0.598", theme)
    assert "Geometric area = 40.0%" in svg_reg
    assert "Probability mass = 59.8%" in svg_reg

    # vecPQ must normalize to \vec{PQ}, never v_{ecPQ}
    tex = board_math.to_latex("|vecPQ| = sqrt(vecPQ_x^2 + vecPQ_y^2)")
    assert r"\vec{PQ}" in tex
    assert "v_{ec" not in tex

    # Bounded QA metrics must NEVER exceed 1.0!
    eq = scientific_verify.evaluate_educational_quality(
        [{"slide": 1, "spec": {"title": "Slide 1", "figures": ["s1v1"]}}],
        edu_visuals={
            "visual_mode": "smart_auto",
            "preserved_source_figures": 0,
            "specs": [
                {
                    "visual_id": "s1v1", "slide": 1, "semantic_type": "spatial_coordinates",
                    "learning_objective": "Plot 3D displacement vector", "labels": ["P1", "P2"],
                    "rendering_strategy": "deterministic_svg", "engine": "precision_engine",
                    "provenance": "educational_addition", "status": "generated",
                }
            ],
        },
    )
    assert 0.0 <= eq["metrics"]["opportunity_coverage"] <= 1.0
    assert eq["metrics"]["config_compliance"] == 1.0
    assert eq["counts"]["generated"] == 1
    assert eq["counts"]["rendered"] == 1
