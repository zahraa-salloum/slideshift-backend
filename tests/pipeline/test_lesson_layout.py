"""Tests for the two lesson settings: page style (scroll or slides) and slide structure (free or keep)."""
import json

import pytest

from pipeline import knobs as knob_defs
from pipeline import lesson
from pipeline.checks import LayoutChecker
from pipeline.schemas import SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")


def slide(number: int, title: str, *lines: str) -> SlideIR:
    elements = [SlideElement(id=f"s{number}t", kind="title", text=title)]
    elements += [SlideElement(id=f"s{number}e{i}", kind="text", text=line) for i, line in enumerate(lines)]
    return SlideIR(number=number, title=title, elements=elements)


SLIDES = [
    slide(1, "Stacks", "A stack is last in first out", "Push adds an element on top"),
    slide(2, "Queues", "A queue is first in first out", "Enqueue adds an element at the back"),
    slide(3, "Costs", "Push and pop take constant time"),
]


def section(number: int, heading: str, *items: str, component: str = "key_points") -> dict:
    return {"component": component, "heading": heading, "source_slides": [number], "reason": "test",
            "items": list(items)}


KEPT = [section(1, "Stacks", "A stack is last in first out", "Push adds an element on top"),
        section(2, "Queues", "A queue is first in first out", "Enqueue adds an element at the back"),
        section(3, "Costs", "Push and pop take constant time")]


def plan(*sections: dict) -> str:
    return json.dumps({"title": "Stacks and Queues", "subtitle": "", "sections": list(sections)})


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def run(reply: str, browser, **overrides) -> dict:
    knobs = knob_defs.validate(overrides)
    outcome = lesson.evaluate(reply, SLIDES, THEME, knobs, browser, False)
    return {check["name"]: check for check in outcome["checks"]} | {"_html": outcome["html"]}


def all_pass(checks: dict) -> bool:
    return all(check["status"] in ("pass", "skipped") for name, check in checks.items() if name != "_html")


# ------------------------------------------------------------------ page style
def test_scroll_is_the_default_and_has_no_slide_controls(browser):
    checks = run(plan(*KEPT), browser)
    assert all_pass(checks), checks
    assert 'id="next"' not in checks["_html"] and 'class="slides' not in checks["_html"]


def test_slides_style_passes_every_check(browser):
    checks = run(plan(*KEPT), browser, lesson_layout="slides")
    assert all_pass(checks), checks
    assert 'id="next"' in checks["_html"]


