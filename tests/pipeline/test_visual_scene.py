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
    """The library the planner learns from (math, AI, code, physics, chemistry, biology, engineering, medicine,
    physiology)."""
    from pipeline.checks.closeness import number_set
    library = json.loads((vs._EXAMPLES).read_text(encoding="utf-8"))
    assert set(library) == {"math", "ai_ml", "code", "physics", "chemistry", "biology", "engineering", "medicine",
                            "physiology"}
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


def test_an_image_is_kept_only_when_it_fits_and_is_explained_by_labels_on_its_parts(monkeypatch):
    """Even a real image is explained by the illustrator: labels on its parts, revealed as the voice names them."""
    import base64
    import io

    from PIL import Image

    from pipeline import commons_images, video

    buffer = io.BytesIO()
    Image.new("RGB", (600, 400), "white").save(buffer, format="PNG")
    uri = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    monkeypatch.setattr(commons_images, "lookup", lambda q: {"uri": uri, "title": "Ion channel", "source": "https://x",
                                                             "license": "CC BY-SA 4.0", "artist": "A", "credit": "Image: A, CC BY-SA, Wikimedia Commons"})

    class Result:
        input_tokens = output_tokens = 1
        latency = 0.1

        def __init__(self, text):
            self.text = text
            self.model, self.prompt_version, self.request_id, self.retries, self.truncated = "m", "p", "r", 0, False
    source = "The cell membrane holds ion channels that let ions cross."
    visual = _plan({"beat": 1, "parts": [{"id": "img", "kind": "image", "query": "ion channel membrane", "size": 50}]})

    def fits(system, user, knobs):
        assert knobs["mode"] == "video_annotate" and knobs["images"]
        return Result(json.dumps({"fits": True, "labels": [{"text": "cell membrane", "x": 20, "y": 50, "words": "membrane"},
                                                           {"text": "quantum tunnel", "x": 70, "y": 40}]}))
    figures, record = {}, {}
    explained, _, notes = video._explain_images(visual, 1, {"say": source}, figures, source, fits, record)
    labels = [p for p in explained.parts if p.kind == "label"]
    assert [l.text for l in labels] == ["cell membrane"] and labels[0].point == [20, 50] and labels[0].x == 8
    assert explained.parts[0].figure in figures and "CC BY-SA" in explained.parts[0].credit
    assert record["web_illustrations"]["1"]["license"] == "CC BY-SA 4.0"

    refused, _, notes = video._explain_images(visual, 2, {"say": source}, {}, source,
                                              lambda *a: Result('{"fits": false, "labels": []}'), {})
    assert refused.parts == [] and notes[0]["kind"] == "image_not_fitting"


def test_only_free_licences_are_accepted_and_the_credit_line_has_no_digits():
    from pipeline import commons_images as ci
    for ok in ("CC BY-SA 4.0", "CC BY 3.0", "CC0", "Public domain", "PD-US"):
        assert ci.FREE.match(ok), ok
    for bad in ("All rights reserved", "CC BY-NC 4.0", "Fair use", "GFDL"):
        assert not ci.FREE.match(bad), bad
    assert ci.credit_line("User123 <b>Jane</b>", "CC BY-SA 4.0") == "Image: User Jane, CC BY-SA, Wikimedia Commons"


def test_a_lone_box_or_a_repeated_title_is_too_little_to_explain():
    """CNN run 0a05c681543a: a citation box and a box repeating the title scored 1 of 5."""
    lone = _plan({"beat": 1, "title": "Batch normalization", "parts": [
        {"id": "b", "kind": "box", "text": "Batch normalization", "size": 30}]})
    problems = vs.validate(lone, SOURCE + " Batch normalization", ALLOWED)
    assert any("too little" in p for p in problems) and any("repeats the title" in p for p in problems)


class _Result:
    input_tokens = output_tokens = 1
    latency = 0.1

    def __init__(self, text):
        self.text = text
        self.model, self.prompt_version, self.request_id, self.retries, self.truncated = "m", "p", "r", 0, False


