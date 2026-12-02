import json
from types import SimpleNamespace

import pymupdf

from pipeline import ingest, lesson, ocr
from pipeline.knobs import validate
from pipeline.schemas import Figure, SlideElement, SlideIR, Theme


def test_stacked_fraction_is_preserved_as_one_region():
    def span(text, box, baseline):
        return {"text": text, "bbox": box, "origin": (box[0], baseline), "size": 10, "font": "CambriaMath"}

    lines = [
        {"spans": [span("K =", (30, 90, 48, 102), 99)]},
        {"spans": [span("m v", (53, 84, 69, 96), 92)]},
        {"spans": [span("2", (59, 100, 65, 111), 108)]},
        {"spans": [span("x = 5", (30, 125, 55, 137), 134)]},
        {"spans": [span("y = 8", (230, 90, 255, 102), 99)]},
    ]
    page = SimpleNamespace(
        rect=pymupdf.Rect(0, 0, 400, 300),
        get_text=lambda _: {"blocks": [{"lines": lines}]},
        get_drawings=lambda: [{"rect": pymupdf.Rect(52, 98, 71, 99), "items": [("re",)]}],
    )
    box, = ingest._fraction_regions(page)
    assert box.contains(pymupdf.Rect(30, 84, 69, 111))
    assert box.y1 < 125 and box.x1 < 230


def test_marked_worked_example_checks_problem_first():
    problem = "Find the acceleration of the vehicle after three seconds."
    principle = "The net force equals mass times acceleration."
    slide = SlideIR(number=1, title="Acceleration", elements=[
        SlideElement(id="p", kind="text", text=problem),
        SlideElement(id="s", kind="text", text="Solution"),
        SlideElement(id="a", kind="text", text=principle),
    ])
    sections = [
        {"component": "text", "heading": "Answer", "reason": "Solution", "text": principle,
         "source_slides": [1]},
        {"component": "text", "heading": "Question", "reason": "Problem statement", "text": problem,
         "source_slides": [1]},
    ]
    knobs = validate({"output_mode": "lesson", "academic_lesson": True})

    def sequence_check(order):
        reply = json.dumps({"title": "Acceleration", "sections": order})
        result = lesson.evaluate(reply, [slide], Theme(), knobs, None, False)
        return next(check["status"] for check in result["checks"] if check["name"] == "worked_sequence")

    assert sequence_check(sections) == "fail"
    assert sequence_check(sections[::-1]) == "pass"



def test_source_equation_images_are_not_flattened_again_by_ocr():
    page = SlideIR(number=1, figures=[
        Figure(id="s1f1", file="equation.png", width=600, height=200,
               box=[12, 20, 100, 70], vision_kind="equation"),
        Figure(id="s1f2", file="text.png", width=600, height=200, box=[12, 100, 100, 150]),
    ])
    assert [figure.id for figure in ocr.candidates(page)] == ["s1f2"]
