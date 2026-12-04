"""Figure edits on a PDF to Slides run (4 December 2026): the pictures and charts it adds have ids like s12p1,
which every figure route refused; a crop of a source figure failed with KeyError 'figure' in the page check; a
crop of a chart drawn by code failed with "The picture could not be read"."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.api.v1.editor import FIGURE_ID
from pipeline import diagrams, edits


@pytest.mark.parametrize("figure_id", ["s2f1", "s3a1", "s12p1"])
def test_every_figure_id_of_a_pdf_to_slides_run_is_accepted(figure_id):
    assert re.match(FIGURE_ID, figure_id)


def test_a_crop_record_of_a_figure_never_rebuilt_does_not_break_the_page_check():
    figures = {"s2f1": {"src": "data:image/png;base64,", "record": {"cropped": [0.1, 0.1, 0.9, 0.9]}}}
    assert diagrams.page_check('<img data-figure="s2f1">', figures) is None


def test_a_chart_drawn_by_code_is_refused_for_a_crop_with_its_reason(monkeypatch):
    chart = SimpleNamespace(id="s12p1", file="figure_s12p1.svg")
    picture = SimpleNamespace(id="s3p1", file="figure_s3p1.png")
    monkeypatch.setattr(edits, "_context", lambda run: (None, [SimpleNamespace(figures=[chart, picture])], None, {}))
    with pytest.raises(edits.EditError, match="can not be cropped"):
        edits._not_a_chart({}, "s12p1", "original")
    edits._not_a_chart({}, "s3p1", "original")          # a picture can be cropped
