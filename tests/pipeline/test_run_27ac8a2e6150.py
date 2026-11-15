"""Run 27ac8a2e6150: the digital logic deck in template mode. Every slide passed, but two were wrong.

1. Slide 17: a bullet and its two sub-bullets became one caption under the figure. The structure
   check only compares list items, so with no list at all it found nothing and passed.
2. Slide 1: the model kept the name, email and course code on separate lines, and the template
   joined them into one line.
"""
from pipeline.checks.structure import check_structure
from pipeline.checks.text_source import visible_segments
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

THEME = Theme(primary="#4F81BC", accent="#1F487C", background="#FFFFFF", text="#0D0D0D")
SLIDE_17 = [
    {"text": "Having ascertained that the designed circuit meets all requirements of the specification,",
     "sub": False, "bullet": True},
    {"text": "the circuit is implemented on an actual chip.", "sub": True, "bullet": True},
    {"text": "This step is called chip configuration or programming.", "sub": True, "bullet": True},
]


def kinds(spec: SlideSpec, outline: list[dict]) -> set[str]:
    html = render_slide(spec, THEME, 17, 25)
    return {finding["kind"] for finding in check_structure(html, outline)["findings"]}


# ------------------------------------------------------------------ 1
def test_bullets_merged_into_a_figure_caption_are_caught():
    spec = SlideSpec(layout="figure", title="(6) Chip configuration",
                     text=" ".join(paragraph["text"] for paragraph in SLIDE_17), figures=["s17f1"])
    assert "list_lost" in kinds(spec, SLIDE_17)


def test_the_same_bullets_as_a_list_with_the_figure_pass():
    spec = SlideSpec(layout="bullets", title="(6) Chip configuration", figures=["s17f1"],
                     items=[{"text": SLIDE_17[0]["text"], "sub": [SLIDE_17[1]["text"], SLIDE_17[2]["text"]]}])
    assert "list_lost" not in kinds(spec, SLIDE_17)


def test_one_plain_paragraph_as_a_caption_is_not_a_lost_list():
    outline = [{"text": "A typical CAD system.", "sub": False, "bullet": False}]
    spec = SlideSpec(layout="figure", title="CAD", text="A typical CAD system.", figures=["s17f1"])
    assert "list_lost" not in kinds(spec, outline)


# ------------------------------------------------------------------ 2
def test_the_lines_of_a_text_block_stay_separate():
    text = "Dr. Hussein Hijazi\nhussein.hijazi@liu.edu.lb\nCENG355\nRequired section: 2.9 – 2.10"
    spec = SlideSpec(layout="table", title="Chapter 2", text=text, headers=["Evaluation", "Weight"],
                     rows=[["Quizzes", "15%"], ["Final", "40%"]])
    segments = [segment for segment, _ in visible_segments(render_slide(spec, THEME, 1, 25))]
    for line in text.splitlines():
        assert line in segments


def test_a_line_break_does_not_let_markup_through():
    spec = SlideSpec(layout="callout", title="Note", text="a < b\n<script>alert(1)</script>")
    html = render_slide(spec, THEME, 1, 1)
    assert "<script>alert(1)" not in html and "a &lt; b<br>" in html


# ------------------------------------------------------------------ 3
# Slides 4 and 5: four and three figures in one row, each about 190 px wide on a 1152 px slide,
# because every figure kept the browser's 40 px side margins and code always used one row.
import pymupdf  # noqa: E402
import pytest  # noqa: E402

from pipeline.checks import LayoutChecker  # noqa: E402
from pipeline.render import figure_grid  # noqa: E402
from tests.pipeline.test_lesson_layout import picture  # noqa: E402


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        if not checker.available:
            pytest.skip(checker.reason)
        yield checker


def sizes(*pairs) -> list[dict]:
    return [{"width": w, "height": h} for w, h in pairs]


def test_four_similar_figures_make_two_rows_of_two():
    assert figure_grid(sizes((600, 292), (600, 376), (600, 358), (600, 394))) == (2, 2)


def test_three_figures_on_a_slide_with_no_text_use_the_height():
    assert figure_grid(sizes((600, 426), (600, 329), (600, 410)), height=600) == (2, 2)


def test_one_figure_is_one_cell():
    assert figure_grid(sizes((600, 900))) == (1, 1)


def known_figures(*pairs) -> dict:
    return {f"s4f{i}": {"src": picture(w, h), "alt": "", "width": w, "height": h}
            for i, (w, h) in enumerate(pairs, start=1)}


def test_four_figures_fill_the_slide(browser):
    known = known_figures((600, 292), (600, 376), (600, 358), (600, 394))
    spec = SlideSpec(layout="figure", title="", figures=list(known))
    html = render_slide(spec, THEME, 4, 25, figures=known)
    browser.measure(html, 14)
    widths = browser._page.evaluate("() => [...document.querySelectorAll('.fig img')].map(i => i.getBoundingClientRect().width)")
    assert len(widths) == 4 and min(widths) > 350


# ------------------------------------------------------------------ 4
# Slide 25 was 4 px taller than the page. Printed, its text and figures went to a second page and
# the downloaded PDF, which keeps page one of each slide, showed only the title.
def test_a_slide_a_little_too_tall_still_prints_on_one_page(browser):
    known = {"s25f1": {"src": picture(600, 460), "alt": "", "width": 600, "height": 460},
             "s25f2": {"src": picture(600, 450), "alt": "", "width": 600, "height": 450}}
    spec = SlideSpec(layout="bullets", title="Writing Simple VHDL Code", figures=list(known),
                     items=[{"text": "A second example is given below"}])
    html = render_slide(spec, THEME, 25, 25, figures=known).replace(
        '<div class="withfig">', '<div style="height:100px"></div><div class="withfig">', 1)   # a little too tall
    data, _ = browser.pdf(html, slide=True)
    browser._page.emulate_media(media="print")
    whole = browser._page.pdf(width="1280px", height="720px", print_background=True)
    browser._page.emulate_media(media="screen")
    with pymupdf.open(stream=whole, filetype="pdf") as doc:
        assert doc.page_count == 1
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        assert "A second example" in doc[0].get_text() and len(doc[0].get_images()) == 2


