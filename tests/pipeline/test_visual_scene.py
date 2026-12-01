"""The general visual engine: reusable parts planned by the model, checked and drawn by code."""
import json

from pipeline import semantic_scenes, visual_scene as vs

SOURCE = ("Lithium has mass number 7 and atomic number 3, so it has 3 protons, 4 neutrons and 3 electrons. "
          "Alpha particles were passed through gold foil; most were deflected by less than 5 degrees and 1 in 8000 "
          "bounced back. The electron has a relative mass of 1/2000 and a negative charge.")
ALLOWED = {"7", "3", "4", "5", "8000", "1", "2000"}

LITHIUM = {"beat": 3, "title": "Building a lithium-7 atom", "parts": [
    {"id": "nuc", "kind": "cluster", "x": 50, "y": 50, "size": 14,
     "members": [{"sign": "+", "tone": "positive", "count": 3}, {"sign": "0", "tone": "neutral", "count": 4}]},
    {"id": "shell", "kind": "ring", "x": 50, "y": 50, "size": 30, "count": 3, "sign": "-", "tone": "negative"},
    {"id": "z", "kind": "label", "x": 15, "y": 25, "text": "atomic number", "to": "nuc"}],
    "steps": [{"words": "3 protons", "show": ["nuc"]}, {"words": "electrons", "show": ["shell", "z"]}]}

FOIL = {"beat": 13, "title": "Gold foil", "parts": [
    {"id": "src", "kind": "box", "x": 15, "y": 50, "size": 14, "text": "alpha particles"},
    {"id": "foil", "kind": "box", "x": 60, "y": 50, "size": 6, "text": "gold foil"},
    {"id": "p1", "kind": "path", "from": "22 50", "end": [90, 45], "bend": 0.05},
    {"id": "p2", "kind": "path", "from": "src", "end": [20, 80], "bend": 0.8},
    {"id": "lab", "kind": "label", "x": 35, "y": 88, "text": "1 in 8000 bounced back", "to": "p2"}], "steps": []}

ELECTRON = {"beat": 7, "parts": [{"id": "e", "kind": "card", "text": "electron", "sign": "-", "tone": "negative",
                                  "rows": [{"k": "relative mass", "v": "1/2000"}, {"k": "charge", "v": "negative"}]}]}


def _plan(raw):
    return vs.Plan.model_validate(vs._flatten(json.loads(json.dumps({"beats": [raw]})))).beats[0]


def test_three_different_visuals_are_built_from_the_same_parts_and_pass_their_checks():
    kinds = set()
    for raw in (LITHIUM, FOIL, ELECTRON):
        visual = _plan(raw)
        assert vs.validate(visual, SOURCE, ALLOWED) == [], raw["beat"]
        kinds |= {p.kind for p in visual.parts}
        code = semantic_scenes.render("Atoms", vs.scene(visual, {"words": [], "estimated_timing": True, "voice": 6}))
        assert "SS_SEMANTIC" in code and '"visual"' in code
    assert {"cluster", "ring", "label", "box", "path", "card"} <= kinds


def test_an_invented_count_or_label_is_refused():
    bad = json.loads(json.dumps(LITHIUM))
    bad["parts"][0]["members"][1]["count"] = 6                  # six neutrons: not in the source
    bad["parts"][2]["text"] = "valence orbital hybrid"
    problems = vs.validate(_plan(bad), SOURCE, ALLOWED)
    assert any("6 in 'nuc'" in p for p in problems) and any("not in the source" in p for p in problems)


def test_harmless_shapes_a_model_writes_are_accepted():
    """Gemini wrote parts as {"id", "cluster": {...}}, step words as lists, path ends as "22 50"."""
    raw = {"beat": 1, "parts": [{"id": "nuc", "cluster": {"members": [{"sign": "+", "count": 3}], "size": 10}},
                                {"id": "p", "kind": "path", "from": "22 50", "to": "nuc"}],
           "steps": [{"words": ["3", "protons"], "show": "nuc"}]}
    visual = _plan(raw)
    assert visual.parts[0].kind == "cluster" and visual.parts[1].start == [22.0, 50.0]
    assert visual.steps[0].words == "3 protons" and visual.steps[0].show == ["nuc"]


