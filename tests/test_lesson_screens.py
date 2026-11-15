"""How the lecture editor numbers its screens, and which screens and slides a failed page marks."""

from app.services.editor_service import lesson_screens
from app.services.pipeline_runner import failed_slides, slide_states, unverified_slides


def page(*screens: str) -> str:
    return (
        "<main>"
        + "".join(f'<div class="screen"><div class="inner">{s}</div></div>' for s in screens)
        + "</main>"
    )


def sec(number: int, joined: bool = False) -> str:
    extra = f' data-joined="{number}"' if joined else ""
    return f'<section class="sec"{extra} data-component="text" data-section="{number}"></section>'


def test_screens_are_counted_as_the_student_sees_them() -> None:
    # The title has a screen of its own, a figure joins the screen above, a long table takes two.
    html = page(
        "<header>Title</header>", sec(1), sec(2) + sec(3, joined=True), sec(4), sec(4), sec(5)
    )
    screens, count = lesson_screens(html)
    assert count == 6
    assert screens == {1: [2], 2: [3], 3: [3], 4: [4, 5], 5: [6]}


def test_an_empty_page_has_no_screens() -> None:
    assert lesson_screens("") == ({}, 0)


def lost(*details: str) -> dict:
    return {"name": "lost_text", "status": "fail", "findings": [{"detail": d} for d in details]}


def test_lost_text_of_one_slide_fails_only_that_slide() -> None:
    checks = [
        lost('"Have considered:" from slide 70 is missing or changed (0% of its words survive).'),
        {"name": "ai_text", "status": "warn", "findings": []},
    ]
    assert failed_slides(checks) == {70}


def test_a_failure_that_names_no_slide_fails_every_screen() -> None:
    assert (
        failed_slides(
            [lost('"x" from the slides is missing or changed (0% of its words survive).')]
        )
        is None
    )
    assert failed_slides([{"name": "layout", "status": "fail", "findings": []}]) is None


def lecture(status: str, checks: list[dict]) -> dict:
    spec = {
        "sections": [
            {"id": "s1", "heading": "One", "source_slides": [1]},
            {"id": "s2", "heading": "Two", "source_slides": [2]},
            {"id": "s3", "heading": "Three", "source_slides": [3]},
        ]
    }
    result = {"slide": 0, "repeat": 1, "status": status, "checks": checks, "spec": spec}
    return {"slides": [1, 2, 3], "results": [result]}


def test_the_processing_page_fails_only_the_slides_that_lost_text() -> None:
    # Run 63fe375f6d40: the processing page showed every slide failed, the editor most passed.
    checks = [
        {
            **lost('"x" from slide 2 is missing or changed (60% of its words survive).'),
            "slide_recall": {"2": 0.6, "3": 0.98},
        },
    ]
    assert slide_states(lecture("fail", checks)) == {"1": "pass", "2": "fail", "3": "review"}


def test_ai_written_text_puts_its_slide_in_review() -> None:
    checks = [
        {
            "name": "ai_text",
            "status": "warn",
            "findings": [{"kind": "heading", "detail": 'Heading written by the model: "Three"'}],
        },
    ]
    assert slide_states(lecture("pass", checks)) == {"1": "pass", "2": "pass", "3": "review"}


def test_a_lecture_that_failed_for_another_reason_fails_every_slide() -> None:
    checks = [{"name": "layout", "status": "fail", "findings": []}]
    assert set(slide_states(lecture("fail", checks)).values()) == {"fail"}
    assert set(slide_states(lecture("error", [])).values()) == {"fail"}


def test_a_diagram_that_could_not_be_checked_puts_its_slide_in_review() -> None:
    diagrams = {
        "name": "diagrams",
        "status": "warn",
        "findings": [
            {
                "kind": "unverified",
                "detail": "s2f1: Bar chart read from a picture that has no text.",
            },
            {
                "kind": "diagram_fallback",
                "detail": "s3f1: original picture used, the diagram failed.",
            },
        ],
    }
    assert unverified_slides([diagrams]) == {2}
    assert slide_states(lecture("pass", [diagrams])) == {"1": "pass", "2": "review", "3": "pass"}


def test_ai_text_is_placed_on_its_own_section_not_on_a_table_cell_inside_it() -> None:
    # Run 63fe375f6d40: table cells such as "1" and "OS" pulled the quiz onto the table screen.
    from app.services.editor_figures import _section_of

    table = {
        "id": "s16",
        "component": "table",
        "heading": "Vulnerabilities Reported in 2024",
        "headers": ["#", "Product Type"],
        "rows": [["1", "OS"], ["64", "Application"]],
    }
    quiz = {
        "id": "s21",
        "component": "quiz",
        "heading": "Chapter 1 Review Quiz",
        "questions": [
            {
                "question": "In the context of the OSI security architecture, what is a threat?",
                "options": ["64 bits", "A potential for violation of security"],
            }
        ],
    }
    sections = [table, quiz]
    assert _section_of("Chapter 1 Review Quiz", sections) == "s21"
    assert (
        _section_of("In the context of the OSI security architecture, what is a threat?", sections)
        == "s21"
    )
    assert _section_of("64 bits", sections) == "s21"
    assert _section_of("Vulnerabilities Reported in 2024", sections) == "s16"
    assert _section_of("Something on no screen at all", sections) is None


