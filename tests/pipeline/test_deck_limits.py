"""Row 280: decks up to 300 pages are read; 150 came from the lab and refused EECE 490 C3 (157 pages)."""
import pymupdf
import pytest

from pipeline import config, ingest


def test_the_page_limit_is_300_and_says_slideshift():
    assert config.MAX_SLIDES == 300


def test_a_deck_over_the_limit_is_refused_with_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    doc = pymupdf.open()
    for _ in range(301):
        doc.new_page(width=720, height=405)
    doc.save(tmp_path / "big.pdf")
    with pytest.raises(ValueError, match="301 pages. SlideShift accepts up to 300"):
        ingest.ingest(tmp_path / "big.pdf", "abcdef012345", "big.pdf")


def test_the_upload_size_limit_is_80_mb():
    from app.core.config import Settings
    assert Settings.model_fields["max_upload_bytes"].default == 80 * 1024 * 1024
