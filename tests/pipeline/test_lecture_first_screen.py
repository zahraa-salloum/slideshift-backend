"""Row 307: a lecture in slides style showed as one long page for some seconds before its screens,
since the script that makes the screens runs at the end of the page, after every picture is in."""
import re

import pytest

from pipeline.checks import LayoutChecker
from tests.pipeline.test_lesson_layout import KEPT, render


def _visible_screens(html: str) -> int:
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        page = browser._page
        page.set_viewport_size({"width": 1280, "height": 720})
        page.set_content(html, wait_until="load")
        return page.evaluate("[...document.querySelectorAll('.screen')]"
                             ".filter(s => getComputedStyle(s).display !== 'none').length")


def test_the_first_screen_shows_before_the_page_has_loaded():
    html = render(KEPT, layout="slides")
    loading = re.sub(r"<script>(?!document\.documentElement)[\s\S]*?</script></body>", "</body>", html)
    assert loading != html                                  # the screens script is left out
    assert html.count('<div class="screen"') >= 2
    assert _visible_screens(loading) == 1                   # as the page shows while it loads
    assert _visible_screens(html) == 1                      # and once the script has run


def test_a_scrolling_lecture_has_no_early_script():
    assert "classList.add('js')</script></head>" not in render(KEPT)


def test_automatic_fit_zooms_a_desktop_screen_never_a_phone():
    """Row 312 (run 0f31279ce10c): screen 32 was zoomed to 88% to fit a desktop screen, and on a 390 px
    phone its diagram kept the wide drawing, its labels 12.7 px."""
    html = render(KEPT, layout="slides", fit={0: 0.88})
    assert "--zoom:0.88" in html

    def zoom_at(width: int) -> float:
        with LayoutChecker() as browser:
            if not browser.available:
                pytest.skip(browser.reason)
            page = browser._page
            page.set_viewport_size({"width": width, "height": 720})
            page.set_content(html, wait_until="load")
            return float(page.evaluate("getComputedStyle(document.querySelector('.inner')).zoom"))

    assert zoom_at(1280) == pytest.approx(0.88)
    assert zoom_at(390) == 1