def test_slides_style_moves_with_space_and_arrow_keys(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    html = run(plan(*KEPT), browser, lesson_layout="slides")["_html"]
    page = browser._page
    page.set_viewport_size({"width": 1280, "height": 720})
    page.set_content(html, wait_until="load")

    def state() -> tuple[str, int]:
        return page.inner_text("#count"), page.locator(".screen.active").count()

    assert state() == ("1 / 4", 1)                 # the title screen, then one screen for each heading
    page.keyboard.press("Space")
    assert state() == ("2 / 4", 1)
    assert page.locator(".screen.active h2").inner_text().endswith("Stacks")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")              # already on the last screen, stays there
    assert state() == ("4 / 4", 1)
    assert page.locator("#next").is_disabled()
    page.keyboard.press("ArrowLeft")
    assert state()[0] == "3 / 4"
    page.click("#prev")
    assert state()[0] == "2 / 4"
    page.keyboard.press("Home")
    assert state()[0] == "1 / 4" and page.locator("#prev").is_disabled()


def test_a_screen_that_is_too_tall_is_reported(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    long_slide = slide(1, "Long", *[f"Point {i} says that sorting {i} thousand records takes time" for i in range(1, 31)])
    crowded = plan(section(1, "Long", *[element.text for element in long_slide.elements[1:]]))
    knobs = knob_defs.validate({"lesson_layout": "slides"})
    layout = next(check for check in lesson.evaluate(crowded, [long_slide], THEME, knobs, browser, False)["checks"]
                  if check["name"] == "layout")
    assert layout["status"] == "fail"
    assert any(finding["kind"] == "tall_screen" for finding in layout["findings"])
    # With kept slides the model can not split a slide, so the same thing is noted and does not fail.
    knobs = knob_defs.validate({"lesson_layout": "slides", "lesson_structure": "keep"})
    layout = next(check for check in lesson.evaluate(crowded, [long_slide], THEME, knobs, browser, False)["checks"]
                  if check["name"] == "layout")
    assert layout["status"] == "pass" and layout["findings"][0]["kind"] == "note"


# ------------------------------------------------------------- slide structure
def test_free_structure_lets_the_model_regroup(browser):
    merged = plan({"component": "compare", "heading": "Stack and queue", "source_slides": [1, 2], "reason": "test",
                   "groups": [{"label": "Stack", "items": ["A stack is last in first out", "Push adds an element on top"]},
                              {"label": "Queue", "items": ["A queue is first in first out",
                                                           "Enqueue adds an element at the back"]}]},
                  section(3, "Costs", "Push and pop take constant time"))
    checks = run(merged, browser)
    assert all_pass(checks), checks
    assert "slides_kept" not in checks


def test_keep_gives_one_screen_for_each_original_slide(browser):
    checks = run(plan(*KEPT), browser, lesson_structure="keep", lesson_layout="slides")
    assert all_pass(checks), checks
    assert checks["slides_kept"]["summary"].startswith("3 slide(s) in, 3 out")
    assert checks["_html"].count('class="screen"') == 3          # no extra title screen
    assert [f'data-slide="{n}"' in checks["_html"] for n in (1, 2, 3)] == [True, True, True]


def test_keep_on_a_scrolling_page_keeps_the_title_header(browser):
    checks = run(plan(*KEPT), browser, lesson_structure="keep")
    assert all_pass(checks), checks
    assert checks["_html"].count('class="screen"') == 4          # the header, then the three slides


def test_keep_rejects_merged_slides(browser):
    merged = plan({"component": "key_points", "heading": "Both", "source_slides": [1, 2], "reason": "test",
                   "items": ["A stack is last in first out", "Push adds an element on top",
                             "A queue is first in first out", "Enqueue adds an element at the back"]},
                  section(3, "Costs", "Push and pop take constant time"))
    checks = run(merged, browser, lesson_structure="keep")
    assert checks["slides_kept"]["status"] == "fail"
    assert "exactly one" in checks["slides_kept"]["findings"][0]["detail"]


def test_keep_catches_content_moved_to_another_slide(browser):
    moved = plan(section(1, "Stacks", "A stack is last in first out"),
                 section(2, "Queues", "A queue is first in first out", "Enqueue adds an element at the back",
                         "Push adds an element on top"),                 # this line belongs to slide 1
                 section(3, "Costs", "Push and pop take constant time"))
    assert all_pass({k: v for k, v in run(moved, browser).items() if k != "_html"} | {"_html": ""})   # fine when free
    checks = run(moved, browser, lesson_structure="keep")
    assert checks["slides_kept"]["status"] == "pass"             # the structure itself is right
    assert checks["added_text"]["status"] == "fail" and "Slide 2" in checks["added_text"]["findings"][0]["detail"]
    assert checks["lost_text"]["status"] == "fail" and "Slide 1" in checks["lost_text"]["findings"][0]["detail"]


def test_keep_rejects_wrong_order_and_a_skipped_slide(browser):
    wrong = plan(KEPT[1], KEPT[0])
    kept = run(wrong, browser, lesson_structure="keep")["slides_kept"]
    details = " ".join(finding["detail"] for finding in kept["findings"])
    assert kept["status"] == "fail" and "goes back to slide 1" in details and "Slide 3 has no section" in details


def test_the_model_is_told_about_both_settings():
    assert lesson.structure_rules(knob_defs.validate({})) == ""
    keep = lesson.structure_rules(knob_defs.validate({"lesson_structure": "keep", "lesson_layout": "slides"}))
    assert "Keep the original slides" in keep and "one screen for each original slide" in keep
    free = lesson.structure_rules(knob_defs.validate({"lesson_layout": "slides"}))
    assert "starts a new screen" in free and "Keep the original slides" not in free


def test_mock_planner_respects_kept_slides(browser):
    import random
    knobs = knob_defs.validate({"lesson_structure": "keep", "lesson_layout": "slides",
                                "lesson_components": list(lesson.COMPONENTS)})
    reply = lesson.mock_plan({"slides": [s.model_dump() for s in SLIDES]}, knobs, sloppy=0.0, rng=random.Random(2))
    outcome = lesson.evaluate(reply, SLIDES, THEME, knobs, browser, False)
    by_name = {check["name"]: check for check in outcome["checks"]}
    assert by_name["slides_kept"]["status"] == "pass", by_name["slides_kept"]
    assert by_name["added_text"]["status"] == "pass" and by_name["lost_text"]["status"] == "pass"


# ------------------------------------------------- figures and broken lines
def screens_of(html: str) -> list[str]:
    return html.split('<div class="screen"')[1:]


def render(sections: list[dict], **options) -> str:
    parsed = lesson.LessonPlan.model_validate(json.loads(plan(*sections)))
    return lesson.render_lesson(parsed, THEME, lambda text: True, False, **options)


TEXT_THEN_FIGURE = [section(1, "Stacks", "A stack is last in first out"),
                    {"component": "figure", "heading": "", "figures": ["s1f1"], "source_slides": [1]}]


def test_a_figure_with_no_heading_gets_its_own_screen_in_slides_style():
    # Llama 4 Scout, run 44a3c1917d58: the figure joined the text screen above it and the screen
    # grew to 884 px on a 720 px screen. A figure is big, so code gives it a screen of its own.
    html = render(TEXT_THEN_FIGURE, layout="slides")
    screens = screens_of(html)
    assert len(screens) == 3                                          # hero, text, figure
    assert 'data-component="figure"' in screens[2] and 'data-component="figure"' not in screens[1]


def test_a_figure_right_after_the_title_does_not_join_the_title_screen():
    html = render([TEXT_THEN_FIGURE[1], TEXT_THEN_FIGURE[0]], layout="slides")
    assert 'data-component="figure"' not in screens_of(html)[0]


def test_kept_slides_keep_their_figure_on_their_own_screen():
    html = render(TEXT_THEN_FIGURE, layout="slides", keep_slides=[1])
    assert len(screens_of(html)) == 1                                 # one screen per original slide


SCOUT_BROKEN_LINES = ("our focus is on Internet Security\nwhich consists of measures to:\n  - Deter,\n"
                      "prevent, detect, and correct security\nviolations\n  - Transmission & storage of information")


def test_lines_broken_by_the_pdf_are_joined_and_dashes_become_a_list():
    # Llama 4 Scout copied the PDF's line breaks into a text section, run 44a3c1917d58.
    html = render([{"component": "text", "heading": "Aim of Course", "text": SCOUT_BROKEN_LINES, "source_slides": [1]}])
    assert "<p>our focus is on Internet Security which consists of measures to:</p>" in html
    assert "<li>Deter, prevent, detect, and correct security violations</li>" in html
    assert "<li>Transmission &amp; storage of information</li>" in html
    assert "- Deter" not in html and "<p>violations</p>" not in html


def test_joined_lines_still_pass_the_text_checks(browser):
    slides = [slide(1, "Aim of Course", "our focus is on Internet Security", "which consists of measures to:",
                    "Deter, prevent, detect, and correct security violations", "Transmission & storage of information")]
    reply = plan({"component": "text", "heading": "Aim of Course", "text": SCOUT_BROKEN_LINES,
                  "source_slides": [1], "reason": "test"})
    outcome = lesson.evaluate(reply, slides, THEME, knob_defs.validate({}), browser, False)
    checks = {check["name"]: check for check in outcome["checks"]}
    assert checks["added_text"]["status"] == "pass" and checks["lost_text"]["status"] == "pass", checks


# ------------------------------------------------- tall tables and several figures
def picture(width: int, height: int) -> str:
    import base64
    import pymupdf
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.clear_with(200)
    return "data:image/png;base64," + base64.b64encode(pixmap.tobytes("png")).decode()


def layout_of(reply: str, browser, slides=None, figures=None, **overrides) -> dict:
    knobs = knob_defs.validate({"lesson_layout": "slides", **overrides})
    outcome = lesson.evaluate(reply, slides or SLIDES, THEME, knobs, browser, False, figures or {})
    return next(check for check in outcome["checks"] if check["name"] == "layout") | {"_html": outcome["html"]}


TABLE = {"component": "table", "heading": "Vulnerabilities", "source_slides": [3], "reason": "test",
         "headers": ["Product", "Vendor", "Type", "Count"],
         "rows": [[f"Product number {n}", "Vendor", "OS", str(1000 - n)] for n in range(1, 19)]}


def test_a_long_table_is_split_over_screens_in_slides_style(browser):
    # Llama 4 Scout, run 4415ded8e095: an 18 row table made a screen 1077 px tall on a 720 px screen.
    layout = layout_of(plan(TABLE), browser)
    assert layout["status"] == "pass", layout["findings"]
    html = layout["_html"]
    parts = [screen for screen in screens_of(html) if 'data-component="table"' in screen]
    assert len(parts) >= 2
    assert all("<th" in part for part in parts)                       # the header is repeated on every part
    assert all(f"Product number {n}<" in html for n in range(1, 19))  # no row is lost or repeated
    assert sum(html.count(f"Product number {n}<") for n in range(1, 19)) == 18


def test_a_long_table_stays_whole_in_scroll_style():
    html = render([TABLE])
    assert sum('data-component="table"' in screen for screen in screens_of(html)) == 1


def test_several_figures_in_one_section_sit_side_by_side_and_fit(browser):
    # Llama 4 Scout, run 4415ded8e095: two figures stacked in one section made a screen 986 px tall.
    from pipeline.schemas import Figure
    slides = [slide(1, "Concepts", "Security concepts")]
    slides[0] = slides[0].model_copy(update={"figures": [Figure(id="s1f1", file="a.png", width=800, height=600),
                                                         Figure(id="s1f2", file="b.png", width=800, height=600)]})
    figures = {fid: {"src": picture(800, 600), "alt": "a chart", "width": 800, "height": 600}
               for fid in ("s1f1", "s1f2")}
    reply = plan({"component": "text", "heading": "Concepts", "text": "Security concepts", "source_slides": [1],
                  "reason": "test"},
                 {"component": "figure", "heading": "Charts", "figures": ["s1f1", "s1f2"], "source_slides": [1],
                  "reason": "test"})
    layout = layout_of(reply, browser, slides, figures)
    assert '<div class="figs">' in layout["_html"]
    assert layout["status"] == "pass", layout["findings"]


# ------------------------------------------------- a quiz in slides style
QUIZ = {"component": "quiz", "heading": "Test your knowledge", "source_slides": [1], "reason": "test",
        "questions": [{"question": f"Question {n}: which structure is last in first out, and why does it matter?",
                       "options": ["A stack, because the newest element leaves first",
                                   "A queue, because the oldest element leaves first",
                                   "A tree, because it branches", "A list, because it is ordered"],
                       "answer_index": 0, "explanation": "A stack removes the newest element first."}
                      for n in (1, 2, 3)]}


def test_a_quiz_shows_one_question_per_screen_in_slides_style(browser):
    # Gemini 3.5 Flash Lite, run 5f0c42bf1154: three questions on one screen made it 871 px tall.
    layout = layout_of(plan(section(1, "Stacks", "A stack is last in first out", "Push adds an element on top"),
                            QUIZ), browser, lesson_components=list(lesson.COMPONENTS))
    assert layout["status"] == "pass", layout["findings"]
    parts = [screen for screen in screens_of(layout["_html"]) if 'class="card quiz"' in screen]
    assert len(parts) == 3 and all(part.count('class="question"') == 1 for part in parts)
    assert all("0 / 3" in part for part in parts)                     # one score for the whole quiz


def test_a_quiz_stays_whole_in_scroll_style():
    html = render([QUIZ])
    assert html.count('class="card quiz"') == 1 and html.count('class="question"') == 3


def test_the_score_counts_over_all_parts_of_a_split_quiz(browser):
    html = render([QUIZ], layout="slides")
    page = browser._browser.new_page()
    try:
        page.set_content(html)
        click = "([q, o]) => document.querySelectorAll('.question')[q].querySelectorAll('.opt')[o].click()"
        page.evaluate(click, [0, 0])                                  # right
        page.evaluate(click, [1, 1])                                  # wrong, on a screen not shown yet
        scores = page.locator(".score span").all_inner_texts()
    finally:
        page.close()
    assert scores == ["1 / 3", "1 / 3", "1 / 3"]


# ------------------------------------------------- text of a figure section
def test_the_text_of_a_figure_section_is_shown(browser):
    # Gemini 3.5 Flash Lite, run cb001b3b37fb: the chart caption was in the figure section's "text",
    # but the page left it out, so the lost text check blamed the model.
    from pipeline.schemas import Figure
    caption = "Estimated cost of cybercrime worldwide 2018-2029 (in trillion U.S. dollars)"
    slides = [slide(1, "Cyber Crime", caption)]
    slides[0] = slides[0].model_copy(update={"figures": [Figure(id="s1f1", file="a.png", width=800, height=500)]})
    figures = {"s1f1": {"src": picture(800, 500), "alt": "Cyber Crime", "width": 800, "height": 500}}
    reply = plan({"component": "figure", "heading": "Cyber Crime", "text": caption, "figures": ["s1f1"],
                  "source_slides": [1], "reason": "test"})
    outcome = lesson.evaluate(reply, slides, THEME, knob_defs.validate({"lesson_layout": "slides"}), browser,
                              False, figures)
    checks = {check["name"]: check for check in outcome["checks"]}
    assert "Estimated cost of cybercrime worldwide 2018-2029" in outcome["html"]
    assert checks["lost_text"]["status"] == "pass", checks["lost_text"]
    assert checks["layout"]["status"] == "pass", checks["layout"]["findings"]


# ------------------------------------------------- fitting a screen that is a little too tall
LONG_POINT = "Vulnerabilities in operating systems and network devices are reported to CERT every week"


def points_plan(count: int) -> tuple[str, list]:
    lines = [f"{LONG_POINT} number {n}" for n in range(1, count + 1)]
    slides = [slide(1, "Trends", *lines)]
    return plan(section(1, "Trends", *lines)), slides


def tall_layout(count: int, browser, **overrides) -> dict:
    reply, slides = points_plan(count)
    knobs = knob_defs.validate({"lesson_layout": "slides", **overrides})
    outcome = lesson.evaluate(reply, slides, THEME, knobs, browser, False)
    return next(check for check in outcome["checks"] if check["name"] == "layout") | {"_html": outcome["html"],
                                                                                         "_scale": outcome["scale"]}


@pytest.fixture(scope="module")
def just_too_tall(browser) -> int:
    """The smallest number of points that makes the screen too tall, with fitting off."""
    for count in range(4, 40):
        if tall_layout(count, browser, auto_fit=False)["status"] == "fail":
            return count
    raise AssertionError("never too tall")


def test_a_screen_a_little_too_tall_is_fitted_by_code(browser, just_too_tall):
    # Gemini 3.5 Flash Lite, run cb001b3b37fb: a compare section made screen 15 755 px tall, 5% over.
    layout = tall_layout(just_too_tall, browser)
    assert layout["status"] == "pass", layout["findings"]
    assert "zoom:" in layout["_html"] and layout["_scale"] < 1
    assert any(f["kind"] == "note" and "scaled" in f["detail"] for f in layout["findings"])


def test_a_screen_much_too_tall_still_fails(browser, just_too_tall):
    layout = tall_layout(just_too_tall * 2, browser)
    assert layout["status"] == "fail" and "zoom:" not in layout["_html"]


def test_fitting_is_off_when_automatic_fit_is_off(browser, just_too_tall):
    layout = tall_layout(just_too_tall, browser, auto_fit=False)
    assert layout["status"] == "fail" and "zoom:" not in layout["_html"]


def test_fitting_never_makes_text_smaller_than_allowed(browser, just_too_tall):
    # With the smallest allowed text set to the size the page already uses, nothing may shrink.
    layout = tall_layout(just_too_tall, browser, min_font_px=16)
    assert "zoom:" not in layout["_html"]


# ------------------------------------------------- a figure shares the screen with its text when it fits
def figure_lesson(points: int, height: int, figure_slide: int = 1, heading: str = "Trends chart"):
    from pipeline.schemas import Figure
    lines = [f"{LONG_POINT} number {n}" for n in range(1, points + 1)]
    slides = [slide(1, "Trends", *lines), slide(2, "More", "Another slide")]
    owner = slides[figure_slide - 1]
    slides[figure_slide - 1] = owner.model_copy(
        update={"figures": [Figure(id=f"s{figure_slide}f1", file="a.png", width=800, height=height)]})
    figures = {f"s{figure_slide}f1": {"src": picture(800, height), "alt": "chart", "width": 800, "height": height}}
    reply = plan(section(1, "Trends", *lines),
                 {"component": "figure", "heading": heading, "figures": [f"s{figure_slide}f1"],
                  "source_slides": [figure_slide], "reason": "test"})
    return reply, slides, figures


def lesson_outcome(reply, slides, figures, browser, **overrides) -> dict:
    knobs = knob_defs.validate({"lesson_layout": "slides", **overrides})
    return lesson.evaluate(reply, slides, THEME, knobs, browser, False, figures)


def test_a_figure_that_fits_stays_on_the_screen_with_its_text(browser):
    reply, slides, figures = figure_lesson(points=2, height=200)
    outcome = lesson_outcome(reply, slides, figures, browser)
    screens = screens_of(outcome["html"])
    assert len(screens) == 2                                          # title, then text and figure together
    assert 'data-component="key_points"' in screens[1] and 'data-component="figure"' in screens[1]
    assert next(c for c in outcome["checks"] if c["name"] == "layout")["status"] == "pass"


def test_a_figure_that_does_not_fit_moves_to_its_own_screen(browser):
    reply, slides, figures = figure_lesson(points=6, height=700)
    outcome = lesson_outcome(reply, slides, figures, browser)
    screens = screens_of(outcome["html"])
    assert len(screens) == 3 and 'data-component="figure"' in screens[2]
    layout = next(c for c in outcome["checks"] if c["name"] == "layout")
    assert layout["status"] == "pass", layout["findings"]


def test_a_figure_from_another_slide_starts_its_own_screen(browser):
    reply, slides, figures = figure_lesson(points=2, height=200, figure_slide=2)
    screens = screens_of(lesson_outcome(reply, slides, figures, browser)["html"])
    assert len(screens) == 3


def test_a_figure_a_little_too_big_stays_and_the_screen_is_fitted(browser, just_too_tall):
    # Gemini 3.5 Flash Lite, run fbdb9e44da03: the Security Trends chart and its text made 730 px, 10 px
    # over. Shrinking the screen a little is better than sending the chart to a screen of its own.
    for height in range(200, 700, 20):
        reply, slides, figures = figure_lesson(points=2, height=height)
        outcome = lesson_outcome(reply, slides, figures, browser, auto_fit=False)
        if len(screens_of(outcome["html"])) == 3:                     # without fitting the chart had to move
            break
    outcome = lesson_outcome(reply, slides, figures, browser)
    assert len(screens_of(outcome["html"])) == 2 and "zoom:" in outcome["html"]
    assert next(c for c in outcome["checks"] if c["name"] == "layout")["status"] == "pass"


def points_with_figure(points: int) -> tuple:
    """A card of points and, in the same section, a tall picture under it (CENG415 ch3, run 92d86b69dbb5)."""
    from pipeline.schemas import Figure
    lines = [f"{LONG_POINT} number {n}" for n in range(1, points + 1)]
    slides = [slide(1, "Trends", *lines).model_copy(
        update={"figures": [Figure(id="s1f1", file="a.png", width=800, height=700)]})]
    figures = {"s1f1": {"src": picture(800, 700), "alt": "chart", "width": 800, "height": 700}}
    return plan(section(1, "Trends", *lines) | {"figures": ["s1f1"]}), slides, figures


def test_the_picture_of_a_screen_too_tall_for_the_zoom_shrinks_first(browser, monkeypatch):
    """Row 205: 10 screens of the interactive CENG415 ch3 lecture held points and a 403 px picture under
    them, up to 30% too tall, beyond what the zoom fits. They failed though a smaller picture fits."""
    def layout_of(outcome: dict) -> dict:
        return next(check for check in outcome["checks"] if check["name"] == "layout")

    for count in range(1, 12):
        reply, slides, figures = points_with_figure(count)
        with monkeypatch.context() as old:
            old.setattr(lesson, "_figure_caps", lambda sizes, min_font: {})
            old.setattr(lesson, "_figures_apart", lambda plan, sizes, min_font: set())
            if layout_of(lesson_outcome(reply, slides, figures, browser))["status"] == "pass":
                continue                                    # fits with the zoom alone: not the case here
        outcome = lesson_outcome(reply, slides, figures, browser)
        layout = layout_of(outcome)
        assert layout["status"] == "pass", (count, layout["findings"])
        assert "--fig-max:" in outcome["html"]
        assert any("pictures were made at most" in finding["detail"] for finding in layout["findings"])
        return
    raise AssertionError("no screen was too tall for the zoom")


def test_a_screen_far_too_tall_keeps_its_picture_and_fails():
    assert lesson._figure_caps([(1203, 720, 16, 80, [], [48], [403])], 14) == {}
    assert lesson._figure_caps([(937, 720, 18, 80, [], [33], [403])], 14)[0] >= lesson.MIN_FIGURE_PX
    assert lesson._figure_caps([(700, 720, 16, 80, [], [1], [403])], 14) == {}           # fits already


def test_a_figure_that_can_not_fit_with_its_points_gets_the_next_screen(browser, monkeypatch):
    """Row 216: in CENG415 ch3 (run 209f3d6c01c5) 6 of 7 tall screens held a figure under points that
    neither shrinking the picture nor the zoom could fit. The figure now goes to the next screen,
    under the same heading and section number."""
    def layout_of(outcome: dict) -> dict:
        return next(check for check in outcome["checks"] if check["name"] == "layout")

    for count in range(3, 16):
        reply, slides, figures = points_with_figure(count)
        with monkeypatch.context() as old:
            old.setattr(lesson, "_figures_apart", lambda plan, sizes, min_font: set())
            if layout_of(lesson_outcome(reply, slides, figures, browser))["status"] == "pass":
                continue                                    # shrinking alone was enough here
        outcome = lesson_outcome(reply, slides, figures, browser)
        assert layout_of(outcome)["status"] == "pass", (count, layout_of(outcome)["findings"])
        screens = screens_of(outcome["html"])
        text, picture = screens[-2], screens[-1]
        assert 'data-component="key_points"' in text and "<figure" not in text
        assert 'data-component="figure"' in picture and 'data-section="1"' in picture
        return
    raise AssertionError("no screen was too tall for shrinking and the zoom")
