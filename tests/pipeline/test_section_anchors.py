import json

from pipeline import storyboard, video_visuals


def test_a_book_picture_is_used_only_for_a_matching_section():
    figure = {"id": "s1f1", "about": "a gold foil experiment"}
    checked, briefs = video_visuals.match_figures(json.dumps({"sections": {
        "1": {"figure": "s1f1"},
        "2": {"picture": "a nucleus releasing a particle"},
        "3": {"figure": "s9f1"},
    }}), {1: [figure], 2: [figure], 3: [figure]})
    assert checked == {1: [figure]}
    assert briefs == {2: "a nucleus releasing a particle"}
    spec = {"sections": [{"heading": topic} for topic in ("Scattering", "Decay", "Isotopes")]}
    beats = [{"section": n, "say": section["heading"]} for n, section in enumerate(spec["sections"], 1)]
    anchors = dict(video_visuals.anchor_requests(spec, beats, checked, 2, briefs))
    assert anchors[1]["figure"] == "s1f1"
    assert anchors[2]["subject"] == briefs[2]
    assert anchors[3]["kind"] == "image"


def test_image_slots_are_spread_and_book_figures_do_not_spend_them():
    spec = {"sections": [{"heading": f"Topic {n}", "component": "text"} for n in range(1, 7)]}
    beats = [{"section": n, "picture": f"Teaching picture {n}", "say": f"Topic {n}"} for n in range(1, 7)]
    all_six = video_visuals.anchor_requests(spec, beats, {}, 6)
    assert [section for section, _ in all_six] == list(range(1, 7))
    assert all(anchor["kind"] == "image" for _, anchor in all_six)
    book = {2: [{"id": "s2f1"}], 4: [{"id": "s4f1"}]}
    spread = dict(video_visuals.anchor_requests(spec, beats, book, 3))
    assert spread[2]["figure"] == "s2f1" and spread[4]["figure"] == "s4f1"
    assert spread[6]["kind"] == "image"
    assert sum(anchor["kind"] == "image" for anchor in spread.values()) == 3


def test_storyboard_records_rejection_of_icons_for_anchored_section():
    checker = storyboard._Checker(["Atom", "Nucleus"], "Atom", [{"id": "s1f1"}], .8,
                                  {"left": 0, "prompts": []}, anchor="s1f1")
    raw = {"scenes": {"1": {"template": "picture", "subject": {"icon": "atom"}, "title": "Atom"}}}
    scenes, notes = storyboard.parse(json.dumps(raw), [{}], {1: checker})
    assert not scenes and any("Beat 1" in note and "anchor" in note for note in notes)
    raw["scenes"]["1"]["subject"] = {"figure": "s1f1"}
    scenes, notes = storyboard.parse(json.dumps(raw), [{}], {1: checker})
    assert scenes[1]["subject"] == {"figure": "s1f1"}

