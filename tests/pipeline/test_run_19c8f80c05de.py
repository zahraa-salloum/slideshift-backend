"""Run 19c8f80c05de (seizure_prediction_timeline.pdf, video mode, 1 slide).

Slide 1 is a timeline diagram drawn with 11 loose shapes, so it has no figure that can be cut out.
The model still made both lesson sections figures of a made-up id, s1f1. Code left the id out, both
sections were then left out as empty figure sections, the plan kept no section, and the video stopped
on "Source review stopped the chapter. There are no source entries or no narratable sections."

Now a figure section whose figures were all made up shows its slide's own words instead.
"""
import json

from pipeline import errors, knobs as knob_defs, lesson
from pipeline.schemas import SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#D3D3D3", background="#FFFFFF", text="#222222")
ALL = list(lesson.COMPONENTS)

LINES = ["Interictal\n(far from any seizure)", "Preictal\n(length = SOP)", "Postictal\n(excluded)", "Excluded",
         "SPH Ictal", "Seizure onset", "(b) Evaluating an alarm_{Alarm raised}", "SPH SOP", "time"]
SLIDE = SlideIR(number=1, title="(a) Labelling EEG windows for training", elements=[
    SlideElement(id="t", kind="title", text="(a) Labelling EEG windows for training"),
    *[SlideElement(id=f"e{n}", kind="text", text=text) for n, text in enumerate(LINES, 1)]])

# The plan of the run's last repair: two figure sections, both naming s1f1, which slide 1 does not have.
REPLY = json.dumps({"title": "EEG Window Labelling and Alarm Evaluation", "subtitle": "", "sections": [
    {"component": "figure", "heading": "(a) Labelling EEG windows for training", "source_slides": [1],
     "figures": ["s1f1"], "reason": "Displaying the diagram as a figure preserves its labels."},
    {"component": "figure", "heading": "(b) Evaluating an alarm_{Alarm raised}", "source_slides": [1],
     "figures": ["s1f1"], "reason": "Displaying the second diagram as a figure."}]})


def _evaluate(**overrides) -> dict:
    knobs = knob_defs.validate({"lesson_components": ALL, **overrides})
    return lesson.evaluate(REPLY, [SLIDE], THEME, knobs, None, False)


def test_a_figure_section_of_a_made_up_figure_shows_its_slides_words():
    outcome = _evaluate()
    sections = outcome["spec"]["sections"]
    # The plan keeps a section to narrate, made of slide 1's own words, and shows them once.
    assert len(sections) == 1, sections
    section = sections[0]
    assert section["component"] == "key_points" and section["source_slides"] == [1] and section["figures"] == []
    said = [item["text"] for item in section["items"]]
    assert "Preictal (length = SOP)" in said and "Seizure onset" in said and "time" in said
    # The heading is not repeated as a point.
    assert "(a) Labelling EEG windows for training" not in said
    checks = {check["name"]: check for check in outcome["checks"]}
    assert checks["slides_covered"]["status"] == "pass", checks["slides_covered"]
    assert checks["added_text"]["status"] == "pass"
    # Reported as a warning the repair can read, not a failed format.
    assert checks["format"]["status"] == "warn"
    notes = [finding["detail"] for finding in checks["format"]["findings"]]
    assert any(note.startswith(lesson.FIGURELESS_NOTE) for note in notes), notes
    assert all(errors.reply_type(note) == "figure_dropped" for note in notes if "figure" in note.casefold())


def test_without_key_points_the_words_become_a_text_section():
    sections = _evaluate(lesson_components=["text", "figure"])["spec"]["sections"]
    assert [section["component"] for section in sections] == ["text"]
    assert "Seizure onset" in sections[0]["text"]


def test_a_figure_section_with_a_real_figure_is_not_touched():
    from pipeline.schemas import Figure

    with_figure = SLIDE.model_copy(update={"figures": [Figure(id="s1f1", file="f.png", width=400, height=300)]})
    knobs = knob_defs.validate({"lesson_components": ALL})
    sections = lesson.evaluate(REPLY, [with_figure], THEME, knobs, None, False)["spec"]["sections"]
    assert sections[0]["component"] == "figure" and sections[0]["figures"] == ["s1f1"]


def test_the_video_gets_a_section_to_narrate():
    from pipeline import video_plan
    from pipeline.llm import LLMError

    spec = _evaluate()["spec"]
    asked = []

    def ask(system, user, context):
        asked.append(json.loads(user))
        raise LLMError("offline in this test", "network")

    content = video_plan.analyze("Labelling EEG windows", spec, [SLIDE], False, ask)
    # It gets past the "no narratable sections" stop: the model is asked to read slide 1's section.
    assert len(asked) == 1 and list(asked[0]["sections"]) == ["1"], content["findings"]
    assert asked[0]["sections"]["1"]["pages"] == [1]
