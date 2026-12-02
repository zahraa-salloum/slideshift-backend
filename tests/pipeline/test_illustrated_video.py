import pytest

from pipeline import illustrated_video, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme


def test_illustration_keeps_source_labels_and_marks():
    beat = {"say": "Read the [[a]]GitHub repository", "marks": {"a": {"highlight": "GitHub repository"}}}
    code = illustrated_video.draw_scene(beat, {"heading": "Read the repository"}, "Course", [])
    assert "SS_ICON(p, 'book'" in code and "SS_ICON(p, 'folder'" in code
    assert 'show(repo, m("a")' in code


def test_illustrated_chapter_renders_code_comparison_and_steps_in_browser():
    theme = Theme()
    comparison = "From Static Code to Intelligent Agents"
    first = illustrated_video.draw_scene({"say": comparison, "marks": {}}, {"heading": comparison}, "Course", [])
    steps = {"heading": "Processing steps", "component": "steps",
             "items": [{"title": "Read data"}, {"title": "Run static code"}, {"title": "Review performance"}]}
    second = illustrated_video.draw_scene({"say": "Processing steps", "marks": {}}, steps, "Course", [])
    assert "SS_TRACK" in first and "const link2" in second
    beat = {"audio": b"", "extension": "wav", "voice": 3.0, "length": 3.6, "title": "Course",
            "marks": {}, "cues": []}
    page = video_render.page("Course", theme, [beat, beat], {}, {1: first, 2: second}, {}, [],
                             capture=True, number=7, illustrated=True)
    assert "Chapter 07" in page
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [2])
    assert not probe["errors"], probe["errors"]
    found = check_frames(probe, {0, 1}, [comparison, "Processing steps", "Read data", "Run static code",
                                        "Review performance"], .8, video_render.allowed_colors(theme), coded=set())
    assert found == {0: [], 1: []}, found



def test_equation_build_keeps_parenthesized_steps_together():
    from pipeline import illustrated_video

    assert illustrated_video.equation_pieces("(P x V = constant)") == ["(P x V = constant)"]
    assert illustrated_video.equation_pieces("36 = (6 + 6) + 24") == ["36", "= (6 + 6)", "+ 24"]
    assert illustrated_video.equation_pieces("36 = 6 x 6") == ["36", "= 6 x 6"]
