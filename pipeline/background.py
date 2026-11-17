"""Remove a flat background from a picture (the editor's "Remove background", edits.figure_background).

Most figures on slides are drawn on one plain colour: a diagram, clip art, a screenshot or a logo on
white. The colour around the picture's edge is that background. Only the background connected to
the edge is made transparent, so a white box inside a diagram stays white. The cut edge is softened
a little so the outline is not jagged on a dark slide.

A picture whose edge is not mostly one colour (a photo) is refused with a reason: a flat cut would
eat into it. No model, no cost, and the same picture always gives the same result.
"""
from __future__ import annotations

TOLERANCE = 24          # the most any colour channel may differ from the background (0 to 255)
EDGE_SHARE = 0.6        # this share of the edge pixels must be the background colour
MIN_LEFT = 0.002        # at least this share must stay (a few thin labels or lines are enough)
FLAT_SHARE = 0.9        # a logo with less of its edge in one colour sits on a pattern or a gradient
OBJECT_KEPT = (0.05, 0.95)   # the share a logo cut from a pattern must keep, or the cut found nothing


class NotFlat(ValueError):
    """The picture has no single background colour around its edge."""


def remove(png: bytes, logo: bool = False) -> tuple[bytes, int, int]:
    """(PNG with a transparent background, width, height). Raises NotFlat for a picture with no flat
    background.

    `logo`: the picture is one object in the middle (a course logo). A logo on a pattern or a gradient
    is cut out with GrabCut, which learns the background from the edge. Taken as flat, the LIU logo on
    its grey grid kept most of the grid (row 194). Slide figures keep the flat cut: a diagram may touch
    its edge, and a white box inside it must stay."""
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise NotFlat("The picture could not be read.")
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGRA)
    elif image.shape[2] == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
    colours = image[:, :, :3].astype(np.int16)
    height, width = colours.shape[:2]
    if min(height, width) < 8:
        raise NotFlat("The picture is too small.")

    edge = np.concatenate([colours[0], colours[-1], colours[:, 0], colours[:, -1]])
    # The background: the most common edge colour, counted in steps of 8 so near colours count together.
    steps, counts = np.unique(edge // 8, axis=0, return_counts=True)
    background = edge[(edge // 8 == steps[counts.argmax()]).all(axis=1)].mean(axis=0)
    close = (np.abs(edge - background) <= TOLERANCE).all(axis=1)
    if logo and close.mean() < FLAT_SHARE:
        return _cut_object(image, cv2, np)
    if close.mean() < EDGE_SHARE:
        raise NotFlat("The picture has no single background colour around its edge, like a photo. "
                      "Remove background works on pictures drawn on one plain colour.")

    near = (np.abs(colours - background) <= TOLERANCE).all(axis=2).astype(np.uint8)
    # Only background that touches the edge: a white box inside a diagram keeps its white.
    count, labels = cv2.connectedComponents(near, connectivity=4)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    outside = np.isin(labels, border[border != 0]) & near.astype(bool)
    if not outside.any():
        raise NotFlat("No background was found around the picture.")
    if outside.mean() > 1 - MIN_LEFT:
        raise NotFlat("The whole picture is one colour, so nothing would be left.")
    return _encode(image, np.where(outside, 0, 255).astype(np.uint8), cv2, np)


def _cut_object(image, cv2, np) -> tuple[bytes, int, int]:
    """GrabCut: the outer pixels are background, the rest is learnt from their colours."""
    height, width = image.shape[:2]
    band = max(2, min(height, width) // 60)
    mask = np.full((height, width), cv2.GC_PR_FGD, np.uint8)
    mask[:band, :] = mask[-band:, :] = cv2.GC_BGD
    mask[:, :band] = mask[:, -band:] = cv2.GC_BGD
    models = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(np.ascontiguousarray(image[:, :, :3]), mask, None, *models, 8, cv2.GC_INIT_WITH_MASK)
    kept = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD))
    if not OBJECT_KEPT[0] <= kept.mean() <= OBJECT_KEPT[1]:
        raise NotFlat("The logo could not be told apart from its background. Upload it as a PNG with a "
                      "transparent background, or on a plain colour.")
    return _encode(image, np.where(kept, 255, 0).astype(np.uint8), cv2, np)


def _encode(image, alpha, cv2, np) -> tuple[bytes, int, int]:
    """The picture with `alpha` (0 for background) as its transparency, as PNG bytes."""
    # Soften the cut: the outline pixels mix the background in, so they become half transparent.
    softened = cv2.GaussianBlur(alpha, (3, 3), 0)
    image[:, :, 3] = np.minimum(image[:, :, 3], np.minimum(alpha, softened))
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise NotFlat("The picture could not be written.")
    return encoded.tobytes(), image.shape[1], image.shape[0]
