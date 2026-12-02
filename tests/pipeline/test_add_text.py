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
    # Its own paragraph above the points: not a last bullet ("Bullet 9"), not joined to the slide's text.
    assert edited["items"] == [{"text": "My own words", "bullet": False}, {"text": "a"}]
    assert done == [("paragraph", "", "My own words")]
    led = {**bullets, "text": "Lead line"}
    assert text_edits.apply(led, {"add": "More"})[0]["text"] == "Lead line"
    assert text_edits.apply(led, {"add": "More"})[0]["items"][0] == {"text": "More", "bullet": False}
    no_points = {"layout": "figure", "title": "T", "text": "Lead line", "figures": ["s1f1"]}
    assert text_edits.apply(no_points, {"add": "More"})[0]["text"] == "Lead line\nMore"
    key = {"layout": "key_point", "title": "T", "text": "Main", "items": [{"text": "a"}]}
    assert text_edits.apply(key, {"add": "More"})[0]["items"][-1] == {"text": "More", "bullet": False}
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
    assert run["edits"][-1]["fields"] == {"paragraph": "A line I wrote myself"}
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


def test_the_added_paragraph_is_marked_so_only_one_is_offered(tmp_path, monkeypatch):
    """One Add text per slide or screen: its paragraph is marked while it is on the page, also after
    it is edited, and Add text comes back once it is removed."""
    from app.services.editor_service import template_items, lesson_items

    from pipeline import pipeline

    def marked(run_id: str) -> list[str]:
        item = next(i for i in template_items(pipeline.get_run(run_id), {}) if i.number == 2)
        return [f.value for f in item.texts if f.added]

    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    assert marked(run_id) == []
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"add": "My line"}})
    assert marked(run_id) == ["My line"]
    path = next(p for p, v in text_edits.fields(next(r for r in run["results"] if r["slide"] == 2)["spec"])
                if v == "My line")
    edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {path: "My better line"}})
    assert marked(run_id) == ["My better line"]
    item = next(i for i in template_items(pipeline.get_run(run_id), {}) if i.number == 2)
    assert next(f for f in item.texts if f.added).was is None       # not "Edited · was My line"
    edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {path: ""}})
    assert marked(run_id) == []
    del lesson_items


def test_a_screen_marks_the_text_its_paragraph_went_into(tmp_path, monkeypatch):
    from app.services.editor_service import lesson_items

    from pipeline import pipeline

    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    edits.add(run_id, {"action": "text", "section": "s3", "repeat": 1, "fields": {"add": "A note from me"}})
    items, _, _ = lesson_items(pipeline.get_run(run_id), set())
    screen = next(i for i in items if i.key == "s3")
    assert [f.path for f in screen.texts if f.added] == ["text"]


def test_an_addition_saved_before_is_built_where_it_was(tmp_path, monkeypatch):
    """An "add" saved before the paragraph went above the points was the last point ("Bullet 9"), and
    later edits name it there (items.N.text). Built again, it stays there, so those edits still apply."""
    from pipeline import pipeline

    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = pipeline.get_run(run_id)
    spec = next(r for r in run["results"] if r["slide"] == 2)["spec"]
    last = f"items.{len(spec['items'])}.text"
    run["edits"] = [{"action": "text", "repeat": 1, "at": "", "slide": 2, "fields": {"add": "hii"}, "old": {"add": ""}},
                    {"action": "text", "repeat": 1, "at": "", "slide": 2, "fields": {last: ""}, "old": {last: "hii"}}]
    pipeline._save(run)
    edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"add": "hi"}})
    html = page(run_id, 2)
    assert "hii" not in html and "hi" in html.split("<body")[1]


def test_a_paragraph_added_to_the_text_earlier_stays_there(tmp_path, monkeypatch):
    """An "added" edit put the paragraph at the end of the slide's text ("...June 21, 1948 hi"). Built
    again it stays there, and a new one is its own paragraph, labelled Text, with Bullet 1 unchanged."""
    from app.services.editor_service import template_items

    from pipeline import pipeline

    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = pipeline.get_run(run_id)
    run["edits"] = [{"action": "text", "repeat": 1, "at": "", "slide": 2, "fields": {"added": "hi"}, "old": {"added": ""}}]
    pipeline._save(run)
    run = edits.add(run_id, {"action": "text", "slide": 2, "repeat": 1, "fields": {"add": "Mine"}})
    spec = next(r for r in run["results"] if r["slide"] == 2)["spec"]
    # Points carry an icon (smart.py, 28 November 2026); an added paragraph has none.
    assert spec["text"] == "hi" and spec["items"][0] == {"text": "Mine", "sub": [], "bullet": False, "icon": ""}
    item = next(i for i in template_items(pipeline.get_run(run_id), {}) if i.number == 2)
    assert [(f.label, f.value) for f in item.texts][1:4] == [
        ("Text", "hi"), ("Text", "Mine"), ("Bullet 1", "Body text of slide number 2 here")]
