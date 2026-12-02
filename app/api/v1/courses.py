import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

import anyio
from fastapi import APIRouter, File, Query, Response, UploadFile, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep
from app.core.errors import AppError, NotFoundError
from app.models import CustomTemplate, Deck
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate, LogoBackgroundIn
from app.services import course_logo, template_service
from app.services.course_service import CourseService

router = APIRouter(prefix="/courses", tags=["courses"])


@router.get("", response_model=list[CourseOut])
async def list_courses(user: CurrentUser, db: DbDep) -> list[CourseOut]:
    return await CourseService(db, user.id).list_all()


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
async def create_course(body: CourseCreate, user: CurrentUser, db: DbDep) -> CourseOut:
    return await CourseService(db, user.id).create(body)


@router.get("/{course_id}", response_model=CourseOut)
async def get_course(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> CourseOut:
    return await CourseService(db, user.id).get(course_id)


@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_course(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    """Delete the course and every project in it. This can not be undone."""
    await CourseService(db, user.id).delete(course_id)


@router.patch("/{course_id}", response_model=CourseOut)
async def update_course(
    course_id: uuid.UUID, body: CourseUpdate, user: CurrentUser, db: DbDep
) -> CourseOut:
    return await CourseService(db, user.id).update(course_id, body)


@router.put("/{course_id}/logo", response_model=CourseOut)
async def set_logo(
    course_id: uuid.UUID, user: CurrentUser, db: DbDep, logo: UploadFile = File(...)
) -> CourseOut:
    """A PNG or JPEG up to 2 MB. The server keeps a redrawn copy (pixels only), never the file."""
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    data = await logo.read(course_logo.MAX_LOGO_BYTES + 1)
    await anyio.to_thread.run_sync(course_logo.save, course.id, data)
    return await courses.get(course.id)


@router.post("/{course_id}/logo/background", response_model=CourseOut)
async def logo_background(
    course_id: uuid.UUID, body: LogoBackgroundIn, user: CurrentUser, db: DbDep
) -> CourseOut:
    """Remove the logo's flat background, or put it back."""
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    await anyio.to_thread.run_sync(course_logo.set_background, course.id, body.remove)
    return await courses.get(course.id)


@router.get("/{course_id}/logo")
async def get_logo(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> Response:
    course = await CourseService(db, user.id).get_model(course_id)
    png = course_logo.picture(course.id)
    if png is None:
        raise NotFoundError("This course has no logo.", code="no_logo")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.get("/{course_id}/logo/cover")
async def get_cover_logo(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> Response:
    """The cover logo found by "Match a previous deck" (a white seal for a dark cover, for
    example)."""
    course = await CourseService(db, user.id).get_model(course_id)
    png = course_logo.cover_picture(course.id)
    if png is None:
        raise NotFoundError("This course has no cover logo.", code="no_cover_logo")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.delete("/{course_id}/logo/cover", response_model=CourseOut)
async def remove_cover_logo(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> CourseOut:
    """The cover then shows the main logo."""
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    await anyio.to_thread.run_sync(course_logo.remove_cover, course.id)
    return await courses.get(course.id)


@router.delete("/{course_id}/logo", response_model=CourseOut)
async def remove_logo(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> CourseOut:
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    course_logo.remove(course.id)
    return await courses.get(course.id)


@router.post("/{course_id}/extract-style", response_model=CourseOut)
async def extract_course_style(
    course_id: uuid.UUID,
    user: CurrentUser,
    db: DbDep,
    deck_id: uuid.UUID | None = Query(default=None),
    faithful: bool = Query(default=True),
    logo_query: str = Query(default=""),
    file: UploadFile | None = File(default=None),
) -> CourseOut:
    """Extract a lecturer's exact slide style (colors, cover/content logos, logo placement, font,
    footer, and matching CSS template) from an uploaded PDF or an existing deck, and save it as
    this course's default look."""
    from app.core.config import get_settings
    from app.services.model_service import ModelService
    from pipeline import config as pipeline_config
    from pipeline import deck_style, diagrams

    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    llm_provider: dict[str, Any] | None = None
    llm_model = ""
    try:
        settings = get_settings()
        llm_provider = pipeline_config.get_provider(settings.pipeline_provider)
        llm_model = await ModelService(db, settings).run_model(user)
    except Exception:
        llm_provider, llm_model = None, ""
    temp_path: Path | None = None
    uploaded_pptx: bytes | None = None
    try:
        if deck_id is not None:
            deck = await db.scalar(select(Deck).where(Deck.id == deck_id, Deck.owner_id == user.id))
            if deck is None:
                raise NotFoundError("Reference deck not found.", code="deck_not_found")
            pdf_path = diagrams.source_pdf(pipeline_config.DECKS_DIR / deck.storage_id)
            if not pdf_path.is_file():
                raise AppError(
                    "Reference deck has no PDF file to extract style from.", code="no_pdf"
                )
        elif file is not None:
            raw = await file.read(40 * 1024 * 1024)
            is_pdf = raw.startswith(b"%PDF")
            is_pptx = raw.startswith(b"PK") and (file.filename or "").lower().endswith(".pptx")
            if not (is_pdf or is_pptx):
                raise AppError(
                    "Upload a PDF or PowerPoint (.pptx) reference deck to extract its style.",
                    code="pdf_required",
                )
            if is_pptx:
                uploaded_pptx = raw
            suffix = ".pptx" if is_pptx else ".pdf"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(raw)
                temp_path = Path(tmp.name)
            pdf_path = temp_path
        else:
            raise AppError("Provide either deck_id or a PDF/PPTX file.", code="missing_reference")

        style = await anyio.to_thread.run_sync(
            lambda: deck_style.extract_from_file(
                pdf_path,
                logo_query=logo_query,
                llm_provider=llm_provider,
                llm_model=llm_model,
            )
        )
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    # Save extracted content logo, optional cover logo, and (when a .pptx was uploaded) the course's
    # master .pptx.
    if style.content_logo_png:
        await anyio.to_thread.run_sync(course_logo.save, course.id, style.content_logo_png)
    if style.cover_logo_png:
        await anyio.to_thread.run_sync(course_logo.save_cover, course.id, style.cover_logo_png)
    if uploaded_pptx is not None:
        await anyio.to_thread.run_sync(course_logo.save_pptx_template, course.id, uploaded_pptx)
    else:
        await anyio.to_thread.run_sync(course_logo.clear_pptx_template, course.id)

    # Upsert and publish a course-scoped CustomTemplate so every project in this course can use it.
    slug = re.sub(r"[^a-z0-9]+", "-", course.code.lower()).strip("-")[:24] or course.id.hex[:8]
    tpl_key = f"style-{slug}"
    existing = await db.scalar(
        select(CustomTemplate).where(CustomTemplate.kind == "slides", CustomTemplate.key == tpl_key)
    )
    if existing is None:
        existing = CustomTemplate(
            kind="slides",
            key=tpl_key,
            name=f"{course.code} Style",
            description=style.description,
            css=style.css,
            published_css=style.css,
            colors=style.colors,
        )
        db.add(existing)
    else:
        existing.description = style.description
        existing.css = style.css
        existing.published_css = style.css
        existing.colors = style.colors
    await db.flush()
    await template_service.refresh(db)

    # Apply extracted palette, logo placement, template, font, footer, and faithful preference to
    # course defaults.
    defaults = dict(course.defaults or {})
    defaults.update(
        {
            "slides_look": tpl_key,
            "slides_logo": style.logo_place,
            "slides_footer": style.footer,
            "font": style.font,
            "style_guide": style.style_guide,
            "slides_change_level": "faithful"
            if faithful
            else defaults.get("slides_change_level", "light"),
        }
    )
    course.colors = style.colors
    course.defaults = defaults
    await db.commit()
    return await courses.get(course.id)
