"""Phase 2.0 tests: Centralized GenerationConfig, AI Plan Recommender, Override Precedence,
Independent Visualization Control, Institutional Branding Guard, and Mandatory Integrity Immutability."""
from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

from app.models.enums import ProjectMode
from app.schemas.wizard import LookSettings, ProjectCreate
from app.services import run_settings
from pipeline import edu_visuals, generation_config, pptx_export, render, scientific_verify
from pipeline.checks.layout import LayoutChecker
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, SlideSpec, Theme


def _sample_bio_deck() -> Deck:
    return Deck(
        id="gc_bio01",
        name="respiratory.pdf",
        kind="pdf",
        slides=[
            SlideIR(
                number=1,
                title="Respiration",
                elements=[
                    SlideElement(id="b0", kind="text", text="The events associated with gas exchange consist of:"),
                    SlideElement(id="b1", kind="text", text="Ventilation: movement of air into and out of the lungs"),
                    SlideElement(id="b2", kind="text", text="External Respiration: gas exchange between alveoli and blood"),
                    SlideElement(id="b3", kind="text", text="Internal Respiration: gas exchange between blood and cells"),
                ],
                figures=[Figure(id="src_f1", file="fig_1.png", width=400, height=300)],
            ),
            SlideIR(
                number=2,
                title="Gas Exchange Surfaces",
                elements=[
                    SlideElement(id="g1", kind="text", text="Moist surface for gas dissolution"),
                    SlideElement(id="g2", kind="text", text="Thin membrane for rapid diffusion"),
                    SlideElement(id="g3", kind="text", text="Relatively large surface area"),
                    SlideElement(id="g4", kind="text", text="Rich vascularization for O2 transport"),
                ],
            ),
        ],
    )


def test_generation_config_defaults_and_precedence_and_immutable_integrity():
    deck = _sample_bio_deck()
    plan = generation_config.recommend_plan(deck, [1, 2])
    assert plan.detected_subject in ("medicine_biology", "biology_medicine")
    assert plan.recommended_mode == "visual_learning"
    assert plan.preserved_source_figures_count == 1
    assert len(plan.visualization_opportunities) >= 2

    # 1. Smart Auto default resolves from AI plan and keeps institutional_branding=False.
    res_auto = generation_config.resolve_config(None, plan)
    assert res_auto.effective_config.presentation.control_mode == "smart_auto"
    assert res_auto.effective_config.presentation.presentation_mode == "visual_learning"
    assert res_auto.effective_config.output.institutional_branding is False
    assert res_auto.scientific_integrity_enforced is True

    # 2. Hybrid (ai_assisted_custom): explicit user choices override AI; 'auto' fields filled by AI.
    res_hybrid = generation_config.resolve_config(
        {
            "presentation": {
                "control_mode": "ai_assisted_custom",
                "presentation_mode": "exam_revision",
                "audience_level": "auto",
                "detail_level": "concise",
            },
            "visualization": {
                "visual_mode": "custom",
                "allowed_categories": ["flowcharts"],
                "visual_density": "minimal",
            },
            "output": {"speaker_notes": False, "institutional_branding": True},
        },
        plan,
    )
    assert res_hybrid.effective_config.presentation.presentation_mode == "exam_revision"
    assert res_hybrid.effective_config.presentation.audience_level == plan.suggested_audience
    assert res_hybrid.effective_config.presentation.detail_level == "concise"
    assert res_hybrid.effective_config.visualization.allowed_categories == ["flowcharts"]
    assert res_hybrid.effective_config.output.speaker_notes is False
    assert res_hybrid.effective_config.output.institutional_branding is True
    assert res_hybrid.scientific_integrity_enforced is True

    # 3. Manual mode: explicit user settings enforced; mandatory integrity checks CANNOT be disabled.
    res_manual = generation_config.resolve_config(
        {
            "presentation": {
                "control_mode": "manual",
                "presentation_mode": "storytelling",
                "audience_level": "school",
                "detail_level": "concise",
            },
            "visualization": {"visual_mode": "none"},
            "output": {"editable_equations": False, "speaker_notes": False},
        },
        plan,
    )
    assert res_manual.effective_config.presentation.presentation_mode == "storytelling"
    assert res_manual.effective_config.presentation.audience_level == "school"
    assert res_manual.effective_config.visualization.visual_mode == "none"
    assert res_manual.effective_config.visualization.allowed_categories == []
    assert res_manual.scientific_integrity_enforced is True
    assert res_manual.source_preservation_enforced is True
    assert res_manual.render_validation_enforced is True


