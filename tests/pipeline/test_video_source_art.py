import json
import base64

import pytest

from pipeline import illustrated_video, video, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Figure, SlideElement, SlideIR, Theme


def test_visual_plan_can_choose_a_drawing_without_a_source_image():
    beat = {"section": 1, "say": "Set the temperature.", "marks": {}, "visual": {
        "kind": "concept", "nodes": [{"label": "Temperature", "icon": "dial"},
                                     {"label": "Unsafe", "icon": "<script>"}], "x": 99}}
    beats, errors = video.parse_script(json.dumps({"beats": [beat]}), 1)
    assert not errors
    assert beats[0]["visual"] == {"kind": "concept", "nodes": [{"label": "Temperature", "icon": "dial"}]}
    code = illustrated_video.draw_with_assets(beats[0], {"heading": "Temperature"}, "Course", [])
    assert 'SS_ICON(p, "dial"' in code
    assert illustrated_video.visual_plan({"kind": [], "nodes": []}) == {}


def test_a_missing_figure_reference_and_a_source_equation_are_kept():
    slide = SlideIR(number=4, figures=[Figure(id="s4f1", file="figure.png", width=200, height=100)],
                    elements=[SlideElement(id="e1", kind="text", text="E = mc²")])
    section = {"heading": "Energy", "source_slides": [4], "figures": []}
    beats = [{"section": 1, "say": "Energy", "marks": {}}]
    assets = illustrated_video.source_assets(beats, [section], [slide], {"s4f1": "data:image/png;base64,AA"})
    assert assets == [[{"figure": "s4f1"}, {"equation": "E = mc²", "words": "", "error": False}]]
    code = illustrated_video.draw_with_assets(beats[0], section, "Physics", assets[0])
    assert 'FIGURE(root, "s4f1"' in code
    assert 'SS_EQ(root, ["E", "= mc\\u00b2"]' in code              # built piece by piece (row R44)
    assert "hide(p, slot" in code and "show(asset2" in code


def test_browser_renders_the_source_image_and_equation_in_separate_shots():
    png = base64.b64encode(bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
        "0000000c49444154789c63606060000000040001f61738550000000049454e44ae426082"
    )).decode("ascii")
    scene = {"say": "Energy", "marks": {}}
    objects = [{"figure": "s1f1"}, {"equation": "E = mc²"}]
    code = illustrated_video.draw_with_assets(scene, {"heading": "Energy"}, "Physics", objects)
    beat = {"audio": b"", "extension": "wav", "voice": 7.0, "marks": {}, "cues": []}
    theme = Theme()
    html = video_render.page("Physics", theme, [beat], {}, {1: code}, {"s1f1": "data:image/png;base64," + png}, [],
                             capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(html, PROBE_JS, [1])
    assert any(o["kind"] == "image" for frame in probe["frames"] for o in frame["objects"])
    shown = {o.get("text") for o in probe["frames"][-1]["objects"]}
    assert {"E", "= mc²"} <= shown                                   # its pieces, built one after the other
    assert check_frames(probe, {0}, ["Energy", "E = mc²"], .8,
                        video_render.allowed_colors(theme), coded=set()) == {0: []}

