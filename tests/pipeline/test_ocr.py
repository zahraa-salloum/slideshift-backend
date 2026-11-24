"""Text in pictures (OCR, ocr.py). CENG415 ch1 slide 23 is a scanned question with no text of its own:
the model read it from the picture and nothing could check its reading (row 186). A slide with text
can also hold a picture of text, which the model may show or write out (row 187)."""
import pymupdf

from pipeline import figures, ocr, pipeline
from pipeline.schemas import Figure, Paragraph, SlideElement, SlideIR


def _line(text: str, x: float, y: float, confidence: float = 0.98) -> ocr.Line:
    return ocr.Line(text=text, box=pymupdf.Rect(x, y, x + 300, y + 12), confidence=confidence)


def test_lines_become_paragraphs():
    lines = [_line("Consider the two scenarios below:", 40, 100),
             _line("• A circuit-switching scenario with Ncs users, each one needing", 60, 120),
             _line("a bandwidth of 20 Mbps", 60, 134),
             _line("users", 400, 150),                                    # a label inside the picture
             _line("a. When circuit switching is used, what is the maximum?", 40, 170)]
    assert ocr.paragraphs(lines) == [
        Paragraph(text="Consider the two scenarios below:"),
        Paragraph(text="A circuit-switching scenario with Ncs users, each one needing a bandwidth of 20 Mbps",
                  bullet=True),
        Paragraph(text="a. When circuit switching is used, what is the maximum?")]


def test_only_sentences_read_surely_stand_in_for_a_picture():
    prose = [_line("This question requires a little background in probability and the solutions", 0, 0)]
    console = [_line("1 5 ms 4 ms 5 ms 192.168.1.1 ix-1-2.tcore1.net [80.231.21]", 0, 0),
               _line("Tracing route to www.umontreal.ca [i32.2@4.8.32] over 3e hops", 0, 20)]
    assert ocr._reads_as_text(prose)
    assert not ocr._reads_as_text(console)
    assert not ocr._reads_as_text([_line(prose[0].text, 0, 0, confidence=0.9)])


def _picture_of_text(path, with_slide_text: bool, page_sized: bool = False) -> SlideIR:
    """A slide whose content is a picture of a paragraph, made by rendering text to an image.
    `page_sized`: the picture covers most of the slide, as a scanned page does (row 330)."""
    words = ["The network core moves packets from the source to the destination one hop at a time.",
             "Each router stores the whole packet and then forwards it on the next link.",
             "A packet waits in the queue of the router when the link is busy with others.",
             "When the queue is full, the packet arriving next is dropped and lost for good."]
    lines = words * 3 if page_sized else words
    box = [60, 60, 660, 480] if page_sized else [60, 150, 660, 310]
    source = pymupdf.open()
    page = source.new_page(width=600, height=box[3] - box[1])
    for row, text in enumerate(lines):
        page.insert_text((20, 34 + 32 * row), text, fontsize=14)
    picture = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    doc = pymupdf.open()
    slide_page = doc.new_page(width=720, height=540)
    slide_page.insert_image(pymupdf.Rect(*box), stream=picture)
    doc.save(path)
    elements = [SlideElement(id="s1e1", kind="text", text="Store and forward",
                             paragraphs=[Paragraph(text="Store and forward", bullet=True)])] if with_slide_text else []
    return SlideIR(number=7, elements=elements,
                   figures=[Figure(id="s7f1", file="f.png", width=1200, height=2 * (box[3] - box[1]), box=box)])


def test_a_scanned_slide_gets_its_text_from_the_picture(tmp_path):
    slide = _picture_of_text(tmp_path / "scan.pdf", with_slide_text=False, page_sized=True)
    notes = ocr.read_slides(tmp_path / "scan.pdf", [slide])
    texts = " ".join(slide.source_texts(False))
    assert "network core moves packets" in texts and "next link" in texts
    assert all(element.from_picture and not element.figure for element in slide.elements)
    assert slide.figures[0].scan                                    # showing the picture is optional
    assert notes and "slide 7" in notes[0]
    assert pipeline.slide_input(slide, "auto") == "both"            # the model also sees the slide
    assert slide.outline() == []                                    # no bullet levels judged


def test_a_picture_of_text_beside_slide_text_is_shown_or_written(tmp_path):
    slide = _picture_of_text(tmp_path / "beside.pdf", with_slide_text=True)
    ocr.read_slides(tmp_path / "beside.pdf", [slide])
    written = [element for element in slide.elements if element.figure == "s7f1"]
    assert written and written[0].from_picture
    assert "s7f1 is a picture of text" in figures.prompt_line(slide)
    assert "network core" not in " ".join(slide.source_texts(False, {"s7f1"}))     # the picture is shown
    assert "network core" in " ".join(slide.source_texts(False))                    # its text is written
    assert figures.check_figures([], [slide], html="<p>Store and forward</p>")["status"] == "pass"


def test_a_picture_of_text_the_slide_already_has_is_no_figure(tmp_path):
    """Row 203: CENG415 ch3 slide 8 had "Extending the host to host delivery service ..." as a text box and,
    over it, as a picture. The picture was kept as a figure and the line showed twice."""
    slide = _picture_of_text(tmp_path / "twice.pdf", with_slide_text=True)
    text = ("The network core moves packets from the source to the destination one hop at a time. "
            "Each router stores the whole packet and then forwards it on the next link. "
            "A packet waits in the queue of the router when the link is busy with others. "
            "When the queue is full, the packet arriving next is dropped and lost for good.")
    slide.elements.append(SlideElement(id="s7e2", kind="text", text=text, paragraphs=[Paragraph(text=text)]))
    ocr.read_slides(tmp_path / "twice.pdf", [slide])
    assert slide.figures == []
    assert not any(element.from_picture for element in slide.elements)
