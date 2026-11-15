"""Write it for me: the labels in a drafted picture prompt come from the slide, spelled as printed."""
from __future__ import annotations

from pipeline.picture_draft import MAX_PROMPT_CHARS, _labels, write_prompt


def test_labels_are_kept_only_when_printed_in_the_figure_and_spelled_as_printed():
    printed = "Confidentiality Integrity Data and services Availability"
    labels, from_slide = _labels(["Confidentiality", "integrity", "Data and  services", "Avalability"], printed)
    assert from_slide is True
    assert labels == ["Confidentiality", "Integrity", "Data and services"]      # the misread one is gone


def test_a_figure_with_no_printed_text_keeps_what_the_model_read():
    labels, from_slide = _labels(["Router", "router", " Host. "], "")
    assert (labels, from_slide) == (["Router", "Host"], False)


def test_the_prompt_names_the_labels_and_fits_the_box():
    prompt = write_prompt("A triangle with three sides.", ["Confidentiality", "Integrity"])
    assert prompt == ('A triangle with three sides. Keep these labels exactly as written: '
                      '"Confidentiality", "Integrity".')
    long = write_prompt("word " * 400, ["Availability"])
    assert len(long) <= MAX_PROMPT_CHARS
    assert long.endswith('"Availability".')