def test_parts_shown_by_a_step_start_hidden_and_steps_follow_the_narration():
    clip = {"words": [("It", 0.0, 0.2), ("has", 0.3, 0.5), ("3", 0.6, 0.8), ("protons", 0.9, 1.3),
                      ("and", 1.4, 1.5), ("electrons", 2.0, 2.5)], "estimated_timing": False, "voice": 3}
    scene = vs.scene(_plan(LITHIUM), clip)
    visible = {p["id"]: p["visible"] for p in scene["parts"]}
    assert visible == {"nuc": False, "shell": False, "z": False}
    assert [s["at"] for s in scene["steps"]] == [0.4, 1.8] and scene["timing"] == "word timings"


def test_a_broken_reply_loses_only_its_own_beats_and_is_asked_again_once():
    """Run a12b7fca9529: one malformed spot in a 22 beat reply drew every beat as a fallback."""
    calls = []

    class Result:
        input_tokens = output_tokens = 1
        latency = 0.1

        def __init__(self, text):
            self.text = text
            self.model, self.prompt_version, self.request_id, self.retries, self.truncated = "m", "p", "r", 0, False

    def ask(system, user, knobs):
        wanted = [b["beat"] for b in json.loads(user)["beats"]]
        calls.append(wanted)
        if len(calls) == 1:                                     # the first batch comes back broken
            return Result('{"beats": [ {"beat": 1, "parts": [ {"id": oops} ] } ]}')
        return Result(json.dumps({"beats": [{**ELECTRON, "beat": n} for n in wanted]}))
    beats = [{"say": "The electron has a negative charge.", "scene": {"claim_ids": []}}] * 8
    found, attempts = vs.plan(beats, list(range(1, 9)), None, {}, ask)
    assert sorted(found) == list(range(1, 9))
    assert calls[0] == [1, 2, 3, 4, 5, 6] and calls[1] == [1, 2, 3, 4, 5, 6] and calls[2] == [7, 8]


def test_every_subject_exemplar_passes_the_same_checks_as_a_real_visual():
    """The library the planner learns from (math, AI, code, physics, chemistry, biology, engineering, medicine)."""
    from pipeline.checks.closeness import number_set
    library = json.loads((vs._EXAMPLES).read_text(encoding="utf-8"))
    assert set(library) == {"math", "ai_ml", "code", "physics", "chemistry", "biology", "engineering", "medicine"}
    for subject, items in library.items():
        for example in items:
            visual = _plan(example["visual"])
            assert vs.validate(visual, example["source"] + " " + visual.title, number_set([example["source"]])) == [], \
                (subject, example["name"])


def test_a_formula_is_drawn_by_code_and_can_never_run_as_code():
    f = vs.formula("x^2")
    assert f(3) == 9 and vs.formula("sin(2x)")(0) == 0
    for bad in ('__import__("os")', "x.real", "open('f')", "[x for x in ()]", "lambda: 1"):
        assert vs.formula(bad) is None, bad
    chart = _plan({"beat": 1, "parts": [{"id": "c", "kind": "chart", "xr": [0, 2], "yr": [0, 4],
                                         "series": [{"expr": "x**2"}]}]}).parts[0]
    points = vs.sample(chart)[0]["points"]
    assert points[0] == [0, 0] and points[-1] == [2, 4]


def test_the_planner_gets_examples_of_the_decks_subject():
    assert vs.subject_of("the neural network training loss falls") == "ai_ml"
    assert vs.subject_of("a binary tree algorithm in python") == "code"
    system = vs._examples({"subject": "Calculus"}, {"beats": [{"narration": "the derivative of x squared"}]})
    assert "Examples of good visuals" in system and "tangent" in system


def test_illustrative_chart_data_is_allowed_only_when_marked_and_then_noted():
    raw = {"beat": 1, "parts": [{"id": "c", "kind": "chart", "xr": [0, 10], "yr": [0, 2],
                                 "series": [{"points": [[0, 1.7], [5, 0.3]]}]}]}
    assert any("illustrative" in p for p in vs.validate(_plan(raw), SOURCE, ALLOWED))
    raw["parts"][0]["illustrative"] = True
    visual = _plan(raw)
    assert vs.validate(visual, SOURCE, ALLOWED) == []
    assert "Illustrative data." in vs.scene(visual, {"words": [], "estimated_timing": True})["note"]
