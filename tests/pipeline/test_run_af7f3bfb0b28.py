"""Run af7f3bfb0b28 (EECE 490 C3 - Exploratory Data Analysis, 157 slides, slides mode).

Row 291: the slide master's empty footer boxes (fill opacity 0) and the footer text counted as a
footer band, so most pictures lost their foot ("Understanding Numerical" without "Characteristics");
slide 76, one image built from three cropped copies, showed it three times.
Row 292: the deck's own "Thank you" slide and the course's Thank you made two.
"""
import pymupdf

from pipeline import figures, pipeline
from pipeline.schemas import SlideElement, SlideIR


def test_an_empty_footer_box_and_the_footer_text_do_not_cut_a_picture():
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page(width=720, height=405)
        page.draw_line(pymupdf.Point(31, 57), pymupdf.Point(469, 57))            # the master's line
        page.draw_rect(pymupdf.Rect(9, 367, 163, 398), fill=(0, 0, 0), fill_opacity=0, color=None)
        page.insert_text((16, 388), "EECE 490: Introduction to ML", fontsize=8)
        page.insert_text((692, 388), str(number + 1), fontsize=8)
    top, bottom = figures._bands(doc[0], figures.repeated_drawings(doc), doc.page_count, "")
    assert bottom == 405 and 56 < top < 58


def test_a_seen_footer_shape_still_cuts():
    assert figures._visible({"fill": (0.5, 0, 0.2), "fill_opacity": 1.0, "color": None})
    assert figures._visible({"fill": None, "color": (0, 0, 0), "stroke_opacity": 1.0})
    assert not figures._visible({"fill": (0, 0, 0), "fill_opacity": 0.0, "color": None})


def test_pictures_laid_over_each_other_are_one_figure():
    slide76 = [(pymupdf.Rect(41, 58, 670, 405), 900), (pymupdf.Rect(11, 0, 639, 364), 800),
               (pymupdf.Rect(85, 0, 714, 363), 700)]
    assert figures._join_stacked(slide76) == [(pymupdf.Rect(11, 0, 714, 405), 900)]
    side_by_side = [(pymupdf.Rect(19, 70, 368, 374), 600), (pymupdf.Rect(341, 133, 731, 312), 600)]
    assert figures._join_stacked(side_by_side) == side_by_side


def _slide(number: int, title: str, text: str = "") -> SlideIR:
    elements = [SlideElement(id=f"s{number}e1", kind="text", text=text)] if text else []
    return SlideIR(number=number, title=title, elements=elements)


def test_the_decks_own_thank_you_is_left_out_when_the_course_adds_one():
    slides = [_slide(1, "Intro", "Data"), _slide(2, "Summary", "Thank you for the course data"),
              _slide(3, "Thank you"), _slide(4, "Thank You!", "Any questions?")]
    assert pipeline.without_closing(slides, [1, 2, 3, 4]) == [1, 2]
    # A last slide with other words, or a figure, stays; so does a deck of one slide.
    assert pipeline.without_closing(slides, [1, 2]) == [1, 2]
    assert pipeline.without_closing(slides, [3]) == [3]
    questions = [_slide(1, "Intro", "Data"), _slide(2, "Questions?")]
    assert pipeline.without_closing(questions, [1, 2]) == [1, 2]


def test_the_deck_footer_is_no_label_of_a_diagram():
    """Row 293: "EECE 490: Introduction to ML" joined the arrows and labels of slide 116 and was cut
    out with them."""
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page(width=720, height=405)
        page.insert_text((16, 388), "EECE 490: Introduction to ML", fontsize=8)
        page.insert_text((692, 388), str(number + 1), fontsize=8)
    page = doc[0]
    for y in (230, 260, 290, 320, 350, 374):
        page.draw_line(pymupdf.Point(60, y), pymupdf.Point(400, y), width=2)
        page.draw_rect(pymupdf.Rect(60, y - 12, 140, y - 2), color=(0, 0, 0), width=1)
    page.insert_text((404, 264), "Class", fontsize=11)
    running = figures.running_texts(doc)
    areas = figures.drawn_areas(page, figures.repeated_drawings(doc), doc.page_count, "", [], running)
    assert areas and all("EECE 490: Introduction to ML" not in labels for _, labels, _ in areas)
    assert all(rect.y1 < 378 for rect, _, _ in areas)


def test_the_course_thank_you_counts_in_the_slide_total():
    """Row 294 (run 859a9ad9dd7f): 156 slides read "1 / 156" to "156 / 156", then the Thank you
    was slide 157."""
    shown, total = pipeline.footer_numbers(list(range(1, 157)), closing=True)
    assert shown[1] == 1 and shown[156] == 156 and total == 157
    from pipeline import edits
    assert edits.template_numbers([1, 2, 3], {2}, True) == ({1: 1, 3: 2}, 3)
    assert pipeline.footer_numbers([1, 2, 3]) == ({1: 1, 2: 2, 3: 3}, 3)


def test_a_rebuilt_diagram_stays_in_its_row_and_off_the_footer():
    """Row 295 (run 859a9ad9dd7f slide 30): a rebuilt code panel kept the diagram's 16 px top margin
    on top of its row's full height, so its frame ran onto the course footer, and the layout check,
    which compared only text and pictures, passed it."""
    import pytest
    from pipeline.checks import LayoutChecker
    from pipeline.checks.layout import check_layout
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec, Theme

    spec = SlideSpec.model_validate({"layout": "figure", "title": "Handling Missing Values",
                                     "text": "3. Embarked: the port may depend on Pclass.", "figures": ["s30f1"]})
    panel = ('<figure class="fig diagram" data-figure="s30f1" style="border:2px solid red">'
             '<div style="height:2000px;max-height:100%"></div></figure>')
    picture = {"s30f1": {"src": "data:image/png;base64,AA", "alt": "code", "width": 800, "height": 400}}
    html = render_slide(spec, Theme(), 30, 156, figures=picture, footer="EENG490 · Chapter 3 - V3")
    from pipeline.diagram_render import CSS as DIAGRAM_CSS
    rule = next(line for line in DIAGRAM_CSS.splitlines() if line.startswith(".figs .fig.diagram"))
    html = html.replace("</style>", ".diagram{margin:16px 0 0}" + rule + "</style>", 1)   # diagram_render's rules
    start = html.index('<figure class="fig"')
    html = html[:start] + panel + html[html.index('</figure>', start) + len('</figure>'):]
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html, 14)
        assert check_layout(data, [])["status"] == "pass"
        # Before the fix. The figure row now ends 30 px above the footer (656 and 686 px), so the old
        # 16 px push no longer reaches it: pushed far enough that it does, the check must still see it.
        pushed = html.replace(rule, "", 1).replace(".diagram{margin:16px 0 0}", ".diagram{margin:48px 0 0}", 1)
        data, _, _ = browser.measure(pushed, 14)
        found = check_layout(data, [])
        assert found["status"] == "fail" and "foot-course" in str(found["findings"])
