"""Run 186d8aff9725 (EECE 490 C3 - Exploratory Data Analysis, 157 slides, slides mode): 86 failed.

Row 281: the frame lines of the slide layout made the table finder read each slide as a one column
table; 64 slides failed "the table is not shown as a table" and lost their titles.
Row 282: a text box with no fill over a picture counted as covering it, so charts were left out.
Row 283: picture crops took the slide's text, title, footer and logo with them; the corner logo of
section slides was a figure; the same picture placed twice was two figures.
Row 284: code panels beside text or other panels ran off the slide.
"""
import pymupdf

from pipeline import figures, ingest


def _framed_page(doc):
    """A slide like C3: a box around the title, a line under it, body text in a framed area."""
    page = doc.new_page(width=720, height=405)
    page.draw_rect(pymupdf.Rect(25, 12, 695, 57), color=(0, 0, 0), width=0.5)
    page.draw_line(pymupdf.Point(31, 57), pymupdf.Point(469, 57))
    page.draw_rect(pymupdf.Rect(25, 60, 695, 329), color=(0, 0, 0), width=0.5)
    page.insert_text((31, 40), "Statistical Analysis: Distribution Analysis", fontsize=18)
    page.insert_text((31, 90), "Definition: Analyzing the spread and shape of data values.", fontsize=12)
    page.insert_text((31, 110), "A dataset is always taken as a sample from a population.", fontsize=12)
    return page


def test_a_framed_slide_is_not_a_table_but_a_real_table_is(tmp_path):
    doc = pymupdf.open()
    framed = _framed_page(doc)
    assert ingest._pdf_tables(framed) == []
    table = doc.new_page(width=720, height=405)
    cells = [["Key size", "Keys", "Time"], ["32", "4.3e9", "35.8 min"], ["56", "7.2e16", "1142 y"]]
    for r, row in enumerate(cells):
        for c, text in enumerate(row):
            box = pymupdf.Rect(60 + 200 * c, 80 + 30 * r, 260 + 200 * c, 110 + 30 * r)
            table.draw_rect(box, color=(0, 0, 0), width=0.8)
            table.insert_text((box.x0 + 6, box.y0 + 20), text, fontsize=11)
    found = ingest._pdf_tables(table)
    assert len(found) == 1 and found[0]["rows"][0].startswith("Key size | Keys")


def _picture(width=120, height=80, color=(30, 120, 200)):
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.set_rect(pixmap.irect, color)
    return pixmap


def test_a_text_box_with_no_fill_does_not_hide_a_picture():
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_image(pymupdf.Rect(35, 137, 685, 367), pixmap=_picture())
    page.draw_rect(pymupdf.Rect(25, 60, 695, 329), fill=(0, 0, 0), fill_opacity=0, color=None)
    page.insert_text((31, 90), "Note that we will keep the passenger ID", fontsize=12)
    log = page.get_bboxlog()
    rect = page.get_image_rects(page.get_images()[0][0])[0]                 # kept in proportion
    assert figures._covered(log, rect) > 0.5                                   # the old reading
    assert figures._covered(log, rect, figures.see_through(page)) == 0.0


def test_a_corner_logo_is_not_a_figure():
    assert figures._in_corner(pymupdf.Rect(527, 0, 720, 98), pymupdf.Rect(0, 0, 720, 405))
    assert not figures._in_corner(pymupdf.Rect(77, 183, 678, 351), pymupdf.Rect(0, 0, 720, 405))


def test_a_picture_crop_leaves_out_the_slide_text_and_its_empty_border(tmp_path):
    """Slide 8: one picture from under the title to the bottom, white at the top with the slide's
    paragraph drawn over it, its content at the foot. The crop is only the content."""
    from pipeline.schemas import Paragraph, SlideElement, SlideIR
    doc = pymupdf.open()
    for _ in range(3):
        page = doc.new_page(width=720, height=405)
        page.draw_line(pymupdf.Point(31, 57), pymupdf.Point(469, 57))          # the master's line
    page = doc[0]
    white = _picture(600, 360, (255, 255, 255))
    page.insert_image(pymupdf.Rect(56, 45, 664, 405), pixmap=white)
    page.insert_image(pymupdf.Rect(100, 300, 600, 390), pixmap=_picture())   # the content of the picture
    text = "Exploratory Data Analysis is the process of investigating, visualizing and summarizing a dataset."
    page.insert_textbox(pymupdf.Rect(60, 70, 660, 130), text, fontsize=13)
    page.insert_text((31, 40), "Where EDA Comes in", fontsize=18)
    doc.save(tmp_path / "deck.pdf")
    slide = SlideIR(number=1, title="Where EDA Comes in", elements=[
        SlideElement(id="s1e1", kind="text", text=text, paragraphs=[Paragraph(text=text)])])
    others = [SlideIR(number=n) for n in (2, 3)]
    figures.extract(tmp_path / "deck.pdf", [slide, *others], tmp_path)
    # The saved picture is only its content (about 135 x 90), not the whole area with the text over it,
    # which is saved at least 600 px wide.
    (figure,) = slide.figures
    assert figure.width < 300 and figure.height < 200, (figure.width, figure.height)


def test_a_footer_that_nearly_matches_the_running_one_is_a_footer_too():
    """Row 285: "ECE 490: ..." on the section slides and "EECE 490: Introduction to ML 52" (footer and
    page number as one line, which became slide 52's title) were not taken for the deck's footer."""
    running = {ingest.running_key("EECE 490: Introduction to ML")}
    assert ingest.is_running(ingest.running_key("ECE 490: Introduction to ML"), running)
    assert ingest.is_running(ingest.running_key("EECE 490: Introduction to ML 52"), running)
    assert not ingest.is_running(ingest.running_key("Introduction to Machine Learning"), running)
    assert not ingest.is_running("ml", {"ml #"})                               # too short to judge