def test_a_bad_arrow_or_label_is_dropped_and_the_rest_of_the_drawing_kept():
    """BMEN 610 run 713e4ced5ee2: one arrow with no ends or one invented label cost the whole drawing in 15 beats."""
    raw = json.loads(json.dumps(LITHIUM))
    raw["parts"] += [{"id": "arr", "kind": "arrow", "text": "inflow"},                    # no ends
                     {"id": "bad", "kind": "label", "x": 80, "y": 80, "text": "Instructor", "to": "nuc"},
                     {"id": "sub", "kind": "label", "x": 80, "y": 70, "text": "electrons", "to": "arr"}]
    raw["steps"].append({"words": "electrons", "show": ["arr", "bad", "sub"]})
    visual = _plan(raw)
    assert vs.validate(visual, SOURCE, ALLOWED)
    pruned, removed = vs.prune(visual, SOURCE, ALLOWED)
    assert vs.validate(pruned, SOURCE, ALLOWED) == [] and removed
    assert [p.id for p in pruned.parts] == ["nuc", "shell", "z"]
    assert all(set(s.show) <= {"nuc", "shell", "z"} for s in pruned.steps)


def test_an_arrow_between_two_points_is_drawn():
    visual = _plan({"beat": 1, "parts": [{"id": "a", "kind": "particle", "sign": "+"},
                                         {"id": "b", "kind": "particle", "sign": "-", "x": 70},
                                         {"id": "f", "kind": "arrow", "start": [20, 40], "end": [80, 40]}]})
    assert vs.validate(visual, SOURCE, ALLOWED) == []


def test_a_failing_visual_is_planned_again_once_with_its_problems():
    seen = []

    def ask(system, user, knobs):
        seen.append(system)
        return _Result(json.dumps({"beats": [{**ELECTRON, "beat": 2}]}))
    beats = [{"say": "The electron has a negative charge.", "scene": {"claim_ids": []}}] * 2
    found, _ = vs.repair(beats, {2: ["arrow 'arr' needs from and to"]}, None, {}, ask)
    assert list(found) == [2] and "beat 2: arrow 'arr' needs from and to" in seen[0]


def test_image_points_in_pixels_or_out_of_range_are_brought_into_the_image():
    """BMEN 610: the vision reply gave x above 100 and the image was dropped."""
    import io

    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (600, 400), "white").save(buffer, format="PNG")
    reply = {"fits": True, "labels": [{"text": "cell membrane", "x": 300, "y": 200, "words": "membrane"},
                                      {"text": "ion channels", "x": 450, "y": 100}]}
    fits, spots, _ = vs.annotate(buffer.getvalue(), "membrane", "The cell membrane holds ion channels.",
                                 lambda *a: _Result(json.dumps(reply)))
    assert fits and [(s.x, s.y) for s in spots] == [(30.0, 20.0), (45.0, 10.0)]


def test_a_physiology_deck_gets_membrane_and_image_examples():
    assert vs.subject_of("the resting membrane potential comes from sodium and potassium ions") == "physiology"
    assert '"image"' in vs._examples(None, {"beats": [{"narration": "potassium ions cross the membrane"}]})


def test_placeholder_card_symbols_are_cleared_and_overlapping_labels_moved_apart():
    """LLM deck run 21732bae9bf0: identical "0" badges on cards and stacked labels scored 1 to 2 of 5."""
    visual = _plan({"beat": 1, "parts": [
        {"id": "a", "kind": "card", "text": "electron", "sign": "0", "x": 25},
        {"id": "b", "kind": "card", "text": "charge", "sign": "0", "x": 75},
        {"id": "l1", "kind": "label", "x": 50, "y": 20, "text": "relative mass", "to": "a"},
        {"id": "l2", "kind": "label", "x": 52, "y": 22, "text": "negative charge", "to": "a"}]})
    tidy = vs.tidy(visual)
    assert [p.sign for p in tidy.parts if p.kind == "card"] == ["", ""]
    labels = [p for p in tidy.parts if p.kind == "label"]
    assert abs(labels[0].y - labels[1].y) >= 6.5
    assert [p.sign for p in vs.tidy(_plan(ELECTRON)).parts] == ["-"]          # one meaningful symbol stays


def test_a_weak_drawing_is_planned_again_with_the_reviewers_words_and_a_lone_card_is_too_little():
    """BMEN 610 run 4175261bc10c: 13 weak drawings got no second try; single cards listing numbers scored 2 of 5."""
    seen = []

    def ask(system, user, knobs):
        seen.append(system)
        return _Result(json.dumps({"beats": [{**LITHIUM, "beat": 1}]}))
    beats = [{"say": "Lithium has 3 protons.", "scene": {"claim_ids": []}}]
    found, _ = vs.repair(beats, {1: ["scored 2 of 5. Problem: a text card. Fix: draw the ions."]}, None, {}, ask,
                         why=vs.REVIEWED)
    assert list(found) == [1] and "A reviewer watched" in seen[0] and "draw the ions" in seen[0]
    lone = _plan({"beat": 2, "parts": [{"id": "c", "kind": "card", "text": "electron",
                                       "rows": [{"k": "charge", "v": "negative"}]}]})
    assert any("too little" in p for p in vs.validate(lone, SOURCE, ALLOWED))


