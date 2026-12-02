"""Tests for the educational intelligence modules. None of them call a model."""
import json
from pathlib import Path

import pytest

from edu_intel.director import plan as D
from edu_intel.quality import checks as Q
from edu_intel.scene_spec import registry as R

SPECS = sorted((Path(__file__).parents[1] / "prototypes" / "specs").glob("*.json"))


# ------------------------------------------------------------------------------------------------- registry
@pytest.mark.parametrize("path", SPECS, ids=[p.stem for p in SPECS])
def test_every_prototype_spec_is_valid(path):
    issues = R.validate(json.loads(path.read_text(encoding="utf-8")))
    assert not [i for i in issues if i.severity == "error"], [str(i) for i in issues]


def test_twenty_five_prototypes_cover_five_disciplines():
    disciplines = {json.loads(p.read_text(encoding="utf-8"))["discipline"] for p in SPECS}
    assert len(SPECS) == 25 and {"engineering", "mathematics", "physics", "computer science"} <= disciplines


def _minimal():
    return {"version": "0.1", "id": "t", "title": "T", "objective": "O",
            "source": {"claims": [{"id": "c1", "text": "A battery drives current."}]},
            "elements": [{"id": "bat", "type": "entity", "symbol": "battery", "label": "battery"}],
            "narration": [{"id": "n1", "text": "The battery drives current.", "claims": ["c1"]}],
            "timeline": [{"cue": "n1", "op": "draw", "target": "bat"}]}


def test_a_minimal_spec_is_valid():
    assert R.summary(R.validate(_minimal()))["errors"] == 0


def test_a_spec_that_sets_a_colour_or_a_position_breaks_the_design_rule():
    spec = _minimal()
    spec["elements"][0]["fill"] = "#ff0000"
    spec["elements"][0]["x"] = 300
    codes = [i.code for i in R.validate(spec)]
    assert codes.count("design_rule") == 2


def test_a_plot_axis_named_x_is_data_not_a_position():
    spec = _minimal()
    spec["elements"].append({"id": "g", "type": "plot", "x": {"label": "t", "min": 0, "max": 1},
                             "y": {"label": "v", "min": 0, "max": 1}, "series": []})
    spec["timeline"].append({"cue": "n1", "op": "show", "target": "g"})
    assert "design_rule" not in [i.code for i in R.validate(spec)]


def test_a_parameter_named_like_a_function_is_caught():
    """The prototype once named a capacitance C while C was the combinations function: the curve stayed flat."""
    spec = _minimal()
    spec["model"] = {"params": {"comb": 1, "R": 1}, "vars": {"v": "R*comb"}}
    assert "name_clash" in [i.code for i in R.validate(spec)]


def test_a_python_keyword_as_a_parameter_is_caught():
    spec = _minimal()
    spec["model"] = {"params": {"lambda": 0.7}, "vars": {}}
    assert "reserved_name" in [i.code for i in R.validate(spec)]


def test_unsafe_or_undefined_expressions_are_rejected():
    spec = _minimal()
    spec["model"] = {"params": {"a": 1}, "vars": {"v": "__import__('os')", "w": "a*b"}}
    codes = [i.code for i in R.validate(spec)]
    assert "unsafe_expression" in codes and "unknown_name" in codes


def test_dangling_references_floating_labels_and_unknown_cues_are_errors():
    spec = _minimal()
    spec["elements"].append({"id": "l", "type": "label", "target": "nothing", "text": "x"})
    spec["timeline"].append({"cue": "n9", "op": "draw", "target": "bat"})
    codes = [i.code for i in R.validate(spec)]
    assert "dangling_reference" in codes and "unknown_cue" in codes


def test_a_cue_with_nothing_changing_on_screen_is_reported():
    spec = _minimal()
    spec["narration"].append({"id": "n2", "text": "Now consider the resistor.", "claims": ["c1"]})
    assert "static_cue" in [i.code for i in R.validate(spec)]


# ------------------------------------------------------------------------------------------------- quality
def test_the_probability_video_sum_is_caught_and_correct_sums_pass():
    """Run d1cb809b6390 said 0.535 plus 0.214 equals 0.773; the sum is 0.749."""
    assert Q.arithmetic(["0.535 plus 0.214, which equals 0.773"]).status == "fail"
    assert Q.arithmetic(["adding 0.535 and 0.214 is 0.773"]).status == "fail"
    assert Q.arithmetic(["F(1) = 0.238 + 0.535 = 0.773", "0.987 − 0.238 = 0.749"]).status == "pass"


