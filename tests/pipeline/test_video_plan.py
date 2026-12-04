"""Content review precedes script writing and uses the chapter's source, not a sample answer."""
import json

from pipeline import video, video_plan
from pipeline.llm import LLMResult, _openai_params
from pipeline.schemas import SlideIR, Theme


def slides():
    return [SlideIR(number=3, elements=[
        {"id": "text", "kind": "text", "text": "To count the sample outcomes, combine 2 and 6."},
        {"id": "table", "kind": "table", "text": "x | 0 | 1\ny | 2 | 6"},
    ])]


SPEC = {"title": "Counting outcomes", "sections": [
    {"heading": "Count the outcomes", "component": "text", "text": "Combine the outcome counts.",
     "source_slides": [3]}]}
UNDERSTANDING = {"subject": "statistics", "level": "introductory", "topics": [
    {"section": 1, "objective": "Combine disjoint counts", "claims": [
        {"id": "count", "statement": "The two counts add together", "kind": "calculation", "sources": ["p3e1"]}]}]}
VERIFIED = {"claims": [
    {"id": "count", "verdict": "verified", "reason": "There are eight outcomes in the two groups.",
     "calculation": {"expression": "2 + 6", "result": "8"}}]}


def test_gemini_understands_and_recalculates_before_the_script():
    modes = []

    def ask(system, user, context):
        mode = context["mode"]
        modes.append(mode)
        assert context["effort"] == "high" and context["response_schema"]["type"] == "object"
        if mode == "video_understanding":
            assert '"rows": [["x", "0", "1"], ["y", "2", "6"]]' in user
            assert "Gemini" not in user
            return LLMResult(text=json.dumps(UNDERSTANDING))
        assert '"id": "count"' in user and "recalculate" in system.lower()
        return LLMResult(text=json.dumps(VERIFIED))

    content = video_plan.analyze("Counting outcomes", SPEC, slides(), False, ask)
    assert modes == ["video_understanding", "video_verify"]
    assert content["status"] == "pass"
    assert content["approved"]["count"]["calculation"]["result"] == "8"


def test_a_model_claim_cannot_override_source_evidence_or_the_independent_check():
    review = {"claims": [
        {"id": "count", "verdict": "verified", "reason": "It adds to ten.",
         "calculation": {"expression": "2 + 6", "result": "10"}}]}
    answers = iter((UNDERSTANDING, review))
    content = video_plan.analyze("Counting outcomes", SPEC, slides(), False,
                                 lambda *args: LLMResult(text=json.dumps(next(answers))))
    assert content["status"] == "warn" and content["approved"] == {}
    assert content["findings"][0]["claim"] == "count"

    invented = {**UNDERSTANDING, "topics": [
        {"section": 1, "objective": "Count", "claims": [
            {"id": "count", "statement": "Claim", "kind": "fact", "sources": ["invented"]}]}]}
    content = video_plan.analyze("Counting outcomes", SPEC, slides(), False,
                                 lambda *args: LLMResult(text=json.dumps(invented)))
    assert content["status"] == "fail"


def test_verified_scene_metadata_is_bound_to_the_claims_of_that_section():
    content = {"approved": {"count": {"section": 1, "sources": ["p3e1"]}},
               "blocked": [{"id": "missing", "section": 1}]}
    scene = {"title": "Add the counts", "objective": "Combine disjoint counts",
             "claim_ids": ["count"], "visual_purpose": "Compare the two groups",
             "transition": "cut"}
    assert video_plan.check_scenes([{"section": 1, "scene": scene}], content) == []
    for bad in ("missing", "invented"):
        failed = video_plan.check_scenes([{"section": 1, "scene": {**scene, "claim_ids": [bad]}}], content)
        assert failed and bad in failed[0]["detail"]


