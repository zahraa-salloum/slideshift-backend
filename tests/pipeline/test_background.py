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
    with pytest.raises(background.NotFlat, match="no plain background"):
        background.remove(_png(noise))
    with pytest.raises(background.NotFlat, match="no single background colour"):
        background.remove(_png(noise), uneven=False)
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


# ---------------------------------------------------------------- row 194
def _logo_on_a_grid() -> np.ndarray:
    """Like the LIU logo: a round badge with a white rim, on a light grey grid."""
    image = np.full((200, 220, 3), 246, dtype=np.uint8)
    image[::10, :] = image[:, ::10] = (160, 152, 152)                 # the grid lines
    cv2.circle(image, (110, 100), 80, (255, 255, 255), -1)          # the white rim
    cv2.circle(image, (110, 100), 68, (150, 60, 20), -1)            # the blue badge
    cv2.putText(image, "LIU", (70, 115), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (30, 200, 220), 4)
    return image


def test_a_course_logo_on_a_pattern_is_cut_out_whole():
    png, _, _ = background.remove(_png(_logo_on_a_grid()), logo=True)
    alpha = _alpha(png)
    assert alpha[3, 3] == 0 and alpha[100, 8] == 0 and alpha[30, 30] == 0     # grid and lines are gone
    assert alpha[100, 110] == 255 and alpha[100, 35] == 255                   # the badge and its white rim stay
    assert (alpha[::10, :] == 0).mean() > 0.5                                 # no grid left around it


def test_a_slide_figure_on_a_pattern_keeps_the_flat_cut():
    """The editor's figures do not use the logo cut: their edge may be the drawing itself."""
    with pytest.raises(background.NotFlat):
        background.remove(_png(_logo_on_a_grid()))


# ---------------------------------------------------------------- row 288
def _white_logo_on_maroon() -> np.ndarray:
    """Like the AUB logo: white words on maroon, a darker maroon box behind them, letters that touch
    and close off maroon between them, and a one pixel line of another colour down the left side."""
    image = np.full((240, 320, 3), (50, 1, 132), dtype=np.uint8)           # maroon (BGR)
    image[:, 0] = (72, 39, 143)                                            # the stray line
    image[90:150, 120:300] = (24, 0, 123)                                  # the darker box behind the words
    cv2.rectangle(image, (130, 100), (290, 140), (255, 255, 255), 4)       # a closed outline: maroon inside
    cv2.putText(image, "AUB", (150, 132), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2, cv2.LINE_AA)
    return image


def _rgba(png: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)


def test_a_logo_loses_its_background_colour_everywhere_with_no_fringe():
    image = _rgba(background.remove(_png(_white_logo_on_maroon()), logo=True)[0])
    alpha = image[:, :, 3]
    assert alpha[5, 5] == 0 and alpha[120, 0] == 0          # the maroon and the stray line are gone
    assert alpha[95, 200] == 0 and alpha[120, 140] == 0     # the darker box, and maroon closed in by the outline
    assert alpha[100, 200] == 255                           # the white outline stays
    kept = image[alpha > 0][:, :3].astype(int)
    assert (kept.min(axis=1) > 200).mean() > 0.95           # what is left is white, not pink
    assert ((alpha > 0) & (alpha < 255)).any()              # letter edges are soft


def test_a_logo_on_white_keeps_its_colours():
    image = np.full((200, 300, 3), 255, dtype=np.uint8)
    cv2.circle(image, (100, 100), 70, (160, 80, 30), 12)
    out = _rgba(background.remove(_png(image), logo=True)[0])
    assert out[100, 100, 3] == 0 and out[100, 30, 3] == 255
    assert np.abs(out[100, 30, :3].astype(int) - (160, 80, 30)).max() <= 4


# ---------------------------------------------------------------- row 332
def _mind_map_on_paper() -> np.ndarray:
    """Like EECE 503P C0 slide 4: pencil bubbles and teal arrows on paper photographed under uneven
    light, white in the middle and grey in the corners, tinted and noisy, with one solid ink blob
    bigger than a stroke."""
    height, width = 300, 480
    ys, xs = np.mgrid[0:height, 0:width]
    r = np.hypot((xs - width / 2) / width, (ys - height / 2) / height)
    paper = 248 - 140 * r ** 2
    image = np.repeat(paper[..., None], 3, axis=2)
    image[..., 2] -= 14 * (1 - ys / height)                       # a cool tint at the top, as photographed
    image += np.random.default_rng(4).normal(0, 12, image.shape)  # camera noise
    image = image.clip(0, 255).astype(np.uint8)
    cv2.ellipse(image, (240, 150), (90, 45), 0, 0, 360, (60, 60, 60), 3)         # a pencil bubble
    cv2.ellipse(image, (90, 60), (50, 25), 0, 0, 360, (60, 60, 60), 3)
    cv2.arrowedLine(image, (300, 160), (420, 240), (170, 160, 40), 3)           # a teal arrow (BGR)
    cv2.circle(image, (400, 70), 28, (40, 40, 40), -1)                           # a solid blob
    return image


def test_a_drawing_on_unevenly_lit_paper_loses_its_paper():
    image = _mind_map_on_paper()
    with pytest.raises(background.NotFlat):                       # before: the corners are grey
        background.remove(_png(image), uneven=False)
    png, _, _ = background.remove(_png(image))
    alpha = _alpha(png)
    assert alpha[0, 0] == 0 and alpha[5, 470] == 0 and alpha[150, 30] == 0     # paper in the corners
    assert alpha[150, 240] == 0                                     # and inside the bubble
    assert alpha[150, 150] > 200 and alpha[60, 40] > 200            # the pencil strokes stay
    assert alpha[70, 400] == 255                                    # the solid blob stays whole
    teal = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)[200, 360]
    assert teal[3] > 200 and teal[0] > teal[2] + 60                 # the arrow keeps its colour


def test_a_picture_with_two_backgrounds_is_still_refused():
    image = np.full((200, 300, 3), 250, dtype=np.uint8)
    image[:, :150] = (40, 20, 10)                                   # dark left half, white right half
    cv2.circle(image, (220, 100), 30, (0, 120, 255), -1)
    with pytest.raises(background.NotFlat, match="no plain background"):
        background.remove(_png(image))