def test_rounded_results_are_accepted():
    assert Q.arithmetic(["0.2222 + 0.33333 = 0.555"]).status == "pass"


def test_reading_an_outline_and_not_explaining_fail():
    res = {r.name: r for r in Q.narration_quality(
        ["Let us examine our lecture outline.", "First, we cover vectors.", "Second, we study components."])}
    assert res["no_agenda_reading"].status == "fail" and res["explains"].status == "fail"
    assert res["explains"].suggestions


def test_explaining_narration_passes():
    res = {r.name: r for r in Q.narration_quality(
        ["The current shrinks because the capacitor pushes back, so less voltage is left for the resistor.",
         "That is why the curve bends over: for example, after one tau it has reached 63 percent."])}
    assert res["explains"].status == "pass"


def test_spoken_numbers_match_numbers_on_screen():
    assert "19.6" in Q.spoken_numbers("nineteen point six newtons")
    assert "30" in Q.spoken_numbers("thirty degrees")


def test_every_failed_check_says_why_and_what_to_change():
    for path in SPECS:
        for r in Q.score_spec(json.loads(path.read_text(encoding="utf-8"))):
            if r.status == "fail":
                assert r.reasons and r.suggestions, (path.stem, r.name)


# ------------------------------------------------------------------------------------------------- director
def _plan(steps, concepts=None):
    concepts = concepts or [
        D.Concept(id="v", name="voltage", kind="quantity", definition="push on charge", claims=["c1"], symbols=["V"]),
        D.Concept(id="i", name="current", kind="quantity", definition="flow of charge", claims=["c1"], symbols=["I"]),
        D.Concept(id="ohm", name="Ohm's law", kind="principle", definition="I = V/R", claims=["c2"], prerequisites=["v", "i"], symbols=["R"]),
    ]
    return D.Plan(title="Ohm", subject="circuits", level="university", claims={"c1": "x", "c2": "y"}, concepts=concepts,
                  relations=[D.Relation(source="i", type="proportional_to", target="v", claims=["c2"])],
                  objectives=[D.Objective(id="o1", statement="Apply Ohm's law", verb="apply", concepts=["ohm"])],
                  steps=[D.Step(**s) for s in steps])


GOOD = [
    {"id": "s1", "move": "introduce", "concepts": ["v"], "objective": "o1", "claims": ["c1"], "why": "what pushes charge"},
    {"id": "s2", "move": "introduce", "concepts": ["i"], "objective": "o1", "claims": ["c1"], "why": "what flows"},
    {"id": "s3", "move": "introduce", "concepts": ["ohm"], "relations": [0], "objective": "o1", "claims": ["c2"], "why": "how they relate"},
    {"id": "s4", "move": "worked_example", "concepts": ["ohm"], "objective": "o1", "claims": ["c2"], "equation": "I = V / R"},
    {"id": "s5", "move": "check", "concepts": ["ohm"], "objective": "o1"},
]


def test_a_well_ordered_plan_has_no_errors():
    assert not [f for f in D.check(_plan(GOOD)) if f.severity == "error"]


def test_a_concept_before_its_prerequisites_is_an_ordering_error():
    steps = [GOOD[2], GOOD[0], GOOD[1], GOOD[3], GOOD[4]]
    assert "prerequisite_order" in [f.code for f in D.check(_plan(steps))]


def test_introducing_twice_and_an_untaught_objective_are_reported():
    codes = [f.code for f in D.check(_plan([GOOD[0], GOOD[0]]))]
    assert "redundant_introduction" in codes
    plan = _plan(GOOD)
    plan.objectives.append(D.Objective(id="o2", statement="Explain power", verb="explain", concepts=["v"]))
    assert "objective_not_taught" in [f.code for f in D.check(plan)]


def test_an_equation_before_its_symbols_have_meaning_is_an_error():
    steps = [{"id": "s0", "move": "derive", "concepts": [], "objective": "o1", "claims": ["c2"], "equation": "I = V / R"}, *GOOD]
    assert "symbol_before_meaning" in [f.code for f in D.check(_plan(steps))]


def test_representation_is_chosen_by_relation_not_by_topic():
    plan = _plan(GOOD)
    assert D.choose_representation(plan.steps[2], plan) == "quantitative"      # proportional_to
    assert D.choose_representation(plan.steps[3], plan) == "mathematics"       # worked example with an equation