def test_a_reworded_slide_says_which_words_are_missing(tmp_path, monkeypatch) -> None:
    # Run 1643edfd195f: screen 4 needed review with nothing saying why. Slide 3's "the network
    # performs its critical functions correctly" became "correct critical functions".
    import json

    from app.services.editor_service import _changed_check, _missing_words
    from pipeline import config

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    (tmp_path / "d1").mkdir()
    slide = {
        "number": 3,
        "elements": [
            {"kind": "title", "text": "Cybersecurity"},
            {"kind": "text", "text": "assurance that the network performs its functions correctly"},
        ],
    }
    (tmp_path / "d1" / "deck.json").write_text(json.dumps({"slides": [slide]}), encoding="utf-8")
    page = "Network Security\nassurance of correct network functions, and it performs well"
    missing = _missing_words({"deck_id": "d1"}, page, {3})
    assert missing == {3: ["correctly"]}
    check = _changed_check(missing, {"3": 0.97})
    assert check.status == "warn"
    assert 'slide 3 (97% kept): "correctly"' in check.summary


def test_a_reworded_screen_marked_as_reviewed_passes(tmp_path, monkeypatch) -> None:
    import json

    from app.services.editor_service import lesson_items, reviewed_hash
    from pipeline import config

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    (tmp_path / "d1").mkdir()
    slide = {"number": 3, "elements": [{"kind": "text", "text": "it performs correctly"}]}
    (tmp_path / "d1" / "deck.json").write_text(json.dumps({"slides": [slide]}), encoding="utf-8")
    section = {"id": "s1", "heading": "Security", "source_slides": [3], "text": "it performs"}
    lost = {"name": "lost_text", "status": "pass", "findings": [], "slide_recall": {"3": 0.9}}
    result = {
        "slide": 0,
        "repeat": 1,
        "status": "pass",
        "checks": [lost],
        "text": "it performs",
        "spec": {"sections": [section]},
    }
    state = {"deck_id": "d1", "knobs": {}, "results": [result]}

    items, _, _ = lesson_items(state)
    assert items[0].state == "review"
    assert [c.name for c in items[0].checks] == ["changed_words"]

    mark = reviewed_hash("s1", {3: ["correctly"]})
    items, _, _ = lesson_items(state, {mark})
    assert items[0].state == "pass"
    assert [c.name for c in items[0].checks] == ["changed_words_reviewed"]

    # Other words going missing later needs a new look.
    other = reviewed_hash("s1", {3: ["something"]})
    items, _, _ = lesson_items(state, {other})
    assert items[0].state == "review"


def test_each_screen_of_a_lecture_gets_its_picture(tmp_path, monkeypatch) -> None:
    # The screen list showed sketches; it now shows each screen as the student sees it.
    import os

    import pytest

    from app.services.editor_service import screen_picture
    from pipeline import pipeline
    from pipeline.checks import LayoutChecker
    from pipeline.lesson import LessonPlan
    from pipeline.lesson_render import render_lesson
    from pipeline.schemas import Theme

    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
    plan = LessonPlan.model_validate(
        {
            "title": "Security",
            "sections": [
                {
                    "component": "text",
                    "heading": "One",
                    "text": "First screen",
                    "source_slides": [1],
                },
                {
                    "component": "text",
                    "heading": "Two",
                    "text": "Second screen",
                    "source_slides": [2],
                },
            ],
        }
    )
    theme = Theme(primary="#0B6E85", accent="#4F9EAF", background="#FFFFFF", text="#000000")
    html = render_lesson(plan, theme, lambda text: True, False, layout="slides")
    run = tmp_path / "r1"
    run.mkdir()
    (run / "s0_r1.html").write_text(html, encoding="utf-8")
    monkeypatch.setattr(pipeline, "_run_dir", lambda run_id: str(tmp_path / run_id))

    first = screen_picture("r1", 2)
    assert first.read_bytes()[:2] == b"\xff\xd8"  # a JPEG
    assert sorted(p.name for p in (run / "screens").glob("*.jpg")) == ["1.jpg", "2.jpg", "3.jpg"]
    made = first.stat().st_mtime_ns
    assert screen_picture("r1", 2).stat().st_mtime_ns == made  # kept while the page is the same
    later = (run / "s0_r1.html").stat().st_mtime_ns + 10**9
    os.utime(run / "s0_r1.html", ns=(later, later))  # an edit rebuilds the page
    assert screen_picture("r1", 2).stat().st_mtime_ns != made
