"""The course logo: drawn by code on template slides and the lesson header, and the deck's own copies
of it left out.

The lecturer uploads the logo once in the course settings. A run keeps it as a PNG data URI (knob
`logo`) with where it goes on template slides (knob `logo_place`), so later edits draw the same logo.

A deck often carries the same logo as a picture (on its cover, sometimes on every slide). The template
now places the logo itself, so a deck picture that shows the logo is not offered to the model and is
optional for the figures check (`Figure.logo`). Matching uses ORB features and a geometry check, not
pixels: the deck's copy usually sits on another background (CENG415's logo is on a grey grid), at
another size, and may be a cut out of a bigger picture.
"""
from __future__ import annotations

import base64
import functools
import io
import struct

PLACES = ("cover_footer", "cover_top_right", "top_right", "cover", "footer", "none")
# The logo in the footer, pixels on the 1280 by 720 slide. It fits the footer band under the slide's
# content (the last 34 px): 32 px tall it reached 8 px into it, and every figure that filled the
# slide failed "overlaps img.foot-logo" (40 of 82 slides of run 9db95dd785f7, row 328).
FOOT_HEIGHT = 26
FOOT_MAX_WIDTH = 140
FOOT_LEFT = 28
FOOT_GAP = 12
HEAD_HEIGHT = 58
HEAD_MAX_WIDTH = 240

MATCH_SIDE = 480            # both pictures are matched at this size on the longer side
MIN_INLIERS = 18            # matched points that agree on one placement of the logo
MIN_SHARE = 0.12            # and this share of the logo's own points
RATIO = 0.75                # Lowe's ratio test


