"""AI pictures: photos and drawings from the slides made again by the image model.

The figure reading sorts each figure (photo, drawing or other). At the end of the run the image
model makes a new picture of every photo and drawing the lecturer chose. With approval on, the
pictures wait as versions of their figure and the page keeps the original; with approval off they
go on the page. Charts, diagrams, screenshots and logos are never replaced.
"""
import json

from app.services import editor_figures
from pipeline import diagrams, edits, pipeline
from pipeline.llm import LLMResult
from tests.pipeline.test_edits import DECK, FIGURE, SLIDES, THEME, finished_run, page

PHOTO = {"figure": "s2f1", "slide": 2, "kind": "keep", "status": "kept", "labels": "", "reason": "a photo",
         "picture": "photo", "input_tokens": 0, "output_tokens": 0, "latency": 0.0, "cached": False}
PICTURES = {"picture_mode": "replace", "image_provider": "mock", "image_model": "mock-image"}


def slides_with_figure():
    return [s.model_copy(update={"figures": [FIGURE]}) if s.number == 2 else s for s in SLIDES]


def make(run_id: str, record: dict = PHOTO) -> dict:
    run = pipeline.get_run(run_id)
    run["picture_reads"] = [record]
    slides = slides_with_figure()
    pipeline._make_pictures(run, DECK.model_copy(update={"slides": slides}), slides, THEME)
    pipeline._save(run)
    return run


def checks(run: dict, slide: int = 2) -> dict:
    return {c["name"]: c for c in {r["slide"]: r for r in run["results"]}[slide]["checks"]}


def test_the_reading_says_what_kind_of_picture_a_kept_figure_is():
    spec, problems = diagrams.parse_reply('{"kind": "keep", "picture": "drawing", "reason": "clip art"}', [])
    assert spec.picture == "drawing" and not problems
    spec, _ = diagrams.parse_reply('{"kind": "keep", "picture": "<script>", "reason": "x"}', [])
    assert spec.picture == "other"          # anything else is never replaced
    spec, _ = diagrams.parse_reply('{"kind": "keep", "reason": "a logo"}', [])
    assert spec.picture == "other"
    assert '"picture": "photo"' in diagrams.system_prompt([]) and "one of: (none), keep" in diagrams.system_prompt([])


