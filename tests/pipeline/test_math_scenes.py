"""Maths scenes drawn by code (math_scenes.py): the model names the scene, the numbers and colours are the book's."""
from pipeline import illustrated_video, math_scenes

BOOK = ("A box contains 4 white balls, 2 red balls and 3 black balls. We take simultaneously and without replacement "
        "two balls. P(0,0)+P(0,1)+P(0,1)= 0.02777+0.222+0.16666=0.42")


def test_the_box_of_balls_keeps_the_books_counts_and_colours():
    plan = illustrated_video.visual_plan({"kind": "math", "scene": "urn", "draw": 2, "groups": [
        {"label": "white", "count": 4, "color": "white"}, {"label": "red", "count": 2, "color": "red"},
        {"label": "black", "count": 3, "color": "black"}]})
    scene, notes = math_scenes.check(plan, BOOK)
    assert notes == [] and [g["count"] for g in scene["groups"]] == [4, 2, 3]
    assert math_scenes.colors(scene) == {"#ffffff", "#d62828", "#222222"}


def test_a_count_not_in_the_book_drops_the_scene_and_an_unnamed_colour_is_left_out():
    wrong = math_scenes.parse({"kind": "math", "scene": "urn", "groups": [{"label": "white", "count": 5, "color": "white"}]})
    assert math_scenes.check(wrong, BOOK)[0] is None
    blue = math_scenes.parse({"kind": "math", "scene": "urn", "groups": [{"label": "red", "count": 2, "color": "blue"}]})
    scene, notes = math_scenes.check(blue, BOOK)
    assert scene["groups"][0]["color"] == "" and "blue" in notes[0]


def test_a_table_cell_not_in_the_book_is_left_empty():
    table = math_scenes.parse({"kind": "math", "scene": "table", "row_label": "X", "col_label": "Y", "rows": ["0", "1"],
                               "cols": ["0", "1"], "cells": [["0.02777", "0.99"], ["0.222", "0.16666"]]})
    scene, notes = math_scenes.check(table, BOOK)
    assert scene["cells"][0] == ["0.02777", ""] and len(notes) == 1


def test_an_unknown_scene_is_not_a_plan_and_a_maths_beat_is_drawn_with_its_equations():
    assert illustrated_video.visual_plan({"kind": "math", "scene": "spaceship"}) == {}
    scene = math_scenes.parse({"kind": "math", "scene": "coins", "count": 3})
    code = illustrated_video.math_scene("Coins", scene, [{"equation": "P(X = 2) = 3/8"}])
    assert "SS_MATH(p," in code and "SS_COLUMN(" in code and "mfrac" in code      # the equation as MathML
    assert "Math.min(D * .52, 7)" in code                                      # explain the scene first


def test_the_math_planner_chooses_for_each_beat_inside_a_section():
    from types import SimpleNamespace

    chart = {"scene": "bars", "label": "F(x)", "x": ["0", "1"], "p": ["0.238", "0.773"]}

    def ask(system, user, context):
        import json

        assert "Beat 1" in user and "Beat 2" in user
        assert "F(0) = 0.238" in user and "total integral" in user
        assert context["mode"] == "video_math_scenes"
        return SimpleNamespace(text=json.dumps({"beats": {"1": chart, "2": None, "99": chart}}))

    beats = [{"section": 1, "say": "F(0) = 0.238"}, {"section": 1, "say": "Set up the total integral."}]
    plans, _ = math_scenes.plan_beats([{"heading": "Cumulative distribution"}], beats, ask, lambda _: [])
    assert list(plans) == [1] and plans[1]["label"] == "F(x)"


def test_a_distribution_chart_stops_when_the_narration_moves_to_a_density_integral():
    chart = math_scenes.parse({"scene": "bars", "label": "F(x)", "x": ["0", "1"], "p": ["0.238", "0.773"]})
    assert math_scenes.applies_to_beat(chart, "For the cumulative distribution, F(0) = 0.238.")
    assert not math_scenes.applies_to_beat(chart, "Moving to integrals, set the total area under the piecewise density.")
    assert not math_scenes.applies_to_beat(chart, "Find the point probability f(0) = 0.238.")
    assert math_scenes.applies_to_beat(chart, "Add f(1) to F(0) to get F(1).")
    flat = math_scenes.parse({"scene": "curve", "shape": "uniform", "label": "f(x,y)"})
    assert not math_scenes.applies_to_beat(flat, "The joint density f(x, y) = k (x^2 + y^2).")


