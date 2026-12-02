"""Source figures and worked steps in an interactive academic lesson."""
import json
import re

from pipeline import lesson
from pipeline.knobs import validate
from pipeline.schemas import Figure, SlideElement, SlideIR, Theme

EXPRESSION = "V_out = (R_2 / R_1) * V_in"
EXPLANATION = "Use the resistor ratio to find the output voltage."


def _evaluate(expression=EXPRESSION, misplaced=False, academic=True, original=EXPRESSION):
    circuit = SlideIR(
        number=1,
        title="Amplifier",
        elements=[
            SlideElement(id="title", kind="title", text="Amplifier"),
            SlideElement(id="eq", kind="text", text=original),
            SlideElement(id="explanation", kind="text", text=EXPLANATION),
            SlideElement(id="step2", kind="text", text="Read the output voltage."),
        ],
        figures=[Figure(id="s1f1", file="s1f1.png", width=640, height=350)],
    )
    other = SlideIR(number=2, title="Load", elements=[
        SlideElement(id="next", kind="text", text="Connect the load."),
    ])
    plan = {
        "title": "Amplifier",
        "sections": [
            {"component": "steps", "heading": "Calculate the gain", "source_slides": [1],
             "reason": "Work through the calculation.", "figures": [] if misplaced else ["s1f1"],
             "items": [{"text": expression, "detail": EXPLANATION}, {"text": "Read the output voltage."}]},
            {"component": "text", "heading": "Load", "source_slides": [2],
             "reason": "Describe the load.", "text": "Connect the load.",
             "figures": ["s1f1", "fake"] if misplaced else []},
        ],
    }
    figures = {"s1f1": {"src": "data:image/png;base64,AA==", "alt": "Amplifier",
                      "width": 640, "height": 350, "diagram": '<svg id="replacement"></svg>'}}
    return lesson.evaluate(json.dumps(plan), [circuit, other], Theme(),
                           validate({"output_mode": "lesson", "academic_lesson": academic}), None, False, figures)


def test_source_figure_appears_once_before_the_worked_steps():
    result = _evaluate(misplaced=True)
    html = result["html"]
    assert html.count('data-figure="s1f1"') == 1
    assert 'id="replacement"' not in html
    assert result["spec"]["sections"][0]["figures"] == ["s1f1"]
    assert result["spec"]["sections"][1]["figures"] == []
    button = re.search(r'<button[^>]+class="reveal guided-step"', html)
    assert button and button.start() > html.index('data-figure="s1f1"')
    assert "<math" in html and EXPLANATION in html
    checks = {check["name"]: check["status"] for check in result["checks"]}
    assert checks["figures"] == checks["added_text"] == checks["lost_text"] == "pass"


def test_source_check_catches_changed_operator():
    result = _evaluate(expression=EXPRESSION.replace("/", "+"))
    source = next(check for check in result["checks"] if check["name"] == "academic_steps")
    assert source["status"] == "fail"
    assert any("V_out" in finding["detail"] for finding in source["findings"])


def test_matching_a_pdf_fragment_does_not_make_it_an_equation():
    fragment = "\u00b2) + q\u2206V = 0"
    result = _evaluate(expression=fragment, original=fragment)
    source = next(check for check in result["checks"] if check["name"] == "academic_steps")
    assert source["status"] == "fail"
    assert source["findings"][0]["kind"] == "incomplete_equation"
    assert "<math" not in result["html"]
    assert "Equation needs review" in result["html"]


def test_saved_standard_steps_keep_their_static_rendering():
    html = _evaluate(academic=False)["html"]
    assert '<ol class="timeline">' in html
    assert 'class="reveal guided-step"' not in html
