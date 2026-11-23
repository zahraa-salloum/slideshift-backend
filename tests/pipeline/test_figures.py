from tests.pipeline import LAB_SAMPLES

USES_LAB_SAMPLES = True
"""Figures: pictures, charts and diagrams from the slides reach the page, and are checked.

The deck is samples/ch01_images.pdf, slides 18 to 21 of a real lecture (here numbered
1 to 4): two slides with text and a chart, one with text only, and one with only a
title and a chart. Before figures were cropped, the charts were lost and the last
slide came out almost empty.
"""
import json
from pathlib import Path

import pymupdf
import pytest

from pipeline import errors, figures, knobs as knob_defs, lesson, mock
from pipeline.checks import LayoutChecker
from pipeline.ingest import _pdf_slide
from pipeline.pipeline import evaluate, format_slide
from pipeline.schemas import Theme

SAMPLE = LAB_SAMPLES / "ch01_images.pdf"
THEME = Theme(primary="#12355B", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    """The four slides read and their figures cropped, as at upload: (slides, figure sources)."""
    folder = tmp_path_factory.mktemp("deck")
    with pymupdf.open(SAMPLE) as doc:
        slides = [_pdf_slide(page, index + 1) for index, page in enumerate(doc)]
    figures.extract(SAMPLE, slides, folder)
    return slides, figures.sources(folder, slides)


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def statuses(checks: list[dict]) -> dict[str, str]:
    return {check["name"]: check["status"] for check in checks}


def figure_check(checks: list[dict]) -> dict:
    return next(check for check in checks if check["name"] == "figures")


# ------------------------------------------------------------- at upload
def test_each_chart_is_cropped_and_the_text_only_slide_has_none(deck):
    slides, sources = deck
    assert [[figure.id for figure in slide.figures] for slide in slides] == [["s1f1"], ["s2f1"], [], ["s4f1"]]
    for slide in slides:
        for figure in slide.figures:
            assert figure.width <= figures.MAX_WIDTH_PX and figure.width > figure.height    # sharp, and wide
            assert sources[figure.id]["src"].startswith("data:image/png;base64,")


def _png(width: int, height: int) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.set_rect(pixmap.irect, (40, 90, 160))
    return pixmap.tobytes("png")


def test_logos_icons_and_backgrounds_are_not_figures(tmp_path):
    doc = pymupdf.open()
    logo = background = None
    for number in range(4):
        page = doc.new_page(width=720, height=540)
        if number == 0:
            page.insert_image(pymupdf.Rect(100, 150, 500, 450), stream=_png(400, 300))   # a real figure
        page.insert_image(pymupdf.Rect(10, 10, 30, 30), stream=_png(20, 20))           # an icon
        rect = pymupdf.Rect(600, 450, 710, 530)                                        # a logo on every page
        logo = page.insert_image(rect, stream=_png(110, 80)) if logo is None else page.insert_image(rect, xref=logo)
        if number == 1:
            background = page.insert_image(page.rect, stream=_png(720, 540))           # a full page background
    path = tmp_path / "made.pdf"
    doc.save(path)
    assert background
    with pymupdf.open(path) as made:
        areas = figures.find_areas(made)
    assert [len(page) for page in areas] == [1, 0, 0, 0]


# ------------------------------------------------------------- the prompt
def test_the_model_is_given_the_figure_ids_but_not_in_raw_html_mode(deck):
    slides, _ = deck
    assert "[figures] s1f1" in format_slide(slides[0], False, True, None, figures=True)
    raw = format_slide(slides[0], False, True, None, figures=False)
    assert "s1f1" not in raw and "1 picture(s)" in raw


# --------------------------------------------------------- template mode
def spec(slide, layout="bullets", figure_ids=None) -> str:
    items = [p.text for e in slide.elements if e.kind == "text" for p in e.paragraphs]
    body = {"layout": layout, "title": slide.title, "figures": figure_ids or []}
    if layout != "figure":
        body["items"] = items
    return json.dumps(body)


def test_a_slide_with_its_chart_passes_every_check(deck, browser):
    slides, sources = deck
    knobs = knob_defs.validate({})
    outcome = evaluate(spec(slides[0], figure_ids=["s1f1"]), slides[0], 4, THEME, knobs, browser, False, sources)
    assert set(statuses(outcome["checks"]).values()) == {"pass"}, outcome["checks"]
    assert outcome["html"].count("<img") == 1


def test_the_title_and_chart_slide_passes_with_the_figure_layout(deck, browser):
    slides, sources = deck
    knobs = knob_defs.validate({})
    outcome = evaluate(spec(slides[3], "figure", ["s4f1"]), slides[3], 4, THEME, knobs, browser, False, sources)
    assert set(statuses(outcome["checks"]).values()) == {"pass"}, outcome["checks"]


def test_a_dropped_figure_fails(deck):
    slides, sources = deck
    outcome = evaluate(spec(slides[0]), slides[0], 4, THEME, knob_defs.validate({}), None, False, sources)
    check = figure_check(outcome["checks"])
    assert check["status"] == "fail" and check["findings"][0]["kind"] == "missing_figure"


def test_an_unknown_figure_id_is_left_out_with_a_warning_and_a_repeated_one_fails(deck):
    """Run ec077b829adb: the model listed s16f1 and s17f1 for two table slides that have no figures.
    An id that is not a figure of the slide can never be shown, so code leaves it out and says so,
    as it does when it fills in a missing component name. The run counts it as figure_dropped."""
    slides, sources = deck
    knobs = knob_defs.validate({})
    outcome = evaluate(spec(slides[0], figure_ids=["s1f1", "s9f9", "s2f1"]), slides[0], 4, THEME, knobs,
                       None, False, sources)
    checks = {check["name"]: check for check in outcome["checks"]}
    assert checks["figures"]["status"] == "pass"
    assert checks["format"]["status"] == "warn"
    finding = checks["format"]["findings"][0]
    assert "s9f9" in finding["detail"] and "s2f1" in finding["detail"] and finding["error_type"] == "figure_dropped"
    assert outcome["spec"]["figures"] == ["s1f1"]
    repeated = figure_check(evaluate(spec(slides[0], figure_ids=["s1f1", "s1f1"]), slides[0], 4, THEME, knobs,
                                     None, False, sources)["checks"])
    assert repeated["findings"][0]["kind"] == "repeated_figure"


def test_a_slide_without_figures_gets_no_figure_check(deck):
    slides, sources = deck
    outcome = evaluate(spec(slides[2]), slides[2], 4, THEME, knob_defs.validate({}), None, False, sources)
    assert "figures" not in statuses(outcome["checks"])


def test_raw_html_mode_reports_that_it_can_not_place_figures(deck):
    slides, sources = deck
    knobs = knob_defs.validate({"output_mode": "raw_html"})
    page = "<!DOCTYPE html><html><body><h1>Vulnerability Reporting Rewarded</h1></body></html>"
    assert figure_check(evaluate(page, slides[0], 4, THEME, knobs, None, False, sources)["checks"])["status"] == "skipped"


def test_the_alt_text_is_slide_text_and_is_escaped(deck):
    slides, sources = deck
    hostile = {"s1f1": {**sources["s1f1"], "alt": 'x" onerror="alert(1)'}}
    html = figures.figure_html(["s1f1"], hostile)
    assert 'onerror="' not in html and "&quot; onerror=&quot;" in html
    assert sources["s1f1"]["alt"] == slides[0].title


# ----------------------------------------------------------- lesson mode
def lesson_plan(*sections: dict) -> str:
    return json.dumps({"title": "Vulnerabilities", "subtitle": "", "sections": list(sections)})


def text_section(slide, number: int, figure_ids=None) -> dict:
    items = [{"text": p.text, "sub": []} for e in slide.elements if e.kind == "text" for p in e.paragraphs]
    return {"component": "key_points", "heading": slide.title, "source_slides": [number], "reason": "Points.",
            "items": items, "figures": figure_ids or []}


def full_plan(slides, first_figures=("s1f1",)) -> str:
    return lesson_plan(text_section(slides[0], 1, list(first_figures)), text_section(slides[1], 2, ["s2f1"]),
                       text_section(slides[2], 3),
                       {"component": "figure", "heading": slides[3].title, "source_slides": [4],
                        "reason": "A chart on its own.", "figures": ["s4f1"]})


@pytest.mark.parametrize("settings", [{}, {"lesson_layout": "slides", "lesson_structure": "keep"}])
def test_a_lesson_with_all_figures_passes_every_check_at_every_width(deck, browser, settings):
    slides, sources = deck
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS), **settings})
    outcome = lesson.evaluate(full_plan(slides), slides, THEME, knobs, browser, False, sources)
    assert set(statuses(outcome["checks"]).values()) == {"pass"}, outcome["checks"]
    assert outcome["html"].count("<img") == 3


