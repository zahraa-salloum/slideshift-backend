"""Remove a flat background from a picture (the editor's "Remove background", edits.figure_background).

Most figures on slides are drawn on one plain colour: a diagram, clip art, a screenshot or a logo on
white. The colour around the picture's edge is that background. Only the background connected to
the edge is made transparent, so a white box inside a diagram stays white. The cut edge is softened
a little so the outline is not jagged on a dark slide.

A picture whose edge is not one colour may be a drawing on paper or a board photographed under uneven
light: its background is one smooth surface, lighter in the middle and darker in the corners
(`_uneven`, row 332). A picture whose background is no smooth surface either (a photo, a picture of
two backgrounds) is refused with a reason: a cut would eat into it. No model, no cost, and the same
picture always gives the same result.
"""
from __future__ import annotations

TOLERANCE = 24          # the most any colour channel may differ from the background (0 to 255)
EDGE_SHARE = 0.6        # this share of the edge pixels must be the background colour
MIN_LEFT = 0.002        # at least this share must stay (a few thin labels or lines are enough)
FLAT_SHARE = 0.9        # a logo with less of its edge in one colour sits on a pattern or a gradient
OBJECT_KEPT = (0.05, 0.95)   # the share a logo cut from a pattern must keep, or the cut found nothing
KEY_FULL = (48, 160)    # a logo pixel this far past the background shades is fully seen (row 288)
EDGE_BAND = 32          # the background is read in a band this share (1/32) of the shorter side deep
KEY_SHADE = 48         # shades of the background up to this far from it go too, never more
# An unevenly lit background (row 332).
FIT_SIDE = 160          # the background surface is fitted on the picture shrunk to this longer side
FIT_DEGREE = 3          # a polynomial in x and y of this degree: light that changes smoothly
FIT_ROUNDS = 6          # rounds of fitting, each leaving out what is far from the surface (the drawing)
FIT_SPREAD = 2.5        # ... far: this many times the middle distance, and at least FIT_NEAR
FIT_NEAR = 6.0
LIGHT_RANGE = 100       # the most the surface may change across the picture, darkest to lightest
UNEVEN_KEPT = 0.8       # a cut that keeps more than this found no background
UNEVEN_REFUSED = ("The picture has no plain background around its edge, like a photo. Remove background "
                  "works on pictures on one colour, and on drawings on paper or a board, even in uneven light.")


class NotFlat(ValueError):
    """The picture has no single background colour around its edge."""


