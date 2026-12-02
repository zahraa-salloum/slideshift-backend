"""Run d841e66224f6 (EENG798S C1 - Introduction to GenAI, 131 slides, slides mode): 21 failed.

Row 348: slide 103 draws matrices as rows of boxes. The table finder read the drawing as a grid of
207 cells with text in 18, so the slide failed "1 table lost" and "11 blocks lost" for text that was
never a table. A grid with fewer than a fifth of its cells filled is a drawing, not a table.
"""
from pathlib import Path

import pymupdf
import pytest

from pipeline import config, ingest
from pipeline.diagrams import source_pdf


def _grid(page, columns: int, rows: int, labels: dict[tuple[int, int], str]) -> None:
    for r in range(rows):
        for c in range(columns):
            box = pymupdf.Rect(60 + 40 * c, 80 + 22 * r, 100 + 40 * c, 102 + 22 * r)
            page.draw_rect(box, color=(0, 0, 0), width=0.8)
            if (r, c) in labels:
                page.insert_text((box.x0 + 3, box.y0 + 15), labels[(r, c)], fontsize=9)


def test_a_drawing_of_boxes_with_a_few_labels_is_not_a_table():
    doc = pymupdf.open()
    drawing = doc.new_page(width=720, height=405)
    # Matrix rows: two labelled columns in three rows of a 12 by 8 grid (6 of 96 cells).
    _grid(drawing, 12, 8, {(0, 0): "row", (1, 0): "row", (2, 0): "row",
                           (0, 5): "vec", (1, 5): "vec", (2, 5): "vec"})
    assert ingest._pdf_tables(drawing) == []
    table = doc.new_page(width=720, height=405)
    # A real table with some empty cells (5 of 9 filled) is still a table.
    _grid(table, 3, 3, {(0, 0): "Size", (0, 1): "Keys", (1, 0): "32", (1, 1): "4e9", (2, 0): "56"})
    assert len(ingest._pdf_tables(table)) == 1


def test_the_real_slide_103_has_no_table():
    deck = config.DECKS_DIR / "994e722c7680"
    pdf = source_pdf(deck)
    if not Path(pdf).exists():
        pytest.skip("the EENG798S C1 deck is not on this machine")
    with pymupdf.open(pdf) as doc:
        assert ingest._pdf_tables(doc[102]) == []



def test_overlapping_cells_are_not_a_table(monkeypatch):
    from types import SimpleNamespace

    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((70, 100), "An RL agent acts in an environment.")
    # A decorative rectangle covers the smaller boxes the finder also reports as cells.
    grid = [
        [(60, 80, 260, 180), (260, 80, 320, 120)],
        [(110, 120, 220, 155), (260, 120, 320, 155)],
    ]
    table = SimpleNamespace(
        bbox=(60, 80, 320, 180),
        rows=[SimpleNamespace(cells=row) for row in grid],
        extract=lambda: [["An RL agent acts", "1"], ["in an environment", "2"]],
    )
    monkeypatch.setattr(page, "find_tables", lambda: SimpleNamespace(tables=[table]))
    assert ingest._pdf_tables(page) == []