def test_a_figure_the_plan_left_out_is_placed_with_its_slide(deck):
    """Run c857eb6220db: 8 figures were never listed, the slide text went into text sections, and
    the repair did not put them back. Code puts each one in the section made from its slide."""
    slides, sources = deck
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS)})
    outcome = lesson.evaluate(full_plan(slides, first_figures=()), slides, THEME, knobs, None, False, sources)
    checks = {check["name"]: check for check in outcome["checks"]}
    assert checks["figures"]["status"] == "pass"
    assert outcome["spec"]["sections"][0]["figures"] == ["s1f1"]
    assert checks["format"]["status"] == "warn"
    assert errors.reply_type(checks["format"]["findings"][0]["detail"]) == "figure_placed"


def test_a_figure_whose_slide_has_no_section_still_fails(deck):
    slides, sources = deck
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS)})
    plan = json.loads(full_plan(slides, first_figures=()))
    plan["sections"][0]["source_slides"] = [2]                    # nothing made from slide 1 now
    check = figure_check(lesson.evaluate(json.dumps(plan), slides, THEME, knobs, None, False, sources)["checks"])
    assert check["status"] == "fail" and "s1f1" in check["findings"][0]["detail"]


def test_kept_slides_catch_a_figure_moved_to_another_slide(deck):
    slides, sources = deck
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS), "lesson_structure": "keep"})
    moved = full_plan(slides, first_figures=("s1f1", "s2f1")).replace('"figures": ["s2f1"]', '"figures": []')
    check = figure_check(lesson.evaluate(moved, slides, THEME, knobs, None, False, sources)["checks"])
    assert [finding["kind"] for finding in check["findings"]] == ["moved_figure"]


