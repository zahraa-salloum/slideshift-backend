"""Row 222: a course can end its decks and lectures with a Thank you, drawn by code
(knob thank_you)."""

from pipeline import export, lesson, pipeline
from pipeline import knobs as knob_defs
from pipeline.checks.lesson_text import check_lesson_text
from pipeline.schemas import Theme


def _run(tmp_path, monkeypatch, thank_you: bool) -> dict:
    monkeypatch.setattr(pipeline.config, "RUNS_DIR", tmp_path)
    (tmp_path / "r1").mkdir()
    for number in (1, 2):
        (tmp_path / "r1" / f"s{number}_r1.html").write_text(
            f"<p>Slide {number}</p>", encoding="utf-8"
        )
    return {
        "id": "r1",
        "theme": Theme().colors(),
        "knobs": knob_defs.validate({"output_mode": "template", "thank_you": thank_you}),
        "results": [{"slide": n, "repeat": 1, "has_html": True} for n in (1, 2)],
    }


def test_a_deck_ends_with_a_thank_you_slide_when_the_course_asks(tmp_path, monkeypatch):
    pages = export.deck_pages(_run(tmp_path, monkeypatch, True), 1)
    assert len(pages) == 3
    assert ">Thank you</h1>" in pages[-1]
    assert 'class="cover"' in pages[-1]


def test_a_deck_ends_with_its_last_slide_otherwise(tmp_path, monkeypatch):
    assert len(export.deck_pages(_run(tmp_path, monkeypatch, False), 1)) == 2


def test_a_repaired_slide_has_one_page_and_one_matching_note(tmp_path, monkeypatch):
    run = _run(tmp_path, monkeypatch, False)
    run["results"] += [
        {"slide": 1, "repeat": 1, "has_html": True, "spec": {"title": "Accepted revision"}},
        {"slide": 1, "repeat": 1, "has_html": False, "spec": None},
    ]
    assert len(export.deck_pages(run, 1)) == 2
    notes = export.deck_notes(run, 1)
    assert len(notes) == 2
    assert notes[0].startswith("Slide 1: Accepted revision")
    assert notes[1].startswith("Slide 2: Slide 2")


def test_pdf_repair_preserves_one_result_and_keeps_existing_html_on_a_failed_revision(tmp_path, monkeypatch):
    from pipeline.schemas import SlideIR

    run = _run(tmp_path, monkeypatch, False)
    run.update(results=[], progress={"done": 0})
    run["knobs"]["enhancement"] = "pdf_enhance"
    slide = SlideIR(number=1, title="A slide")
    pipeline._store_result(run, slide, 1, {"html": "<p>Original</p>", "checks": []}, [])
    pipeline._store_result(run, slide, 1, {"html": "<p>Revised</p>", "checks": []}, [])
    pipeline._store_result(run, slide, 1, None, [])
    assert run["progress"]["done"] == 1
    assert len(run["results"]) == 1
    assert export.deck_pages(run, 1) == ["<p>Revised</p>"]


def test_a_lecture_ends_with_a_thank_you_screen_the_checks_leave_out():
    plan = lesson.LessonPlan.model_validate(
        {
            "title": "TCP",
            "sections": [
                {
                    "component": "text",
                    "heading": "Flow control",
                    "source_slides": [1],
                    "reason": "Prose.",
                    "text": "The receiver controls the sender.",
                }
            ],
        }
    )
    html = lesson.render_lesson(
        plan, Theme(), lambda text: True, False, layout="slides", thanks=True
    )
    screens = html.split('<div class="screen"')[1:]
    assert "data-thanks" in screens[-1]
    assert "Thank you" in screens[-1]
    added, _, _ = check_lesson_text(
        html, ["Flow control", "The receiver controls the sender.", "TCP"], 0.8, [], 10
    )
    assert added["status"] == "pass", added["findings"]
    plain = lesson.render_lesson(plan, Theme(), lambda text: True, False, layout="slides")
    assert "data-thanks" not in plain
