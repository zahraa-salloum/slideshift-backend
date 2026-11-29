"""Edit text: the lecturer changes words on a slide or a screen by hand.

Only the words change, code builds the page again with no model call, and the text checks count the
lecturer's words as the source (so they are not "added", and the words they replaced are not "lost").
"""
import pytest

from pipeline import edits, pipeline, text_edits
from pipeline.schemas import Paragraph, SlideElement, SlideIR
from tests.pipeline.test_edits import finished_run, page

NEW = "Body text the lecturer wrote again for slide two"


def checks(run: dict, slide: int) -> dict:
    return {c["name"]: c for c in {r["slide"]: r for r in run["results"]}[slide]["checks"]}


def test_every_page_text_is_a_field_and_ids_are_not():
    spec = {"layout": "steps", "title": "Sort", "items": [{"text": "One", "sub": ["a"], "bullet": True}],
            "figures": ["s1f1"], "rows": [["x", "y"]], "options": [], "answer_index": 0, "subtitle": ""}
    assert text_edits.fields(spec) == [("title", "Sort"), ("items.0.text", "One"), ("items.0.sub.0", "a"),
                                       ("rows.0.0", "x"), ("rows.0.1", "y")]
    assert text_edits.label("items.1.text", "steps") == "Step 2"
    assert text_edits.label("items.0.sub.1", "bullets") == "Bullet 1.2"
    assert text_edits.label("rows.2.1") == "Row 3, column 2"
    assert text_edits.label("options.1") == "Answer B"
    assert text_edits.label("cards.1.title") == "Card 2 title"


def test_only_existing_text_can_change():
    spec = {"title": "Sort", "figures": ["s1f1"]}
    for wrong in ({"figures.0": "x"}, {"nothing": "x"}, {"title": ""}, {"title": "x" * 700}, {}, {"title": 3}):
        with pytest.raises(text_edits.TextEditError):
            text_edits.apply(spec, wrong)
    edited, done = text_edits.apply(spec, {"title": "  Sorting   again "})
    assert edited["title"] == "Sorting again" and spec["title"] == "Sort" and done == [("title", "Sort", "Sorting again")]


def test_the_checks_read_the_lecturers_words_as_the_source():
    slide = SlideIR(number=1, title="T", elements=[
        SlideElement(id="t", kind="title", text="Insertion Sort", paragraphs=[Paragraph(text="Insertion Sort")]),
        SlideElement(id="b", kind="text", text="", paragraphs=[
            Paragraph(text="Deter,", level=1, bullet=True), Paragraph(text="prevent, detect"),
            Paragraph(text="Keep this line", bullet=True)])])
    edited = text_edits.edited_slide(slide, [("Deter, prevent, detect", "Stop attacks"),
                                             ("A heading the model wrote", "My heading")])
    assert edited.source_texts(False) == ["Insertion Sort", "Stop attacks", "Keep this line", "My heading"]
    assert slide.source_texts(False)[1] == "Deter,"          # the deck itself is never changed


def test_a_template_slide_text_edit_is_built_checked_and_undone(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    before = page(run_id, 2)
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"items.0.text": NEW}})
    action = run["edits"][-1]
    assert action["fields"] == {"items.0.text": NEW}
    assert action["old"] == {"items.0.text": "Body text of slide number 2 here"}
    assert NEW in page(run_id, 2)
    found = checks(run, 2)
    assert found["your_text"]["status"] == "pass" and "Bullet 1 was changed by you" in found["your_text"]["summary"]
    failing = [c for c in found.values() if c["status"] == "fail"]
    assert not failing, failing
    assert "your_text" not in checks(run, 1)
    run = edits.undo(run_id, 1)
    assert page(run_id, 2) == before and "your_text" not in checks(run, 2)


def test_a_second_edit_starts_from_the_first(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"title": "First title"}})
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"title": "Second title"}})
    assert run["edits"][-1]["old"] == {"title": "First title"}
    assert "Second title" in page(run_id, 2) and "First title" not in page(run_id, 2)
    with pytest.raises(edits.EditError, match="No text changed"):
        edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"title": "Second title"}})
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "text", "slide": 9, "repeat": 1, "fields": {"title": "x"}})