def test_a_lesson_leaves_out_figure_ids_that_are_not_on_its_slides(deck):
    slides, sources = deck
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS)})
    plan = json.loads(full_plan(slides))
    plan["sections"][2]["figures"] = ["s3f1"]                     # slide 3 has no figure
    plan["sections"].append({"component": "figure", "heading": "", "source_slides": [3], "figures": ["s16f1"]})
    outcome = lesson.evaluate(json.dumps(plan), slides, THEME, knobs, None, False, sources)
    checks = {check["name"]: check for check in outcome["checks"]}
    assert checks["figures"]["status"] == "pass", checks["figures"]["findings"]
    assert checks["format"]["status"] == "warn"
    assert "s3f1" in checks["format"]["findings"][0]["detail"] and "s16f1" in checks["format"]["findings"][0]["detail"]
    # The figure section had nothing left to show, so it is gone too.
    assert len(outcome["spec"]["sections"]) == 4 and outcome["spec"]["sections"][2]["figures"] == []


def test_a_figure_section_needs_a_figure():
    parsed, problems = lesson.parse_plan(lesson_plan({"component": "figure", "heading": "x", "figures": [], "text": "A caption"}),
                                         list(lesson.COMPONENTS))
    assert parsed is None and "figure id" in problems[0]


# ------------------------------------------------------------- the mock
@pytest.mark.parametrize("mode", ["template", "lesson"])
def test_the_mock_model_places_every_figure_at_temperature_zero(deck, mode):
    slides, sources = deck
    knobs = knob_defs.validate({"output_mode": mode, "temperature": 0, "seed": 1,
                                "lesson_components": list(lesson.COMPONENTS)})
    context = {"slides": [slide.model_dump() for slide in slides], "mode": mode, "theme": THEME.colors(),
               "components": knobs["components"], "enhancement": knobs["enhancement"], "repeat": 1}
    reply = mock.generate(context, knobs, "", "")
    if mode == "lesson":
        checks = lesson.evaluate(reply, slides, THEME, knobs, None, False, sources)["checks"]
        assert figure_check(checks)["status"] == "pass"
    else:
        assert all('"s%df1"' % n in reply for n in (1, 2, 4)) and '"layout": "figure"' in reply


