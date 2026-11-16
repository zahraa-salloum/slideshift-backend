"""Row 173: a page number typed as a text box on a few slides only ("27" on slide 30 of CENG415 ch1,
7 of 51 slides) is left out at upload, like the running footer. A number elsewhere on the slide stays."""
import pymupdf
from pptx import Presentation
from pptx.util import Pt

from pipeline import ingest


def test_a_typed_page_number_in_a_pptx_is_left_out(tmp_path):
    deck = Presentation()
    slide_height = deck.slide_height
    for number in range(1, 6):
        slide = deck.slides.add_slide(deck.slide_layouts[5])          # title only
        slide.shapes.title.text = f"Topic {number}"
        body = slide.shapes.add_textbox(Pt(40), Pt(150), Pt(500), Pt(60))
        body.text_frame.text = "A: 62 minutes"
        if number == 2:                                               # one slide only, so not a running footer
            corner = slide.shapes.add_textbox(Pt(650), slide_height - Pt(40), Pt(40), Pt(20))
            corner.text_frame.text = "27"
            middle = slide.shapes.add_textbox(Pt(300), Pt(250), Pt(40), Pt(30))
            middle.text_frame.text = "62"
    path = tmp_path / "deck.pptx"
    deck.save(path)
    slides, left_out = ingest._pptx_slides(path)
    texts = slides[1].source_texts(False)
    assert "27" not in texts and "27" in left_out
    assert "62" in texts and "A: 62 minutes" in texts


def test_a_typed_page_number_in_a_pdf_is_left_out():
    doc = pymupdf.open()
    for number in range(1, 6):
        page = doc.new_page(width=720, height=540)
        page.insert_text((60, 60), f"Topic {number}", fontsize=32)
        page.insert_text((60, 200), "A: 62 minutes", fontsize=20)
        if number == 2:
            page.insert_text((680, 530), "27", fontsize=12)
            page.insert_text((300, 300), "62", fontsize=20)
    slides, left_out = ingest._pdf_slides(doc)
    texts = slides[1].source_texts(False)
    assert "27" not in texts and "27" in left_out
    assert "62" in texts
