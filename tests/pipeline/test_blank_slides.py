"""Row 362: a blank slide was called "a picture or a scanned page" that the AI reads from the slide
picture, at upload and in its checks (FAILURE_TESTS case 10, run bcb7104160fe). It is now marked
blank: the upload says so, and anything written on it is made up."""

import json

import pymupdf

from pipeline import config, ingest, pipeline
from pipeline import knobs as knob_defs
from pipeline.checks.text_source import check_text
from pipeline.schemas import Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")


def _deck(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "d1"
    folder.mkdir()
    doc = pymupdf.open()
    first = doc.new_page(width=960, height=540)
    first.insert_text((60, 80), "Sorting", fontsize=36)
    first.insert_text((60, 160), "Merge sort splits and merges", fontsize=22)
    doc.new_page(width=960, height=540)                                       # blank
    scan = doc.new_page(width=960, height=540)                                # a picture of a slide
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 960, 540), False)
    pixmap.set_rect(pixmap.irect, (240, 240, 236))
    pixmap.set_rect(pymupdf.IRect(80, 60, 700, 120), (30, 30, 30))            # a dark band, as printed text
    scan.insert_image(scan.rect, pixmap=pixmap)
    doc.save(folder / "source.pdf")
    return ingest.ingest(folder / "source.pdf", "d1", "sorting.pdf")


def test_a_blank_slide_is_marked_and_named_blank_at_upload(tmp_path, monkeypatch):
    deck = _deck(tmp_path, monkeypatch)
    assert [slide.number for slide in deck.slides if slide.blank] == [2]
    assert "Slide 2 is blank, with nothing on it. It stays empty on the new slides." in deck.warnings
    picture = [w for w in deck.warnings if "no text we could read" in w]
    assert picture and picture[0].startswith("Slide 3 has") and "2" not in picture[0].split("has")[0]


def test_a_blank_slide_that_stays_blank_passes_and_text_on_it_fails(tmp_path, monkeypatch):
    deck = _deck(tmp_path, monkeypatch)
    blank = deck.slides[1]
    knobs = knob_defs.validate({"output_mode": "template"})

    def text_checks(spec: dict) -> dict:
        outcome = pipeline.evaluate(json.dumps(spec), blank, 3, THEME, knobs, None, False, {}, shown=2)
        return {check["name"]: check for check in outcome["checks"]}

    empty = text_checks({"layout": "title", "title": ""})
    assert empty["added_text"]["status"] == "pass" and empty["lost_text"]["status"] == "pass"
    assert "blank" in empty["lost_text"]["summary"] and "scanned" not in empty["lost_text"]["summary"]
    made_up = text_checks({"layout": "bullets", "title": "Merge Sort Overview", "items": ["Divide and conquer"]})
    assert made_up["added_text"]["status"] == "fail"
    assert any("Merge Sort Overview" in finding["detail"] for finding in made_up["added_text"]["findings"])


def test_a_slide_with_no_text_that_is_not_blank_is_still_read_from_its_picture():
    checks = check_text("<h1>Read from the picture</h1>", [], 0.6, [], blank=False)
    assert checks[0]["status"] == "warn" and "scanned page" in checks[0]["summary"]