def data_uri(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def png_of(uri: str) -> bytes | None:
    """The PNG bytes of a knob value, or None when it is not a PNG data URI."""
    prefix = "data:image/png;base64,"
    if not uri or not uri.startswith(prefix):
        return None
    try:
        png = base64.b64decode(uri[len(prefix):], validate=True)
    except ValueError:
        return None
    return png if png.startswith(b"\x89PNG\r\n\x1a\n") else None


VISIBLE_ALPHA = 60          # a pixel fainter than this is padding, not logo


@functools.lru_cache(maxsize=16)
def trimmed(png: bytes) -> bytes:
    """The logo cut to what can be seen. An extracted cover logo kept near transparent padding round
    the seal (600 by 406 with the seal 500 by 166 in it), so the cover drew it at a third of its size."""
    try:
        from PIL import Image
        picture = Image.open(io.BytesIO(png))
        if picture.mode != "RGBA":
            return png
        box = picture.getchannel("A").point(lambda v: 255 if v > VISIBLE_ALPHA else 0).getbbox()
        if not box or box == (0, 0, *picture.size):
            return png
        out = io.BytesIO()
        picture.crop(box).save(out, "PNG")
        return out.getvalue()
    except Exception:              # a logo that can not be read is drawn as it was given
        return png


def size(png: bytes) -> tuple[int, int]:
    """Width and height from the PNG header."""
    width, height = struct.unpack(">II", png[16:24])
    return int(width), int(height)


def footer_width(png: bytes) -> int:
    """The logo's width in the footer: FOOT_HEIGHT tall, never wider than FOOT_MAX_WIDTH."""
    width, height = size(png)
    return max(1, min(FOOT_MAX_WIDTH, round(FOOT_HEIGHT * width / max(1, height))))


def slide_parts(uri: str, place: str, cover: bool, cover_uri: str = "") -> tuple[str, str, int]:
    """(html inside the cover before its title, html of the content slide logo (footer or top-right),
    the footer text's left in px).

    `cover` is a title layout slide. `cover_uri`, when set, is an alternate logo for dark covers
    (e.g. a white university seal on a burgundy cover while `uri` is the coloured seal on white slides)."""
    png = png_of(uri)
    c_png = png_of(cover_uri) if cover_uri else None
    png = trimmed(png) if png else png
    c_png = trimmed(c_png) if c_png else c_png
    if (png is None and c_png is None) or place not in PLACES or place == "none":
        return "", "", FOOT_LEFT
    on_cover = cover and place in ("cover_footer", "cover_top_right", "cover")
    in_header = place == "top_right" or (not cover and place == "cover_top_right")
    in_footer = place == "footer" or (place == "cover_footer" and not cover)
    cover_src = data_uri(c_png or png) if on_cover and (c_png or png) else ""
    cover_html = f'<img class="cover-logo" src="{cover_src}" alt="">' if cover_src else ""
    header_png = (c_png or png) if cover else png
    if in_header and header_png is not None:
        w, h = size(header_png)
        width = max(1, min(HEAD_MAX_WIDTH, round(HEAD_HEIGHT * w / max(1, h))))
        head_html = f'<img class="head-logo" src="{data_uri(header_png)}" alt="" style="width:{width}px">'
        return cover_html, head_html, FOOT_LEFT
    if not in_footer or png is None:
        return cover_html, "", FOOT_LEFT
    width = footer_width(png)
    foot_html = f'<img class="foot-logo" src="{data_uri(png)}" alt="" style="width:{width}px">'
    return cover_html, foot_html, FOOT_LEFT + width + FOOT_GAP


def hero_html(uri: str) -> str:
    """The logo above the lesson title."""
    png = png_of(uri)
    return f'<img class="hero-logo" src="{data_uri(png)}" alt="">' if png else ""


# ------------------------------------------------------------------ matching
def _gray(png: bytes):  # type: ignore[no-untyped-def]
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None:
        return None
    if image.ndim == 3 and image.shape[2] == 4:
        # A transparent background reads as white, as on a light slide.
        alpha = image[:, :, 3:4].astype(np.float32) / 255
        image = (image[:, :, :3] * alpha + 255 * (1 - alpha)).astype(np.uint8)
    if image.ndim == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    scale = MATCH_SIDE / max(image.shape[:2])
    return cv2.resize(image, None, fx=scale, fy=scale,
                      interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)


def _features(png: bytes):  # type: ignore[no-untyped-def]
    import cv2

    gray = _gray(png)
    if gray is None:
        return [], None
    return cv2.ORB_create(nfeatures=1500).detectAndCompute(gray, None)


def matches(logo_png: bytes, picture_png: bytes) -> bool:
    """Whether the picture shows the logo: enough of the logo's points found in it, in one placement
    (a homography found by RANSAC), at a sensible size."""
    return _matches(_features(logo_png), picture_png)


def _matches(logo, picture_png: bytes) -> bool:  # type: ignore[no-untyped-def]
    import cv2
    import numpy as np

    logo_points, logo_desc = logo
    points, desc = _features(picture_png)
    if logo_desc is None or desc is None or len(logo_points) < MIN_INLIERS or len(points) < MIN_INLIERS:
        return False
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(logo_desc, desc, k=2)
    good = [m for m, *rest in pairs if rest and m.distance < RATIO * rest[0].distance]
    if len(good) < MIN_INLIERS:
        return False
    source = np.float32([logo_points[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    target = np.float32([points[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    homography, mask = cv2.findHomography(source, target, cv2.RANSAC, 6.0)
    if homography is None:
        return False
    inliers = int(mask.sum())
    # The placement keeps the logo upright and not squashed to a line.
    scale = float(np.sqrt(abs(np.linalg.det(homography[:2, :2]))))
    return inliers >= MIN_INLIERS and inliers >= MIN_SHARE * len(logo_points) and 0.1 < scale < 10


def matching_figures(logo_png: bytes, pictures: dict[str, bytes]) -> list[str]:
    """The ids of the deck pictures (id: PNG) that show the logo."""
    logo = _features(logo_png)
    found = []
    for figure_id, png in pictures.items():
        try:
            if _matches(logo, png):
                found.append(figure_id)
        except Exception:          # a picture that can not be read is simply not the logo
            continue
    return found


def find(deck, numbers: list[int], uri: str) -> list[str]:  # type: ignore[no-untyped-def]
    """The ids of the pictures on the run's slides that show the course logo (knob `logo`)."""
    from . import config

    logo_png = png_of(uri)
    if logo_png is None:
        return []
    folder = config.DECKS_DIR / deck.id
    pictures = {}
    for slide in deck.slides:
        if slide.number not in numbers:
            continue
        for figure in slide.figures:
            path = folder / figure.file
            if not figure.drawn and path.exists():
                pictures[figure.id] = path.read_bytes()
    return matching_figures(logo_png, pictures)


def mark(deck, ids: list[str]) -> None:  # type: ignore[no-untyped-def]
    """Flag the run's logo copies (run["logo_figures"]) on the loaded deck."""
    chosen = set(ids or [])
    for slide in deck.slides:
        for figure in slide.figures:
            figure.logo = figure.id in chosen
