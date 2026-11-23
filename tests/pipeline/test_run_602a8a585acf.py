"""Run 602a8a585acf (EECE 490 C1, interactive lecture).

Row 309: slide 4 lays "One main project throughout the semester" in 50 pt over its faded grading
table (an animation step). The table finder cut those words into the cells, so the table was read as
"Ho | meworks On | e15 %main p | roject semester" and its text was lost.
"""
import pymupdf

from pipeline import ingest

ROWS = [("Homeworks", "15%"), ("Hackathon", "10%"), ("Quizzes", "20%"), ("Project", "40%"), ("Final", "15%")]


def _grading(overlay: bool) -> pymupdf.Page:
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    for index, (name, share) in enumerate(ROWS):
        top = 122 + 40 * index
        for x0, x1 in ((31, 228), (228, 425)):
            page.draw_rect(pymupdf.Rect(x0, top, x1, top + 40), color=(0.7, 0.7, 0.7), width=0.7)
        page.insert_text((37, top + 26), name, fontsize=20, color=(0.85, 0.85, 0.85))
        page.insert_text((235, top + 26), share, fontsize=20, color=(0.85, 0.85, 0.85))
    if overlay:
        page.insert_text((156, 175), "One main project", fontsize=50, color=(1, 0, 0))
        page.insert_text((66, 235), "throughout the semester", fontsize=50, color=(1, 0, 0))
    return page


def test_big_text_laid_over_a_table_is_not_read_into_its_cells():
    expected = [f"{name} | {share}" for name, share in ROWS]
    assert ingest._pdf_tables(_grading(overlay=False))[0]["rows"] == expected
    (table,) = ingest._pdf_tables(_grading(overlay=True))
    assert table["rows"] == expected


def test_shapes_that_do_not_show_are_no_uncut_diagram():
    """Row 310: slides 50 to 54 (photos and a paragraph) were "a diagram drawn with shapes that could not
    be cut out" for the master's empty text boxes, the white box behind each line of text and the bar
    on every slide. Red connector lines drawn over a screenshot (C3 slide 32) still count."""
    from collections import Counter

    from pipeline import figures

    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.draw_rect(pymupdf.Rect(9, 367, 163, 398), fill=(0, 0, 0), fill_opacity=0, color=None)   # empty box
    for top in (70, 92, 114, 136):
        page.draw_rect(pymupdf.Rect(26, top, 680, top + 18), fill=(1, 1, 1), color=None)    # behind a line
        page.draw_rect(pymupdf.Rect(26, top, 680, top + 18), fill=(0, 0, 0), fill_opacity=0, color=None)
    assert figures.loose_shapes(page, [], Counter(), 1) == 0
    for top in (150, 190, 230, 270, 310, 350):
        page.draw_line(pymupdf.Point(200, top), pymupdf.Point(290, top), color=(0.8, 0, 0), width=1)
    assert figures.loose_shapes(page, [], Counter(), 1) >= figures.LOOSE_SHAPES_WARN
