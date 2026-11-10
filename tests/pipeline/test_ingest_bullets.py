from tests.pipeline import LAB_SAMPLES

USES_LAB_SAMPLES = True
"""Bullets in a PDF are read as the slide shows them.

In the settings sweep the structure check was the most common template failure: 106 of 1410
slide results, 92 of them on ch01 slides 60 and 63. The model was right and the source was
wrong. PowerPoint stored some bullet marks as a line of their own, a little above their text,
so the mark was thrown away and the text lost its bullet. A numbered item ("1." then
"Firewall: ...") also kept its wrapped lines apart, because they start under the text, not
under the number. The check then failed every slide that showed these lines as the slide does.
"""
from pathlib import Path

import pymupdf
import pytest

from pipeline.ingest import _pdf_slide

CH01 = LAB_SAMPLES / "ch01.pdf"


def paragraphs(slide) -> list[tuple[bool, int, str]]:
    return [(p.bullet, p.level, p.text) for e in slide.elements if e.kind == "text" for p in e.paragraphs]


def test_a_bullet_mark_on_a_line_of_its_own_still_marks_its_text(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((60, 50), "Title", fontsize=36)
    page.insert_text((60, 120), "•", fontsize=20)            # the mark, 3 points above its text
    page.insert_text((90, 123), "Device security", fontsize=20)
    page.insert_text((60, 170), "•", fontsize=20)
    page.insert_text((90, 173), "Network security", fontsize=20)
    path = tmp_path / "marks.pdf"
    doc.save(path)
    with pymupdf.open(path) as pdf:
        slide = _pdf_slide(pdf[0], 1)
    assert paragraphs(slide) == [(True, 0, "Device security"), (True, 0, "Network security")]


@pytest.mark.skipif(not CH01.exists(), reason="sample lecture not present")
def test_slide_60_keeps_its_red_bullets_and_joins_a_wrapped_line():
    with pymupdf.open(CH01) as doc:
        slide = _pdf_slide(doc[59], 60)
    found = paragraphs(slide)
    assert [(bullet, level) for bullet, level, _ in found] == [(True, 0)] * 3 + [(True, 1)] * 6
    assert found[5][2] == ("Only the possessor of the private key can have performed the encryption "
                           "and any possessor of the public key can perform the decryption.")
    assert found[6][2] == ("An encryption algorithm takes as input some data to be protected and a "
                           "public key and produces an unintelligible transformation on that data.")


@pytest.mark.skipif(not CH01.exists(), reason="sample lecture not present")
def test_slide_63_keeps_its_levels_and_joins_numbered_items():
    with pymupdf.open(CH01) as doc:
        slide = _pdf_slide(doc[62], 63)
    found = paragraphs(slide)
    assert found[0] == (True, 0, "Device Security")
    assert [(bullet, level) for bullet, level, _ in found[1:4]] == [(True, 1)] * 3
    numbered = [text for bullet, _, text in found[4:]]
    assert len(numbered) == 3
    assert numbered[0].startswith("1. Firewall: A hardware") and numbered[0].endswith("and/or traffic pattern.")
    assert numbered[2] == ("3. Intrusion prevention: Hardware or software products designed to detect intrusive "
                           "activity and attempt to stop the activity, ideally before it reaches its target.")


def test_a_bullet_deeper_than_a_sub_bullet_is_shown_to_the_model_as_a_sub_bullet():
    """Slide 70 has three levels ("Have considered:", "definitions for:", "computer, network, internet
    security"), but an item has only one "sub" list. The model saw the third level indented twice,
    had nowhere to put it and left it out in 19 sweep results."""
    from pipeline.pipeline import _element_text
    from pipeline.schemas import Paragraph, SlideElement
    element = SlideElement(id="e1", kind="text", text="", paragraphs=[
        Paragraph(text="Have considered:", bullet=True, level=0),
        Paragraph(text="definitions for:", bullet=True, level=1),
        Paragraph(text="computer, network, internet security", bullet=True, level=2)])
    assert _element_text(element).splitlines() == ["- Have considered:", "  - definitions for:",
                                                   "  - computer, network, internet security"]


@pytest.mark.skipif(not CH01.exists(), reason="sample lecture not present")
def test_slide_49_keeps_each_quote_in_one_paragraph():
    """The opening quote hangs in front of the text, so the wrapped lines start under the text,
    not under the quote, and each quote was cut in two."""
    with pymupdf.open(CH01) as doc:
        slide = _pdf_slide(doc[48], 49)
    found = paragraphs(slide)
    assert [(bullet, text[:9]) for bullet, _, text in found] == [
        (True, "X.800:"), (False, "“ A servi"), (True, "RFC 2828:"), (False, "“ A proce")]
    assert found[1][2].endswith("of the systems or of data transfers”")


@pytest.mark.skipif(not CH01.exists(), reason="sample lecture not present")
def test_slide_55_keeps_each_numbered_item_apart():
    """Run 7bc9f5ed83f2: "2. Single-key: ... a secret key." reaches the right edge, so the line wrap rule
    took "3. Two-key: ..." for its next line and the slide came out with two items in one."""
    with pymupdf.open(CH01) as doc:
        slide = _pdf_slide(doc[54], 55)
    numbered = [text for _, _, text in paragraphs(slide) if text[:2] in ("1.", "2.", "3.")]
    assert [text[:12] for text in numbered] == ["1. Keyless: ", "2. Single-ke", "3. Two-key: "]
    assert numbered[1].endswith("known as a secret key.")