def test_sorting_reads_each_figure_without_changing_the_page(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", **PICTURES)
    run = pipeline.get_run(run_id)
    sent: list[str] = []

    def fake_call(provider, model, system, user, images, knob_values, context):
        sent.append(system)
        return LLMResult(text=json.dumps({"kind": "keep", "picture": "photo", "reason": "a photo"}),
                         input_tokens=5, output_tokens=5)

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    slides = slides_with_figure()
    figures = {"s2f1": {"src": "x"}}
    pipeline._sort_pictures(run, DECK, {"id": "mock", "type": "mock"}, slides, figures)
    assert run["picture_reads"][0]["picture"] == "photo" and run["picture_reads"][0]["status"] == "kept"
    assert figures == {"s2f1": {"src": "x"}} and not run.get("diagrams")
    assert "one of: (none), keep" in sent[0]


def test_with_approval_the_picture_waits_and_the_slide_keeps_the_original(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", **PICTURES)
    before = page(run_id, 2)
    run = make(run_id)
    made = [a for a in run["edits"] if a["action"] == "figure_image"]
    assert len(made) == 1 and made[0]["auto"] and made[0]["model"] == "mock-image"
    assert "no writing at all" in made[0]["prompt"] and "Use mostly red and orange colours." in made[0]["prompt"]
    assert "#" not in made[0]["prompt"]          # a colour code ends up drawn in the picture (row 146)
    assert not [a for a in run["edits"] if a["action"] == "figure"]
    assert page(run_id, 2) == before
    assert checks(run)["ai_pictures"]["status"] == "warn"
    assert "1 of 1 AI picture waits for your approval" in checks(run)["ai_pictures"]["summary"]
    assert "ai_pictures" not in checks(run, 1)
    assert run["pictures"] == {"wanted": 1, "made": 1, "failed": 0, "cost": 0.0, "reasons": []}

    figure = editor_figures.figure_state(run)[0][0]
    assert (figure.status, figure.kind) == ("waiting", "photo")
    assert [v.label for v in figure.versions] == ["Original", "AI picture", "No picture"]
    assert figure.versions[0].on_page
    assert "no writing at all" in figure.prompt     # Try again opens the editor with this prompt

    # Approve: the picture goes on the page, labelled as AI generated.
    image = made[0]["image"]
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": image, "repeat": 1})
    assert "AI image</figcaption>" in page(run_id, 2) and "ai_pictures" not in checks(run)
    assert editor_figures.figure_state(run)[0][0].status == "ai_image"


def test_keeping_the_original_ends_the_wait(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", **PICTURES)
    make(run_id)
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    assert editor_figures.figure_state(run)[0][0].status == "picture"


def test_without_approval_the_picture_goes_on_the_page(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", picture_approval=False,
                          **PICTURES)
    run = make(run_id)
    assert [a["action"] for a in run["edits"]] == ["figure_image", "figure"]
    assert "AI image</figcaption>" in page(run_id, 2)
    assert "ai_pictures" not in checks(run)
    assert editor_figures.figure_state(run)[0][0].status == "ai_image"


def test_a_lesson_page_waits_too(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson", figure="picture", **PICTURES)
    run = make(run_id)
    names = [c["name"] for c in run["results"][0]["checks"]]
    assert "ai_pictures" in names and "page uses the original" in run["results"][0]["checks"][-1]["summary"]


def test_charts_screenshots_and_unticked_kinds_are_never_replaced(tmp_path, monkeypatch):
    for record, kinds in (({**PHOTO, "picture": "other"}, ["photo", "drawing"]),
                          (PHOTO, ["drawing"]),
                          ({**PHOTO, "status": "fallback"}, ["photo"])):
        run_id = finished_run(tmp_path / str(len(kinds)) / record["status"], monkeypatch, mode="template",
                              figure="picture", picture_kinds=kinds, **PICTURES)
        run = make(run_id, record)
        assert not run.get("edits") and run["pictures"]["wanted"] == 0


def test_a_failed_picture_is_counted_and_the_run_goes_on(tmp_path, monkeypatch):
    from pipeline import images
    from pipeline.llm import LLMError

    def refuse(*args, **kwargs):
        raise LLMError("The image model answered without a picture.", "refused")

    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", **PICTURES)
    monkeypatch.setattr(images, "generate", refuse)
    run = make(run_id)
    assert "without a picture" in run["pictures"]["reasons"][0]
    assert run["pictures"]["failed"] == 1 and run["pictures"]["made"] == 0 and not run.get("edits")
    assert "ai_pictures" not in checks(run)


def test_the_picture_cost_is_part_of_the_run_cost():
    run = {"results": [], "knobs": {}, "model": "mock-model",
           "pictures": {"wanted": 2, "made": 2, "failed": 0, "cost": 0.08, "reasons": []}}
    summary = pipeline.summarise(run, {"id": "mock", "type": "mock", "models": [
        {"id": "mock-model", "input_price": 0, "output_price": 0}]}, 1.0)
    assert summary["pictures"]["made"] == 2 and summary["cost"] == 0.08


def test_theme_colours_are_named_in_words_never_as_codes():
    from pipeline import images

    # Run a680f9978c49: given "#2878C8, #F0B43C" the image model drew both codes into the picture.
    assert [images.color_name(c) for c in ("#2878C8", "#F0B43C", "#FFFFFF", "#000000", "#0b6e85")] == [
        "blue", "orange", "white", "black", "teal"]
    prompt = images.picture_prompt("Sorting in daily life", "match",
                                   {"primary": "#2878C8", "accent": "#F0B43C", "text": "#000000",
                                    "background": "#FFFFFF"}, "drawing")
    assert "#" not in prompt and "Use mostly blue and orange colours." in prompt
    assert "Use mostly" not in images.picture_prompt("T", "photo", {"primary": "#2878C8"}, "photo")


def test_try_again_builds_the_prompt_again(tmp_path, monkeypatch):
    # A picture made before the prompt fix (row 146) must not be asked for again with its old prompt.
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", **PICTURES)
    run = make(run_id)
    run["edits"][0]["prompt"] = "old prompt with #2878C8"
    prompt = pipeline.auto_picture_prompt(run, "s2f1")
    assert prompt and "#" not in prompt and "Topic 2" in prompt
    assert pipeline.auto_picture_prompt({**run, "knobs": {**run["knobs"], "picture_mode": "keep"}}, "s2f1") is None
