"""An upload on a machine without the OCR package: every deck with pictures failed with "The deck could
not be read" (ModuleNotFoundError), though only the text inside pictures needs OCR. Now that step is
skipped and the deck says so. Any other error still fails the upload."""
import pymupdf
import pytest

from pipeline import config, ingest, ocr


def make_pdf(path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((60, 90), "Agents", fontsize=32)
    page.insert_text((60, 160), "An agent perceives and acts", fontsize=18)
    doc.save(path)
    doc.close()


def missing(*args, **kwargs):
    raise ModuleNotFoundError("No module named 'rapidocr_onnxruntime'", name="rapidocr_onnxruntime")


def test_a_deck_uploads_without_the_ocr_package_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    monkeypatch.setattr(ocr, "read_slides", missing)
    monkeypatch.setattr(ingest, "_ocr_installed", lambda: False)
    (tmp_path / "0a0b0c0d0e0f").mkdir()
    make_pdf(tmp_path / "0a0b0c0d0e0f" / "source.pdf")
    deck = ingest.ingest(tmp_path / "0a0b0c0d0e0f" / "source.pdf", "0a0b0c0d0e0f", "agents.pdf")
    assert deck.slides[0].title == "Agents"
    assert ingest.OCR_MISSING in deck.warnings


def test_another_missing_module_still_fails(tmp_path, monkeypatch):
    def other(*args, **kwargs):
        raise ModuleNotFoundError("No module named 'somethingelse'", name="somethingelse")
    monkeypatch.setattr(ocr, "read_slides", other)
    with pytest.raises(ModuleNotFoundError):
        ingest._without_ocr(lambda: ocr.read_slides(None, []), [])
