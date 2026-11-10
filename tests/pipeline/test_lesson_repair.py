"""Tests for the lesson repair: the model returns only the sections it changes.

Before, a repair sent the whole plan back and the model returned a whole new plan,
so one small failure could change sections that had already passed. Now code
merges the changes into the previous plan, then builds and checks the whole page.
"""
import json
import random

from pipeline import config, errors, lesson, pipeline
from pipeline import knobs as knob_defs
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
SLIDES = [
    SlideIR(number=1, title="Sorting", elements=[
        SlideElement(id="a", kind="title", text="Sorting"),
        SlideElement(id="b", kind="text", text="A stable sort keeps equal elements in their original order"),
        SlideElement(id="c", kind="text", text="Bubble sort compares neighbours and swaps them"),
    ]),
    SlideIR(number=2, title="Merging", elements=[
        SlideElement(id="d", kind="title", text="Merging"),
        SlideElement(id="e", kind="text", text="Merge sort splits the list and merges the halves"),
    ]),
]
ALL = list(lesson.COMPONENTS)
STABLE = {"component": "callout", "heading": "Stability", "source_slides": [1], "reason": "A definition.",
          "text": "A stable sort keeps equal elements in their original order"}
BUBBLE = {"component": "text", "heading": "Bubble sort", "source_slides": [1], "reason": "Prose.",
          "text": "Bubble sort compares neighbours and swaps them"}
MERGE = {"component": "text", "heading": "Merge sort", "source_slides": [2], "reason": "Prose.",
         "text": "Merge sort splits the list and merges the halves"}
INVENTED = {**MERGE, "text": "Merge sort splits the list and merges the halves. It is always the fastest sort."}


def knobs(**overrides) -> dict:
    return knob_defs.validate({"lesson_components": ALL, **overrides})


def previous(*sections: dict) -> dict:
    return {"title": "Sorting", "subtitle": "", "sections": list(sections)}


def checks(outcome: dict) -> dict:
    return {check["name"]: check for check in outcome["checks"]}


# ------------------------------------------------------------ applying a patch
def test_a_patch_replaces_inserts_and_removes_by_section_number():
    old = previous(STABLE, BUBBLE, INVENTED)
    reply = json.dumps({"replace": {"3": MERGE}, "insert_after": {"0": [BUBBLE]}, "remove": [2]})
    merged, notes = lesson.apply_patch(old, reply)
    assert notes == []
    assert merged["sections"] == [BUBBLE, STABLE, MERGE]
    assert merged["title"] == "Sorting"


def test_sections_the_patch_does_not_name_stay_exactly_as_they_were():
    old = previous(STABLE, BUBBLE, INVENTED)
    merged, _ = lesson.apply_patch(old, json.dumps({"replace": {"3": MERGE}}))
    assert merged["sections"][:2] == [STABLE, BUBBLE]


def test_a_patch_can_change_only_the_title():
    merged, _ = lesson.apply_patch(previous(STABLE), '{"title": "Stable sorting"}')
    assert merged["title"] == "Stable sorting" and merged["sections"] == [STABLE]


def test_a_whole_plan_instead_of_a_patch_is_used_with_a_warning():
    whole = previous(STABLE, BUBBLE, MERGE)
    merged, notes = lesson.apply_patch(previous(STABLE), json.dumps(whole))
    assert merged == whole
    assert [errors.reply_type(note) for note in notes] == ["full_plan"]


def test_a_patch_naming_a_section_that_does_not_exist_is_a_bad_patch():
    merged, problems = lesson.apply_patch(previous(STABLE, BUBBLE), json.dumps({"replace": {"5": MERGE}}))
    assert merged is None
    assert "section 5" in problems[0] and "1 to 2" in problems[0]
    assert errors.reply_type(problems[0]) == "bad_patch"


def test_replacing_and_removing_the_same_section_is_a_bad_patch():
    reply = json.dumps({"replace": {"1": MERGE}, "remove": [1]})
    merged, problems = lesson.apply_patch(previous(STABLE), reply)
    assert merged is None and "both replaced and removed" in problems[0]


def test_a_reply_with_no_changes_is_a_bad_patch():
    merged, problems = lesson.apply_patch(previous(STABLE), '{"note": "all good"}')
    assert merged is None and errors.reply_type(problems[0]) == "bad_patch"


def test_a_broken_patch_is_bad_json():
    merged, problems = lesson.apply_patch(previous(STABLE), '{"replace": {"1": ')
    assert merged is None and errors.reply_type(problems[0]) == "bad_json"


# ------------------------------------------------------- checking the result
def test_a_patch_that_fixes_the_added_text_passes_and_keeps_what_the_model_wrote():
    first = lesson.evaluate(json.dumps(previous(STABLE, BUBBLE, INVENTED)), SLIDES, THEME, knobs(), None, False)
    assert checks(first)["added_text"]["status"] == "fail"
    reply = json.dumps({"replace": {"3": MERGE}})
    fixed = lesson.evaluate_patch(first["spec"], reply, SLIDES, THEME, knobs(), None, False)
    assert checks(fixed)["added_text"]["status"] == "pass"
    assert fixed["raw"] == reply
    assert [section["heading"] for section in fixed["spec"]["sections"]] == ["Stability", "Bubble sort", "Merge sort"]


