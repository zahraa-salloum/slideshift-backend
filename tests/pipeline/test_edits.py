"""Editing a finished run: delete a section or a slide, then the page is built and checked again.

The design rule holds for edits too: an edit changes the saved plan, never the HTML, and code
builds the page again with no model call. Every edit is kept, so undo gives back the page the
model made, and the run's summary stays the evidence for what the model did.
"""
import base64
import contextlib
import json

import pytest

from pipeline import config, diagrams, edits, figures as figure_tools, lesson, pipeline
from pipeline import knobs as knob_defs
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
ALL = list(lesson.COMPONENTS)


def slide(number: int) -> SlideIR:
    return SlideIR(number=number, title=f"Topic {number}", elements=[
        SlideElement(id=f"t{number}", kind="title", text=f"Topic {number}"),
        SlideElement(id=f"b{number}", kind="text", text=f"Body text of slide number {number} here")])


SLIDES = [slide(number) for number in range(1, 5)]
DECK = Deck(id="0f0e0d0c0b0a", name="Edits", kind="pdf", slides=SLIDES)


def section(number: int) -> dict:
    return {"component": "text", "heading": f"Topic {number}", "source_slides": [number], "reason": "Prose.",
            "text": f"Body text of slide number {number} here"}


PLAN = {"title": "Edits", "subtitle": "", "sections": [section(number) for number in range(1, 5)]}

# Slide 2 with one figure that the run rebuilt as a bar chart.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
FIGURE = Figure(id="s2f1", file="figures/s2f1.png", width=400, height=200)
CHART = {"kind": "bar_chart", "categories": ["2", "4"], "series": [{"name": "", "values": [2, 4]}]}
RECORD = {"figure": "s2f1", "slide": 2, "kind": "bar_chart", "status": "rebuilt", "labels": "verified", "reason": "",
          "input_tokens": 0, "output_tokens": 0, "latency": 0.0, "cached": False, "spec": CHART}


@contextlib.contextmanager
def no_browser():
    yield None


def finished_run(tmp_path, monkeypatch, mode: str = "lesson", figure: bool | str | dict = False, **overrides) -> str:
    """A finished mock run saved on disk, as the lab leaves it, with its deck. With `figure`, slide 2
    has a figure that the run rebuilt as a diagram."""
    slides = [s.model_copy(update={"figures": [FIGURE]}) if figure and s.number == 2 else s for s in SLIDES]
    deck = DECK.model_copy(update={"slides": slides})
    plan = {**PLAN, "sections": [{**s, "figures": ["s2f1"]} if figure and s["source_slides"] == [2] else s
                                 for s in PLAN["sections"]]}
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    monkeypatch.setattr(edits, "LayoutChecker", no_browser)
    (tmp_path / "decks" / DECK.id).mkdir(parents=True)
    (tmp_path / "decks" / DECK.id / "deck.json").write_text(deck.model_dump_json(), encoding="utf-8")
    (tmp_path / "decks" / DECK.id / "figures").mkdir()
    (tmp_path / "decks" / DECK.id / "figures" / "s2f1.png").write_bytes(PNG)
    (tmp_path / "runs" / "a1b2c3d4e5f6").mkdir(parents=True)
    calls: list[str] = []

    def fake_call(provider, model, system, user, images, knob_values, context):
        calls.append(user)
        if mode == "lesson":
            return LLMResult(text=json.dumps(plan), output_tokens=10, input_tokens=10)
        return LLMResult(text="\n".join(f"=== SLIDE {s.number} ===\n" + json.dumps(
            {"layout": "bullets", "title": s.title, "items": [s.elements[1].text],
             "figures": [f.id for f in s.figures]}) for s in slides),
            output_tokens=10, input_tokens=10)

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": mode, "repair_loops": 0,
                                "slides_per_call": 4, **overrides})
    run = {"id": "a1b2c3d4e5f6", "created": "2026-10-29T10:00:00", "status": "running", "label": "", "deck_id": DECK.id,
           "deck_name": DECK.name, "provider": "mock", "model": "test", "theme": THEME.colors(), "knobs": knobs,
           "slides": [s.number for s in SLIDES], "progress": {"done": 0, "total": 1, "message": ""},
           "results": [], "summary": {}, "error": ""}
    sources = figure_tools.sources(tmp_path / "decks" / DECK.id, slides)
    # figure: True is a rebuilt chart, a dict another record, "picture" a figure that was never rebuilt.
    if figure and figure != "picture":
        record = figure if isinstance(figure, dict) else RECORD
        run["diagrams"] = [record]
        sources = diagrams.restore(sources, [record], knobs)
    if mode == "lesson":
        pipeline._process_lesson(run, deck, {}, THEME, slides, 1, None, sources)
    else:
        result = fake_call(None, None, None, "", [], None, None)
        chunks = pipeline.split_reply(result.text, [s.number for s in SLIDES])
        for s in slides:
            pipeline._process_slide(run, deck, {}, THEME, s, 1, chunks.get(s.number), result, 0.25, None, sources)
    run["status"] = "done"
    run["summary"] = {"slides": len(run["results"]), "passed": sum(r["status"] == "pass" for r in run["results"])}
    pipeline._save(run)
    monkeypatch.setattr(pipeline, "call_llm", lambda *args, **kwargs: pytest.fail("an edit must not call the model"))
    return "a1b2c3d4e5f6"


