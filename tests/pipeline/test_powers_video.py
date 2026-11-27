import json

import pytest

from pipeline import illustrated_video, lesson, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme


def test_lone_exercise_card_keeps_its_title_and_equation_in_a_valid_plan():
    data = {"title": "Roots", "sections": [{
        "component": "cards", "heading": "Cube roots",
        "text": "Practice problems for roots:",
        "items": [{"title": "Exercise 1", "text": "Find ³√27 and ³√125."}],
        "source_slides": [2],
    }]}
    plan, notes = lesson.parse_plan(json.dumps(data), ["text", "cards", "key_points"])
    assert plan is not None, notes
    section = plan.sections[0]
    assert section.component == "key_points"
    assert section.text == "Practice problems for roots:"
    assert section.items[0].text == "Exercise 1: Find ³√27 and ³√125."
    assert section.source_slides == [2]


def test_long_equation_stays_below_the_spoken_callout():
    equation = ("The cube root of a number, is the number which when cubed gives the original number. "
                "For example, because 4³ = 64 we know that the cube root of 64 is 4, written")
    phrase = "cube root of 64 is 4"
    beat = {"say": equation, "marks": {"a": {"highlight": phrase}},
            "callout": {"text": phrase, "mark": "a"}}
    # The paragraph gives the equation "4³ = 64" and its one complete sentence (row R44).
    code = illustrated_video.draw_with_assets(beat, {"heading": "Cube roots"}, "Powers",
                                              illustrated_video.book_equations([equation]))
    media = [{"audio": b"", "extension": "wav", "voice": 9.0, "marks": {"a": 2.0}, "cues": []}]
    theme = Theme()
    page = video_render.page("Powers", theme, media, {}, {1: code}, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [1])
    # The spoken phrase and the equation's sentence both appear (one after the other) and never overlap.
    assert any(o.get("text") == phrase for f in probe["frames"] for o in f["objects"])
    assert any("The cube root of a number" in o.get("text", "") for f in probe["frames"] for o in f["objects"])
    assert not any("written" in o.get("text", "") for f in probe["frames"] for o in f["objects"])
    assert check_frames(probe, {0}, ["Cube roots", equation], .8,
                        video_render.allowed_colors(theme), coded=set()) == {0: []}