COMPARTMENTS = {"beat": 2, "title": "Two compartments", "parts": [
    {"id": "left", "kind": "box", "x": 28, "y": 55, "size": 36, "text": "left compartment"},
    {"id": "right", "kind": "box", "x": 72, "y": 55, "size": 36, "text": "right compartment"},
    {"id": "mem", "kind": "box", "x": 50, "y": 55, "size": 4, "text": "membrane"},
    {"id": "k1", "kind": "particle", "x": 22, "y": 55, "sign": "+", "size": 5},
    {"id": "c1", "kind": "particle", "x": 75, "y": 55, "sign": "-", "size": 5},
    {"id": "lab", "kind": "label", "x": 22, "y": 55, "text": "membrane", "to": "k1"}], "steps": []}


def test_a_label_on_a_drawn_part_moves_off_it_and_a_box_holding_ions_names_itself_above():
    """BMEN 610 run ff7128b86108: 'Right Compartment' over a '-' ion made the stage check show a page of text."""
    visual = _plan(COMPARTMENTS)
    label = next(p for p in vs.tidy(visual).parts if p.id == "lab")
    x0, y0, x1, y1 = vs._box(next(p for p in visual.parts if p.id == "k1"))
    assert not (y0 < label.y + 3.5 and label.y - 3.5 < y1)
    parts = {p["id"]: p for p in vs.scene(visual, {"words": [], "estimated_timing": True})["parts"]}
    assert parts["left"].get("label_top") and parts["right"].get("label_top") and not parts["mem"].get("label_top")
    assert [p.id for p in vs.bare(visual).parts] == ["left", "right", "mem", "k1", "c1"]


def test_a_crowd_shows_more_or_fewer_without_a_number_and_is_marked_not_to_scale():
    """BMEN 610 run d6241df2dbc0: one K and one Na stood for whole concentrations (2 of 5); crowds show more or fewer."""
    visual = _plan({"beat": 1, "parts": [
        {"id": "a", "kind": "particle", "crowd": True, "count": 9, "sign": "+", "x": 25, "size": 30},
        {"id": "b", "kind": "particle", "crowd": True, "count": 2, "sign": "+", "x": 75, "size": 30}],
        "steps": [{"words": "electron", "counts": {"a": 6}}]})
    assert vs.validate(visual, SOURCE, ALLOWED) == []
    assert "Not to scale" in vs.scene(visual, {"words": [], "estimated_timing": True})["note"]
    too_many = _plan({"beat": 1, "parts": [{"id": "a", "kind": "particle", "crowd": True, "count": 30, "sign": "+"},
                                           {"id": "b", "kind": "particle", "sign": "-"}]})
    assert any("at most 12" in p for p in vs.validate(too_many, SOURCE, ALLOWED))
    assert any("9 in 'a'" in p for p in vs.validate(_plan({"beat": 1, "parts": [
        {"id": "a", "kind": "cluster", "members": [{"sign": "+", "count": 9}]}]}), SOURCE, ALLOWED))   # a cluster is a fact


def test_an_equation_is_typeset_as_maths_and_must_be_the_sources():
    """BMEN 610: the Goldman equation was a cut-off sentence in a box; a formula is typeset and checked."""
    source = "The Nernst equation is E = (RT/zF) ln(Co/Ci) for one ion."
    visual = _plan({"beat": 1, "parts": [{"id": "eq", "kind": "equation", "math": "E = (RT/zF) ln(Co/Ci)"}]})
    assert vs.validate(visual, source, {"1"}) == []
    part = vs.scene(visual, {"words": [], "estimated_timing": True})["parts"][0]
    assert "<mfrac><mrow><mi>R</mi><mi>T</mi></mrow><mrow><mi>z</mi><mi>F</mi></mrow></mfrac>" in part["mathml"]   # RT over zF
    changed = _plan({"beat": 1, "parts": [{"id": "eq", "kind": "equation", "math": "E = (2RT/zF) log(Qo/Wi)"}]})
    problems = vs.validate(changed, source, {"1"})
    assert any("2 in equation" in p for p in problems) and any("not in the source" in p for p in problems)


