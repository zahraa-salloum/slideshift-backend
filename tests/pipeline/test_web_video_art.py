import base64
import io

import httpx
import pytest
from PIL import Image, ImageDraw

from pipeline import illustrated_video, video_render
from pipeline import web_video_art as art
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS
from pipeline.schemas import Theme


def picture(size=(550, 450), visible=True):
    image = Image.new("RGB", size, "white")
    if visible:
        ink = ImageDraw.Draw(image)
        ink.ellipse((40, 40, size[0] - 40, size[1] - 40), fill="#894034")
    output = io.BytesIO()
    image.save(output, format="PNG", comment=b"remote metadata")
    return output.getvalue()


def test_checks_actual_image_quality_and_reencodes_valid_pixels():
    assert art.checked_image(picture((180, 180))) is None
    assert art.checked_image(picture(visible=False)) is None
    assert art.checked_image(b"<svg><script>fake</script></svg>") is None
    uri = art.checked_image(picture())
    assert uri.startswith("data:image/png;base64,")
    with Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))) as result:
        assert result.size == (550, 450) and not result.info


def test_only_fixed_public_topics_can_trigger_a_lookup():
    assert art.topic_for("My private class note about the animal cell") == "animal cell"
    assert art.topic_for("Atomic nucleus in Rutherford's experiment") is None
    assert art.lookup("Private client data") is None


def test_lookup_rejects_restricted_unrelated_or_non_commons_results(monkeypatch):
    raw = picture()
    seen = []
    def page(title, slug, license_name="CC0", host=art.UPLOAD):
        return {"title": "File:" + title + ".svg", "imageinfo": [{
            "mime": "image/svg+xml", "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + slug,
            "thumburl": f"https://{host}/wikipedia/commons/{slug}.png",
            "extmetadata": {"LicenseShortName": {"value": license_name}},
        }]}
    def handler(request):
        seen.append(request.url)
        if request.url.host == "commons.wikimedia.org":
            assert request.url.params["gsrsearch"] == '"water cycle" filetype:drawing'
            return httpx.Response(200, json={"query": {"pages": [
                page("Water cycle logo", "logo", "All rights reserved"),
                page("Animal cell", "cell"),
                page("Water cycle wrong host", "external", host="example.net"),
                page("Water cycle diagram", "diagram"),
            ]}})
        return httpx.Response(200, headers={"content-type": "image/png"}, content=raw)

    client_type = httpx.Client
    monkeypatch.setattr(art.httpx, "Client", lambda **kw: client_type(transport=httpx.MockTransport(handler), **kw))
    selected = art.lookup("water cycle")
    assert selected["title"] == "Water cycle diagram"
    assert len(seen) == 2 and seen[1].host == art.UPLOAD and seen[1].path.endswith("/diagram.png")


def test_lookup_failure_returns_no_art_instead_of_failing_the_video(monkeypatch):
    def unavailable(request):
        raise httpx.ConnectError("Network unavailable", request=request)

    client_type = httpx.Client
    monkeypatch.setattr(art.httpx, "Client", lambda **kw: client_type(transport=httpx.MockTransport(unavailable), **kw))
    assert art.lookup("animal cell") is None


def test_power_falls_back_to_an_animated_cube_drawn_in_code():
    power = illustrated_video.narrated_power("Consider 2³", "2^3")
    assert power == (2, 3)
    assert illustrated_video.narrated_power("Consider 3³", "2^3") is None
    beat = {"say": "Consider 2³", "marks": {}, "power": power}
    code = illustrated_video.draw_with_assets(beat, {"heading": "Powers"}, "Powers", [])
    media = [{"audio": b"", "extension": "wav", "voice": 4, "marks": {}, "cues": []}]
    page = video_render.page("Powers", Theme(), media, {}, {1: code}, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [1])
    assert not probe["errors"]
    assert not any(frame["failed"] for frame in probe["frames"])
    counts = [sum(ob["kind"] == "polygon" for ob in frame["objects"]) for frame in probe["frames"]]
    assert 0 < counts[0] < counts[-1] == 24

