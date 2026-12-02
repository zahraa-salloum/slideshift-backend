from tests.pipeline import LAB_SAMPLES

USES_LAB_SAMPLES = True
"""The "auto" slide input: a fixed rule decides per slide whether the model also sees the image.

Text, or text with figures: text only (figures are placed by id, the model need not see them),
unless the text is short (under 120 characters): a title and an equation or diagram picture, which
the model also sees so it does not make up what is in it (pipeline.slide_input).
No text, such as a scanned slide: the image. Drawn shapes, such as a diagram built from
PowerPoint shapes or a table drawn with lines: text and image.
"""
from pathlib import Path

import pymupdf
import pytest

from pipeline import figures, knobs as knob_defs, pipeline
from pipeline.ingest import _pdf_slide
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR

SAMPLE = LAB_SAMPLES / "ch01_images.pdf"
TEXT = [SlideElement(id="a", kind="title", text="Attacks"), SlideElement(id="b", kind="text", text="Passive and active")]


@pytest.mark.parametrize("slide, expected", [
    (SlideIR(number=1, elements=TEXT), "text"),
    (SlideIR(number=2, elements=TEXT, figures=[Figure(id="s2f1", file="f.png", width=800, height=400)]), "both"),
    (SlideIR(number=6, elements=TEXT + [SlideElement(id="c", kind="text", text="A passive attack only reads "
                                                     "the traffic; an active one changes it, replays it or "
                                                     "blocks it, so it is easier to notice.")],
             figures=[Figure(id="s6f1", file="f.png", width=800, height=400)]), "text"),
    (SlideIR(number=3, elements=[]), "image"),
    (SlideIR(number=4, elements=TEXT, shapes=pipeline.SHAPES_FOR_IMAGE), "both"),
    (SlideIR(number=5, elements=TEXT, shapes=pipeline.SHAPES_FOR_IMAGE - 1), "text"),
])
def test_the_auto_rule(slide, expected):
    assert pipeline.slide_input(slide, "auto") == expected


def test_the_other_settings_are_not_changed_by_the_rule():
    scanned = SlideIR(number=1, elements=[])
    assert [pipeline.slide_input(scanned, mode) for mode in ("text", "image", "both")] == ["text", "image", "both"]


def test_a_diagram_drawn_with_shapes_is_detected_and_bullet_marks_are_not(tmp_path):
    doc = pymupdf.open()
    diagram = doc.new_page(width=720, height=540)
    diagram.draw_rect(pymupdf.Rect(0, 0, 720, 540), fill=(1, 1, 1))                 # background, not counted
    for x in (60, 300, 540):
        diagram.draw_rect(pymupdf.Rect(x, 200, x + 120, 280), color=(0, 0, 0))     # three boxes
    for x in (180, 420):
        diagram.draw_line(pymupdf.Point(x, 240), pymupdf.Point(x + 120, 240))      # two arrows between them
    bullets = doc.new_page(width=720, height=540)
    for y in range(100, 400, 50):
        bullets.draw_rect(pymupdf.Rect(60, y, 68, y + 8), fill=(0.8, 0, 0))         # six square bullet marks
    path = tmp_path / "shapes.pdf"
    doc.save(path)
    with pymupdf.open(path) as made:
        assert figures.count_shapes(made[0]) == 5
        assert figures.count_shapes(made[1]) == 0


def test_slides_with_chart_pictures_are_sent_as_text_only(tmp_path):
    # Slides 18 to 21 of a real lecture: two charts, a text slide and a title with a chart.
    # The charts are pictures, so auto sends no slide image at all.
    with pymupdf.open(SAMPLE) as doc:
        slides = [_pdf_slide(page, index + 1) for index, page in enumerate(doc)]
    figures.extract(SAMPLE, slides, tmp_path)
    assert [slide.shapes for slide in slides] == [0, 0, 0, 0]
    deck = Deck(id="x", name="x", kind="pdf", slides=slides)
    text, images = pipeline.slides_block(deck, slides, knob_defs.validate({"output_mode": "lesson", "input_mode": "auto"}))
    assert images == [] and "Image 1 attached" not in text


def test_only_the_scanned_and_diagram_slides_get_an_image(monkeypatch):
    monkeypatch.setattr(pipeline, "_slide_image", lambda deck, slide, width: b"png of slide %d" % slide.number)
    slides = [SlideIR(number=1, elements=TEXT), SlideIR(number=2, elements=[]),
              SlideIR(number=3, elements=TEXT, shapes=12)]
    deck = Deck(id="x", name="x", kind="pdf", slides=slides)
    text, images = pipeline.slides_block(deck, slides, knob_defs.validate({"input_mode": "auto"}))
    assert images == [b"png of slide 2", b"png of slide 3"]
    assert "(Image 1 attached to this message shows this slide.)" in text
    assert text.count("Passive and active") == 2                     # text kept for slides 1 and 3