# ------------------------------------------------ kept slides, real plan
def scout_plan(slides) -> str:
    """The plan Llama 4 Scout returned for these slides with "Keep the original slides" (run
    fd737ef0cfad): every figure section has no heading, the charts of slides 1 and 2 come before
    their titles, and slide 4 is only a figure, so its screen had no title at all."""
    def lines(slide):
        return [p.text for e in slide.elements if e.kind == "text" for p in e.paragraphs]

    def figure(number):
        return {"component": "figure", "heading": "", "source_slides": [number], "reason": "A chart.",
                "figures": [f"s{number}f1"]}
    return lesson_plan(
        figure(1), {"component": "text", "heading": slides[0].title, "source_slides": [1], "reason": "Prose.",
                    "text": "\n".join(lines(slides[0]))},
        figure(2), text_section(slides[1], 2),
        text_section(slides[2], 3), figure(4))


def test_kept_slides_start_with_their_title_and_show_figures_after_the_text(deck, browser):
    slides, sources = deck
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS), "lesson_layout": "slides",
                                "lesson_structure": "keep"})
    outcome = lesson.evaluate(scout_plan(slides), slides, THEME, knobs, browser, False, sources)
    assert set(statuses(outcome["checks"]).values()) == {"pass"}, outcome["checks"]
    screens = outcome["html"].split('<div class="screen"')[1:]
    assert len(screens) == 4
    for screen in (screens[0], screens[1], screens[3]):
        assert screen.index("<h2") < screen.index("<img")          # the title comes before the chart
    # Slide 4 had no heading at all: code shows the slide's own title, as slide text (no role).
    assert f"<span>{slides[3].title}</span>" in screens[3]


def test_a_figure_on_the_cover_layout_is_invalid_output(deck):
    # Llama 4 Scout in template mode (run 813877ec9f08) put the chart of the title and chart
    # slide on the cover layout, which can not show figures. The chart was lost but the
    # figures check passed, because it trusted the list instead of the page.
    slides, sources = deck
    reply = json.dumps({"layout": "title", "title": slides[3].title, "subtitle": "", "figures": ["s4f1"]})
    outcome = evaluate(reply, slides[3], 4, THEME, knob_defs.validate({}), None, False, sources)
    assert outcome["html"] is None
    assert statuses(outcome["checks"]) == {"format": "fail"}
    assert "use the 'figure' layout" in outcome["checks"][0]["summary"].lower()


def test_the_figures_check_counts_only_figures_that_are_on_the_page(deck):
    slides, sources = deck
    listed = [("s4f1", [4])]
    page_without = "<html><body><h1>Vulnerability by Categories</h1></body></html>"
    check = figures.check_figures(listed, [slides[3]], html=page_without)
    assert check["status"] == "fail" and "It is listed" in check["findings"][0]["detail"]
    page_with = figures.figure_html(["s4f1"], sources)
    assert figures.check_figures(listed, [slides[3]], html=page_with)["status"] == "pass"


@pytest.mark.parametrize("flag", ["cover", "logo"])
def test_a_cover_or_logo_picture_the_plan_left_out_is_not_put_back(deck, flag):
    """Row 189: the cover's pictures (row 184) and copies of the course logo are never offered to the
    model, but a lesson put every picture the plan left out back into a section of its slide, so the
    cut title pieces and the logo came back. They stay out, and the figures check allows it."""
    slides, sources = deck
    slides = [slide.model_copy(deep=True) for slide in slides]
    setattr(slides[0].figures[0], flag, True)
    knobs = knob_defs.validate({"lesson_components": list(lesson.COMPONENTS)})
    outcome = lesson.evaluate(full_plan(slides, first_figures=()), slides, THEME, knobs, None, False, sources)
    assert outcome["spec"]["sections"][0]["figures"] == []
    assert figure_check(outcome["checks"])["status"] == "pass"
