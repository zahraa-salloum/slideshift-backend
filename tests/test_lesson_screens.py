"""How the lecture editor numbers its screens, and which screens and slides a failed page marks."""

from app.services.editor_service import lesson_screens
from app.services.pipeline_runner import lesson_trace, slide_states, unverified_slides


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
    checks = [
        {
            "name": "colors",
            "status": "fail",
            "findings": [{"detail": "#ff0000 is not a theme colour"}],
        }
    ]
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


def test_a_failed_screen_marked_as_reviewed_keeps_its_failed_check(tmp_path, monkeypatch) -> None:
    """Row 274 (run c01dbf2648a9, screen 3): Mark as reviewed replaced every check of the screen
    with the reviewed card, so a screen that still failed No lost text showed no reason."""
    import json

    from app.services.editor_service import lesson_items, reviewed_hash
    from pipeline import config

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    (tmp_path / "d1").mkdir()
    slide = {"number": 3, "elements": [{"kind": "text", "text": "it performs correctly"}]}
    (tmp_path / "d1" / "deck.json").write_text(json.dumps({"slides": [slide]}), encoding="utf-8")
    section = {"id": "s1", "heading": "Security", "source_slides": [3], "text": "it performs"}
    lost = {
        "name": "lost_text",
        "label": "No lost text",
        "status": "fail",
        "slide_recall": {"3": 0.9},
        "findings": [
            {"kind": "lost_text", "detail": '"it performs correctly" from slide 3 is missing.'}
        ],
    }
    result = {
        "slide": 0,
        "repeat": 1,
        "status": "fail",
        "checks": [lost],
        "text": "it performs",
        "spec": {"sections": [section]},
    }
    state = {"deck_id": "d1", "knobs": {}, "results": [result]}

    mark = reviewed_hash("s1", {3: ["correctly"]})
    items, _, _ = lesson_items(state, {mark})
    assert items[0].state == "fail"
    names = [c.name for c in items[0].checks]
    assert "changed_words_reviewed" in names
    assert "changed_words" not in names
    assert any(c.status == "fail" and c.label == "No lost text" for c in items[0].checks)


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
    third = (run / "screens" / "3.jpg").read_bytes()
    assert screen_picture("r1", 2).stat().st_mtime_ns == made  # kept while the page is the same
    # An edit rebuilds the page: a screen it changed is drawn again, the others are kept (row 357).
    (run / "s0_r1.html").write_text(
        html.replace("Second screen", "Second screen, edited"), encoding="utf-8"
    )
    later = (run / "s0_r1.html").stat().st_mtime_ns + 10**9
    os.utime(run / "s0_r1.html", ns=(later, later))
    assert screen_picture("r1", 2).stat().st_mtime_ns == made
    assert screen_picture("r1", 3).read_bytes() != third


def found(name: str, *details: str, **extra: object) -> dict:
    return {
        "name": name,
        "label": name,
        "status": "fail",
        "findings": [{"detail": d} for d in details],
        **extra,
    }


def test_lost_text_of_one_slide_fails_only_that_slide() -> None:
    trace = lesson_trace(
        lecture(
            "fail",
            [
                lost('"Have considered:" from slide 2 is missing or changed.'),
                {"name": "ai_text", "status": "warn", "findings": []},
            ],
        )["results"][0]
    )
    assert (trace.sections, trace.slides, trace.page) == ({2}, {2}, [])


def test_each_section_fails_only_for_what_was_found_in_it() -> None:
    """Row 209: one added sentence (section 26) or one tall screen (section 35) failed all the 80
    screens of the CENG415 ch3 lecture. Every finding that names its section or slide now fails
    only that section and the slides behind it."""
    checks = [
        found("added_text", 'Section 1: "It takes the sender 30 ms" is not in the source slides.'),
        found(
            "layout",
            "Screen 4 (section 3) is 754 px tall but a screen shows 720 px.",
            "Screen 2 was 886 px tall, so its pictures were made at most 235 px tall.",
        ),
        found("figures", "Figure s2f1 from slide 2 is not on the page."),
    ]
    checks[1]["findings"][1]["kind"] = "note"  # a note fails nothing
    trace = lesson_trace(lecture("fail", checks)["results"][0])
    assert trace.page == []
    assert trace.sections == {1, 2, 3}
    assert trace.slides == {1, 2, 3}
    assert [label for label, _ in trace.found[3]] == ["layout"]
    one = lecture("fail", checks[:1])
    assert slide_states(one) == {"1": "fail", "2": "pass", "3": "pass"}


