"""Row 199: an approved AI picture on creative slide 17 (seven long steps) was shown 0 px tall under
the text, with only its "AI image" tag left over the last step, and the slide passed every check."""
from __future__ import annotations

import base64

import pymupdf
import pytest

from pipeline.checks import LayoutChecker
from pipeline.checks.layout import check_layout, has_overflow
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

STEPS = [
    "For example, suppose there is a dating website where members scan the profiles of other members to "
    "see if they look interesting.",
    "For privacy reasons, this site hides everybody's real name and email. These are kept secret on the "
    "server. The only time a member's real name and email are in the browser is when the member is signed in.",
    "Suppose that Mallory, an attacker, joins the site and wants to figure out the real names of the people "
    "she sees on the site.",
    "She writes a script designed to run from other people's browsers when they visit her profile.",
    "The script then sends a quick message to her own server, which collects this information.",
    "To do this, she answers \"Describe your Ideal First Date\", by a short answer and puts at the end her "
    "script to steal names and emails.",
    "Then suppose that Bob, a member of the dating site, reaches Mallory's profile, which has her answer to "
    "the First Date question. Her script is run automatically by the browser and steals a copy of Bob's "
    "real name and email directly from his own machine.",
]


def _figure() -> dict[str, dict]:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 704, 384), 0)
    pixmap.clear_with(120)
    src = "data:image/png;base64," + base64.b64encode(pixmap.tobytes("png")).decode("ascii")
    return {"s17a1": {"src": src, "alt": "", "width": 1408, "height": 768, "ai_image": True}}


def _spec(steps: list[str]) -> SlideSpec:
    return SlideSpec.model_validate({"layout": "steps", "title": "Cross-Site Scripting Scenario",
                                     "items": steps, "figures": ["s17a1"]})


def test_a_wide_picture_goes_beside_long_text_and_under_short_text():
    beside = render_slide(_spec(STEPS), Theme(), 17, 18, 1.0, 14, _figure())
    assert 'class="withfig"' in beside and 'class="figs"' not in beside
    under = render_slide(_spec(["Mallory joins the site.", "Bob visits her profile."]), Theme(), 17, 18, 1.0,
                         14, _figure())
    assert 'class="figs"' in under


def test_a_squeezed_picture_fails_the_layout_check_and_asks_for_auto_fit(monkeypatch):
    from pipeline import render
    monkeypatch.setattr(render, "MIN_BELOW", -10_000)        # the old rule: always under the text
    html = render_slide(_spec(STEPS), Theme(), 17, 18, 1.0, 14, _figure())
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html, 14)
    check = check_layout(data, [])
    assert check["status"] == "fail"
    assert [finding["kind"] for finding in check["findings"]] == ["small_figure"]
    assert has_overflow(check)


def test_a_picture_thin_by_nature_is_not_called_squeezed():
    """Row 201: CENG415 ch3 slides 8 and 39 failed as squeezed for a 1400 x 45 strip of text and a
    759 x 95 banner, both shown at their own shape."""
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 759, 95), 0)
    pixmap.clear_with(90)
    src = "data:image/png;base64," + base64.b64encode(pixmap.tobytes("png")).decode("ascii")
    figure = {"s39f1": {"src": src, "alt": "", "width": 759, "height": 95}}
    spec = SlideSpec.model_validate({"layout": "bullets", "title": "Selective repeat", "items": STEPS,
                                     "figures": ["s39f1"]})
    html = render_slide(spec, Theme(), 39, 83, 1.0, 14, figure)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html, 14)
    assert data["tiny"] == []