def page(run_id: str, number: int = 0) -> str:
    return (config.RUNS_DIR / run_id / f"s{number}_r1.html").read_text(encoding="utf-8")


# -------------------------------------------------------------------- ids
def test_every_section_gets_an_id_that_a_repair_keeps():
    knobs = knob_defs.validate({"lesson_components": ALL})
    outcome = lesson.evaluate(json.dumps(PLAN), SLIDES, THEME, knobs, None, False)
    assert [s["id"] for s in outcome["spec"]["sections"]] == ["s1", "s2", "s3", "s4"]
    patch = json.dumps({"replace": {"2": section(2)}, "insert_after": {"2": section(2)}, "remove": [3]})
    merged, _ = lesson.apply_patch(outcome["spec"], patch)
    ids = [s["id"] for s in lesson.with_ids(merged["sections"])]
    assert ids == ["s1", "s2", "s5", "s4"]          # replaced keeps s2, the new one gets the next free id


def test_ids_are_never_sent_to_the_model_in_a_repair():
    spec = {"title": "Edits", "sections": lesson.with_ids(PLAN["sections"])}
    assert '"id"' not in lesson.numbered_plan(spec)


def test_a_repeated_or_made_up_id_is_replaced():
    ids = [s["id"] for s in lesson.with_ids([{"id": "s1"}, {"id": "s1"}, {"id": "<b>"}, {}])]
    assert ids == ["s1", "s2", "s3", "s4"]