def test_beats_match_the_current_scene_schema():
    beats = D.to_beats(_plan(GOOD))
    for b in beats:
        sc = b["scene"]
        assert set(sc) == {"title", "objective", "visual_purpose", "transition", "claim_ids"}
        assert sc["transition"] in {"cut", "continue", "compare"} and len(sc["objective"]) <= 200


def test_a_strict_visual_reply_becomes_a_valid_spec():
    from edu_intel.prompts.visual_schema import Visual, to_spec
    reply = Visual.model_validate({"title": "Ohm", "objective": "I = V/R", "elements": [
        {"id": "loop", "type": "container", "layout": "loop"},
        {"id": "bat", "type": "entity", "symbol": "battery", "within": "loop", "label": "6 V"},
        {"id": "res", "type": "entity", "symbol": "resistor", "within": "loop", "label": "12 ohm"},
        {"id": "g", "type": "plot", "x_axis": {"label": "V", "min": 0, "max": 6}, "y_axis": {"label": "I", "min": 0, "max": 1},
         "series": [{"expr": "t/12"}]},
        {"id": "l", "type": "label", "target": "res", "text": "resistor"}],
        "params": [{"name": "R", "value": 12}], "vars": [{"name": "I", "expr": "6/R"}]}).model_dump()
    spec = {"version": "0.1", "id": "x", "title": "Ohm", "objective": "o", "source": {"claims": [{"id": "c1", "text": "I = V/R"}]},
            **to_spec(reply), "narration": [{"id": "n1", "text": "The battery pushes current through the resistor.", "claims": ["c1"]}],
            "timeline": [{"cue": "n1", "op": "draw", "target": "loop"}, {"cue": "n1", "op": "show", "target": "g"}]}
    assert not [i for i in R.validate(spec) if i.severity == "error"], [str(i) for i in R.validate(spec)]
    assert spec["elements"][1]["in"] == "loop" and spec["model"]["params"] == {"R": 12}


def test_malformed_elements_are_reported_not_crashed_on():
    spec = _minimal()
    spec["elements"] = ["a text element"]
    assert [i.code for i in R.validate(spec)] == ["malformed"]


def test_scene_repair_preserves_source_and_narration_and_normalizes_known_layout():
    from copy import deepcopy
    from edu_intel.evaluation.heldout import review_revision

    base = _minimal()
    base["narration"][0]["levels"] = {"beginner": "A battery moves charge."}
    base["elements"][0]["target"] = "absent"
    revised = deepcopy(base)
    revised["source"]["claims"][0]["text"] = "A new claim unsupported by the source."
    revised["narration"][0]["levels"] = ["beginner"]
    revised["narration"][0]["text"] = "The battery is made of silver."
    del revised["elements"][0]["target"]
    revised["elements"].append({"id": "group", "type": "container", "layout": "row"})
    revised["timeline"].append({"cue": "n1", "op": "show", "target": "group"})

    result, decision = review_revision(base, {"scene": revised, "changes": ["repair the layout"]})

    assert decision["status"] == "accepted"
    assert result["source"] == base["source"] and result["narration"] == base["narration"]
    assert result["elements"][-1]["layout"] == {"type": "row"}
    assert revised["elements"][-1]["layout"] == "row"


def test_scene_repair_fails_closed_if_quantitative_variable_remains_undefined():
    from copy import deepcopy
    from edu_intel.evaluation.heldout import review_revision

    base = _minimal()
    base["elements"] = [{"id": "bat", "type": "quantity", "kind": "counter", "var": "unknown"}]
    revised = deepcopy(base)
    revised["narration"][0]["levels"] = "beginner"

    result, decision = review_revision(base, {"scene": revised, "changes": ["adjust the format"]})

    assert result == base
    assert decision["status"] == "rejected"
    assert any("unknown_name" in message for message in decision["issues"])


def test_invalid_nested_scene_fields_report_their_own_paths():
    spec = _minimal()
    spec["narration"][0]["levels"] = ["beginner"]
    spec["elements"][0] = {"id": "bat", "type": "container", "layout": "row"}

    issues = {i.path: i.code for i in R.validate(spec)}

    assert issues["elements[0].layout"] == "malformed"
    assert issues["narration[0].levels"] == "malformed"
