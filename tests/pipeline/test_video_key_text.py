import pytest

from pipeline import illustrated_video, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme


def test_visual_plan_accepts_grounded_callout_and_falls_back_to_checked_highlight():
    phrase = "The atom is electrically neutral"
    plan = illustrated_video.visual_plan({
        "kind": "concept", "nodes": [],
        "callout": {"text": "The atom is electrically neutral", "mark": "why", "x": 99},
    })
    assert plan["callout"] == {"text": phrase, "mark": "why"}
    beat = {"say": f"[[why]]{phrase}", "marks": {"why": {"highlight": phrase}}, "visual": plan}
    assert illustrated_video.checked_callout(beat, f" {phrase.lower()} ", "Atomic structure") == plan["callout"]
    plan["callout"] = {"text": "An invented claim", "mark": "why"}
    assert illustrated_video.checked_callout(
        beat, f" {phrase.lower()} ", "Atomic structure") == {"text": phrase, "mark": "why"}
    assert illustrated_video.checked_callout(beat, f" {phrase.lower()} ", phrase) == {}


def test_browser_shows_key_text_at_the_narration_mark_without_overlap():
    phrase = "The atom is electrically neutral"
    beat = {"say": f"[[why]]{phrase}", "marks": {"why": {"highlight": phrase}},
            "callout": {"text": phrase, "mark": "why"}}
    code = illustrated_video.draw_with_assets(beat, {"heading": "Atomic structure"}, "Atoms", [])
    media = [{"audio": b"", "extension": "wav", "voice": 7, "marks": {"why": 2.5}, "cues": []}]
    theme = Theme()
    html = video_render.page("Atoms", theme, media, {}, {1: code}, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(html, PROBE_JS, [1])
    present = [frame["t"] for frame in probe["frames"] if any(ob.get("text") == phrase for ob in frame["objects"])]
    assert present and min(present) >= 2.5 and max(present) < 7
    assert check_frames(probe, {0}, ["Atomic structure", phrase], .8,
                        video_render.allowed_colors(theme), coded=set()) == {0: []}

