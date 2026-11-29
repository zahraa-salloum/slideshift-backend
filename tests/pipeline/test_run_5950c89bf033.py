"""Run 5950c89bf033 (ELECTRONIC CIRCUITS -I, chapter1_zh_spring2020.pdf, 24 slides, slides mode).

Row 352: the deck writes its footer "Electronic Circuit -I Page 5", "page: 6", "CH 1, Page:10" and
"CH1, Page: 17". Compared with their punctuation, no spelling was on half the slides, so the footer
was slide text on 23 of 24 slides and the title of the last one.
"""
from pathlib import Path

import pymupdf
import pytest

from pipeline import config, ingest
from pipeline.diagrams import source_pdf


def test_a_footer_written_with_other_punctuation_is_one_footer():
    keys = {ingest.running_key(text) for text in ("Electronic Circuit -I CH 1, Page:10",
                                                  "Electronic Circuit -I CH1, Page: 17",
                                                  "Electronic Circuit -I CH:1,page: 16")}
    assert len(keys) == 1
    running = ingest.find_running([keys] * 3 + [{ingest.running_key(".")}] * 2)
    assert ingest.is_running(ingest.running_key("Electronic Circuit -I page: 6"), running)
    assert not ingest.is_running(ingest.running_key("."), running)          # punctuation alone is no footer
    assert ingest.running_key("2:00") != ingest.running_key("27")            # a time is not a page number


def test_the_real_deck_keeps_no_footer_in_its_slides():
    pdf = source_pdf(config.DECKS_DIR / "6e22ecf0703e")
    if not Path(pdf).exists():
        pytest.skip("the ELECTRONIC CIRCUITS -I deck is not on this machine")
    with pymupdf.open(pdf) as doc:
        slides, left_out = ingest._pdf_slides(doc)
    texts = [(slide.number, element.text) for slide in slides for element in slide.elements]
    assert not [t for t in texts if "Electronic Circuit -I" in t[1] and "Page" in t[1].title()], texts[:5]
    assert "Page" not in slides[23].title
