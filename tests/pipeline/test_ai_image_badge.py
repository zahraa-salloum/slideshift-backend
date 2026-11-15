"""The "AI image" badge sits on its picture in small type on purpose: the layout check ignores it."""
from __future__ import annotations

import base64

import pymupdf
import pytest

from pipeline.checks import LayoutChecker
from pipeline.figures import AI_IMAGE_LABEL
from pipeline.render import CSS


def _png() -> str:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 300), 0)
    pixmap.clear_with(200)
    return base64.b64encode(pixmap.tobytes("png")).decode("ascii")


def test_the_badge_is_neither_an_overlap_nor_small_text():
    css = CSS % {"w": 1280, "h": 720, "font": "24", "foot": 14, "below": 706}
    html = (f"<!DOCTYPE html><html><head><style>{css}</style></head><body><div class='content'>"
            f"<h1>Key Security Concepts</h1><figure class='fig'><img src='data:image/png;base64,{_png()}'>"
            f"<figcaption class='ai-image' data-role='ui'>{AI_IMAGE_LABEL}</figcaption></figure>"
            "</div></body></html>")
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html, 14)
    assert data["overlaps"] == []
    assert data["small"] == []