def test_a_batch_that_breaks_twice_is_asked_one_beat_at_a_time_and_off_grid_numbers_are_kept():
    """BMEN 610 run 61c4aaf41c08: two broken batch replies left three beats with no drawing; x 120 cost a beat."""
    def ask(system, user, knobs):
        wanted = [b["beat"] for b in json.loads(user)["beats"]]
        if len(wanted) > 1:
            return _Result('{"beats": [ {"beat": 1, "parts": [ {"id": oops} ] } ]}')
        return _Result(json.dumps({"beats": [{**ELECTRON, "beat": wanted[0],
                                              "parts": [{**ELECTRON["parts"][0], "x": 120}]}]}))
    beats = [{"say": "The electron has a negative charge.", "scene": {"claim_ids": []}}] * 3
    found, _ = vs.plan(beats, [1, 2, 3], None, {}, ask)
    assert sorted(found) == [1, 2, 3] and found[1].parts[0].x == 100


def test_ready_images_found_by_code_are_offered_to_the_planner_for_picture_subjects():
    """Razan, 2 December 2026: biology has many real illustrations; use them instead of drawing boxes."""
    seen = []

    def ask(system, user, knobs):
        seen.append((system, json.loads(user)))
        return _Result(json.dumps({"beats": [{"beat": 1, "parts": [{"id": "img", "kind": "image", "figure": "web:1"}]}]}))
    beats = [{"say": "The sodium potassium pump moves ions.", "scene": {"claim_ids": [], "title": "Na-K pump"}}]
    found, _ = vs.plan(beats, [1], None, {}, ask, None, {1: [{"id": "web:1", "title": "Sodium Potassium Pump labeled"}]})
    assert seen[0][1]["beats"][0]["ready_images"][0]["id"] == "web:1" and "ready_images" in seen[0][0]
    assert found[1].parts[0].figure == "web:1"
    assert vs.image_phrase(beats[0]) == "Na-K pump"
    assert "physiology" in vs.PICTURE_SUBJECTS and "math" not in vs.PICTURE_SUBJECTS


def test_picture_subjects_offer_each_beat_its_ready_image():
    """Razan, 2 December 2026: biology has pictures already; the planner gets each beat's ready image to build on."""
    assert vs.subject_of("the resting membrane potential of the neuron, sodium and potassium") in vs.PICTURE_SUBJECTS
    assert vs.subject_of("the derivative of x squared and the integral") not in vs.PICTURE_SUBJECTS
    beat = {"say": "The pump moves sodium out.", "scene": {"title": "Sodium potassium pump", "claim_ids": []}}
    assert vs.image_phrase(beat) == "Sodium potassium pump"
    seen = []

    def ask(system, user, knobs):
        seen.append(json.loads(user))
        return _Result(json.dumps({"beats": [{"beat": 1, "parts": [{"id": "img", "kind": "image", "figure": "web:1"}]}]}))
    found, _ = vs.plan([beat], [1], None, {}, ask, None, {1: [{"id": "web:1", "title": "Sodium Potassium Pump"}]})
    assert seen[0]["beats"][0]["ready_images"] == [{"id": "web:1", "title": "Sodium Potassium Pump"}]
    assert found[1].parts[0].figure == "web:1" and "ready_images" in vs.PROMPT


def test_image_search_phrases_name_the_object_and_fall_back_to_the_title():
    """Run ebdffcfd5b6d: the title "Active Maintenance" found a heathland photo; the model names the object."""
    beats = [{"say": "The pump uses ATP.", "scene": {"title": "Active Maintenance"}},
             {"say": "Space charge neutrality holds.", "scene": {"title": "Charge Balance"}},
             {"say": "Ions cross.", "scene": {"title": "Ion Gradients"}}]
    reply = {"phrases": {"1": "sodium potassium pump diagram", "2": "", "3": "x"}}
    phrases, _ = vs.image_phrases(beats, [1, 2, 3], "physiology", lambda *a: _Result(json.dumps(reply)))
    assert phrases == {1: "sodium potassium pump diagram", 2: "", 3: "Ion Gradients"}
    broken, _ = vs.image_phrases(beats, [1], "physiology", lambda *a: _Result("not json"))
    assert broken == {1: "Active Maintenance"}