def test_a_bad_patch_fails_the_format_check():
    outcome = lesson.evaluate_patch(previous(STABLE), '{"remove": [9]}', SLIDES, THEME, knobs(), None, False)
    assert outcome["html"] is None and outcome["spec"] is None
    assert [check["status"] for check in outcome["checks"]] == ["fail"]
    assert errors.from_checks(outcome["checks"]) == ["bad_patch"]


def test_a_whole_plan_in_a_repair_shows_as_a_warning():
    whole = json.dumps(previous(STABLE, BUBBLE, MERGE))
    outcome = lesson.evaluate_patch(previous(STABLE), whole, SLIDES, THEME, knobs(), None, False)
    assert checks(outcome)["format"]["status"] == "warn"
    assert "full_plan" in errors.from_checks(outcome["checks"])


# ------------------------------------------- findings say where the problem is
def test_added_text_names_its_section_and_lost_text_names_its_slide():
    outcome = lesson.evaluate(json.dumps(previous(STABLE, INVENTED)), SLIDES, THEME, knobs(), None, False)
    added = checks(outcome)["added_text"]["findings"]
    lost = checks(outcome)["lost_text"]["findings"]
    assert added and added[0]["detail"].startswith("Section 2: ")
    assert any("from slide 1 is missing" in finding["detail"] and "Bubble sort" in finding["detail"]
               for finding in lost)


def test_every_rendered_section_carries_its_place_in_the_plan():
    outcome = lesson.evaluate(json.dumps(previous(STABLE, BUBBLE, MERGE)), SLIDES, THEME, knobs(), None, False)
    for number in (1, 2, 3):
        assert f'data-section="{number}"' in outcome["html"]


def test_every_part_of_a_split_table_keeps_its_section_number():
    rows = [[f"row {index}", str(index)] for index in range(20)]
    table = {"component": "table", "heading": "Rows", "headers": ["name", "value"], "rows": rows,
             "source_slides": [1], "reason": "Data."}
    outcome = lesson.evaluate(json.dumps(previous(STABLE, table)), SLIDES, THEME,
                              knobs(lesson_layout="slides"), None, False)
    assert outcome["html"].count('data-section="2"') >= 3


def test_the_previous_plan_is_numbered_and_leaves_out_empty_fields():
    spec = lesson.evaluate(json.dumps(previous(STABLE, BUBBLE)), SLIDES, THEME, knobs(), None, False)["spec"]
    text = lesson.numbered_plan(spec)
    lines = text.splitlines()
    assert lines[1].startswith("Section 1: ") and lines[2].startswith("Section 2: ")
    assert '"items"' not in text and '"attribution"' not in text


def test_a_long_previous_plan_is_cut_between_sections():
    long = {**BUBBLE, "text": "Bubble sort compares neighbours and swaps them " * 100}
    text = lesson.numbered_plan(previous(*[long] * 10))
    assert "They stay as they are." in text
    for line in text.splitlines()[1:-1]:
        json.loads(line.split(": ", 1)[1])                 # every section shown is whole


# ------------------------------------------------------- the repair loop itself
def _run_lesson(tmp_path, monkeypatch, replies: list[str], **overrides) -> tuple[dict, list[str]]:
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    (tmp_path / "r1").mkdir()
    sent: list[str] = []

    def fake_call(provider, model, system, user, images, knob_values, context):
        sent.append(user)
        return LLMResult(text=replies[len(sent) - 1], output_tokens=len(replies[len(sent) - 1]))

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    run = {"id": "r1", "knobs": knobs(repair_loops=2, **overrides), "model": "test",
           "progress": {"done": 0, "total": 1, "message": ""}, "results": []}
    deck = Deck(id="d1", name="Sorting", kind="pdf", slides=SLIDES)
    pipeline._process_lesson(run, deck, {}, THEME, SLIDES, 1, None, {})
    return run["results"][0], sent


def test_the_repair_loop_asks_for_changes_and_keeps_the_passing_sections(tmp_path, monkeypatch):
    first = json.dumps(previous(STABLE, BUBBLE, INVENTED))
    result, sent = _run_lesson(tmp_path, monkeypatch, [first, json.dumps({"replace": {"3": MERGE}})])
    assert len(sent) == 2
    assert "Return one JSON object that holds only your changes" in sent[1]
    findings, plan_shown = sent[1].split("Your previous plan")
    assert "Section 3: " in findings and "Section 3: " in plan_shown
    assert result["status"] == "pass"
    assert [attempt["kind"] for attempt in result["attempts"]] == ["generate", "repair"]
    assert result["spec"]["sections"][0]["text"] == STABLE["text"]


def test_with_no_usable_plan_the_repair_asks_for_the_whole_plan(tmp_path, monkeypatch):
    whole = json.dumps(previous(STABLE, BUBBLE, MERGE))
    result, sent = _run_lesson(tmp_path, monkeypatch, ['{"title": "Sorting", "sections": [', whole])
    assert "Return the corrected plan as one JSON object" in sent[1]
    assert result["status"] == "pass"


def test_the_mock_model_repairs_a_lesson_with_a_patch():
    spec = previous(STABLE, BUBBLE, INVENTED)
    context = {"slides": [slide.model_dump() for slide in SLIDES], "previous": spec, "repair": True}
    reply = lesson.mock_patch(context, knobs(), 0.0, random.Random(1))
    merged, notes = lesson.apply_patch(spec, reply)
    assert merged is not None and notes == [] and "sections" not in json.loads(reply)
