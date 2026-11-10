from tests.pipeline import LAB_SAMPLES

USES_LAB_SAMPLES = True
"""Tables in a PDF are read as tables.

A PDF stores a table as loose lines such as "1 Linux Kernel Linux OS 1705", so the model could not
tell the rank column from noise. In runs dac58635639b (Llama 4 Scout) and 5f0c42bf1154 (Gemini 3.5
Flash Lite) both models dropped the rank column, and about 20 of the 25 lost text findings were
those rows. Row 17 was also split over two lines.
"""
from pathlib import Path

import pymupdf
import pytest

from pipeline import knobs as knob_defs, pipeline
from pipeline.ingest import _pdf_slide
from pipeline.schemas import Deck, SlideElement, SlideIR

CH01 = LAB_SAMPLES / "ch01.pdf"


def drawn_table(tmp_path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((60, 60), "Security Trends", fontsize=28)
    page.insert_text((60, 110), "Vulnerabilities per system", fontsize=16)
    cells = [["#", "Product", "Count"], ["1", "Linux Kernel", "1705"], ["2", "Windows Server", "400"]]
    for r, row in enumerate(cells):
        for c, text in enumerate(row):
            rect = pymupdf.Rect(60 + c * 180, 140 + r * 40, 240 + c * 180, 180 + r * 40)
            page.draw_rect(rect, color=(0, 0, 0), width=1)
            page.insert_text((rect.x0 + 8, rect.y0 + 26), text, fontsize=14)
    path = tmp_path / "table.pdf"
    doc.save(path)
    return path


def test_a_drawn_table_becomes_a_table_element(tmp_path):
    with pymupdf.open(drawn_table(tmp_path)) as doc:
        slide = _pdf_slide(doc[0], 1)
    tables = [e for e in slide.elements if e.kind == "table"]
    assert len(tables) == 1
    assert tables[0].text.splitlines() == ["# | Product | Count", "1 | Linux Kernel | 1705", "2 | Windows Server | 400"]
    texts = [e.text for e in slide.elements if e.kind == "text"]
    assert texts == ["Vulnerabilities per system"]                   # table lines are not repeated as text
    assert slide.title == "Security Trends"


def test_each_table_row_is_its_own_source_text():
    slide = SlideIR(number=1, elements=[SlideElement(id="t", kind="table", text="# | Product\n1 | Linux Kernel")])
    assert slide.source_texts(False) == ["# | Product", "1 | Linux Kernel"]


@pytest.mark.skipif(not CH01.exists(), reason="sample lecture not present")
def test_the_real_vulnerability_tables_keep_their_rank_column():
    with pymupdf.open(CH01) as doc:
        first, second = _pdf_slide(doc[15], 16), _pdf_slide(doc[16], 17)
    rows = next(e for e in first.elements if e.kind == "table").text.splitlines()
    assert rows[0] == " | Product Name | Vendor Name | Product Type | Number of Vulnerabilities"
    assert rows[1] == "1 | Linux Kernel | Linux | OS | 1705"
    later = next(e for e in second.elements if e.kind == "table").text.splitlines()
    assert any(row.startswith("17 | ") for row in later)              # no longer split over two lines
    assert first.title == "Security Trends"


def test_the_model_sees_the_table_with_its_columns(tmp_path):
    with pymupdf.open(drawn_table(tmp_path)) as doc:
        slide = _pdf_slide(doc[0], 1)
    deck = Deck(id="x", name="x", kind="pdf", slides=[slide])
    text, _ = pipeline.slides_block(deck, [slide], knob_defs.validate({"output_mode": "lesson"}))
    assert "[table]\n# | Product | Count\n1 | Linux Kernel | 1705" in text
