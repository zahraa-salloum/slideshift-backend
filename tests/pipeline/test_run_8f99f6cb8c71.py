"""Run 8f99f6cb8c71: CENG415 chapter 3 as slides (83 slides, 7 of them hidden), 15 slides failed.

Row 200: LibreOffice and PowerPoint leave hidden slides out of the PDF, so the PDF had 76 pages for 83
slides. From slide 19 on, every slide was given the picture, figures and screen text of a later slide:
slide 39 "Go-back-N" showed the "Selective repeat" diagram, and its labels were added as bullets.
Row 202: drawn diagrams on slides 8 and 14 were refused, and their labels left as slide text.
Row 204: a footnote that starts with a star in the source failed as a leftover bullet mark.
"""
import zipfile
from collections import Counter
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.util import Inches

from pipeline import figures, ingest
from pipeline.checks.structure import check_structure


def _deck(path: Path, hidden: set[int]) -> Path:
    deck = Presentation()
    for number in range(1, 5):
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = f"Slide {number}"
        slide.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1)).text_frame.text = f"Body {number}"
        if number in hidden:
            slide._element.set("show", "0")
    deck.save(path)
    return path


def _hidden_in(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        return sorted(name for name in archive.namelist()
                      if name.startswith("ppt/slides/slide") and b'show="0"' in archive.read(name))


def test_hidden_slides_are_shown_in_the_copy_that_is_turned_into_a_pdf(tmp_path):
    source = _deck(tmp_path / "source.pptx", {2, 3})
    copy = ingest._shown_copy(source, tmp_path)
    assert copy != source
    assert _hidden_in(copy) == []
    assert _hidden_in(source) == ["ppt/slides/slide2.xml", "ppt/slides/slide3.xml"]   # the upload is kept
    assert len(Presentation(copy).slides) == 4


def test_a_deck_with_no_hidden_slide_is_converted_as_it_is(tmp_path):
    source = _deck(tmp_path / "source.pptx", set())
    assert ingest._shown_copy(source, tmp_path) == source


def test_the_copy_is_converted_and_then_removed(tmp_path, monkeypatch):
    source = _deck(tmp_path / "source.pptx", {2})
    seen: list[Path] = []

    def convert(pptx: Path, pdf: Path) -> str:
        seen.append(pptx)
        assert _hidden_in(pptx) == []
        return ""

    monkeypatch.setattr(ingest, "_convert", convert)
    assert ingest._pptx_to_pdf(source, tmp_path / "converted.pdf") == ""
    assert seen and seen[0] != source and not seen[0].exists()


def test_pages_that_do_not_match_the_slides_give_no_pictures(tmp_path, monkeypatch):
    """Pictures of the wrong slides are worse than none."""
    source = _deck(tmp_path / "source.pptx", {2})

    def short_pdf(pptx: Path, pdf: Path) -> str:
        import pymupdf
        doc = pymupdf.open()
        for _ in range(3):
            doc.new_page()
        doc.save(pdf)
        return ""

    monkeypatch.setattr(ingest, "_pptx_to_pdf", short_pdf)
    deck = ingest.ingest(source, "d1", "source.pptx")
    assert all(not slide.image for slide in deck.slides)
    assert not any(slide.figures for slide in deck.slides)
    assert any("4 slides but the PDF made from it has 3 pages" in warning for warning in deck.warnings)


def _stacks_under_framed_text() -> pymupdf.Page:
    """CENG415 ch3 slide 8: two framed paragraphs, a legend, and three stacks of layers under them."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((60, 60), "Multiplexing / Demultiplexing", fontsize=28)
    for x in (40, 380):
        page.draw_rect(pymupdf.Rect(x, 150, x + 300, 290), color=(1, 0, 0))
        page.insert_textbox(pymupdf.Rect(x + 8, 160, x + 292, 285),
                            "gathering data from multiple sockets and enveloping data with a header that "
                            "is later used for demultiplexing at the host", fontsize=14)
    page.insert_text((440, 304), "= process = socket", fontsize=14)
    for x in (60, 300, 540):
        for row in range(5):
            page.draw_rect(pymupdf.Rect(x, 316 + 38 * row, x + 140, 354 + 38 * row), color=(0, 0, 0))
        page.insert_text((x + 6, 340), "application", fontsize=14)
    return page


def test_a_legend_between_a_diagram_and_framed_text_does_not_lose_the_diagram():
    """Row 202: the legend touched the stacks and the frames, the joined box took in the paragraphs, and
    the diagram was refused; its 23 labels were left as slide text."""
    page = _stacks_under_framed_text()
    found = figures.drawn_areas(page, Counter(), 1, "Multiplexing / Demultiplexing")
    assert len(found) == 1
    area, labels, _ = found[0]
    assert 270 < area.y0 < 290 and area.y1 >= 500 and area.x1 >= 680        # the legend and every stack
    assert labels == ["= process = socket", "application application application"]


def test_a_star_explained_with_an_equals_sign_is_a_label_not_a_bullet():
    """Row 202: '* = "any"' beside "SP: *" on slide 14 was taken for a bullet inside the diagram."""
    assert figures._is_label('* = "any"', ['* = "any"'], set())
    assert not figures._is_label("* Server is listening on socket", ["* Server is listening on socket"], set())


def test_a_footnote_star_of_the_source_is_not_a_leftover_bullet_mark():
    """Row 204: slide 72 failed for "* MSS = maximum segment size ...", which starts with a star in the source."""
    outline = [{"text": "When connection begins, CongWin = 1 MSS*", "sub": False, "bullet": True},
               {"text": "* MSS = maximum segment size (e.g., 1420 bytes) specified as a TCP option",
                "sub": False, "bullet": False}]
    html = ("<ul><li>When connection begins, CongWin = 1 MSS*</li></ul>"
            "<p>* MSS = maximum segment size (e.g., 1420 bytes) specified as a TCP option</p>")
    assert check_structure(html, outline)["status"] == "pass"
    leftover = "<ul><li>* When connection begins, CongWin = 1 MSS*</li></ul>"
    assert [finding["kind"] for finding in check_structure(leftover, outline[:1])["findings"]] == ["bullet_mark"]
