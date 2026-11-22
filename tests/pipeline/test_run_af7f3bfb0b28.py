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