def test_an_element_in_a_section_and_the_full_lists_of_the_text_checks_are_traced() -> None:
    # The layout check names the section of an element; the text checks list every section and
    # slide they failed, past the 25 findings they show.
    checks = [
        found(
            "layout",
            'On a phone (390 px wide): p "Seq=92" in section 2  overlaps  div.fig in section 2',
        ),
        found("lost_text", '"x" from slide 1 is missing or changed.', where={"slides": [1, 3]}),
    ]
    trace = lesson_trace(lecture("fail", checks)["results"][0])
    assert trace.sections == {1, 2, 3}
    assert trace.page == []
    assert trace.found[3] == [("lost_text", "")]  # the check's summary says why


def test_a_replaced_slide_title_fails_nothing_on_its_own() -> None:
    checks = [found("lost_text", '"x" from slide 2 is missing or changed.')]
    checks[0]["findings"].append({"kind": "title", "detail": 'The slide title "One" was replaced.'})
    assert lesson_trace(lecture("fail", checks)["results"][0]).page == []


def test_a_page_check_shows_failed_only_on_its_screens() -> None:
    from types import SimpleNamespace

    from app.schemas.editor import CheckOut
    from app.services.editor_service import _traced_page_checks

    checks = [
        found("added_text", 'Section 2: "x" is not in the source slides.'),
        found("colors", "#ff0000 is not a theme colour"),
    ]
    trace = lesson_trace(lecture("fail", checks)["results"][0])
    page = [
        CheckOut(name="added_text", label="added_text", status="fail", summary="1 piece"),
        CheckOut(name="colors", label="colors", status="fail", summary="1 colour"),
    ]
    items = [SimpleNamespace(number=n) for n in (2, 3, 4)]
    out = _traced_page_checks(page, trace, items)  # type: ignore[arg-type]
    assert out[0].status == "warn"
    assert out[0].summary.startswith("Failed only on screen 3,")
    assert out[1].status == "fail"  # failed page wide: every screen shows it


def test_the_text_checks_list_every_section_and_slide_they_failed() -> None:
    """Row 209: the text checks show 25 findings. A lecture with more had sections that failed
    with nothing saying so, so the checks also list every section and slide they failed."""
    from pipeline.checks.lesson_text import check_lesson_text

    html = "".join(
        f'<section class="sec" data-section="{n}"><p>made up sentence number {n} here</p></section>'
        for n in range(1, 31)
    )
    sources = [f"slide text {n} about packets and windows" for n in range(1, 31)]
    added, lost_check, _ = check_lesson_text(
        html, sources, 0.8, [], 10, None, {text: n for n, text in enumerate(sources, start=1)}
    )
    assert len(added["findings"]) == 25
    assert added["where"]["sections"] == list(range(1, 31))
    assert len(lost_check["findings"]) == 25
    assert lost_check["where"]["slides"] == list(range(1, 31))


def test_a_lecture_of_a_course_that_ends_with_thank_you_shows_that_screen_alone() -> None:
    # Row 237: the editor lists the Thank you screen last, in lectures as in decks.
    from app.services.editor_service import thank_you_page

    theme = {"primary": "#cf0a0a", "accent": "#dc5f00", "background": "#eeeeee", "text": "#000000"}
    knobs = {"output_mode": "lesson", "thank_you": True, "lesson_layout": "slides"}
    html = thank_you_page({"knobs": knobs, "theme": theme, "results": []})
    assert html is not None
    assert html.count('class="screen"') == 1
    assert "data-thanks" in html
    assert "Thank you" in html
    assert thank_you_page({"knobs": {**knobs, "thank_you": False}, "theme": theme}) is None


def test_words_a_pdf_broke_over_two_lines_are_joined_before_the_text_checks() -> None:
    # Row 237: slide 23 lost "par- ticular" and "consid- ering" though the model wrote them right.
    from pipeline.schemas import SlideIR, mend_broken_words

    assert mend_broken_words("for a par- ticular computer, consid- ering two") == (
        "for a particular computer, considering two"
    )
    assert (
        mend_broken_words("high- and low-level, pre- or post")
        == "high- and low-level, pre- or post"
    )
    slide = SlideIR.model_validate(
        {
            "number": 1,
            "title": "",
            "elements": [
                {"id": "e1", "kind": "text", "text": "a par- ticular one", "paragraphs": []}
            ],
        }
    )
    assert slide.source_texts(False) == ["a particular one"]