# ------------------------------------------------------------------ 5
# Run f588302c7f3c, slide 6: six plain lines of the source, "(1) Design entry" to "(6) Chip
# Configuration", were written as sub-bullets. The repair said "bullet": false on each, which a
# sub-bullet can not hold, so the slide failed twice. Code now moves them back out as plain lines.
def test_plain_lines_written_as_sub_bullets_go_back_out_as_plain_lines():
    from pipeline.checks.structure import nest_items
    from pipeline.schemas import Item
    outline = [{"text": "Designing complex Logic circuits cannot be designed manually", "sub": False, "bullet": True},
               {"text": "They are designed using sophisticated CAD tools", "sub": True, "bullet": True},
               {"text": "A CAD system typically include tools for the following tasks:", "sub": False, "bullet": True},
               {"text": "(1) Design entry", "sub": False, "bullet": False},
               {"text": "(2) Synthesis", "sub": False, "bullet": False}]
    items = [Item(text=outline[0]["text"], sub=[outline[1]["text"]]),
             Item(text=outline[2]["text"], sub=["(1) Design entry", "(2) Synthesis"])]
    moved, unbulleted, _ = nest_items(items, outline)
    assert unbulleted == 2
    assert [(i.text, i.bullet, i.sub) for i in items] == [
        (outline[0]["text"], True, [outline[1]["text"]]), (outline[2]["text"], True, []),
        ("(1) Design entry", False, []), ("(2) Synthesis", False, [])]
    html = render_slide(SlideSpec(layout="bullets", title="Introduction to CAD tools", items=items), THEME, 6, 25)
    assert check_structure(html, outline)["status"] == "pass"


# Run 58417a618495, slide 7: the plain line sits between two sub-bullets in the source. Moving it
# after all the sub-bullets changed the order (closeness 94%), so it goes back where it was.
def test_a_plain_line_between_sub_bullets_keeps_its_place():
    from pipeline.checks.closeness import closeness
    from pipeline.checks.structure import nest_items
    from pipeline.checks.text_source import visible_segments
    from pipeline.schemas import Item
    outline = [{"text": "Starting point of the design", "sub": False, "bullet": True},
               {"text": "Start with the concept of the circuit", "sub": True, "bullet": True},
               {"text": "(done manually by the designer based on experience and intuition)", "sub": False, "bullet": False},
               {"text": "You need to enter into the CAD system a description of the circuit", "sub": True, "bullet": True},
               {"text": "Two method exist", "sub": False, "bullet": True},
               {"text": "Schematics capture", "sub": True, "bullet": True}]
    items = [Item(text=outline[0]["text"], sub=[outline[1]["text"], outline[2]["text"], outline[3]["text"]]),
             Item(text=outline[4]["text"], sub=[outline[5]["text"]])]
    nest_items(items, outline)
    html = render_slide(SlideSpec(layout="bullets", title="(1) Design entry", items=items), THEME, 7, 25)
    shown = [text for text, _ in visible_segments(html)]
    assert [text for text in shown if text != "(1) Design entry" and "/" not in text] == [p["text"] for p in outline]
    assert check_structure(html, outline)["status"] == "pass"
    assert closeness([p["text"] for p in outline], shown)["order"] == 1.0


# Run 58417a618495, s9f2: the model chose "keep" with a 270 character reason, over the 200 allowed,
# so the figure counted as a failed reading instead of a figure kept on purpose.
def test_a_long_keep_reason_is_cut_not_a_failed_reading():
    from pipeline import diagrams
    reply = ('```json\n{"kind": "keep", "reason": "The figure is a screenshot of a schematic capture software '
             'application containing a logic circuit diagram with custom graphical symbols, wires, and text labels, '
             'which cannot be accurately represented by the standard chart, equation, or flow JSON formats."}\n```')
    spec, problems = diagrams.parse_reply(reply, ["flow"])
    assert spec is not None and spec.kind == "keep" and problems == []
    assert len(spec.reason) <= 200 and spec.reason.endswith("...")


# Run 58417a618495, slide 4: figures were numbered by their exact top edge, and the right figure of
# each row starts 10 pt higher than the left one, so both rows came out swapped on the slide.
def test_figures_in_one_row_are_numbered_left_to_right():
    from pipeline.figures import reading_order
    boxes = {"switches nmos": (304, 72, 672, 251), "symbol nmos": (36, 82, 288, 240),
             "switches pmos": (315, 281, 688, 503), "symbol pmos": (44, 292, 286, 451)}
    ordered = reading_order([(pymupdf.Rect(box), name) for name, box in boxes.items()])
    assert [name for _, name in ordered] == ["symbol nmos", "switches nmos", "symbol pmos", "switches pmos"]


def test_figures_one_under_the_other_stay_top_to_bottom():
    from pipeline.figures import reading_order
    # Slide 9: a small circuit at the top left and a wide screenshot under it, starting further left.
    ordered = reading_order([(pymupdf.Rect(156, 238, 717, 540), "screenshot"), (pymupdf.Rect(6, 76, 288, 234), "circuit")])
    assert [name for _, name in ordered] == ["circuit", "screenshot"]