def remove(png: bytes, logo: bool = False, uneven: bool = True) -> tuple[bytes, int, int]:
    """(PNG with a transparent background, width, height). Raises NotFlat for a picture with no flat
    background.

    `uneven`: a slide figure on paper or a board under uneven light has its background taken out too.
    Pictures made by the image model are cleared by code only when flat, with no one looking.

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

    # A band along the edge, not one line: the AUB picture has a one pixel line of another colour down
    # its left side, which made its plain maroon look like a pattern, so GrabCut kept the maroon (row
    # 288). In a band that line is a small share, while a grid's lines still cross it again and again.
    # Slide figures keep the edge line itself, so a figure on a grid is still refused.
    band = max(1, min(height, width) // EDGE_BAND) if logo else 1
    edge = np.concatenate([colours[:band].reshape(-1, 3), colours[-band:].reshape(-1, 3),
                           colours[:, :band].reshape(-1, 3), colours[:, -band:].reshape(-1, 3)])
    # The background: the most common edge colour, counted in steps of 8 so near colours count together.
    steps, counts = np.unique(edge // 8, axis=0, return_counts=True)
    background = edge[(edge // 8 == steps[counts.argmax()]).all(axis=1)].mean(axis=0)
    close = (np.abs(edge - background) <= TOLERANCE).all(axis=1)
    if logo and close.mean() < FLAT_SHARE:
        return _cut_object(image, cv2, np)
    if close.mean() < EDGE_SHARE:
        if uneven:
            return _uneven(image, cv2, np)
        raise NotFlat("The picture has no single background colour around its edge, like a photo. "
                      "Remove background works on pictures drawn on one plain colour.")

    if logo:
        return _key_out(image, colours, background, cv2, np)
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


def _uneven(image, cv2, np) -> tuple[bytes, int, int]:
    """A drawing on paper or a board photographed under uneven light: the mind map of EECE 503P C0
    slide 4 is on paper white in the middle and grey in the corners, so no colour went round its edge
    and Remove background was refused (row 332).

    The light on paper changes smoothly, so the background is one smooth surface: a polynomial in x
    and y fitted to the picture with its strokes thinned away, fitted again without what lies far from
    it, so a big solid shape of the drawing is never taken for background. Each pixel is then keyed
    against the surface at its place, as a logo is against its colour (`_key_out`): strokes keep their
    colour, and the paper inside the drawing's shapes goes too. A picture whose edge does not lie on
    such a surface (a photo, a picture with two backgrounds) is refused."""
    colours = image[:, :, :3].astype(np.float32)
    height, width = colours.shape[:2]
    side = max(height, width)
    small_w, small_h = max(8, width * FIT_SIDE // side), max(8, height * FIT_SIDE // side)
    small = cv2.resize(np.ascontiguousarray(image[:, :, :3]), (small_w, small_h),
                       interpolation=cv2.INTER_AREA).astype(np.float32)
    # Thin strokes go first: dark ink on light paper is filled with the paper around it, and the other
    # way round on a dark board.
    gray = cv2.cvtColor(np.ascontiguousarray(image[:, :, :3]), cv2.COLOR_BGR2GRAY)
    light = np.median(np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])) >= 128
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    paper = (cv2.dilate(small, kernel) if light else cv2.erode(small, kernel)).reshape(-1, 3)
    ys, xs = np.mgrid[0:small_h, 0:small_w]
    x, y = xs.ravel() / small_w - 0.5, ys.ravel() / small_h - 0.5
    terms = np.stack([x ** i * y ** j for i in range(FIT_DEGREE + 1) for j in range(FIT_DEGREE + 1 - i)], axis=1)
    keep = np.ones(len(paper), bool)
    for _ in range(FIT_ROUNDS):
        coef = np.linalg.lstsq(terms[keep], paper[keep], rcond=None)[0]
        far = np.abs(paper - terms @ coef).max(axis=1)
        keep = far <= max(FIT_NEAR, FIT_SPREAD * float(np.median(far[keep])))
    surface = cv2.resize((terms @ coef).reshape(small_h, small_w, 3).astype(np.float32), (width, height),
                         interpolation=cv2.INTER_CUBIC)
    distance = np.abs(colours - surface).max(axis=2)
    # Read through camera noise: the edge of a photographed page is grainy, not far from its paper.
    smooth = cv2.blur(distance, (5, 5))
    edge = np.concatenate([smooth[0], smooth[-1], smooth[:, 0], smooth[:, -1]])
    shade = surface.mean(axis=2)
    if ((edge <= TOLERANCE).mean() < EDGE_SHARE or float(shade.max() - shade.min()) > LIGHT_RANGE
            or not MIN_LEFT <= (distance > TOLERANCE).mean() <= UNEVEN_KEPT):
        raise NotFlat(UNEVEN_REFUSED)
    split, _ = cv2.threshold(np.clip(distance, 0, 255).astype(np.uint8), 0, 255,
                             cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    low = float(np.clip(split / 2, TOLERANCE / 2, KEY_SHADE))
    ink = distance[distance > max(split, low)]
    full = float(np.clip(np.percentile(ink, 75) if ink.size else 0, low + KEY_FULL[0], KEY_FULL[1]))
    alpha = np.clip((distance - low) / (full - low), 0, 1)
    seen = np.maximum(alpha, 1e-3)[..., None]
    # The colour under the paper: pixel = alpha * ink + (1 - alpha) * paper at that place.
    unmixed = np.clip(surface + (colours - surface) / seen, 0, 255)
    image[:, :, :3] = np.where(alpha[..., None] > 0, unmixed, colours).astype(np.uint8)
    image[:, :, 3] = np.minimum(image[:, :, 3], (alpha * 255).round().astype(np.uint8))
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise NotFlat("The picture could not be written.")
    return encoded.tobytes(), image.shape[1], image.shape[0]


def _key_out(image, colours, background, cv2, np) -> tuple[bytes, int, int]:
    """A logo on one plain colour: that colour goes everywhere, not only where it touches the edge.

    The AUB logo is white on maroon, and its serifs touch, so the maroon between the letters and inside
    the seal was closed off from the edge and stayed (row 288). A logo's background colour is never
    part of the logo. Each pixel's transparency follows how far its colour is from the background, so
    the soft edge of a letter is half see-through, and the background mixed into it is taken out, so
    no fringe of the old colour is left around the letters."""
    distance = np.abs(colours - background).max(axis=2).astype(np.float32)
    strong = distance[distance > TOLERANCE]
    if strong.size < MIN_LEFT * distance.size:
        raise NotFlat("The whole picture is one colour, so nothing would be left.")
    # Where background shades end: the AUB picture has a darker maroon box behind the words, 26 levels
    # off the rest. Otsu's split of the distances puts it with the background, at most KEY_SHADE away.
    split, _ = cv2.threshold(np.clip(distance, 0, 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    low = float(np.clip(split / 2, TOLERANCE / 2, KEY_SHADE))
    # How far the logo's own colour is from the background: an edge pixel half way there is half seen.
    full = float(np.clip(np.percentile(distance[distance > max(split, low)], 75), low + KEY_FULL[0], KEY_FULL[1]))
    alpha = np.clip((distance - low) / (full - low), 0, 1)
    seen = np.maximum(alpha, 1e-3)[..., None]
    # The colour under the background: pixel = alpha * logo + (1 - alpha) * background.
    unmixed = np.clip(background + (colours - background) / seen, 0, 255)
    image[:, :, :3] = np.where(alpha[..., None] > 0, unmixed, colours).astype(np.uint8)
    image[:, :, 3] = np.minimum(image[:, :, 3], (alpha * 255).round().astype(np.uint8))
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise NotFlat("The picture could not be written.")
    return encoded.tobytes(), image.shape[1], image.shape[0]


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
