import json

from pipeline import config, visual_progress
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, Theme


SCENE = {
    "schema_version": 1,
    "visuals": [{
        "slide": 1,
        "mode": "comparison",
        "sides": [
            {"label": "Inlet", "value": "12 m/s", "evidence": "Inlet flow is 12 m/s."},
            {"label": "Outlet", "value": "8 m/s", "evidence": "Outlet flow is 8 m/s."},
        ],
    }],
}


def _deck():
    return Deck(id="abcd98765432", name="Flows", kind="pdf", slides=[
        SlideIR(number=1, title="Changes in flow", worked_stage="problem", elements=[
            SlideElement(id="a", kind="text", text="Inlet flow is 12 m/s."),
            SlideElement(id="b", kind="text", text="Outlet flow is 8 m/s."),
        ]),
        SlideIR(number=2, title="Calculation", worked_stage="derivation",
                figures=[Figure(id="s2f1", file="eq.png", width=600, height=180, vision_kind="equation")]),
    ])


def test_worked_slide_can_use_a_versioned_source_comparison(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)

    def ask(_system, _user, context):
        assert context["slides"] == [1]
        assert "s2f1" not in context["figures"]
        return LLMResult(text=json.dumps(SCENE))

    deck, report = visual_progress.enrich(_deck(), Theme(), ask)
    assert report["compared"] == 1
    assert [figure.id for figure in deck.slides[1].figures] == ["s2f1"]
    visual = deck.slides[0].figures[0]
    body = (tmp_path / deck.id / visual.file).read_text(encoding="utf-8")
    assert all(text in body for text in ("Inlet", "12 m/s", "Outlet", "8 m/s"))


def test_invented_value_and_excluded_category_do_not_attach(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    invalid = json.loads(json.dumps(SCENE))
    invalid["visuals"][0]["sides"][0]["value"] = "2 m/s"
    output, report = visual_progress.enrich(_deck(), Theme(), lambda *_: LLMResult(text=json.dumps(invalid)))
    assert not output.slides[0].figures
    assert report["rejected"][0]["reason"] == "unsupported_comparison"

    output, report = visual_progress.enrich(_deck(), Theme(), lambda *_: LLMResult(text=json.dumps(SCENE)),
                                            allowed_categories={"charts"})
    assert not output.slides[0].figures
    assert report["rejected"][0]["reason"] == "category_excluded"



def test_pdf_slide_keeps_source_graph_when_equation_reuses_data_labels():
    from pipeline.knobs import defaults
    from pipeline.pipeline import evaluate
    from pipeline.schemas import SlideSpec

    slide = SlideIR(number=1, title="Force and spring extension", figures=[
        Figure(id="s1f1", file="spring.png", width=1049, height=667,
               drawn=True, labels=["2 cm, 4 N", "4 cm, 8 N", "Force (N)"]),
    ])
    spec = SlideSpec(layout="figure", title=slide.title, figures=["s1f1"],
                     text="A 4 N load produces 2 cm. An 8 N load produces 4 cm. Stiffness = 200 N/m.")
    image = {"src": "data:image/png;base64,AA==", "alt": "Source graph", "width": 1049, "height": 667}
    knobs = {**defaults(), "output_mode": "template", "enhancement": "pdf_enhance"}
    result = evaluate(spec.model_dump_json(), slide, 1, Theme(), knobs, None, False, {"s1f1": image})
    assert result["spec"]["figures"] == ["s1f1"]
    assert 'data-figure="s1f1"' in result["html"]
    assert next(check for check in result["checks"] if check["name"] == "figures")["status"] == "pass"


def test_unsplit_worked_pdf_uses_grounded_visual_instead_of_concept_hub(tmp_path, monkeypatch):
    from pipeline import edu_visuals

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = _deck()
    (tmp_path / deck.id).mkdir()
    slide = deck.slides[0]
    slide.worked_stage = ""
    slide.elements.extend([
        SlideElement(id="c", kind="text", text="Calculate the speed change."),
        SlideElement(id="d", kind="text", text="SOLUTION"),
        SlideElement(id="e", kind="text", text="Change in speed = 8 - 12 = -4 m/s."),
    ])
    updated, report = edu_visuals.attach_educational_visuals(deck, Theme(), selected_slides=[1])
    assert not updated.slides[0].figures
    assert report["attached"] == 0
    planned, progress = visual_progress.enrich(updated, Theme(), lambda *_: LLMResult(text=json.dumps(SCENE)))
    assert progress["compared"] == 1
    assert planned.slides[0].figures[0].vision_name
