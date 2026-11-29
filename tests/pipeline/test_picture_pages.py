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
    assert scanned.deck_note([1, 2], 2).startswith("Every slide of this PDF is a picture only")
    assert scanned.deck_note([1, 2], 4).startswith("2 of 4 slides of this PDF are pictures only")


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


def test_labels_side_by_side_stay_apart():
    """Row 316: "Video Data" and "Tabular Data", in cards side by side, were read as one line."""
    rows = scanned._rows([_line("Video Data", (60, 200, 150, 216)), _line("Tabular Data", (400, 200, 500, 216)),
                          _line("Python implementation of", (41, 91, 260, 115)),
                          _line("word level tokenization.", (266, 91, 402, 115))])
    assert [row.text for row in rows] == ["Python implementation of word level tokenization.", "Video Data",
                                          "Tabular Data"]


def test_the_decks_thank_you_read_from_its_picture_is_left_out(monkeypatch, tmp_path):
    """Row 316: slide 117 "Thank You" had no text when the run began, so the lecture had two."""
    from pipeline import pipeline
    from pipeline.schemas import SlideElement

    slides = [SlideIR(number=1, elements=[SlideElement(id="a", kind="text", text="Data")]),
              SlideIR(number=2, picture_page=True)]
    assert pipeline.without_closing(slides, [1, 2]) == [1, 2]              # unread: kept, as at run start
    slides[1].title = "Thank You"
    slides[1].elements = [SlideElement(id="t", kind="title", text="Thank You", from_picture=True)]
    assert pipeline.without_closing(slides, [1, 2]) == [1]                 # read: left out
