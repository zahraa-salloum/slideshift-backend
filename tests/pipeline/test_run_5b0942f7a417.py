"""Run 5b0942f7a417: CENG415 chapter 3 uploaded again as slides (83 slides), 8 slides failed, and lecture
run 1df7a6b52c4e of the same deck.

Row 207: drawn diagrams kept their labels as slide text. The state diagram of slide 28 and the timing
diagram of slide 34 were refused, as "sndpkt = make_pkt(0, data, checksum)" and "t = L / R" counted as
too many words for a label. The rotated arrows of slides 50 and 60 ("Seq=92, 8 bytes data", "FIN") are
not text in the PDF, so they were never labels; slide 60 lost them when it showed the diagram.
Row 208: a two column slide with nothing in its right column showed an empty card (slide 17).
"""
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.util import Emu, Inches

from pipeline import figures, ingest
from pipeline.render import render_slide
from pipeline.schemas import Paragraph, SlideElement, SlideIR, SlideSpec, Theme


def test_a_name_of_code_is_one_word_and_a_lone_symbol_is_none():
    assert figures._label_words("sndpkt = make_pkt(0, data, checksum)") == 4
    assert figures._label_words("last packet bit transmitted, t = L / R") == 4
    assert figures._is_label("sndpkt = make_pkt(0, data, checksum) udt_send(sndpkt) start_timer",
                             ["sndpkt = make_pkt(0, data, checksum)", "udt_send(sndpkt)", "start_timer"], set())
    assert figures._is_label("first packet bit transmitted, t = 0", ["first packet bit transmitted, t = 0"], set())
    assert not figures._is_label("Window: Number of pkts that can be sent before waiting for ACK",
                                 ["Window: Number of pkts that can be sent before waiting for ACK"], set())


def test_a_text_box_in_a_group_is_placed_on_the_slide(tmp_path):
    """The boxes of a group are in the group's own coordinates: read as slide places, every text box of
    slide 60 sat in the top left corner."""
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(Emu(100), Emu(100), Emu(200), Emu(100)).text_frame.text = "Seq=92, 8 bytes data"
    xfrm = group._element.xpath("./p:grpSpPr/a:xfrm")[0]
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for name, values in (("off", {"x": str(Inches(5)), "y": str(Inches(3))}),
                         ("ext", {"cx": str(Inches(2)), "cy": str(Inches(2))}),
                         ("chOff", {"x": "0", "y": "0"}), ("chExt", {"cx": "1000", "cy": "1000"})):
        part = xfrm.find(ns + name)
        for key, value in values.items():
            part.set(key, value)
    deck.save(tmp_path / "group.pptx")
    slides, _ = ingest._pptx_slides(tmp_path / "group.pptx")
    place = slides[0].elements[0].place
    width, height = deck.slide_width, deck.slide_height
    assert abs(place[0] - (Inches(5) + 0.1 * Inches(2)) / width) < 0.001          # 100 of 1000 across 2 in
    assert abs(place[1] - (Inches(3) + 0.1 * Inches(2)) / height) < 0.001


def _timeline() -> tuple[pymupdf.Page, SlideIR]:
    """Slide 50: bullets that use the words FIN and ACK, and beside them a drawn timeline whose arrow
    labels are not text in the PDF (PowerPoint drew them rotated, as shapes)."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((20, 160), "Client end system sends TCP FIN", fontsize=14)
    page.insert_text((20, 200), "Server receives FIN, replies with ACK", fontsize=14)
    for x in (450, 650):
        page.draw_line(pymupdf.Point(x, 120), pymupdf.Point(x, 420))
    for y in (140, 220, 300):
        page.draw_line(pymupdf.Point(450, y), pymupdf.Point(650, y + 40))
    page.insert_text((470, 115), "client", fontsize=14)
    page.insert_text((600, 115), "server", fontsize=14)

    def box(text: str, left: float, top: float, right: float, bottom: float) -> SlideElement:
        return SlideElement(id="x", kind="text", text=text, paragraphs=[Paragraph(text=text)],
                            place=[left / 720, top / 540, right / 720, bottom / 540])

    slide = SlideIR(number=50, title="TCP connection management", elements=[
        SlideElement(id="s50e1", kind="text", text="Client end system sends TCP FIN\nServer receives FIN, replies with ACK",
                     paragraphs=[Paragraph(text="Client end system sends TCP FIN", bullet=True),
                                 Paragraph(text="Server receives FIN, replies with ACK", bullet=True)]),
        box("FIN", 540, 150, 580, 170), box("ACK", 540, 240, 580, 260), box("client", 470, 100, 520, 118)])
    return page, slide


def test_a_label_drawn_as_shapes_inside_a_diagram_is_one_of_its_labels():
    page, slide = _timeline()
    area = pymupdf.Rect(440, 95, 660, 425)
    # "FIN" and "ACK" are in the bullets too, but not as text inside the diagram. "client" is text there,
    # so the PDF already gives it as a label.
    assert figures.unseen_labels(slide, page, area) == ["FIN", "ACK"]
    assert figures.unseen_labels(slide, page, pymupdf.Rect(0, 300, 300, 540)) == []        # not inside


def test_an_empty_column_is_not_drawn():
    spec = SlideSpec.model_validate({"layout": "two_column", "title": "UDP format",
                                     "left": {"heading": "", "items": ["Sender:", "Receiver:"]},
                                     "right": {"heading": "", "items": []}})
    html = render_slide(spec, Theme(), 17, 83, 1.0, 14, {})
    assert html.count('class="col"') == 1 and 'grid-template-columns:1fr' in html
    both = spec.model_copy(update={"right": spec.left})
    assert render_slide(both, Theme(), 17, 83, 1.0, 14, {}).count('class="col"') == 2
