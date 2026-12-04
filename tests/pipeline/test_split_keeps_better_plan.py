"""A short first person report is a presentation, the split keeps the better of its two plans, and a half cut
between two pages takes the second page's title, not "(cont.)" (run cf9b9e48c3f7, 4 December 2026: a 6 page
report became 14 slides, 7 titled "Academic Review Statistics (cont.)")."""
from __future__ import annotations

import json
from types import SimpleNamespace

from pipeline import split, subject_classifier
from pipeline.schemas import Deck, SlideElement, SlideIR


def _slide(number, title, lines):
    return SlideIR(number=number, title=title, elements=[SlideElement(id=f"s{number}e{k}", kind="text", text=line)
                                                         for k, line in enumerate(lines)])


def test_a_short_first_person_report_is_a_presentation():
    report = Deck(id="r", name="PDF to Slides and the Educational Video.pdf", kind="pdf", slides=[
        _slide(1, "PDF to Slides and the Educational Video", ["My part of SlideShift turns that PDF into two things."]),
        _slide(2, "Results of the video", ["Failures I found and fixed.", "Each one has a row in the failure matrix."]),
        _slide(3, "Cost", ["The project costs $0.047 per passed slide."])])
    assert subject_classifier.classify(report, [1, 2, 3])["archetype"] == "project_presentation"


def test_a_short_lecture_with_a_few_cues_but_no_first_person_is_still_a_lecture():
    lecture = Deck(id="l", name="Software process.pdf", kind="pdf", slides=[_slide(1, "Process", [
        "A project has a team and an evaluation.", "Limitations of the waterfall model.",
        "The model has phases."])])
    assert subject_classifier.classify(lecture, [1])["archetype"] != "project_presentation"


def test_a_long_document_still_needs_five_cues():
    blob = "Our project has limitations. Our team. " + "word " * 2000
    assert not subject_classifier.is_presentation(blob)


LINES = [{"id": f"{p}.{k}", "text": " ".join(["word"] * 20)} for p in (1, 2) for k in range(1, 5)]


def test_overflow_counts_words_over_the_limit():
    rows = [{"title": "A", "lines": [l["id"] for l in LINES], "figures": []}]
    assert split.overflow(rows, LINES, 100) == 160 - 100
    assert split.overflow([{"title": "A", "lines": ["1.1"], "figures": []}], LINES, 100) == 0


def test_a_half_cut_between_two_pages_takes_the_second_page_s_title():
    text = {l["id"]: l["text"] for l in LINES}
    row = {"title": "Academic Review Statistics", "lines": [l["id"] for l in LINES], "figures": [], "picture": ""}
    first, second = split.halves(row, text, {"1": "The problem", "2": "How the video works"})
    assert second["lines"][0] == "2.1"
    assert second["title"] == "How the video works"
    first, second = split.halves(row, text)                  # no page titles: as before
    assert second["title"] == "Academic Review Statistics (cont.)"


def test_the_whole_pdf_split_keeps_the_better_reply(monkeypatch):
    topics = {1: "Gradient descent", 2: "Learning rate"}
    pages = [_slide(n, topics[n], [f"{topics[n]} sentence {k}: " + " ".join(["the update moves weights"] * 7)
                                   for k in range(4)]) for n in (1, 2)]
    deck = Deck(id="d", name="notes.pdf", kind="pdf", slides=pages)
    lines = [line for n in (1, 2) for line in split.page_lines(deck, n)]
    # The first reply has one slide a little too long (4 lines): a finding, so a repair is asked for.
    # The repair puts every line on one slide of every line: worse, so the first reply is kept.
    rows_good = [lines[:4], lines[4:6], lines[6:]]
    good = {"slides": [{"title": topics[int(r[0]["id"][0])], "lines": [l["id"] for l in r], "figures": []}
                       for r in rows_good]}
    bad = {"slides": [{"title": "Gradient descent", "lines": [l["id"] for l in lines], "figures": []}]}
    replies = iter([json.dumps(good), json.dumps(bad)])

    def ask(system, prompt, context):
        return SimpleNamespace(text=next(replies), input_tokens=1, output_tokens=1)

    plans, records = split.plan_deck(deck, [1, 2], 75, ask)
    rows = [row for page in plans.values() for row in page]
    assert records[0]["calls"] == 2
    assert len(rows) >= 4                          # the repair's one slide of every line was not kept
    assert any(row["title"] == "Learning rate" for row in rows)    # the first reply's own titles


def test_a_chart_of_two_categories_is_drawn_as_columns_not_a_thin_strip():
    """Slides 8 and 12: two bars made a picture of 1200 by 124, shown as a thin strip."""
    from pipeline import visual_progress as vp
    from pipeline.schemas import Theme
    theme = Theme(primary="#840032", accent="#0b6e85", text="#1f2937", background="#ffffff")
    chart = {"title": "Beats", "unit": "beats", "categories": ["Before", "After"],
             "series": [{"name": "Beats on the network", "values": [8.0, 25.0]}]}
    svg, width, height = vp.chart_svg(chart, theme)
    assert height / width > 0.5
    assert "8 beats" in svg and "25 beats" in svg and "Before" in svg and "After" in svg
    many = {**chart, "categories": [f"Run {k}" for k in range(8)], "series": [{"name": "n", "values": list(range(1, 9))}]}
    _, width, height = vp.chart_svg(many, theme)
    assert width == 1200 and height > 300                  # many categories stay horizontal bars
