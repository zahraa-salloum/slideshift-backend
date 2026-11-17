"""Cropping a figure's picture in the editor (edits.figure_crop). The server cuts its own
stored picture: the editor only sends which part, as shares of the picture."""
import base64

import pymupdf
import pytest

from pipeline import edits


def _png(width: int, height: int) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.set_rect(pixmap.irect, (240, 240, 240))
    pixmap.set_rect(pymupdf.IRect(0, 0, width // 2, height // 2), (200, 30, 30))     # the top left quarter
    return pixmap.tobytes("png")


def _source(png: bytes) -> dict:
    return {"src": "data:image/png;base64," + base64.b64encode(png).decode("ascii"), "alt": "Cards",
            "width": 400, "height": 200}


def test_a_crop_keeps_that_part_at_full_resolution():
    png, width, height = edits.crop_png(_png(400, 200), [0.0, 0.0, 0.5, 0.5])
    assert (width, height) == (200, 100)
    pixmap = pymupdf.Pixmap(png)
    assert tuple(pixmap.pixel(100, 50)) == (200, 30, 30)                 # only the red quarter is left


def test_the_crop_of_the_picture_on_the_page_is_applied():
    sources = {"s2f1": _source(_png(400, 200))}
    crop = {"action": "figure_crop", "figure": "s2f1", "version": "original", "box": [0.0, 0.0, 0.5, 0.5]}
    updated, notes = edits.figure_choices(sources, [crop])
    assert (updated["s2f1"]["width"], updated["s2f1"]["height"]) == (200, 100)
    assert updated["s2f1"]["record"]["cropped"] == [0.0, 0.0, 0.5, 0.5]
    assert notes == [("s2f1", "Figure s2f1 cropped by the lecturer.")]
    # A crop of a new picture that is not on the page changes nothing.
    other = {**crop, "version": "image:s2f1_0123abcd.png"}
    assert edits.figure_choices(sources, [other])[0]["s2f1"]["width"] == 400
    # The whole picture takes the crop back.
    assert edits.figure_choices(sources, [crop, {**crop, "box": [0, 0, 1, 1]}])[0]["s2f1"]["width"] == 400


@pytest.mark.parametrize("box", [[0, 0, 1], [0.2, 0.2, 0.21, 0.9], [0.6, 0.1, 0.2, 0.9], ["a", 0, 1, 1],
                                 [0, 0, float("nan"), 1], [True, 0, 1, 1]])
def test_a_bad_box_is_refused(box):
    with pytest.raises(edits.EditError):
        edits._crop_box(box)
