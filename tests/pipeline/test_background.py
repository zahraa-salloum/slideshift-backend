"""Removing a flat background from a picture (background.py, the editor's "Remove background")."""
import cv2
import numpy as np
import pytest

from pipeline import background, edits


def _png(image: np.ndarray) -> bytes:
    return cv2.imencode(".png", image)[1].tobytes()


def _diagram() -> np.ndarray:
    """A diagram on white: a blue box with a white box inside it, and a thin black line."""
    image = np.full((200, 300, 3), 255, dtype=np.uint8)
    image[40:160, 60:240] = (200, 80, 20)            # the blue box (BGR)
    image[80:120, 120:180] = (255, 255, 255)         # a white box inside it
    image[180:182, 20:280] = (0, 0, 0)               # a line
    return image


def _alpha(png: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)[:, :, 3]


def test_the_background_around_the_drawing_becomes_transparent():
    png, width, height = background.remove(_png(_diagram()))
    alpha = _alpha(png)
    assert (width, height) == (300, 200)
    assert alpha[5, 5] == 0 and alpha[100, 30] == 0               # the white around it is gone
    assert alpha[60, 100] == 255                                   # the box stays
    assert alpha[100, 150] == 255                                  # the white box inside it stays white
    assert alpha[181, 150] > 0                                     # and the thin line stays


def test_a_photo_or_a_plain_picture_is_refused_with_a_reason():
    noise = np.random.default_rng(1).integers(0, 255, (200, 300, 3), dtype=np.uint8)
    with pytest.raises(background.NotFlat, match="no single background colour"):
        background.remove(_png(noise))
    with pytest.raises(background.NotFlat, match="one colour"):
        background.remove(_png(np.full((200, 300, 3), 240, dtype=np.uint8)))


def test_a_tight_crop_of_a_picture_with_its_background_removed():
    """Row 188, slide 15: background removed, then a crop tight around the drawing was refused ("no
    single background colour around its edge"), since the crop was cut first. The background now
    comes off the whole picture first, and the crop keeps the transparency."""
    png, width, height = edits.edited_png(_png(_diagram()), [0.15, 0.15, 0.85, 0.85], True)
    alpha = _alpha(png)
    assert (width, height) == (210, 140)
    assert alpha[0, 0] == 0                        # still transparent after the crop
    assert alpha[70, 105] == 255                   # the drawing stays


def test_crop_then_background_on_the_picture_on_the_page():
    import base64

    sources = {"s2f1": {"src": "data:image/png;base64," + base64.b64encode(_png(_diagram())).decode("ascii"),
                        "alt": "x", "width": 300, "height": 200}}
    actions = [{"action": "figure_crop", "figure": "s2f1", "version": "original", "box": [0.0, 0.0, 0.5, 1.0]},
               {"action": "figure_background", "figure": "s2f1", "version": "original", "remove": True}]
    updated, notes = edits.figure_choices(sources, actions)
    figure = updated["s2f1"]
    assert (figure["width"], figure["height"]) == (150, 200)
    assert figure["record"]["background"] == "removed"
    assert _alpha(base64.b64decode(figure["src"].split(",", 1)[1]))[5, 5] == 0
    assert [text for _, text in notes][-1] == "Figure s2f1: background removed by the lecturer."
    # Put back: the last choice counts.
    back = actions + [{**actions[1], "remove": False}]
    assert "background" not in edits.figure_choices(sources, back)[0]["s2f1"]["record"]
