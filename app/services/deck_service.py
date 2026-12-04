"""Upload and read a slide deck.

The file is checked before anything parses it: extension, size, real file signature, and
for PowerPoint the zip structure (entry count and unpacked size, against zip bombs). Then
the pipeline's own reader (pipeline/ingest.py) extracts the slides, images and figures into
the pipeline's storage folder. Reading a deck never calls the model.
"""

import gc
import logging
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import BinaryIO

import anyio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models import Deck, DeckKind
from app.schemas.deck import DeckOut

logger = logging.getLogger(__name__)

CHUNK = 1024 * 1024
# Slide pictures for "Choose the slides": the 1600 px pictures made at upload, made smaller.
PICTURE_WIDTH = 400
MAX_ZIP_ENTRIES = 5_000
MAX_UNPACKED_BYTES = 600 * 1024 * 1024
_UNSAFE_NAME = re.compile(r"[\x00-\x1f\x7f<>:\"/\\|?*]")


class DeckError(AppError):
    code = "deck_invalid"
    title = "This deck can not be used"


class DeckTooLargeError(DeckError):
    status_code = 413
    code = "deck_too_large"


def _becomes(deck: object, number: int) -> int:
    """About how many slides page `number` becomes in PDF to slides mode (split.estimate); 1 if
    unknown."""
    try:
        from pipeline import split

        return int(split.estimate(deck, number, split.DEFAULT_LIMIT))
    except Exception:
        return 1


def clean_name(filename: str | None) -> str:
    name = Path(filename or "deck").name
    name = _UNSAFE_NAME.sub("_", name).strip(" .") or "deck"
    return name[-120:]


def remove_folder(folder: Path) -> None:
    """Delete a failed upload. On Windows a reader that failed can still hold the file open
    until it is garbage collected, so collect and retry briefly before giving up."""
    for attempt in range(5):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        gc.collect()
        time.sleep(0.05 * (attempt + 1))
    logger.warning("deck_cleanup_failed", extra={"folder": folder.name})


def deck_kind(name: str) -> DeckKind:
    suffix = Path(name).suffix.lower()
    if suffix == ".ppt":
        raise DeckError(
            "Old .ppt files are not supported. Save it as .pptx or PDF in PowerPoint and upload "
            "that.",
            code="deck_old_ppt",
        )
    if suffix == ".pdf":
        return DeckKind.PDF
    if suffix == ".pptx":
        return DeckKind.PPTX
    raise DeckError("Upload a PDF or a PowerPoint (.pptx) file.", code="deck_wrong_type")


def check_signature(path: Path, kind: DeckKind) -> None:
    with path.open("rb") as handle:
        head = handle.read(8)
    if kind is DeckKind.PDF and not head.startswith(b"%PDF-"):
        raise DeckError("This file is not a real PDF.", code="deck_wrong_type")
    if kind is DeckKind.PPTX:
        if not head.startswith(b"PK"):
            raise DeckError("This file is not a real PowerPoint file.", code="deck_wrong_type")
        try:
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                names = {entry.filename for entry in entries}
        except zipfile.BadZipFile as exc:
            raise DeckError("This PowerPoint file is damaged.", code="deck_damaged") from exc
        if "ppt/presentation.xml" not in names:
            raise DeckError("This file is not a PowerPoint deck.", code="deck_wrong_type")
        if len(entries) > MAX_ZIP_ENTRIES or sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
            raise DeckError(
                "This PowerPoint file is too large when unpacked.", code="deck_too_large"
            )


def save_upload(source: BinaryIO, target: Path, max_bytes: int) -> int:
    """Copy the upload to disk in chunks, stopping as soon as it is too large."""
    size = 0
    with target.open("wb") as out:
        while chunk := source.read(CHUNK):
            size += len(chunk)
            if size > max_bytes:
                raise DeckTooLargeError(
                    f"The file is larger than {max_bytes // (1024 * 1024)} MB.",
                    code="deck_too_large",
                )
            out.write(chunk)
    if size == 0:
        raise DeckError("The file is empty.", code="deck_empty")
    return size


def _title_of(slide: object) -> str:
    title = str(getattr(slide, "title", "") or "").strip()
    if title:
        return title.splitlines()[0][:120]
    elements = getattr(slide, "elements", [])
    for element in elements:
        if element.kind == "title" and element.text.strip():
            return str(element.text.strip().splitlines()[0])[:120]
    for element in elements:
        if element.kind == "text" and element.text.strip():
            return str(element.text.strip().splitlines()[0])[:120]
    return f"Slide {getattr(slide, 'number', '')}".strip()


# Slides and interactive lectures are made from slides. A PDF of document pages (a book, notes, an
# article) is portrait; every slide deck uploaded so far is landscape, also one exported at A4 size.
# Video mode reads books, so it takes pages.
PAGES_MESSAGE = (
    "This PDF is made of document pages, not slides. Slides and interactive lectures need a slide "
    "deck: a PowerPoint, or a PDF of landscape slides."
)


LOCKED_MESSAGE = (
    "This PDF is protected by a password, so SlideShift can not read it. Save a copy without the "
    "password and upload that."
)


def pdf_locked(path: Path) -> bool:
    """Whether a PDF needs a password to be read. Such a file was refused with the reader's own
    words, "document closed or encrypted" (FAILURE_TESTS case 7, row 360)."""
    import pymupdf

    try:
        with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]
            return bool(doc.needs_pass)
    except Exception:
        return False


def page_document(path: Path) -> bool:
    """Whether a PDF is document pages, not slides: most of its pages are taller than they are
    wide."""
    import pymupdf

    with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]
        if not doc.page_count:
            return False
        tall = sum(1 for page in doc if page.rect.height > page.rect.width * 1.05)
        return bool(tall * 2 > doc.page_count)