# ----------------------------------------------------------- lesson edits
def test_deleting_a_section_numbers_the_rest_again_and_still_passes(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    run = edits.add(run_id, {"action": "delete_section", "section": "s2", "repeat": 1})
    result = run["results"][0]
    assert [s["id"] for s in result["spec"]["sections"]] == ["s1", "s3", "s4"]
    html = page(run_id)
    assert "Body text of slide number 2" not in html
    assert '<span class="n" data-role="ui">3</span><span data-role="heading">Topic 4</span>' in html
    assert result["status"] == "pass", [c for c in result["checks"] if c["status"] == "fail"]
    assert result["edited"] and result["original"]["status"] == "pass"


def test_a_deleted_slide_leaves_the_lesson_and_its_text_is_not_asked_for(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, lesson_structure="keep")
    run = edits.add(run_id, {"action": "delete_slide", "slide": 3, "repeat": 1})
    result = run["results"][0]
    assert 'data-slide="3"' not in page(run_id)
    assert all(3 not in s["source_slides"] for s in result["spec"]["sections"])
    assert result["status"] == "pass", [c for c in result["checks"] if c["status"] == "fail"]


def test_text_a_remaining_section_still_shows_is_still_checked():
    shared = {**section(2), "heading": "", "text": "Body text of slide number 2 here"}
    spec = {"title": "Edits", "sections": [section(1), section(2), shared]}
    _, kept, _ = edits.lesson_state(spec, SLIDES, [{"action": "delete_section", "section": "s2"}], 0.8)
    assert "Body text of slide number 2 here" in kept[1].source_texts(False)


def test_text_only_a_deleted_section_showed_is_no_longer_asked_for():
    alone = SlideIR(number=2, title="Topic 2", elements=[
        SlideElement(id="b2", kind="text", text="Quicksort picks a pivot and partitions around it")])
    spec = {"title": "Edits", "sections": [section(1), {**section(2), "heading": "Pivots",
                                                       "text": "Quicksort picks a pivot and partitions around it"},
                                           {**section(2), "heading": "", "text": "Topic 2"}]}
    _, kept, _ = edits.lesson_state(spec, [SLIDES[0], alone], [{"action": "delete_section", "section": "s2"}], 0.8)
    assert kept[1].source_texts(False) == []


def test_undo_gives_back_the_page_the_model_made(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    before = page(run_id)
    edits.add(run_id, {"action": "delete_section", "section": "s1", "repeat": 1})
    edits.add(run_id, {"action": "delete_section", "section": "s4", "repeat": 1})
    run = edits.undo(run_id, 1)
    assert [s["id"] for s in run["results"][0]["spec"]["sections"]] == ["s2", "s3", "s4"]
    run = edits.undo(run_id, 1)
    assert page(run_id) == before
    assert not run["results"][0]["edited"] and "original" not in run["results"][0]
    assert run["edits"] == []


def test_a_wrong_target_changes_nothing(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    before = page(run_id)
    for action in ({"action": "delete_section", "section": "s7"}, {"action": "delete_slide", "slide": 9},
                   {"action": "delete_section", "section": "<script>"}, {"action": "rewrite"}):
        with pytest.raises(edits.EditError):
            edits.add(run_id, {**action, "repeat": 1})
    assert page(run_id) == before
    assert pipeline.get_run(run_id).get("edits") is None


def test_the_last_section_can_not_be_deleted():
    spec = {"title": "Edits", "sections": [section(1)]}
    with pytest.raises(edits.EditError):
        edits.lesson_state(spec, SLIDES[:1], [{"action": "delete_section", "section": "s1"}], 0.8)


def test_an_edit_does_not_change_the_run_summary(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    summary = pipeline.get_run(run_id)["summary"]
    run = edits.add(run_id, {"action": "delete_section", "section": "s2", "repeat": 1})
    assert run["summary"] == summary


def test_a_running_run_can_not_be_edited(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    run = pipeline.get_run(run_id)
    run["status"] = "running"
    monkeypatch.setitem(pipeline.RUNS, run_id, run)
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "delete_section", "section": "s2", "repeat": 1})


# --------------------------------------------------------- template edits
def test_template_numbers_close_up_over_a_deleted_slide():
    shown, total = edits.template_numbers([1, 2, 3, 4], {2})
    assert shown == {1: 1, 3: 2, 4: 3} and total == 3


def test_template_numbers_count_only_the_chosen_slides():
    # 7 slides chosen out of a 70 slide deck read "1 / 7" to "7 / 7", not "12 / 70".
    shown, total = edits.template_numbers([12, 30, 31, 40, 55, 60, 70], set())
    assert total == 7 and shown[12] == 1 and shown[70] == 7
    shown, total = edits.template_numbers([12, 30, 31], {30})
    assert shown == {12: 1, 31: 2} and total == 2


def test_deleting_a_template_slide_numbers_the_footers_again(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    assert "3 / 4" in page(run_id, 3)
    run = edits.add(run_id, {"action": "delete_slide", "slide": 2, "repeat": 1})
    by_slide = {r["slide"]: r for r in run["results"]}
    assert by_slide[2]["deleted"]
    assert "2 / 3" in page(run_id, 3) and "3 / 3" in page(run_id, 4) and "1 / 3" in page(run_id, 1)
    assert all(by_slide[n]["status"] == "pass" for n in (1, 3, 4)), by_slide[3]["checks"]
    run = edits.undo(run_id, 1)
    assert "3 / 4" in page(run_id, 3) and not any(r.get("deleted") for r in run["results"])


def test_template_mode_can_not_delete_a_section(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "delete_section", "section": "s1", "repeat": 1})


# ---------------------------------------------------------------- figures
def test_keeping_the_original_shows_the_picture_and_the_check_does_not_warn(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    assert 'class="fig diagram"' in page(run_id)
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    html = page(run_id)
    assert 'class="fig diagram"' not in html and '<figure class="fig" data-figure="s2f1">' in html
    checks = {c["name"]: c for c in run["results"][0]["checks"]}
    assert checks["diagrams"]["status"] == "pass", checks["diagrams"]
    assert run["results"][0]["status"] == "pass", [c for c in checks.values() if c["status"] == "fail"]
    assert "Figure s2f1 shown as the original picture." in run["results"][0]["edit_notes"]


def test_choosing_the_diagram_again_or_undo_brings_it_back(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    before = page(run_id)
    edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "generated", "repeat": 1})
    assert 'class="fig diagram"' in page(run_id)
    edits.undo(run_id, 1)
    assert 'class="fig diagram"' not in page(run_id)
    edits.undo(run_id, 1)
    assert page(run_id) == before


def test_a_figure_choice_and_a_delete_work_together(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    run = edits.add(run_id, {"action": "delete_section", "section": "s1", "repeat": 1})
    assert '<figure class="fig" data-figure="s2f1">' in page(run_id)
    assert [s["id"] for s in run["results"][0]["spec"]["sections"]] == ["s2", "s3", "s4"]


def test_a_figure_that_was_not_rebuilt_has_no_choice(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    for action in ({"figure": "s2f1", "choice": "original"}, {"figure": "s2f1", "choice": "<b>"}, {"choice": "original"}):
        with pytest.raises(edits.EditError):
            edits.add(run_id, {"action": "figure", "repeat": 1, **action})
    assert pipeline.get_run(run_id).get("edits") is None


def test_keeping_the_original_on_a_template_slide(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure=True)
    assert 'class="fig diagram"' in page(run_id, 2)
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    assert 'class="fig diagram"' not in page(run_id, 2) and 'data-figure="s2f1"' in page(run_id, 2)
    assert "2 / 4" in page(run_id, 2)
    by_slide = {r["slide"]: r for r in run["results"]}
    assert by_slide[2]["edit_notes"] == ["Figure s2f1 shown as the original picture."]
    assert by_slide[1].get("edit_notes", []) == []          # slide 1 was not built again (row 255)


# ---------------------------------------------------------- chart numbers
def numbers_on(html: str) -> str:
    """The table of numbers under a rebuilt chart (the Show the numbers button)."""
    return html[html.index('class="dg-data"'):]


def test_edited_numbers_are_drawn_and_the_page_still_passes(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    run = edits.add(run_id, {"action": "figure_data", "figure": "s2f1", "values": [[3, "9.5"]], "repeat": 1})
    table = numbers_on(page(run_id))
    assert "<td>2</td><td>3</td>" in table and "<td>4</td><td>9.5</td>" in table
    assert run["results"][0]["status"] == "pass", [c for c in run["results"][0]["checks"] if c["status"] == "fail"]
    assert "Figure s2f1: numbers edited by the lecturer." in run["results"][0]["edit_notes"]
    assert run["diagrams"][0]["spec"] == CHART          # the run keeps what the model read


def test_an_empty_value_is_a_gap_in_the_chart(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    run = edits.add(run_id, {"action": "figure_data", "figure": "s2f1", "values": [[3, ""]], "repeat": 1})
    assert run["results"][0]["status"] == "pass"


def test_bad_numbers_are_refused_and_change_nothing(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    before = page(run_id)
    for values in ([["three", 4]], [[1, 2, 3]], [[1]], [[1, 2], [3, 4]], [["<script>", 1]], [[1e300, 2]],
                   [["nan", 2]], [[None, None]], "12", [[1, 2]] * 7):
        with pytest.raises(edits.EditError):
            edits.add(run_id, {"action": "figure_data", "figure": "s2f1", "values": values, "repeat": 1})
    assert page(run_id) == before
    assert pipeline.get_run(run_id).get("edits") is None


def test_numbers_can_be_edited_only_on_a_rebuilt_chart(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch)
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "figure_data", "figure": "s2f1", "values": [[1, 2]], "repeat": 1})
    flow = {"kind": "flow", "nodes": [], "edges": []}
    with pytest.raises(edits.EditError):
        edits.chart_values(flow, [])


def test_undo_gives_back_the_numbers_the_model_read(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    before = page(run_id)
    edits.add(run_id, {"action": "figure_data", "figure": "s2f1", "values": [[3, 9]], "repeat": 1})
    edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    assert 'class="fig diagram"' not in page(run_id)
    edits.undo(run_id, 1)
    assert "<td>4</td><td>9</td>" in numbers_on(page(run_id))
    edits.undo(run_id, 1)
    assert page(run_id) == before


def test_edited_numbers_on_a_template_slide(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure=True)
    run = edits.add(run_id, {"action": "figure_data", "figure": "s2f1", "values": [[3, 9]], "repeat": 1})
    by_slide = {r["slide"]: r for r in run["results"]}
    assert by_slide[2]["edit_notes"] == ["Figure s2f1: numbers edited by the lecturer."]
    assert by_slide[2]["status"] == "pass", [c for c in by_slide[2]["checks"] if c["status"] == "fail"]


# ------------------------------------------------------------ new pictures
FLOW = {"kind": "flow", "direction": "right",
        "nodes": [{"id": "a", "label": "Threat identified"}, {"id": "b", "label": "Assess risk level"}],
        "edges": [{"from": "a", "to": "b"}]}
FLOW_RECORD = {**RECORD, "kind": "flow", "spec": FLOW}
MOCK_IMAGE = {"action": "figure_image", "figure": "s2f1", "repeat": 1, "provider": "mock", "model": "mock-image",
              "prompt": "Redraw it"}


def test_a_new_picture_is_kept_but_changes_no_page_until_it_is_chosen(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure="picture")
    before = page(run_id)
    run = edits.add(run_id, MOCK_IMAGE)
    made = run["edits"][0]
    assert made["model"] == "mock-image" and made["prompt"] == "Redraw it" and made["cost"] == 0
    assert (config.RUNS_DIR / run_id / "images" / made["image"]).exists()
    assert page(run_id) == before and not run["results"][0].get("edited")


def test_a_chosen_new_picture_is_marked_as_ai_and_the_check_passes(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure="picture")
    image = edits.add(run_id, MOCK_IMAGE)["edits"][0]["image"]
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": image, "repeat": 1})
    html = page(run_id)
    assert '<figcaption class="ai-image" data-role="ui">AI image</figcaption>' in html
    checks = {c["name"]: c for c in run["results"][0]["checks"]}
    assert checks["diagrams"]["status"] == "pass" and not checks["diagrams"]["findings"]
    assert "contains 1 AI generated picture you chose" in checks["diagrams"]["summary"]
    assert run["results"][0]["status"] == "pass", [c for c in checks.values() if c["status"] == "fail"]


def test_every_new_picture_is_kept_and_any_can_be_chosen_or_undone(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure="picture")
    before = page(run_id)
    first = edits.add(run_id, MOCK_IMAGE)["edits"][-1]["image"]
    second = edits.add(run_id, {**MOCK_IMAGE, "prompt": "Again"})["edits"][-1]["image"]
    assert first != second
    edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": first, "repeat": 1})
    edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "original", "repeat": 1})
    assert "AI image</figcaption>" not in page(run_id)
    for _ in range(4):
        run = edits.undo(run_id, 1)
    assert page(run_id) == before and run["edits"] == []


def test_a_rebuilt_flow_can_get_a_new_picture(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=FLOW_RECORD)
    image = edits.add(run_id, MOCK_IMAGE)["edits"][0]["image"]
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": image, "repeat": 1})
    assert 'class="fig diagram"' not in page(run_id) and "AI image</figcaption>" in page(run_id)
    assert run["results"][0]["status"] == "pass"


def test_a_rebuilt_chart_gets_no_new_picture(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure=True)
    with pytest.raises(edits.EditError, match="pictures and flow diagrams only"):
        edits.add(run_id, MOCK_IMAGE)
    assert not (config.RUNS_DIR / run_id / "images").exists()


def test_a_new_picture_that_does_not_exist_can_not_be_chosen(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure="picture")
    for image in ("s2f1_0123abcd.png", "../run.json", "s2f1_0123abcd.html"):
        with pytest.raises(edits.EditError):
            edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": image, "repeat": 1})
    for wrong in ({"figure": "s9f9"}, {"figure": "../x"}, {"provider": "nowhere"}, {"model": ""}, {"provider": "anthropic"}):
        with pytest.raises(edits.EditError):
            edits.add(run_id, {**MOCK_IMAGE, **wrong})
    assert pipeline.get_run(run_id).get("edits") is None


def test_a_new_picture_on_a_template_slide_passes_the_text_checks(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    image = edits.add(run_id, MOCK_IMAGE)["edits"][0]["image"]
    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": image, "repeat": 1})
    slide = {r["slide"]: r for r in run["results"]}[2]
    assert "AI image</figcaption>" in page(run_id, 2)
    assert slide["status"] == "pass", [c for c in slide["checks"] if c["status"] == "fail"]



# ------------------------------------------------------ checked by the lecturer
def diagrams_check(run: dict, slide: int = 2) -> dict:
    result = {r["slide"]: r for r in run["results"]}[slide]
    return {c["name"]: c for c in result["checks"]}["diagrams"]


def test_a_diagram_the_lecturer_checked_no_longer_warns(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure={**RECORD, "labels": "unverified"})
    assert diagrams_check(pipeline.get_run(run_id))["status"] == "warn"
    run = edits.add(run_id, {"action": "figure_check", "figure": "s2f1", "repeat": 1})
    assert diagrams_check(run)["status"] == "pass"
    by_slide = {r["slide"]: r for r in run["results"]}
    assert "Figure s2f1: checked against the original by the lecturer." in by_slide[2]["edit_notes"]
    edits.undo(run_id, 1)
    assert diagrams_check(pipeline.get_run(run_id))["status"] == "warn"


def test_only_a_rebuilt_diagram_can_be_checked(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, figure="picture")
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "figure_check", "figure": "s2f1", "repeat": 1})
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "figure_check", "repeat": 1})
