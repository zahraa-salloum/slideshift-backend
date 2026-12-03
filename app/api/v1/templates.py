"""Templates: the list for the Templates pages, the wizard and the course settings, and example
pages of a template in the colours the lecturer picks, so it can be seen before there is a deck."""

import uuid
from typing import Annotated

import anyio
from fastapi import APIRouter, Query, Response
from sqlalchemy import delete, select

from app.api.deps import CurrentUser, DbDep
from app.core.errors import NotFoundError
from app.models import Course, TemplateFavorite
from app.schemas.common import HexColor
from app.schemas.course import DEFAULT_COURSE_COLORS, CourseDefaults, Font, SlidesLogo
from app.schemas.template import ExamplePage, TemplateExampleOut, TemplateKind, TemplateOut
from app.services import course_logo
from app.services.course_service import CourseService

router = APIRouter(prefix="/templates", tags=["templates"])

DEFAULT_FIELD = {"slides": "slides_look", "lesson": "lesson_template"}


async def _default_in(db: DbDep, owner_id: object, kind: str) -> dict[str, list[str]]:
    """Template id to the codes of the lecturer's courses that use it as their default."""
    from pipeline import templates

    courses = (await db.execute(select(Course).where(Course.owner_id == owner_id))).scalars()
    used: dict[str, list[str]] = {}
    for course in courses:
        value = str((course.defaults or {}).get(DEFAULT_FIELD[kind]) or templates.DEFAULT)
        if value in templates.LEGACY or not templates.known(kind, value):
            value = templates.DEFAULT
        used.setdefault(value, []).append(course.code)
    return used


async def _favorites(db: DbDep, owner_id: uuid.UUID) -> set[tuple[str, str]]:
    """(kind, template id) of every template the lecturer marked with the heart."""
    rows = await db.execute(
        select(TemplateFavorite.kind, TemplateFavorite.template_id).where(
            TemplateFavorite.owner_id == owner_id
        )
    )
    return {(kind, template_id) for kind, template_id in rows.all()}


def _out(
    template: object, used: dict[str, list[str]], favorites: set[tuple[str, str]] | None = None
) -> TemplateOut:
    return TemplateOut(
        id=template.id,  # type: ignore[attr-defined]
        kind=template.kind,  # type: ignore[attr-defined]
        name=template.name,  # type: ignore[attr-defined]
        description=template.description,  # type: ignore[attr-defined]
        default_in=sorted(used.get(template.id, [])),  # type: ignore[attr-defined]
        favorite=(template.kind, template.id) in (favorites or set()),  # type: ignore[attr-defined]
        colors=list(template.colors) or None,  # type: ignore[attr-defined]
    )


@router.get("", response_model=list[TemplateOut])
async def list_templates(
    user: CurrentUser, db: DbDep, kind: Annotated[TemplateKind, Query()]
) -> list[TemplateOut]:
    from app.services.template_service import refresh
    from pipeline import templates

    await refresh(db)  # an admin may have published or withdrawn one in another process
    used = await _default_in(db, user.id, kind)
    favorites = await _favorites(db, user.id)
    return [_out(template, used, favorites) for template in templates.catalog(kind)]


@router.get("/favorites", response_model=list[TemplateOut])
async def favorite_templates(user: CurrentUser, db: DbDep) -> list[TemplateOut]:
    """The slide and lesson templates the lecturer marked with the heart, slides first. One that is
    no longer offered (an admin template withdrawn) is left out (row 230)."""
    from app.services.template_service import refresh
    from pipeline import templates

    await refresh(db)
    favorites = await _favorites(db, user.id)
    out = []
    for kind in ("slides", "lesson"):
        used = await _default_in(db, user.id, kind)
        out += [
            _out(template, used, favorites)
            for template in templates.catalog(kind)
            if (kind, template.id) in favorites
        ]
    return out


@router.put("/{kind}/{template_id}/favorite", status_code=204)
async def add_favorite(kind: TemplateKind, template_id: str, user: CurrentUser, db: DbDep) -> None:
    """Mark a template with the heart. Marking it again changes nothing."""
    from pipeline import templates

    if not templates.known(kind, template_id):
        raise NotFoundError("This template does not exist.", code="template_not_found")
    if (kind, template_id) not in await _favorites(db, user.id):
        db.add(TemplateFavorite(owner_id=user.id, kind=kind, template_id=template_id))
        await db.flush()


