"""In the Edit text panel the last text of a slide or screen could not be removed ("Keep at
least one text besides the title"), and there was no way to add text. The last text may go now, and
Add text adds the lecturer's words as a plain paragraph."""
import pytest

from pipeline import edits, text_edits
from tests.pipeline.test_edits import finished_run, page

from .test_text_edits import checks


def test_add_text_is_a_plain_line_or_a_new_line_of_text():
    bullets = {"layout": "bullets", "title": "T", "items": [{"text": "a"}]}
    edited, done = text_edits.apply(bullets, {"add": "  My   own words "})
    assert edited["items"][-1] == {"text": "My own words", "bullet": False}
    assert done == [("add", "", "My own words")]
    steps = {"layout": "steps", "title": "T", "text": "Lead", "items": [{"text": "a"}, {"text": "b"}]}
    assert text_edits.apply(steps, {"add": "More"})[0]["text"] == "Lead\nMore"
    screen = {"component": "key_points", "heading": "H", "items": [{"text": "a"}]}
    assert text_edits.apply(screen, {"add": "More"})[0]["text"] == "More"
    for spec in ({"layout": "quiz", "title": "T", "question": "Q?", "options": ["a", "b"]},
                 {"component": "quiz", "heading": "H"}, {"layout": "title", "title": "T"}):
        with pytest.raises(text_edits.TextEditError, match="no place"):
            text_edits.apply(spec, {"add": "More"})
    with pytest.raises(text_edits.TextEditError, match="Write the text"):
        text_edits.apply(bullets, {"add": "   "})


def test_the_lecturer_adds_text_to_a_slide_and_it_is_their_text(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"add": "A line I wrote myself"}})
    assert run["edits"][-1]["fields"] == {"add": "A line I wrote myself"}
    assert "A line I wrote myself" in page(run_id, 2)
    found = checks(run, 2)
    assert not [c for c in found.values() if c["status"] == "fail"], found      # not "added text"
    run = edits.undo(run_id, 1)
    assert "A line I wrote myself" not in page(run_id, 2)


def test_the_lecturer_removes_everything_but_the_title(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"items.0.text": ""}})
    spec = next(r for r in run["results"] if r["slide"] == 2)["spec"]
    assert text_edits.only_title(spec)
    found = checks(run, 2)
    assert not [c for c in found.values() if c["status"] == "fail"], found      # removed text is not lost


def test_the_lecturer_empties_a_screen_and_adds_to_another(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    run = pipeline_run = edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1, "fields": {
        path: "" for path, _ in text_edits.fields(_section(run_id, "s2")) if path != "heading"}})
    assert text_edits.only_title(_section(run_id, "s2"))
    run = edits.add(run_id, {"action": "text", "section": "s3", "repeat": 1, "fields": {"add": "A note from me"}})
    assert "A note from me" in page(run_id)
    found = {c["name"]: c for c in run["results"][0]["checks"]}
    assert not [c for c in found.values() if c["status"] == "fail"], found
    del pipeline_run


def _section(run_id: str, section_id: str) -> dict:
    from pipeline import pipeline
    run = pipeline.get_run(run_id)
    return next(s for s in run["results"][0]["spec"]["sections"] if s.get("id") == section_id)
