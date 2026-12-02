"""PDF to slides: Slides where a full PDF page becomes several slides (pipeline/split.py). Slides keeps one
slide a page."""
from app.schemas.wizard import ProjectCreate
from app.services.run_settings import build_knobs
from pipeline import split
from tests.test_wizard import wizard_body

COURSE, DECK = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"


def test_only_pdf_to_slides_splits_pages():
    slides = build_knobs(ProjectCreate.model_validate(wizard_body(COURSE, DECK, mode="slides")))
    pdf = build_knobs(ProjectCreate.model_validate(wizard_body(COURSE, DECK, mode="pdf_slides")))
    assert slides["split_dense_words"] == 0 and pdf["split_dense_words"] == split.DEFAULT_LIMIT
    assert pdf["output_mode"] == "template" and pdf["components"] == slides["components"]   # the Slides choices



def test_default_diagrams_and_explicit_layout_choices():
    from app.schemas.course import DEFAULT_LAYOUTS, DIAGRAM_LAYOUTS

    for mode in ("slides", "pdf_slides", "creative"):
        body = wizard_body(COURSE, DECK, mode=mode)
        body.pop("slides_ai", None)
        body.pop("creative_ai", None)
        knobs = build_knobs(ProjectCreate.model_validate(body))
        assert set(DIAGRAM_LAYOUTS) <= set(knobs["components"])
        field = "creative_ai" if mode == "creative" else "slides_ai"
        body[field] = {"layouts": list(DEFAULT_LAYOUTS)}
        custom = build_knobs(ProjectCreate.model_validate(body))
        assert custom["components"] == [*DEFAULT_LAYOUTS, "figure"]