def _ingest(source: Path, storage_id: str, name: str) -> object:
    """Run the pipeline reader. Imported here so the API starts without loading it."""
    from pipeline import ingest

    deck = ingest.ingest(source, storage_id, name)
    (source.parent / "deck.json").write_text(deck.model_dump_json(indent=1), encoding="utf-8")
    return deck


def decks_dir() -> Path:
    from pipeline import config

    return Path(config.DECKS_DIR)


def slide_picture(storage_id: str, number: int) -> Path:
    """A small JPEG of one slide, made from the upload's picture on first use and kept."""
    folder = decks_dir() / storage_id
    small = folder / "small" / f"slide_{number}.jpg"
    if small.exists():
        return small
    from pipeline import pipeline

    deck = pipeline.load_deck(storage_id)
    slide = next((s for s in deck.slides if s.number == number), None)
    source = folder / str(slide.image) if slide is not None and slide.image else None
    if source is None or not source.is_file():
        raise NotFoundError("No picture of this slide.", code="slide_image_not_found")
    make_small(source, small)
    return small


def make_small(source: Path, small: Path) -> None:
    """Write a JPEG about PICTURE_WIDTH wide of a PNG, for lists of slides."""
    import pymupdf

    picture = pymupdf.Pixmap(str(source))  # type: ignore[no-untyped-call]
    while picture.width >= PICTURE_WIDTH * 2:
        picture.shrink(1)  # type: ignore[no-untyped-call]  # halves the width and height
    if picture.alpha:
        picture = pymupdf.Pixmap(picture, 0)  # type: ignore[no-untyped-call]
    data = picture.tobytes("jpeg", jpg_quality=80)  # type: ignore[no-untyped-call]
    small.parent.mkdir(exist_ok=True)
    # Written aside and moved in, so two requests at once never read half a file.
    partial = small.with_name(f"{small.stem}.{uuid.uuid4().hex}.part")
    partial.write_bytes(data)
    partial.replace(small)


class DeckService:
    def __init__(self, db: AsyncSession, owner_id: uuid.UUID) -> None:
        self.db = db
        self.owner_id = owner_id

    async def upload(
        self, filename: str | None, source: BinaryIO, max_bytes: int, slides_only: bool = False,
        *, pdf_only: bool = False,
    ) -> DeckOut:
        """`slides_only`: the deck is for slides or an interactive lecture, so a PDF of pages is
        refused."""
        name = clean_name(filename)
        kind = deck_kind(name)
        if pdf_only and kind is not DeckKind.PDF:
            raise DeckError("Choose a PDF for PDF to Slides.", code="pdf_required")
        storage_id = uuid.uuid4().hex[:12]
        folder = decks_dir() / storage_id
        folder.mkdir(parents=True)
        path = folder / f"source.{kind.value}"
        # The error is built inside the except blocks but raised after them: the reader's
        # traceback holds the open file, and on Windows the folder can only be removed once
        # that traceback is gone.
        failure: AppError | None = None
        try:
            size = await anyio.to_thread.run_sync(save_upload, source, path, max_bytes)
            await anyio.to_thread.run_sync(check_signature, path, kind)
            if kind is DeckKind.PDF and await anyio.to_thread.run_sync(pdf_locked, path):
                raise AppError(LOCKED_MESSAGE, code="deck_locked")
            if (
                slides_only
                and kind is DeckKind.PDF
                and await anyio.to_thread.run_sync(page_document, path)
            ):
                raise AppError(PAGES_MESSAGE, code="not_slides")
            deck = await anyio.to_thread.run_sync(_ingest, path, storage_id, name)
        except AppError as exc:
            failure = DeckError(exc.detail, code=exc.code)
            failure.status_code = exc.status_code
        except ValueError as exc:  # the reader's own limits, for example too many slides
            failure = DeckError(str(exc), code="deck_rejected")
        except Exception as exc:  # damaged or password protected files end up here
            logger.warning("deck_unreadable", extra={"error_type": type(exc).__name__})
            failure = DeckError(
                "The deck could not be read. It may be damaged or password protected.",
                code="deck_unreadable",
            )
        if failure is not None:
            await anyio.to_thread.run_sync(remove_folder, folder)
            raise failure

        slides = list(getattr(deck, "slides", []))
        if not slides:
            await anyio.to_thread.run_sync(remove_folder, folder)
            raise DeckError("The deck has no slides.", code="deck_empty")
        theme = deck.suggested_theme  # type: ignore[attr-defined]
        row = Deck(
            owner_id=self.owner_id,
            storage_id=storage_id,
            original_name=name,
            kind=kind,
            size_bytes=size,
            slide_count=len(slides),
            slides=[
                {
                    "number": s.number,
                    "title": _title_of(s),
                    "has_text": bool(s.elements),
                    "figures": len(getattr(s, "figures", []) or []),
                    # About how many slides this page becomes: a full PDF page is split (split.py).
                    "becomes": _becomes(deck, s.number),
                }
                for s in slides
            ],
            warnings=list(deck.warnings),  # type: ignore[attr-defined]
            suggested_colors=[
                c.lower() for c in (theme.primary, theme.accent, theme.text, theme.background)
            ],
        )
        self.db.add(row)
        await self.db.flush()
        logger.info("deck_uploaded", extra={"deck_id": str(row.id), "slides": len(slides)})
        return DeckOut.model_validate(row)

    async def get_model(self, deck_id: uuid.UUID) -> Deck:
        deck = await self.db.get(Deck, deck_id)
        if deck is None or deck.owner_id != self.owner_id:
            raise NotFoundError("Deck not found.", code="deck_not_found")
        return deck

    async def get(self, deck_id: uuid.UUID) -> DeckOut:
        return DeckOut.model_validate(await self.get_model(deck_id))
