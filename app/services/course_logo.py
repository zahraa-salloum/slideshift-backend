"""The course logo, kept on disk next to the decks: data/logos/<course id>/.

original.png  the upload drawn again (pixels only, transparency kept, at most LOGO_SIZE pixels)
cleared.png   the same without its flat background, when the lecturer removed it
state.json    {"width", "height", "background_removed", "version"}

A run takes the logo shown now (cleared or not) as a PNG data URI in its knobs, so later changes to
the course logo never change a run that is already made.
"""

import shutil
import uuid
from pathlib import Path
from typing import Any

from app.core.errors import AppError, NotFoundError
from app.schemas.course import CourseLogo

MAX_LOGO_BYTES = 2 * 1024 * 1024
LOGO_SIZE = 600  # pixels on the longer side
# A small file can describe a huge picture. Refuse anything bigger than this before decoding it.
MAX_LOGO_PIXELS = 40_000_000
_SIGNATURES = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"))


def logos_dir() -> Path:
    """Beside the decks folder (data/logos), so tests that move the decks move the logos too."""
    from pipeline import config

    return Path(config.DECKS_DIR).parent / "logos"


def _folder(course_id: uuid.UUID) -> Path:
    return logos_dir() / course_id.hex


def redraw_logo(data: bytes) -> bytes:
    """The uploaded logo drawn again as a PNG with its transparency.

    Only the pixels survive: no metadata, no second file after the picture, nothing a browser
    could read as another type. Raises AppError for anything that is not a readable PNG or JPEG."""
    import cv2
    import numpy as np
    import pymupdf

    if len(data) > MAX_LOGO_BYTES:
        raise AppError("The logo is larger than 2 MB.", code="logo_too_large")
    kind = next((name for sig, name in _SIGNATURES if data.startswith(sig)), None)
    if kind is None:
        raise AppError("Choose a PNG or JPEG logo.", code="logo_type")
    try:
        # The size is read from the header first, so a picture bomb is refused before decoding.
        with pymupdf.open(stream=data, filetype=kind) as doc:  # type: ignore[no-untyped-call]
            if doc.page_count != 1:
                raise AppError("Choose a single picture.", code="logo_type")
            rect = doc[0].rect
            width, height = rect.width * 4 / 3, rect.height * 4 / 3
        if width < 16 or height < 16:
            raise AppError("The logo is too small to use.", code="logo_too_small")
        if width * height > MAX_LOGO_PIXELS:
            raise AppError("The logo is too large to use.", code="logo_too_large")
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if image is None:
            raise AppError("This logo could not be read.", code="logo_unreadable")
        if image.dtype != np.uint8:
            image = (image / 257).astype(np.uint8)
        if image.ndim == 2:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGRA)
        elif image.shape[2] == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
        scale = min(1.0, LOGO_SIZE / max(image.shape[:2]))
        if scale < 1:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise AppError("This logo could not be read.", code="logo_unreadable")
        return bytes(encoded.tobytes())
    except AppError:
        raise
    except Exception as exc:
        raise AppError("This logo could not be read.", code="logo_unreadable") from exc


def state(course_id: uuid.UUID) -> CourseLogo | None:
    path = _folder(course_id) / "state.json"
    if not path.exists():
        return None
    try:
        logo = CourseLogo.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    # The cover logo is a separate file (save_cover), found by "Match a previous deck".
    return logo.model_copy(update={"has_cover": (_folder(course_id) / "cover.png").exists()})


def _write_state(course_id: uuid.UUID, values: dict[str, Any]) -> CourseLogo:
    logo = CourseLogo.model_validate(values)
    (_folder(course_id) / "state.json").write_text(logo.model_dump_json(), encoding="utf-8")
    return logo


def save(course_id: uuid.UUID, data: bytes) -> CourseLogo:
    from pipeline import logo as logo_tools

    png = redraw_logo(data)
    folder = _folder(course_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "original.png").write_bytes(png)
    (folder / "cleared.png").unlink(missing_ok=True)
    width, height = logo_tools.size(png)
    old = state(course_id)
    return _write_state(
        course_id,
        {
            "width": width,
            "height": height,
            "background_removed": False,
            "version": (old.version + 1) if old else 1,
        },
    )


def set_background(course_id: uuid.UUID, remove: bool) -> CourseLogo:
    """Remove the logo's flat background (pipeline/background.py), or put it back."""
    from pipeline import background

    current = state(course_id)
    folder = _folder(course_id)
    if current is None or not (folder / "original.png").exists():
        raise NotFoundError("This course has no logo.", code="no_logo")
    if remove:
        try:
            png, _, _ = background.remove((folder / "original.png").read_bytes(), logo=True)
        except background.NotFlat as exc:
            raise AppError(str(exc), code="logo_not_flat") from exc
        (folder / "cleared.png").write_bytes(png)
    else:
        (folder / "cleared.png").unlink(missing_ok=True)
    return _write_state(
        course_id,
        {**current.model_dump(), "background_removed": remove, "version": current.version + 1},
    )


def picture(course_id: uuid.UUID) -> bytes | None:
    """The logo as it is shown now: without its background when it was removed."""
    current = state(course_id)
    folder = _folder(course_id)
    if current is None:
        return None
    name = "cleared.png" if current.background_removed else "original.png"
    path = folder / name
    return path.read_bytes() if path.exists() else None


def save_cover(course_id: uuid.UUID, data: bytes) -> None:
    """Save an optional alternate logo for dark cover slides (e.g. white seal on a dark cover)."""
    png = redraw_logo(data)
    folder = _folder(course_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cover.png").write_bytes(png)


def remove_cover(course_id: uuid.UUID) -> None:
    """Drop the cover logo: the cover then shows the main logo. The version goes up so the page
    reloads."""
    (_folder(course_id) / "cover.png").unlink(missing_ok=True)
    current = state(course_id)
    if current is not None:
        _write_state(
            course_id, {**current.model_dump(exclude={"has_cover"}), "version": current.version + 1}
        )


def cover_picture(course_id: uuid.UUID) -> bytes | None:
    path = _folder(course_id) / "cover.png"
    return path.read_bytes() if path.exists() else None


def save_pptx_template(course_id: uuid.UUID, data: bytes) -> Path:
    """Persist an uploaded PowerPoint (.pptx) reference deck as this course's master template."""
    folder = _folder(course_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "template.pptx"
    path.write_bytes(data)
    return path


def clear_pptx_template(course_id: uuid.UUID) -> None:
    (_folder(course_id) / "template.pptx").unlink(missing_ok=True)


def pptx_template_path(course_id: uuid.UUID) -> Path | None:
    path = _folder(course_id) / "template.pptx"
    return path if path.is_file() else None


def remove(course_id: uuid.UUID) -> None:
    shutil.rmtree(_folder(course_id), ignore_errors=True)


def knobs(course_id: uuid.UUID, place: str) -> dict[str, str]:
    """The run's logo knobs: the logo shown now (plus optional cover logo) and where it goes."""
    from pipeline import logo as logo_tools

    png = picture(course_id)
    if png is None:
        return {}
    out = {"logo": logo_tools.data_uri(png), "logo_place": place}
    c_png = cover_picture(course_id)
    if c_png is not None:
        out["cover_logo"] = logo_tools.data_uri(c_png)
    return out
