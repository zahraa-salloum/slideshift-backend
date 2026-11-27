"""The PowerPoint download on the AUB template: the lecturer's text in the template's own layouts."""
from __future__ import annotations

import base64
import io

from PIL import Image
from pptx import Presentation

from pipeline import pptx_template

INFO = {"course": "EECE 693: Neural Networks", "lecturer": "Dr. Test Lecturer",
        "department": "Electrical and Computer Engineering", "term": "Fall 2026"}


def _picture_source() -> dict:
    out = io.BytesIO()
    Image.new("RGB", (400, 200), "#336699").save(out, "PNG")
    return {"f1": {"src": "data:image/png;base64," + base64.b64encode(out.getvalue()).decode(), "alt": "A chart"}}


SPECS = [
    {"layout": "title", "title": "Training Networks", "subtitle": "Lecture 3"},
    {"layout": "bullets", "title": "Outline", "items": [{"text": "Loss", "sub": ["Cross entropy"]}, {"text": "Gradients"}]},
    {"layout": "steps", "title": "Four steps", "items": [{"text": "Forward"}, {"text": "Loss"}, {"text": "Backward"}, {"text": "Update"}]},
    {"layout": "steps", "title": "Three things", "items": [{"text": "Rate", "sub": ["log scale"]}, {"text": "Batch"}, {"text": "Epochs"}]},
    {"layout": "two_column", "title": "Compare", "left": {"heading": "Batch", "items": [{"text": "Exact"}]},
     "right": {"heading": "SGD", "items": [{"text": "Noisy"}]}},
    {"layout": "table", "title": "Optimizers", "headers": ["Name", "Idea"], "rows": [["SGD", "plain"], ["Adam", "adaptive"]]},
    {"layout": "callout", "title": "Why", "text": "Why not a huge rate?", "items": [{"text": "It overshoots"}]},
    {"layout": "quiz", "title": "Check", "question": "What is wrong?", "options": ["Small rate", "Large rate"],
     "answer_index": 1, "explanation": "The loss jumps."},
    {"layout": "figure", "title": "A network", "text": "Every line is a weight.", "figures": ["f1"]},
    {"layout": "bullets", "title": "Text and picture", "items": [{"text": "Left text"}], "figures": ["f1"]},
]


def _deck() -> Presentation:
    return Presentation(io.BytesIO(pptx_template.build(SPECS, INFO, _picture_source())))


def _texts(slide) -> list[str]:
    return [s.text_frame.text for s in slide.shapes if s.has_text_frame and s.text_frame.text]


def test_one_slide_per_spec_and_none_of_the_templates_samples():
    deck = _deck()
    assert len(deck.slides) == len(SPECS)
    assert "Neural Networks" not in " ".join(" ".join(_texts(s)) for s in deck.slides if "EECE" not in " ".join(_texts(s)))


def test_each_spec_uses_the_layout_made_for_it():
    names = [slide.slide_layout.name for slide in _deck().slides]
    assert names == ["title", "bullets", "steps", "cards", "two_column", "table", "callout", "quiz", "figure",
                     "text_image"]


def test_the_cover_carries_the_lecturers_details_and_the_logo():
    cover = _deck().slides[0]
    text = " ".join(_texts(cover))
    for part in ("Training Networks", "Lecture 3", "Fall 2026", "Dr. Test Lecturer", "Electrical and Computer Engineering"):
        assert part in text
    assert any(shape.shape_type == 13 for shape in cover.shapes)     # the AUB logo


def test_the_footer_is_the_course_and_nothing_else_is_added():
    for slide in list(_deck().slides)[1:]:
        footers = [p.text_frame.text for p in slide.placeholders if p.placeholder_format.idx == 11]
        assert footers == ["EECE 693: Neural Networks"]


def test_the_text_is_real_text_in_placeholders_with_the_templates_levels():
    bullets = _deck().slides[1]
    body = next(p for p in bullets.placeholders if p.placeholder_format.idx == 1)
    assert [(p.text, p.level) for p in body.text_frame.paragraphs] == [("Loss", 0), ("Cross entropy", 1), ("Gradients", 0)]


def test_a_table_is_a_native_table():
    table = next(s for s in _deck().slides[5].shapes if s.has_table).table
    assert [[c.text for c in row.cells] for row in table.rows] == [["Name", "Idea"], ["SGD", "plain"], ["Adam", "adaptive"]]


