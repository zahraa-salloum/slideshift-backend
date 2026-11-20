"""Failures found in Gemini 3.5 Flash Lite run ac4e52ca9f69 (interactive lecture of Chapter 1,
20 November 2026).

1. Slide 24 is a scanned page (a picture with no text of its own). The model wrote the text read
   from it as two steps ("CPU clock cycles = ≥ (CPI,x C)", "CPl", "_10") and also showed the
   picture, rebuilt as equations, on the next screen. The page said it twice, once with reading
   errors, and the added text check failed on the 9 of "= 9 cycles".
"""
from pipeline import lesson
from pipeline.schemas import SlideElement, SlideIR

KNOBS = {"text_match": 0.6, "include_notes": False}
SCANNED = ("We can use the equation for CPU clock cycles for each sequence:\n"
           "CPU clock cycles = ≥ (CPI,x C)\nThis yields\n"
           "CPU clock cycles,= (4 × 1) + (1 × 2) + (1 × 3) = 4 + 2 + 3 = 9 cycles\n"
           "So code sequence 2 is faster. The CPl values can be computed by\nCPU clock cycles, 9\nInstruction count, 6")


def slides() -> list[SlideIR]:
    return [
        SlideIR(number=23, elements=[SlideElement(id="s23e1", kind="text", text="Code sequence 2 executes one extra instruction.")]),
        SlideIR(number=24, elements=[SlideElement(id="s24e1", kind="text", text=SCANNED, from_picture=True, figure="s24f1")]),
    ]


def plan(figures: list[str], items: list[dict]) -> lesson.LessonPlan:
    return lesson.LessonPlan.model_validate({"title": "Ch 1", "sections": [
        {"component": "steps", "heading": "Evaluating Code Sequence Performance", "source_slides": [23, 24],
         "reason": "test", "text": "We can use the equation for CPU clock cycles for each sequence:",
         "items": items, "figures": figures}]})


STEPS = [
    {"title": "Calculate Clock Cycles", "text": "CPU clock cycles = ≥ (CPI,x C)\nThis yields\n"
                                                "CPU clock cycles,= (4 × 1) + (1 × 2) + (1 × 3) = 4 + 2 + 3 = 9 cycles"},
    {"title": "Determine Speed and CPI", "text": "So code sequence 2 is faster. The CPl values can be computed by\n"
                                                 "CPU clock cycles, 9\nInstruction count, 6"},
]


def test_steps_copying_a_shown_pictures_text_are_left_out_and_the_picture_stays():
    shown = plan(["s24f1"], STEPS)
    notes = lesson._drop_picture_text(shown, slides(), KNOBS)
    section = shown.sections[0]
    assert notes and "2 item(s)" in notes[0]
    assert section.items == [] and section.component == "figure" and section.figures == ["s24f1"]
    assert section.text.startswith("We can use")


def test_text_also_on_the_slide_and_text_of_a_picture_not_shown_stay():
    real = {"title": "", "text": "Code sequence 2 executes one extra instruction."}
    shown = plan(["s24f1"], [*STEPS, real])
    lesson._drop_picture_text(shown, slides(), KNOBS)
    assert [item.text for item in shown.sections[0].items] == [real["text"]]
    assert shown.sections[0].component == "steps"
    # The picture is not on the page, so its read text is the only place the content is.
    hidden = plan([], STEPS)
    assert lesson._drop_picture_text(hidden, slides(), KNOBS) == []
    assert len(hidden.sections[0].items) == 2