def test_a_named_ball_uses_the_same_colour_in_the_drawing_and_the_validator():
    scene, _ = math_scenes.check(math_scenes.parse({"scene": "urn", "groups": [
        {"label": "red balls", "count": 2, "color": "red"}]}), BOOK)
    code = illustrated_video.math_scene("Draw two balls", scene, [])
    assert all(color in code for color in math_scenes.colors(scene))
    assert '#d62828' in code
    assert scene["groups"][0]["color"] == "red"


def test_a_ball_count_belongs_to_the_right_group():
    reversed_counts = math_scenes.parse({"scene": "urn", "groups": [
        {"label": "white", "count": 2, "color": "white"},
        {"label": "red", "count": 4, "color": "red"}]})
    assert math_scenes.check(reversed_counts, BOOK)[0] is None
    unsupported_draw = math_scenes.parse({"scene": "urn", "draw": 1, "groups": [
        {"label": "red", "count": 2, "color": "red"}]})
    checked, notes = math_scenes.check(unsupported_draw, BOOK)
    assert not checked["draw"] and notes
    assert unsupported_draw["draw"] == 1


def test_a_malformed_math_plan_can_be_skipped():
    assert math_scenes.parse({"scene": "urn", "groups": 4}) == {}
    assert math_scenes.parse({"scene": "table", "rows": [1], "cols": [2], "cells": [23],
                              "highlight": [0, [0], [0, 0]]})["highlight"] == [[0, 0]]


def test_the_urn_and_sampling_row_pass_the_real_stage_check():
    import pytest

    from pipeline import video, video_render
    from pipeline.checks import LayoutChecker
    from pipeline.checks.animation import PROBE_JS
    from pipeline.schemas import Theme

    source = BOOK + " Draw the balls."
    scene, notes = math_scenes.check(math_scenes.parse({"scene": "urn", "draw": 2, "groups": [
        {"label": "white", "count": 4, "color": "white"}, {"label": "red", "count": 2, "color": "red"},
        {"label": "black", "count": 3, "color": "black"}]}), source)
    assert notes == []
    code = illustrated_video.math_scene("Draw the balls", scene, [{"equation": "0.02777 + 0.222 + 0.16666 = 0.42"}])
    theme = Theme(primary="#840132", accent="#dd8b18", background="#ffffff", text="#211122")
    clip = {"audio": b"", "extension": "mp3", "voice": 8.0, "marks": {}, "cues": []}
    page = video_render.page("Draw the balls", theme, [clip], {}, {1: code}, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("needs a browser")
        probe = browser.probe_page(page, PROBE_JS, [1])
    result = video.stage_check(probe, 1, [source], .8, theme, "", extra_colors=math_scenes.colors(scene))
    assert result["status"] == "pass", result["findings"]
    objects = probe["frames"][-1]["objects"]
    assert any("rgb(214, 40, 40)" in item["colors"] for item in objects)
    assert {"4 white", "2 red", "3 black", "Draw 2"} <= {item.get("text", "") for item in objects}


def test_a_density_derivation_stays_active_until_the_subject_changes():
    beats = [
        {"section": 4, "say": "Find F(2) for the cumulative distribution."},
        {"section": 4, "say": "Set the total integral of the density to one."},
        {"section": 4, "say": "Next, substitute the endpoints."},
        {"section": 4, "say": "Finally, isolate k."},
        {"section": 4, "say": "Return to the cumulative distribution F(3)."},
        {"section": 5, "say": "Three dice are rolled."},
    ]
    assert math_scenes.density_derivations(beats) == {2, 3, 4}


def test_a_piecewise_density_draws_its_printed_intervals_without_inventing_a_curve():
    source = ["k e^{\u2212x} if 0 \u2264x\u22642", "x if 2 \u2264x\u22643", "0 elsewhere"]
    scene = math_scenes.piecewise_density(source)
    assert scene["ranges"] == [
        {"from": "0", "to": "2", "expression": "k e^{\u2212x}"},
        {"from": "2", "to": "3", "expression": "x"},
    ]
    assert scene["elsewhere"] == "0 elsewhere"
    assert "SS_MATH" in illustrated_video.math_scene("Probability density", scene, [])
    assert math_scenes.piecewise_density(source[:1]) == {}