def test_a_quiz_keeps_its_answer_in_the_notes_not_on_the_slide():
    quiz = _deck().slides[7]
    assert "B.  Large rate" in " ".join(_texts(quiz))
    assert "Answer: B" in quiz.notes_slide.notes_text_frame.text
    assert "The loss jumps." not in " ".join(_texts(quiz))


def test_a_figure_is_a_picture_with_alt_text_and_no_empty_placeholder_is_left():
    deck = _deck()
    figure = deck.slides[8]
    pictures = [s for s in figure.shapes if s.shape_type == 13]
    assert len(pictures) == 1 and pictures[0]._element.nvPicPr.cNvPr.get("descr") == "A chart"
    for slide in deck.slides:
        for shape in slide.placeholders:
            if shape.placeholder_format.idx not in (11, 12):
                assert shape.has_text_frame and shape.text_frame.text.strip()


def test_the_template_colors_are_not_overridden():
    """Nothing here writes a color: text colors are the template's theme colors, never an RGB value."""
    for slide in _deck().slides:
        runs = [r for s in slide.shapes if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs]
        assert all("srgbClr" not in r._r.xml for r in runs)


def test_more_figures_than_room_follow_on_their_own_slide():
    specs = [{"layout": "steps", "title": "Four", "items": [{"text": str(i)} for i in range(4)], "figures": ["f1"]}]
    deck = Presentation(io.BytesIO(pptx_template.build(specs, INFO, _picture_source())))
    assert [s.slide_layout.name for s in deck.slides] == ["steps", "figure"]


def test_a_deck_without_a_cover_gets_one_with_the_lecturers_details():
    specs = [{"layout": "bullets", "title": "Outline", "items": [{"text": "Loss"}]}]
    deck = Presentation(io.BytesIO(pptx_template.build(specs, {**INFO, "title": "Lecture 3"}, {})))
    assert [s.slide_layout.name for s in deck.slides] == ["title", "bullets"]
    assert "Dr. Test Lecturer" in " ".join(_texts(deck.slides[0]))


def _slide(number: int, *lines: str):
    from pipeline.schemas import SlideElement, SlideIR

    return SlideIR(number=number, elements=[SlideElement(id=f"e{i}", kind="text", text=t) for i, t in enumerate(lines)])


def _entry(number: int, spec: dict) -> dict:
    return {"slide": number, "spec": spec}


def test_a_spec_with_no_title_takes_its_first_line_as_the_title():
    """A model that put every line in the bullets (the mock) must not give slides with no title."""
    from pipeline import export

    bullets = [{"text": "Outline", "sub": []}, {"text": "Loss", "sub": []}]
    specs = export.university_specs(
        [_entry(1, {"layout": "title", "title": "Cover", "subtitle": "x"}),
         _entry(2, {"layout": "bullets", "title": "", "items": bullets, "figures": []})],
        [_slide(1, "Cover"), _slide(2, "Outline", "Loss")])
    assert specs[1]["title"] == "Outline" and [i["text"] for i in specs[1]["items"]] == ["Loss"]


def test_a_title_only_slide_with_a_picture_becomes_a_picture_slide():
    from pipeline import export

    specs = export.university_specs(
        [_entry(5, {"layout": "bullets", "title": "", "items": [{"text": "2-Literature Review", "sub": []}],
                    "figures": ["f1"]})], [_slide(1, "Cover"), _slide(5, "2-Literature Review")])
    assert specs[0]["layout"] == "figure" and specs[0]["title"] == "2-Literature Review"


def test_a_cover_like_first_slide_becomes_the_cover_without_the_old_logos():
    from pipeline import export

    lines = ["Seizure Detection", "Razan Al Moghrabi", "Meeting June 18"]
    specs = export.university_specs(
        [_entry(1, {"layout": "bullets", "title": "", "items": [{"text": t, "sub": []} for t in lines],
                    "figures": ["s1f1", "s1f2"]})], [_slide(1, *lines)])
    assert specs[0] == {"layout": "title", "title": "Seizure Detection",
                        "subtitle": "Razan Al Moghrabi  |  Meeting June 18"}


def test_a_title_is_not_repeated_as_the_first_bullet():
    from pipeline import export

    specs = export.university_specs(
        [_entry(2, {"layout": "bullets", "title": "Outline", "items": [{"text": "Outline", "sub": []},
                                                                      {"text": "Loss", "sub": []}], "figures": []})],
        [_slide(2, "Outline", "Loss")])
    assert [i["text"] for i in specs[0]["items"]] == ["Loss"]