def test_an_edit_draws_only_the_screens_it_changed(tmp_path, monkeypatch) -> None:
    # Row 357: after every edit all 185 screens of EECE 503P C1 (run f80fdf29bc26) were drawn again,
    # 30 to 55 seconds, most of it loading the page's 55 MB of pictures. Now only changed screens
    # are drawn, from a page that holds only them, and the other pictures are kept.
    import pytest

    from app.services import editor_service
    from pipeline.checks import LayoutChecker
    from pipeline.lesson import LessonPlan
    from pipeline.lesson_render import render_lesson
    from pipeline.schemas import Theme

    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
    theme = Theme(primary="#0B6E85", accent="#4F9EAF", background="#FFFFFF", text="#000000")

    def page(texts: list[str]) -> str:
        plan = LessonPlan.model_validate(
            {
                "title": "Security",
                "sections": [
                    {
                        "component": "text",
                        "heading": f"Part {n}",
                        "text": text,
                        "source_slides": [n],
                    }
                    for n, text in enumerate(texts, start=1)
                ],
            }
        )
        return render_lesson(plan, theme, lambda text: True, False, layout="slides")

    loaded: list[str] = []
    draw = editor_service._draw_screens

    def counted(html, numbers, out):
        loaded.append(html)
        return draw(html, numbers, out)

    monkeypatch.setattr(editor_service, "_draw_screens", counted)
    out = tmp_path / "screens"
    editor_service._shoot_screens(page(["Alpha", "Beta", "Gamma", "Delta"]), out)
    first = {p.name: p.read_bytes() for p in out.glob("*.jpg")}
    assert len(first) == 5
    assert len(loaded) == 1

    editor_service._shoot_screens(page(["Alpha", "Beta", "Gamma", "Delta"]), out)
    assert len(loaded) == 1  # nothing changed, nothing is drawn

    editor_service._shoot_screens(page(["Alpha", "Beta changed", "Gamma", "Delta"]), out)
    assert len(loaded) == 2
    assert loaded[-1].count('<div class="screen"') == 1
    assert "Beta changed" in loaded[-1]
    after = {p.name: p.read_bytes() for p in out.glob("*.jpg")}
    assert [name for name in sorted(first) if first[name] != after[name]] == ["3.jpg"]

    # A screen removed: the ones before it are kept, and the one after it is drawn again, since its
    # section number changed.
    editor_service._shoot_screens(page(["Alpha", "Beta changed", "Delta"]), out)
    moved = {p.name: p.read_bytes() for p in out.glob("*.jpg")}
    assert len(loaded) == 3
    assert loaded[-1].count('<div class="screen"') == 1
    assert "Delta" in loaded[-1]
    assert len(moved) == 4
    assert all(moved[name] == after[name] for name in ("1.jpg", "2.jpg", "3.jpg"))


def test_many_changed_screens_are_drawn_by_several_browsers(tmp_path, monkeypatch) -> None:
    # Row 359: a picture removed with its screen renumbers every screen after it, 145 on EECE 503P
    # C1. They are shared between browsers, each drawing its share at half scale, 640 by 360.
    import pytest
    from PIL import Image

    from app.services import editor_service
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
                    "heading": f"Part {n}",
                    "text": f"Screen {n}",
                    "source_slides": [n],
                }
                for n in range(1, 50)
            ],
        }
    )
    theme = Theme(primary="#0B6E85", accent="#4F9EAF", background="#FFFFFF", text="#000000")
    html = render_lesson(plan, theme, lambda text: True, False, layout="slides")
    shares: list[list[int] | None] = []
    draw = editor_service._draw_screens
    monkeypatch.setattr(
        editor_service,
        "_draw_screens",
        lambda page, numbers, out: (shares.append(numbers), draw(page, numbers, out)),
    )
    out = tmp_path / "screens"
    editor_service._shoot_screens(html, out)
    assert len(shares) == 3
    assert sorted(n for share in shares for n in share) == list(range(50))
    assert len(list(out.glob("*.jpg"))) == 50
    assert Image.open(out / "50.jpg").size == (640, 360)
    # A few changed screens are drawn by one browser.
    editor_service._shoot_screens(html.replace("Screen 7<", "Screen seven<"), out)
    assert shares[-1] == [7]