@router.delete("/{kind}/{template_id}/favorite", status_code=204)
async def remove_favorite(
    kind: TemplateKind, template_id: str, user: CurrentUser, db: DbDep
) -> None:
    await db.execute(
        delete(TemplateFavorite).where(
            TemplateFavorite.owner_id == user.id,
            TemplateFavorite.kind == kind,
            TemplateFavorite.template_id == template_id,
        )
    )
    await db.flush()


@router.get("/{kind}/{template_id}/example", response_model=TemplateExampleOut)
async def template_example(
    kind: TemplateKind,
    template_id: str,
    user: CurrentUser,
    db: DbDep,
    colors: Annotated[list[HexColor] | None, Query(max_length=4)] = None,
    font: Font | None = None,
    course_id: uuid.UUID | None = None,
    logo_place: SlidesLogo | None = None,
) -> TemplateExampleOut:
    """Example pages in this template: every slide layout, or a lecture with every component.
    `colors` are main, second, text and background, as in the wizard; SlideShift's by default.
    `font` is the chosen font, built into the pages (row 226); the system font without it."""
    from pipeline import template_examples, templates
    from pipeline.schemas import Theme

    if not templates.known(kind, template_id):
        raise NotFoundError("This template does not exist.", code="template_not_found")
    main, second, text, background = (
        colors if colors and len(colors) == 4 else DEFAULT_COURSE_COLORS
    )
    theme = Theme(primary=main, accent=second, text=text, background=background)
    if kind == "slides":
        branding = None
        if course_id is not None:
            course = await CourseService(db, user.id).get_model(course_id)
            defaults = CourseDefaults.model_validate(course.defaults)
            branding = course_logo.knobs(course.id, logo_place or defaults.slides_logo)
        made = await anyio.to_thread.run_sync(
            template_examples.example_slides, template_id, theme, None, font or "", branding
        )
        pages = [ExamplePage(key=p["layout"], label=p["label"], html=p["html"]) for p in made]
    else:
        html = await anyio.to_thread.run_sync(
            template_examples.example_lesson, template_id, theme, "slides", None, font or ""
        )
        pages = [ExamplePage(key="lesson", label="Example lecture", html=html)]
    template = next(t for t in templates.catalog(kind) if t.id == template_id)
    return TemplateExampleOut(
        template=_out(template, await _default_in(db, user.id, kind)), pages=pages
    )


@router.get("/lesson/{template_id}/page", include_in_schema=False)
async def lesson_page(
    template_id: str,
    colors: Annotated[list[HexColor] | None, Query(max_length=4)] = None,
) -> Response:
    """The example lecture as its own page, for the preview frame. It needs its own script to move
    between screens, and a page written into the app's frame would run under the app's policy,
    which allows no inline script. Served like a lecture in the editor: sandboxed, its own script
    only, nothing loaded from anywhere. No sign in: the content is the fixed example, and the only
    input is four colours, checked as hex."""
    from app.api.v1.editor import PAGE_CSP
    from pipeline import template_examples, templates
    from pipeline.schemas import Theme

    if not templates.known("lesson", template_id):
        raise NotFoundError("This template does not exist.", code="template_not_found")
    main, second, text, background = (
        colors if colors and len(colors) == 4 else DEFAULT_COURSE_COLORS
    )
    theme = Theme(primary=main, accent=second, text=text, background=background)
    html = await anyio.to_thread.run_sync(template_examples.example_lesson, template_id, theme)
    return Response(
        html,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": PAGE_CSP,
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "public, max-age=300",
        },
    )


@router.get("/drafts/{draft_id}/page", include_in_schema=False)
async def draft_lesson_page(
    draft_id: uuid.UUID,
    db: DbDep,
    colors: Annotated[list[HexColor] | None, Query(max_length=4)] = None,
) -> Response:
    """An admin's saved lesson draft as the example lecture, screen by screen (Try as a student
    in the template editor). Served like the published example: sandboxed, its own script only.
    No sign in, as a frame can not send one; the id is random and the content is the example."""
    from app.api.v1.editor import PAGE_CSP
    from app.services.template_service import draft_page

    html = await draft_page(db, draft_id, colors)
    return Response(
        html,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": PAGE_CSP,
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "private, no-store",
        },
    )
