"""Row R47: the storyboard director plans each scene as a template, code checks it and draws it."""
import json

import pytest

from pipeline import icons, storyboard, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme

from .test_safe_scene import PIXEL

BOOK = ["From static code to intelligent agents", "Static code executes predefined tasks",
        "Agents learn and adapt to their environment", "Decision making", "Performance improvement",
        "Autonomous systems"]
C3 = {"template": "transform", "title": "From static code to intelligent agents",
      "a": {"icon": "code", "label": "Static code", "note": "Executes predefined tasks", "at": "static code"},
      "b": {"icon": "robot", "label": "Decision making", "note": "Learns and adapts to its environment", "at": "agents learn",
            "cycle": [{"label": "Performance improvement", "at": "performance"}, {"label": "Autonomous systems",
                                                                                    "at": "autonomous"}]}}


def _checker(budget=None, figures=()):
    return storyboard._Checker(BOOK, "Agents", [{"id": f} for f in figures], .8, budget or {"left": 2, "prompts": []})


def test_the_icon_pack_is_clean_and_finds_icons_by_meaning():
    assert len(icons.pack()) > 5000
    assert icons.exists("robot") and not icons.exists("<script>") and not icons.exists("no-such-icon")
    assert "atom" in icons.shortlist("the atom and its nucleus")
    uri = icons.data_uri("robot", "#840132")
    assert uri.startswith("data:image/svg+xml;base64,") and icons.data_uri("robot", "red") is None


def test_the_c3_example_passes_and_made_up_words_are_dropped():
    scene = storyboard.check_scene(C3, _checker())
    assert scene["template"] == "transform" and [c["label"] for c in scene["b"]["cycle"]] == ["Performance improvement",
                                                                                              "Autonomous systems"]
    invented = json.loads(json.dumps(C3))
    invented["title"] = "Robots will replace programmers"           # not in the book: the heading is used
    invented["a"]["note"] = "Programmers are slow"                   # not from the book: left out
    invented["b"]["cycle"] = [{"label": "Total world domination", "at": ""}]
    checker = _checker()
    scene = storyboard.check_scene(invented, checker)
    assert scene["title"] == "Agents" and scene["a"]["note"] == "" and scene["b"]["cycle"] == []
    assert len(checker.notes) == 2


def test_objects_are_checked_icons_figures_and_the_image_budget():
    budget = {"left": 1, "prompts": []}
    checker = _checker(budget, figures=["s1f1"])
    assert checker.obj({"icon": "robot"}) == {"icon": "robot"}
    assert checker.obj({"icon": "made-up-icon"}) is None
    assert checker.obj({"figure": "s1f1"}) == {"figure": "s1f1"} and checker.obj({"figure": "s9f9"}) is None
    assert checker.obj({"image": "a solid sphere"}) == {"image": "a solid sphere"}
    assert checker.obj({"image": "a solid sphere"}) == {"image": "a solid sphere"}   # the same image costs once
    assert checker.obj({"image": "another picture"}) is None and budget["left"] == 0
    timeline = storyboard.check_scene({"template": "timeline", "title": "x", "steps": ["Decision making"]}, checker)
    assert timeline is None                                                        # a timeline needs two steps


def test_things_appear_when_the_voice_says_them():
    words = [("Static", 0.4, 0.8), ("code", 0.8, 1.1), ("runs.", 1.1, 1.5), ("Agents", 2.0, 2.4), ("learn", 2.4, 2.8)]
    assert storyboard.cue(words, "agents learn", 9.0) == 2.0
    assert storyboard.cue(words, "nothing like it", 9.0) == 9.0


def test_the_templates_never_overlap_and_show_their_labels_in_a_real_browser():
    theme = Theme()
    keys = {("icon", "code"): "icon:code", ("icon", "robot"): "icon:robot", ("image", "x"): "ai:x"}
    figures = {"icon:code": icons.data_uri("code", theme.primary), "icon:robot": icons.data_uri("robot", theme.primary),
               "ai:x": PIXEL}
    words = [("static", 0.5, 0.9), ("code", 0.9, 1.2), ("agents", 2.0, 2.3), ("learn", 2.3, 2.6),
             ("performance", 3.6, 4.0), ("autonomous", 5.0, 5.4)]
    scenes = [
        storyboard.check_scene(C3, _checker()),
        {"template": "compare", "title": "Static code and agents",
         "left": {"icon": "code", "label": "Static code", "points": ["Executes predefined tasks"], "at": ""},
         "right": {"icon": "robot", "label": "Agents", "points": ["Learn and adapt to their environment"], "at": ""}},
        {"template": "timeline", "title": "Where we are", "steps": ["Generative AI", "LLMs", "Introduction to Agents",
                                                                    "Agent components", "Agent architectures",
                                                                    "Evaluation and scalability"], "here": 2, "at": ""},
        {"template": "anatomy", "title": "Agents", "subject": {"image": "x"},
         "labels": [{"text": "Decision making", "region": "top-left", "at": ""},
                    {"text": "Autonomous systems", "region": "bottom-right", "at": ""}]},
    ]
    codes = {n: storyboard.scene_code(scene, keys, words, 7.0, [], {}) for n, scene in enumerate(scenes, start=1)}
    media = [{"audio": b"", "extension": "wav", "voice": 7.0, "marks": {}, "cues": []} for _ in scenes]
    page = video_render.page("Agents", theme, media, {}, codes, figures, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [len(media)])
    assert not probe["errors"], probe["errors"]
    source = BOOK + ["Static code and agents", "Where we are", "Generative AI", "LLMs", "Introduction to Agents",
                     "Agent components", "Agent architectures", "Evaluation and scalability", "You are here", "Agents",
                     "AI generated image", "Learn and adapt to their environment", "Executes predefined tasks"]
    found = check_frames(probe, set(range(len(media))), source, .8, video_render.allowed_colors(theme), coded=set())
    assert found == {n: [] for n in range(len(media))}
    shown = {o.get("text") for f in probe["frames"] for o in f["objects"]}
    assert {"Static code", "Autonomous systems", "You are here", "Decision making"} <= shown


def test_transform_cycle_never_puts_two_labels_at_the_same_late_cue():
    scene = storyboard.check_scene(C3, _checker())
    scene["b"]["at"] = "approach"
    scene["b"]["cycle"] = [{"label": "First", "at": "next"}, {"label": "Second", "at": "next"}]
    keys = {("icon", obj["icon"]): obj["icon"] for obj in [scene["a"], scene["b"]]}
    result = storyboard.scene_code(scene, keys, [("approach", 4.6, 4.8), ("next", 4.9, 5)], 5.5, [], {})
    import json
    data, _ = json.JSONDecoder().raw_decode(result.split("SS_TRANSFORM(p, ", 1)[1])
    starts = [data["b"]["at"], *(item["at"] for item in data["b"]["cycle"])]
    assert all(b - a >= .65 for a, b in zip(starts, starts[1:]))
    assert starts[0] == 4.6