def test_independent_visualization_control_genuinely_changes_output(tmp_path: Path, monkeypatch):
    from pipeline import config

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    deck_dir = tmp_path / "decks" / "gc_bio01"
    deck_dir.mkdir(parents=True)
    theme = Theme(primary="#0F4C81", accent="#D97706", background="#FFFFFF", text="#1E293B")
    deck = _sample_bio_deck()

    # Smart Auto -> generates both process_mechanism (flowcharts) + structure_function (concept_maps)
    _, meta_auto = edu_visuals.attach_educational_visuals(
        deck, theme, pedagogy={"subject": "biology_medicine"},
        vis_config={"visual_mode": "smart_auto", "visual_density": "adaptive"},
    )
    assert meta_auto["attached"] == 2

    # Custom (only flowcharts permitted, minimal density) -> generates ONLY 1 flowchart, never concept_maps!
    _, meta_custom = edu_visuals.attach_educational_visuals(
        deck, theme, pedagogy={"subject": "biology_medicine"},
        vis_config={"visual_mode": "custom", "allowed_categories": ["flowcharts"], "visual_density": "minimal"},
    )
    assert meta_custom["attached"] == 1
    assert meta_custom["visuals"][0]["kind"] == "process_mechanism"

    # Source Only -> 0 supplementary visuals, source figure preserved!
    _, meta_src = edu_visuals.attach_educational_visuals(
        deck, theme, pedagogy={"subject": "biology_medicine"},
        vis_config={"visual_mode": "source_only"},
    )
    assert meta_src["attached"] == 0
    assert meta_src["preserved_source_figures"] == 1

    # None -> 0 supplementary visuals, and Educational Quality Gate respects explicit visual_mode='none'
    _, meta_none = edu_visuals.attach_educational_visuals(
        deck, theme, pedagogy={"subject": "biology_medicine"},
        vis_config={"visual_mode": "none"},
    )
    assert meta_none["attached"] == 0
    eq = scientific_verify.evaluate_educational_quality(
        [{"slide": 1, "spec": {"title": "Respiration", "figures": []}}],
        edu_visuals=meta_none,
        vis_config={"visual_mode": "none"},
    )
    assert eq["gates"]["visualization_opportunity_coverage"] is True


def test_institutional_branding_not_auto_inserted_unless_opted_in():
    look = LookSettings(colors=["#0F4C81", "#D97706", "#0F172A", "#FFFFFF"])
    logo = {"logo": "data:image/png;base64,AAA", "logo_place": "header"}

    # Default ProjectCreate (backward compatible, no generation_config passed) -> institutional_branding=False!
    req_default = ProjectCreate(
        course_id=uuid.uuid4(),
        deck_id=uuid.uuid4(),
        title="External Worksheet",
        mode=ProjectMode.PDF_SLIDES,
        slides=[1, 2],
        look=look,
    )
    knobs_default = run_settings.build_knobs(req_default, logo=logo)
    assert "logo" not in knobs_default

    # Explicit opt-in -> institutional branding IS included!
    req_branded = ProjectCreate(
        course_id=uuid.uuid4(),
        deck_id=uuid.uuid4(),
        title="Course Lecture",
        mode=ProjectMode.PDF_SLIDES,
        slides=[1, 2],
        look=look,
        generation_config={"output": {"institutional_branding": True}},
    )
    knobs_branded = run_settings.build_knobs(req_branded, logo=logo)
    assert knobs_branded.get("logo") == logo["logo"]


def test_pptx_export_respects_editable_equations_and_speaker_notes_toggles():
    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000")
    spec = SlideSpec(
        layout="steps",
        title="Integral Check",
        items=["Evaluate ∫_0^1 x^2 dx = 1 / 3"],
    )
    html = render.render_slide(spec, theme, 1, 1)
    with LayoutChecker() as browser:
        if not browser.available:
            return
        pptx_omml = pptx_export.build([html], browser, notes=["Instructor note"], profile="native_powerpoint")
        pptx_flat = pptx_export.build([html], browser, notes=None, profile="universal")

    with zipfile.ZipFile(io.BytesIO(pptx_omml)) as z1:
        assert "<m:oMath" in z1.read("ppt/slides/slide1.xml").decode("utf-8")
        assert "ppt/notesSlides/notesSlide1.xml" in z1.namelist()
    with zipfile.ZipFile(io.BytesIO(pptx_flat)) as z2:
        assert "<m:oMath" not in z2.read("ppt/slides/slide1.xml").decode("utf-8")
        assert "ppt/notesSlides/notesSlide1.xml" not in z2.namelist()


def test_the_generation_config_accepts_default_and_legacy_json():
    from pipeline import knobs

    plan = generation_config.recommend_plan(_sample_bio_deck())
    default = generation_config.resolve_config(knobs.defaults()["generation_config"], plan)
    assert default.effective_config.presentation.presentation_mode == plan.recommended_mode
    saved = '{"presentation":{"presentation_mode":"exam_revision"}}'
    recovered = generation_config.resolve_config(saved, plan)
    assert recovered.effective_config.presentation.presentation_mode == "exam_revision"
    assert recovered.scientific_integrity_enforced
