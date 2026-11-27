"""Row R32: the powers deck showed "√ ab = √" and "25 = 4 × 5 = 20" in its video."""
import pytest

from pipeline import illustrated_video, ingest
from pipeline.checks import equations


@pytest.mark.parametrize("text", ["√ ab = √", "√ a + b = √", "a ×", "25 = 4 × 5 = 20", "2 × 3 = 7",
                                  "√16 × 25 = √16 × √25 = 4 × 5 = 20"])
def test_a_cut_or_false_equation_is_not_sound(text):
    assert not equations.sound(text)
    assert not illustrated_video.equation_text(text)


@pytest.mark.parametrize("text", ["√ab = √a × √b", "²√25 = 5", "³√64 = 4", "⁵√32 = 2", "√79 = 8.8882",
                                  "√3 × √16 = 4√3", "6² = 6 × 6 = 36", "2⁵ = 2 × 2 × 2 × 2 × 2 = 32",
                                  "E = mc²", "4³ = 64"])
def test_a_complete_true_equation_is_sound(text):
    assert equations.sound(text)


def _line(bbox, *spans):
    return {"bbox": bbox, "spans": [{"text": text, "size": size, "font": font, "flags": 0,
                                     "bbox": (bbox[0], bbox[1], bbox[2], bbox[3])} for text, size, font in spans]}


class _Page:
    """The line boxes the powers PDF gives: TeX draws √ about 7 points above its number."""
    def get_text(self, kind):
        return {"blocks": [{"type": 0, "lines": [
            _line((108.8, 504.4, 118.8, 521.7), ("2", 6.0, "CMR6"), ("√", 12.0, "CMSY10")),
            _line((118.8, 511.1, 160.0, 531.6), ("25 = 5", 12.0, "CMR12")),
            _line((264.7, 756.4, 274.7, 773.7), ("√", 12.0, "CMSY10")),
            _line((274.7, 757.9, 311.5, 784.5), ("ab = √", 12.0, "CMMI12")),
            _line((311.5, 761.2, 329.7, 784.5), ("a ×", 12.0, "CMMI12")),
            _line((332.3, 756.3, 342.2, 773.7), ("√", 12.0, "CMSY10")),
            _line((342.2, 761.2, 347.2, 773.2), ("b", 12.0, "CMMI12")),
        ]}]}


def test_a_root_sign_raised_above_its_number_joins_it(monkeypatch):
    monkeypatch.setattr(ingest.figures, "see", lambda page: None)
    monkeypatch.setattr(ingest.figures, "blank", lambda seen, rect: False)
    rows = [row["text"] for row in ingest._pdf_rows(_Page())]
    assert rows == ["²√25 = 5", "√ab = √a × √b"]