def test_json_schema_is_configured_only_for_the_targeted_request():
    provider = {"id": "gemini", "max_tokens_param": "max_tokens"}
    base = {"max_tokens": 5000, "effort": "high"}
    wire = _openai_params(provider, {**base, "video_response_schema": {"type": "object"},
                                      "video_schema_name": "video_verify"})
    assert wire["reasoning_effort"] == "high"
    assert wire["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert "response_format" not in _openai_params(provider, base)


def test_scene_rejects_a_duplicate_or_an_absent_joint_probability():
    content = {"approved": {"joint": {"section": 1, "table": {
        "rows": ["0", "1"], "columns": ["0", "1"], "cells": [["1/4", "1/4"], ["1/4", "1/4"]]}}},
        "blocked": []}
    scene = {"title": "Possible cases", "objective": "Count the event", "claim_ids": ["joint"],
             "visual_purpose": "Highlight the cells", "transition": "cut"}
    def check(say):
        return video_plan.check_scenes([{"section": 1, "scene": scene, "say": say}], content)

    assert "missing" in check("Add P(2,0) to the total.")[0]["detail"]
    assert "twice" in check("The result is P(0,0) + P(0,1) + P(0,1).")[0]["detail"]
    assert check("The event covers P(0,0) and P(0,1).") == []


def test_the_verified_plan_is_used_before_narration_and_rendering(tmp_path):
    from pipeline import knobs

    events = []
    scene = {"title": "Count both groups", "objective": "Combine disjoint counts", "claim_ids": ["count"],
             "visual_purpose": "Show why the counts add", "transition": "cut"}
    def ask(system, user, context):
        mode = context["mode"]
        events.append(mode)
        if mode == "video_understanding":
            result = UNDERSTANDING
        elif mode == "video_verify":
            result = VERIFIED
        else:
            assert '"result": "8"' in user
            result = {"beats": [{"section": 1, "scene": scene, "say":
                                 "Combine 2 and 6 to count 8 sample outcomes."}]}
        return LLMResult(text=json.dumps(result))

    settings = knobs.validate({"video_animation": "illustrated", "video_voice": "mock", "video_director": False,
                               "video_mp4": False, "video_ai_images": False, "video_online_art": False})
    result = video.make_chapter(tmp_path, SPEC["title"], SPEC, slides(), Theme(), settings, {}, None, ask,
                                stage=events.append, use_source_plan=True)
    assert events[:5] == ["plan", "video_understanding", "video_verify", "script", "video_script"]
    assert result["has_player"], result["checks"]
    assert result["beats"][0]["scene"] == {**scene, "givens": [], "goal": ""}   # givens and goal: network steps
    assert (tmp_path / "education_plan.json").exists()
    assert any(item["name"] == "education_review" and item["status"] == "pass" for item in result["checks"])


def test_a_combinatorial_proof_can_compute_the_population_from_source_counts():
    proof = video_plan.Calculation(expression="choose(2 + 6, 2)", result="28")
    assert video_plan._arithmetic_problem(proof, ["There are 2 red counters and 6 blue counters."]) == ""
    assert video_plan._arithmetic_problem(proof.model_copy(update={"result": "29"}), ["There are 2 and 6."])


def test_a_cross_page_exercise_keeps_local_and_adjacent_evidence():
    from copy import deepcopy

    source = [SlideIR(number=2, elements=[{"id": "setup", "kind": "text", "text": "Start with 2."}]), *slides()]
    draft = deepcopy(UNDERSTANDING)
    draft["topics"][0]["claims"][0]["sources"] = ["p2e1", "p3e1"]
    replies = iter((draft, VERIFIED))
    content = video_plan.analyze("Counting outcomes", SPEC, source, False,
                                 lambda *a: LLMResult(text=json.dumps(next(replies))))

    assert content["status"] == "pass"
    assert content["approved"]["count"]["sources"] == ["p2e1", "p3e1"]


def test_an_unknown_citation_is_withheld_without_discarding_the_other_claims():
    from copy import deepcopy

    draft = deepcopy(UNDERSTANDING)
    draft["topics"][0]["claims"].append(
        {"id": "wrong", "statement": "Unrelated material.", "kind": "fact", "sources": ["invented"]})
    replies = iter((draft, VERIFIED))

    def ask(system, user, context):
        if context["mode"] == "video_verify":
            assert '"id": "wrong"' not in user
        return LLMResult(text=json.dumps(next(replies)))

    content = video_plan.analyze("Counting outcomes", SPEC, slides(), False, ask)
    assert content["status"] == "warn"
    assert list(content["approved"]) == ["count"]
    assert content["blocked"] == [{"id": "wrong", "section": 1}]
    assert "unknown source ID" in content["findings"][0]["detail"]


def test_an_adjacent_page_cannot_be_the_only_evidence_for_a_claim():
    from copy import deepcopy

    source = [SlideIR(number=2, elements=[{"id": "setup", "kind": "text", "text": "An earlier exercise."}]), *slides()]
    draft = deepcopy(UNDERSTANDING)
    draft["topics"][0]["claims"][0]["sources"] = ["p2e1"]
    content = video_plan.analyze("Counting outcomes", SPEC, source, False,
                                 lambda *a: LLMResult(text=json.dumps(draft)))
    assert content["status"] == "fail"
    assert not content["approved"]


def test_continuing_an_objective_requires_new_claims_and_a_new_visual_action():
    content = {"approved": {
        "airway": {"section": 1, "sources": ["p1e1"]},
        "alveolus": {"section": 1, "sources": ["p1e2"]},
    }}
    first = {"title": "Airway", "objective": "Describe the route of air", "claim_ids": ["airway"],
             "visual_purpose": "Show the airway branching", "transition": "cut"}
    later = {**first, "title": "Alveolus", "claim_ids": ["alveolus"],
             "visual_purpose": "Highlight the airspace at the end", "transition": "continue"}

    def check(second):
        return video_plan.check_scenes([{"section": 1, "scene": first}, {"section": 1, "scene": second}], content)

    assert check(later) == []
    assert check({**later, "claim_ids": ["airway"]})            # nothing new: a repeat
    # Row R98: steps that each add a claim are a sequence, whatever their wording or transition; repeated
    # pictures are the visual layer's concern, and tidy_scenes sets the transition to continue.
    assert check({**later, "visual_purpose": first["visual_purpose"]}) == []
    assert check({**later, "transition": "cut"}) == []


def test_verified_symbolic_formula_is_kept_only_from_the_approved_beat_source():
    formula = "V_C(t) = V_s (1 - exp(-t / (R C)))"
    source = {"equation": formula, "words": "The curve approaches the source voltage."}
    other = {"equation": "V_C(0) = 0"}
    beat = {"section": 1, "scene": {"claim_ids": ["formula"]}}
    claim = {"section": 1, "statement": f"During charging, {formula}.", "kind": "fact"}
    assert video_plan.verified_source_equations(beat, {"approved": {"formula": claim}}, [source, other]) == [source]
    assert video_plan.verified_source_equations(beat, {"approved": {}}, [source]) == []
    wrong_section = {**claim, "section": 2}
    assert video_plan.verified_source_equations(beat, {"approved": {"formula": wrong_section}}, [source]) == []
    altered = {**claim, "statement": formula.replace("1 -", "1 +")}
    assert video_plan.verified_source_equations(beat, {"approved": {"formula": altered}}, [source]) == []

def test_symbolic_relationship_uses_the_printed_operands_without_numeric_proof():
    source = [SlideIR(number=3, elements=[{"id": "formula", "kind": "text",
        "text": "The neutron number (N) = mass number (A) - atomic number (Z)."}])]
    spec = {"sections": [{"source_slides": [3]}]}
    claim = {"id": "relation", "kind": "calculation", "sources": ["p3e1"],
             "statement": "The neutron number (N) is calculated by subtracting the atomic number (Z) from the mass number (A)."}
    verified = {"claims": [{"id": "relation", "verdict": "verified", "reason": "The source defines the relationship."}]}

    def check(statement):
        understanding = {"subject": "Physics", "level": "Introductory", "topics": [
            {"section": 1, "objective": "Understand notation", "claims": [{**claim, "statement": statement}]}]}
        replies = iter([understanding, verified])
        return video_plan.analyze("Atomic structure", spec, source, False,
                                  lambda *_: LLMResult(text=json.dumps(next(replies))))

    assert check(claim["statement"])["approved"]["relation"]["kind"] == "relationship"
    assert not check("N = Z - A.")["approved"]
    assert not check("For hydrogen, the neutron number (N) is 2.")["approved"]


def test_adjacent_source_is_reviewed_and_distant_source_stays_held():
    source = [SlideIR(number=n, elements=[{"id": "text", "kind": "text", "text": text}]) for n, text in [
        (3, "Hydrogen isotopes"), (4, "Deuterium has one proton and one neutron."),
        (7, "Tritium has one proton and two neutrons.")]]
    spec = {"sections": [{"heading": "Hydrogen isotopes", "source_slides": [3]}]}
    claims = [{"id": key, "kind": "fact", "sources": [ref], "statement": statement}
              for key, ref, statement in [("near", "p4e1", source[1].elements[0].text),
                                          ("far", "p7e1", source[2].elements[0].text)]]
    understanding = {"subject": "Physics", "level": "Introductory", "topics": [
        {"section": 1, "objective": "Explain isotopes", "claims": claims}]}

    def ask(_system, user, ctx):
        if ctx["mode"] == "video_understanding":
            return LLMResult(text=json.dumps(understanding))
        reviewed = json.loads(user)["understanding"]["topics"][0]["claims"]
        assert [c["id"] for c in reviewed] == ["near"]
        return LLMResult(text=json.dumps({"claims": [
            {"id": "near", "verdict": "verified", "reason": "The adjacent page gives both particles."}]}))

    content = video_plan.analyze("Atomic structure", spec, source, False, ask)
    assert content["approved"]["near"]["sources"] == ["p4e1"]
    assert content["blocked"] == [{"id": "far", "section": 1}]


def test_every_stage_the_video_reports_is_one_the_app_knows():
    """Row R113: a new 'evidence' stage raised KeyError in the app's progress words and stopped a real run."""
    import inspect
    import re

    from pipeline import pipeline as app_pipeline, video
    known = set(re.search(r"words = \{([^}]*)\}", inspect.getsource(app_pipeline)).group(1).split('"')[1::4])
    used = set(re.findall(r'\bstage\("(\w+)"\)', inspect.getsource(video)))
    assert used <= known, used - known
