"""An illustration on every beat: planned by the model, checked and drawn by code, never text or an icon."""
import json

from pipeline import illustration as il

SOURCE = ("The atom has a small dense nucleus of protons and neutrons. Electrons occupy shells around the nucleus. "
          "The first shell holds 2 electrons and the second shell holds 8 electrons.")


class Result:
    input_tokens = output_tokens = 10
    latency = 0.1

    def __init__(self, text):
        self.text = text
        self.model, self.prompt_version, self.request_id, self.retries, self.truncated = "m", "p", "r", 0, False


ATOM = {"beat": 1, "layout": "structure", "title": "Atom", "items": [
    {"id": "n", "label": "nucleus", "role": "center"},
    {"id": "s1", "label": "first shell", "role": "ring", "parent": "n", "count": 2},
    {"id": "s2", "label": "second shell", "role": "ring", "parent": "n", "count": 8},
    {"id": "p", "label": "protons and neutrons", "role": "part", "parent": "n"}]}


def test_a_structure_from_source_words_and_numbers_passes():
    plan = il.BeatPlan.model_validate(ATOM)
    assert il.validate(plan, SOURCE, {"2", "8"}) == []


def test_invented_labels_numbers_and_broken_layouts_are_refused():
    bad = json.loads(json.dumps(ATOM))
    bad["items"][1]["label"] = "quantum foam layer"
    bad["items"][2]["count"] = 18
    problems = il.validate(il.BeatPlan.model_validate(bad), SOURCE, {"2", "8"})
    assert any("not in the source" in p for p in problems) and any("count 18" in p for p in problems)
    process = il.BeatPlan.model_validate({"beat": 1, "layout": "process", "items": [
        {"id": "a", "label": "nucleus", "role": "step"}]})
    assert il.validate(process, SOURCE, set())


def test_a_missing_or_failed_plan_becomes_a_hub_code_builds_from_the_beat():
    beat = {"say": "Electrons occupy shells around the nucleus, and the nucleus holds protons and neutrons."}
    hub = il.fallback(beat, "Atomic structure", SOURCE + " Atomic structure")
    assert hub.layout == "hub" and hub.items[0].role == "center" and len(hub.items) >= 3
    assert all(il.label_ok(i.label, SOURCE + " Atomic structure") for i in hub.items)


def test_the_plan_call_is_read_and_a_broken_reply_never_raises():
    beats = [{"say": "Electrons occupy shells around the nucleus.", "scene": {"claim_ids": []}}]
    good = lambda s, u, k: Result(json.dumps({"beats": [ATOM]}))
    plans, attempts = il.plan(beats, [1], None, {1: SOURCE}, {}, good)
    assert plans[1].layout == "structure" and attempts[0]["kind"] == "video_illustration"
    plans, attempts = il.plan(beats, [1], None, {1: SOURCE}, {}, lambda s, u, k: Result("not json"))
    assert plans == {} and any("error" in a for a in attempts)


def test_each_part_appears_when_the_narration_names_it():
    clip = {"words": [("Electrons", 0.0, 0.4), ("occupy", 0.5, 0.8), ("the", 0.9, 1.0), ("first", 1.1, 1.3),
                      ("shell", 1.4, 1.7)], "estimated_timing": False, "voice": 2.0}
    scene = il.scene(il.BeatPlan.model_validate(ATOM), clip)
    times = {i["id"]: i["at"] for i in scene["items"]}
    assert times["s1"] == round(1.1 - il.LEAD, 3) and times["n"] is None and scene["system"] == "illustration"
