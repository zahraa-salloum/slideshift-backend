"""Row R45: the visual director plans a picture for each part of a chapter, and code checks the plan."""
import json

import pytest

from pipeline import config, illustrated_video, knobs as knob_defs, lesson, video, video_director, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme

from .test_safe_scene import PIXEL
from .test_video import ALL, SLIDES, THEME, FakeBrowser, plan_for

BEATS = [{"section": 0, "say": "Welcome."}, {"section": 1, "say": "Protons."}, {"section": 2, "say": "Neutrons."},
         {"section": 3, "say": "Dalton."}, {"section": 4, "say": "Thomson."}]
FIGURES = {1: [{"id": "s1f1"}], 2: [], 3: [], 4: []}


def _plan(parts):
    return json.dumps({"parts": parts})


def test_the_plan_is_checked_by_code():
    reply = _plan([
        {"sections": [1, 2], "visual": {"kind": "figure", "figure": "s1f1"}, "focus": {"2": "whole", "3": "top-left"}},
        {"sections": [2, 3], "visual": {"kind": "image", "prompt": "a solid <b>sphere</b>"}, "focus": {"4": "nowhere"}},
        {"sections": [4], "visual": {"kind": "figure", "figure": "s9f9"}},          # not this section's figure
        {"sections": [0], "visual": {"kind": "image", "prompt": "the opening"}},    # the opening is not a part
    ])
    plan, notes = video_director.parse_plan(reply, BEATS, FIGURES, 10)
    assert [p["sections"] for p in plan] == [[1, 2], [3]]                          # section 2 only once
    assert plan[0]["focus"] == {2: "whole", 3: "top-left"}
    assert plan[1]["visual"] == {"kind": "image", "prompt": "a solid b sphere /b"}  # one plain line
    assert plan[1]["focus"] == {4: "whole"}                                         # an unknown region
    assert any("s9f9" in note for note in notes)


def test_the_image_limit_and_an_unreadable_plan():
    reply = _plan([{"sections": [s], "visual": {"kind": "image", "prompt": f"picture {s}"}} for s in (1, 2, 3)])
    plan, notes = video_director.parse_plan(reply, BEATS, FIGURES, 2)
    assert len(plan) == 2 and any("limit of 2" in note for note in notes)
    assert video_director.parse_plan("no plan here", BEATS, FIGURES, 2)[0] == []


def test_a_chapter_gets_a_picture_for_each_part_with_the_director(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "temperature": 0, "video": True,
                                "video_voice": "mock", "repair_loops": 1, "video_animation": "illustrated",
                                "image_provider": "mock", "image_model": "mock-image", "video_storyboard": False,
                                "video_ai_images": True})
    spec = lesson.evaluate(json.dumps(plan_for([1, 2, 3])), SLIDES[:3], THEME, knobs, None, False)["spec"]
    from pipeline.llm import call_llm
    asked = []

    def ask(system, user, context):
        asked.append(context)
        return call_llm({"type": "mock", "id": "mock"}, "m", system, user, [], knobs, context)
    record = video.make_chapter(tmp_path / "ch", "Book", spec, SLIDES[:3], THEME, knobs, {}, FakeBrowser(), ask)
    director = [c for c in asked if c.get("mode") == "video_director"]
    assert len(director) == 1 and director[0]["effort"] == "low"
    checks = {check["name"]: check for check in record["checks"]}
    assert checks["director"]["status"] == "pass" and "3 with an AI image" in checks["director"]["summary"]
    assert {row["scene"] for row in record["measure"] if row["section"]} == {"director picture"}
    assert len(record["ai_images"]) == 3 and record["status"] == "review"
    assert "SS_FOCUS(" in (tmp_path / "ch" / "video.html").read_text(encoding="utf-8")


def test_the_camera_moves_inside_the_frame_and_nothing_overlaps_in_a_real_browser():
    theme = Theme()
    points = ["Protons and neutrons are in the nucleus.", "Electrons orbit the nucleus.",
              "The atomic number Z is the number of protons."]
    regions = video_director.REGIONS
    codes = {1: illustrated_video.part_scene("The nucleus", "ai:part1", regions["whole"], regions["top-right"], True, points),
             2: illustrated_video.part_scene("The nucleus", "ai:part1", regions["top-right"], regions["center"], True, [])}
    media = [{"audio": b"", "extension": "wav", "voice": 7.0, "marks": {}, "cues": []} for _ in codes]
    page = video_render.page("Atoms", theme, media, {}, codes, {"ai:part1": PIXEL}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [len(media)])
    assert not probe["errors"], probe["errors"]
    found = check_frames(probe, {0, 1}, ["The nucleus", "AI generated image"] + points, .8,
                         video_render.allowed_colors(theme), coded=set())
    assert found == {0: [], 1: []}
    # The zoomed picture is measured as seen: never larger than its frame (x 80 to 980 beside the points).
    images = [o for f in probe["frames"] if f["beat"] == 0 for o in f["objects"] if o["kind"] == "image"]
    assert images and all(o["box"][0] >= 79 and o["box"][0] + o["box"][2] <= 981 for o in images)
    shown = {o.get("text") for f in probe["frames"] if f["beat"] == 0 for o in f["objects"]}
    # Every point is shown; a long one wraps, so its first line starts it.
    assert all(any(text and point.startswith(text) for text in shown) for point in points)


def test_initials_and_abbreviations_do_not_split_a_point():
    # Atoms run 7f7e32ce4124 showed "…proposed by J." and "J." as two points.
    text = "The model was proposed by J. J. Thomson in 1897. It can be induced (e.g. by bombarding it). Done."
    assert video_render._items({"text": text}) == ["The model was proposed by J. J. Thomson in 1897.",
                                                   "It can be induced (e.g. by bombarding it).", "Done."]


def test_a_book_figure_is_never_zoomed_only_an_ai_image_is():
    # C3 run caedeef22c1f: zooming into the book's diagrams cut their labels ("usiness", "Plan Execut").
    regions = video_director.REGIONS
    figure = illustrated_video.part_scene("Agents", "s1f1", regions["whole"], regions["top-left"], False, [])
    image = illustrated_video.part_scene("Agents", "ai:1", regions["whole"], regions["top-left"], True, [])
    assert "[0.5, 0.5, 1.0], [0.5, 0.5, 1.0]" in figure
    assert list(regions["top-left"]).__str__() in image
