import base64
from io import BytesIO

import pytest
from PIL import Image
from playwright.sync_api import Error, expect, sync_playwright

from pipeline import tts, video_render
from pipeline.schemas import Theme
from pipeline.video_opening import enhance_player


def test_opener_preserves_stored_player_and_only_installs_once():
    original = b'<html><body><script>const CHAPTER = {};</script></body></html>'
    result = enhance_player(original)

    assert b'id="ss-video-opening"' in result
    prefix, _, suffix = result.partition(b'<style ')
    assert prefix + b'</body>' + suffix.rsplit(b'</body>', 1)[1] == original
    assert enhance_player(result) is result
    unknown = b'<html><body>Legacy chapter</body></html>'
    assert enhance_player(unknown) is unknown


@pytest.fixture(scope="module")
def edge():
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="msedge")
        except Error as error:
            if "not found" in str(error):
                pytest.skip("Microsoft Edge is not installed")
            raise
        yield browser
        browser.close()


@pytest.mark.parametrize(
    ("title", "figure_size", "art"),
    [
        ("Atoms and isotopes", None, ".ss-opening-atom"),
        ("How to read a circuit", (960, 640), ".ss-opening-figure img"),
        ("Algorithms and software", (96, 64), ".ss-opening-motif img"),
        ("Xqz", None, None),
    ],
)
def test_real_player_cover_art_motion_and_play(title, figure_size, art, tmp_path, edge):
    clip = {
        "audio": tts.silent_wav(2), "extension": "wav", "voice": 2,
        "title": title, "marks": {}, "cues": [],
    }
    figures = {}
    if figure_size:
        output = BytesIO()
        Image.new("RGB", figure_size, "#117480").save(output, format="PNG")
        figures["figure"] = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
    scene = 'FIGURE(panel(0), "figure", {o: 1});' if figure_size else "panel(0);"
    rendered = video_render.page(title, Theme(), [clip], {}, {1: scene}, figures, [], illustrated=True)
    player = tmp_path / "video.html"
    player.write_bytes(enhance_player(rendered.encode(), title))

    page = edge.new_page(viewport={"width": 1200, "height": 760})
    try:
        page.goto(player.as_uri())
        cover = page.get_by_role("button", name=f"Play: {title}")
        expect(cover).to_be_visible()
        expect(page.locator("#bar")).to_be_visible()
        expect(page.locator("#bPlay")).to_have_css("background-color", "rgb(32, 81, 92)")
        expect(page.locator("#bPlay .i-play")).to_have_css("fill", "rgb(255, 255, 255)")
        if art:
            expect(cover.locator(art)).to_be_visible()
        else:
            expect(cover.locator(".ss-opening-art")).to_have_count(0)
        if art == ".ss-opening-figure img":
            assert cover.locator(art).evaluate("(image) => image.naturalWidth") == 960
        if art == ".ss-opening-motif img":
            assert cover.locator(art).get_attribute("src").startswith("data:image/svg+xml;base64,")
            expect(cover.locator(".ss-opening-figure")).to_have_count(0)
        if art == ".ss-opening-atom":
            electron = cover.locator(".ss-opening-orbit i").first
            expect(electron).to_have_css("animation-name", "ss-opening-orbit")
            moved = electron.evaluate("""(node) => {
              const animation = node.getAnimations()[0];
              animation.pause();
              animation.currentTime = 100;
              const before = node.getBoundingClientRect();
              animation.currentTime = 1000;
              const after = node.getBoundingClientRect();
              return Math.hypot(after.x - before.x, after.y - before.y) > 5;
            }""")
            assert moved
            page.emulate_media(reduced_motion="reduce")
            expect(electron).to_have_css("animation-name", "none")
        cover.focus()
        cover.press("Enter")
        expect(cover).to_be_hidden()
        expect(page.locator("#bar")).to_be_visible()
        assert page.evaluate("P.started && P.playing")
        assert page.evaluate("SS_ERRORS.length") == 0
    finally:
        page.close()
