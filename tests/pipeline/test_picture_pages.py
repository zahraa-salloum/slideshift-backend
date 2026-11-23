"""Row 315: a PDF whose every page is one picture of the slide (EECE 490 C2, made by ReportLab) had no
text and no figures: the checks had nothing to compare with and the lecture showed none of its pictures.
Its pages are marked at upload and read (OCR and figures) at the first run, then kept."""
import pymupdf

from pipeline import scanned
from pipeline.ocr import Line
from pipeline.schemas import SlideIR


def _picture_pdf(path, pages: int = 1) -> None:
    doc = pymupdf.open()
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 160, 90), False)
    pixmap.set_rect(pixmap.irect, (255, 255, 255))
    for _ in range(pages):
        page = doc.new_page(width=960, height=540)
        page.insert_image(page.rect, pixmap=pixmap)
    doc.save(path)


def test_a_page_that_is_one_picture_is_marked(tmp_path):
    _picture_pdf(tmp_path / "deck.pdf", 2)
    slides = [SlideIR(number=1), SlideIR(number=2)]
    assert scanned.mark(tmp_path / "deck.pdf", slides) == [1, 2] and slides[0].picture_page
    assert "pictures only" in scanned.deck_note([1, 2], 2)


def _line(text: str, box: tuple) -> Line:
    return Line(text=text, box=pymupdf.Rect(box), confidence=0.98)


def test_the_title_text_and_figures_are_built_from_what_was_read(tmp_path):
    _picture_pdf(tmp_path / "deck.pdf")
    page = pymupdf.open(tmp_path / "deck.pdf")[0]
    slide = SlideIR(number=7, picture_page=True)
    lines = [_line("Numerical Representation of Text", (42, 31, 643, 57)),
             _line("Python implementation of word level tokenization.", (41, 91, 402, 115)),
             _line("import nltk", (471, 120, 541, 135))]                     # inside the code picture
    scanned._build(slide, page, lines, [pymupdf.Rect(468, 84, 950, 530)], tmp_path)
    assert slide.title == "Numerical Representation of Text"
    assert [element.text for element in slide.elements if element.kind == "text"] == [
        "Python implementation of word level tokenization."]
    (figure,) = slide.figures
    assert figure.id == "s7f1" and (tmp_path / figure.file).exists()


def test_a_section_slide_is_its_title(tmp_path):
    _picture_pdf(tmp_path / "deck.pdf")
    page = pymupdf.open(tmp_path / "deck.pdf")[0]
    slide = SlideIR(number=98, picture_page=True)
    scanned._build(slide, page, [_line("Code Reference", (299, 221, 664, 263))], [], tmp_path)
    assert slide.title == "Code Reference"