def test_a_lesson_section_text_edit(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    run = edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1,
                             "fields": {"heading": "Topic two, in my words", "text": NEW}})
    html = page(run_id)
    assert NEW in html and "Topic two, in my words" in html
    found = {c["name"]: c for c in run["results"][0]["checks"]}
    assert found["your_text"]["status"] == "pass"
    assert not [c for c in found.values() if c["status"] == "fail"], found
    with pytest.raises(edits.EditError, match="no section"):
        edits.add(run_id, {"action": "text", "section": "s9", "repeat": 1, "fields": {"heading": "x"}})


def test_text_that_does_not_fit_warns_and_does_not_fail():
    softened = text_edits.soften_layout([{"name": "layout", "status": "fail", "summary": "1 overflow"},
                                         {"name": "colors", "status": "fail", "summary": "x"}])
    assert softened[0]["status"] == "warn" and "Your text does not fit" in softened[0]["summary"]
    assert softened[1]["status"] == "fail"


def test_the_fit_check_saves_nothing(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    before = page(run_id, 2)
    result = edits.text_fits(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"title": "x" * 300}})
    assert result["fits"] is True and "could not be measured" in result["summary"]     # no browser in tests
    assert page(run_id, 2) == before and not pipeline.get_run(run_id).get("edits")


def test_a_lecture_text_edit_after_an_accepted_check(tmp_path, monkeypatch):
    """Row 275 (run c01dbf2648a9, screen 13): after Accept anyway in a lecture, every text change failed
    with "Unknown edit accept_check", because the lecture's edits are replayed and that one was unknown."""
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    edits.add(run_id, {"action": "accept_check", "item": "s2", "check": "lost_text", "repeat": 1})
    run = edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1, "fields": {"heading": "Brute Force Search"}})
    assert run["edits"][-1]["action"] == "text"
    assert edits.accepted_checks(run["edits"]) == {("s2", "lost_text")}


def test_a_slide_text_edit_after_an_accepted_check(tmp_path, monkeypatch):
    """Row 331 (run 9db95dd785f7, slide 4): after Accept anyway on slide 1, every edit of a slide failed
    with "Template mode can only delete a whole slide", as lectures did before row 275."""
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    edits.add(run_id, {"action": "accept_check", "item": "1", "check": "lost_text", "repeat": 1})
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"items.0.text": "New words"}})
    assert run["edits"][-1]["action"] == "text" and "New words" in page(run_id, 2)
    assert edits.accepted_checks(run["edits"]) == {("1", "lost_text")}


def test_a_lecture_title_screen_text_edit(tmp_path, monkeypatch):
    """Row 276: the title screen of a lecture could not be edited, and an AI written subtitle on it
    could only be approved. Its title and subtitle are now edited as the section "title"."""
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    run = edits.add(run_id, {"action": "text", "section": "title", "repeat": 1,
                             "fields": {"title": "Classical Encryption, week two"}})
    assert "Classical Encryption, week two" in page(run_id)
    assert run["results"][0]["spec"]["title"] == "Classical Encryption, week two"
    written = [f["detail"] for c in run["results"][0]["checks"] for f in c.get("findings", [])]
    assert not any("week two" in detail for detail in written)            # the lecturer's words
    with pytest.raises(edits.EditError):
        edits.add(run_id, {"action": "text", "section": "title", "repeat": 1, "fields": {"sections.0.heading": "x"}})


def test_a_text_changed_elsewhere_is_not_saved_over_but_another_field_is(tmp_path, monkeypatch):
    # Row 364: only the fields a save changes are compared with what the editor showed.
    import pytest

    from pipeline import edits

    from .test_edits import finished_run

    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = edits.pipeline.get_run(run_id)
    entry = next(e for e in run["results"] if e["slide"] == 2)
    shown = dict(edits.text_edits.fields(entry["spec"]))
    title_path = next(path for path in shown if path == "title")
    other = next(path for path in shown if path != "title")
    edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {title_path: "New title"},
                       "was": {title_path: shown[title_path]}})
    with pytest.raises(edits.ChangedElsewhere, match="New title"):
        edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {title_path: "Other title"},
                           "was": {title_path: shown[title_path]}})
    # A field the other tab did not change is saved, though the slide changed.
    edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {other: "Another line"},
                       "was": {other: shown[other]}})
    saved = edits.pipeline.get_run(run_id)
    texts = dict(edits.text_edits.fields(next(e for e in saved["results"] if e["slide"] == 2)["spec"]))
    assert texts["title"] == "New title" and texts[other] == "Another line"
    assert all("was" not in action for action in saved["edits"])       # not kept with the edit
