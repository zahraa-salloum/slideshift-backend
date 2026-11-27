import json

import pytest

from pipeline import illustrated_video, video, video_art, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme


def test_shortlist_prefers_teaching_diagram_and_rejects_unoffered_ids():
    options = video_art.shortlist("Animal cell organelles and nucleus")
    assert options[0]["id"] == "science/animal-cell"
    assert len(options) <= 3
    assert "science/animal-cell" in video_art.prompt_of({2: options})
    assert video_art.choose("healthcare/lungs", options, "Animal cell") is None
    assert video_art.choose("../../.env", options, "Animal cell") is None
    assert video_art.choose("", options, "Animal cell")["id"] == options[0]["id"]
    unrelated = video_art.shortlist("Atomic nucleus in Rutherford's gold foil experiment")
    assert not {"science/animal-cell", "science/test-pipe"} & {asset["id"] for asset in unrelated}


def test_parser_keeps_an_asset_id_and_renderer_checks_original_bytes(monkeypatch, tmp_path):
    beats, errors = video.parse_script(json.dumps({"beats": [
        {"section": 1, "say": "Animal cell", "visual": {"kind": "concept", "nodes": [], "asset": "science/animal-cell"}}
    ]}), 1)
    assert not errors and beats[0]["visual"]["asset"] == "science/animal-cell"
    asset = video_art.catalog()["science/animal-cell"]
    assert video_art.data_uri(asset, "#840132").startswith("data:image/svg+xml;base64,")
    path = tmp_path / asset["file"]
    path.parent.mkdir()
    path.write_text("<svg/>", encoding="utf-8")
    monkeypatch.setattr(video_art, "ROOT", tmp_path)
    assert video_art.data_uri(asset, "#840132") is None


def test_existing_video_browser_displays_bundled_svg_without_clipping():
    theme = Theme()
    asset = video_art.catalog()["science/animal-cell"]
    key = "library:" + asset["id"]
    code = illustrated_video.draw_with_assets(
        {"say": "Animal cell", "marks": {}, "library_asset": {"key": key, "kind": "diagram"}},
        {"heading": "Animal cell"}, "Biology", [],
    )
    media = [{"audio": b"", "extension": "wav", "voice": 3, "marks": {}, "cues": []}]
    html = video_render.page("Biology", theme, media, {}, {1: code}, {key: video_art.data_uri(asset, theme.primary)},
                             [], capture=True, illustrated=True)
    assert "data:image/svg+xml;base64," in html and "MIT License" in html
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(html, PROBE_JS, [1])
    assert any(ob["kind"] == "image" for ob in probe["frames"][-1]["objects"])
    assert check_frames(probe, {0}, ["Animal cell"], .8,
                        video_render.allowed_colors(theme), coded=set()) == {0: []}

