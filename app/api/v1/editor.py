"""The editor endpoints, and the generated pages it shows in a sandboxed iframe."""

import re
import uuid
from typing import Annotated, Any, Literal

import anyio
from fastapi import APIRouter, Path, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.security import decode_page_token, decode_previews_token
from app.models import Deck, Project, Run, RunStatus, User
from app.schemas.editor import (
    AcceptCheckIn,
    DownloadKind,
    EditIn,
    EditorOut,
    FigureAnimateIn,
    FigureBackgroundIn,
    FigureChoiceIn,
    FigureCropIn,
    FigureCutIn,
    FigureLookIn,
    FigureNumbersIn,
    FigurePictureIn,
    LineIn,
    PatchIn,
    PictureDraftOut,
    TextFitOut,
    TextIn,
)
from app.services import editor_figures, editor_look, editor_service
from app.services.academic_review_service import AcademicDecisionIn, AcademicReviewService
from app.services.editor_service import EditorService

router = APIRouter(prefix="/projects/{project_id}", tags=["editor"])

# A generated page may run its own small scripts (steps, tabs, flip cards) and nothing else:
# no network, no forms, no plugins, no top navigation, and it can not read the app's cookies
# or storage (sandbox without allow-same-origin gives it an opaque origin).
PAGE_CSP = (
    "sandbox allow-scripts; default-src 'none'; style-src 'unsafe-inline'; "
    "script-src 'unsafe-inline'; img-src data:; font-src data:; frame-ancestors 'self'"
)
PAGE_HEADERS = {
    "Content-Security-Policy": PAGE_CSP,
    "X-Frame-Options": "SAMEORIGIN",
    "Cache-Control": "private, no-store",
}
PAGE_NAME = re.compile(
    r"^(lesson|slide-\d{1,3}|look-slide-\d{1,3}|screen-s\d{1,3}|patch-before|patch-after|thank-you)$"
)


@router.get("/editor", response_model=EditorOut)
async def view(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """The finished result: slides or screens, checks, edits. Never calls the model."""
    return await EditorService(db, user, settings).view(project_id)


@router.post("/editor/edits", response_model=EditorOut)
async def edit(
    project_id: uuid.UUID, body: EditIn, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """Delete a slide or a screen. The page is built and checked again, no model call."""
    return await EditorService(db, user, settings).edit(project_id, body)


@router.post("/editor/text", response_model=EditorOut)
async def save_text(
    project_id: uuid.UUID, body: TextIn, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """Edit text: new words for one slide or screen. Built and checked again, no model call."""
    return await EditorService(db, user, settings).save_text(project_id, body)


@router.post("/editor/text/check", response_model=TextFitOut)
async def check_text(
    project_id: uuid.UUID, body: TextIn, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> TextFitOut:
    """Would the page still fit with these words? Nothing is saved."""
    return await EditorService(db, user, settings).text_fits(project_id, body)


@router.post("/editor/lines", response_model=EditorOut)
async def line(
    project_id: uuid.UUID, body: LineIn, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """Creative slides: add a line that is on no slide to a slide, or leave it out on purpose."""
    return await EditorService(db, user, settings).line(project_id, body)


@router.post("/editor/undo", response_model=EditorOut)
async def undo(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    return await EditorService(db, user, settings).undo(project_id)


@router.post("/editor/patch", response_model=EditorOut)
async def patch(
    project_id: uuid.UUID, body: PatchIn, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """Change one slide or screen through a prompt. One model call, checked, kept as a preview."""
    return await EditorService(db, user, settings).patch(project_id, body)


@router.post("/editor/patch/accept", response_model=EditorOut)
async def accept(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    return await EditorService(db, user, settings).accept(project_id)


@router.post("/editor/patch/reject", response_model=EditorOut)
async def reject(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    return await EditorService(db, user, settings).reject(project_id)


@router.get("/editor/download")
async def download(
    project_id: uuid.UUID,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
    kind: Annotated[DownloadKind, Query()],
    slide: Annotated[int | None, Query(ge=1, le=500)] = None,
    profile: Annotated[
        str | None, Query(pattern="^(universal|native_powerpoint|perfect_fidelity)$")
    ] = None,
) -> Response:
    data, media, name = await EditorService(db, user, settings).download(
        project_id, kind, slide, profile=profile
    )
    return Response(
        data,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "private, no-store",
        },
    )


async def _owned_run(
    project_id: uuid.UUID, token: str, db: AsyncSession, settings: Settings
) -> tuple[Project, Run]:
    user_id = decode_page_token(settings, token, project_id)
    project = await db.get(Project, project_id)
    if project is None or project.owner_id != user_id:
        raise NotFoundError("Not found.")
    return project, await _done_run(db, project_id)


async def _done_run(db: AsyncSession, project_id: uuid.UUID) -> Run:
    """The project's latest finished run, which the editor and its pictures show."""
    run = (
        await db.execute(
            select(Run)
            .where(Run.project_id == project_id, Run.status == RunStatus.DONE)
            .order_by(Run.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if run is None or not run.pipeline_run_id:
        raise NotFoundError("Not found.")
    return run


@router.get("/pages/{name}", include_in_schema=False)
async def page(
    project_id: uuid.UUID,
    name: str,
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """A generated page for the editor's iframe. Opened with a short lived page token."""
    if not PAGE_NAME.match(name):
        raise NotFoundError("Not found.")
    _, run = await _owned_run(project_id, token, db, settings)
    pid = str(run.pipeline_run_id)
    folder = editor_service.run_folder(pid)
    if name == "thank-you":
        state = await anyio.to_thread.run_sync(editor_service._get_run, pid)
        closing = await anyio.to_thread.run_sync(editor_service.thank_you_page, state)
        if closing is None:
            raise NotFoundError("Not found.")
        return Response(closing, media_type="text/html; charset=utf-8", headers=PAGE_HEADERS)
    if name.startswith("look-slide-"):
        state = await anyio.to_thread.run_sync(editor_service._get_run, pid)
        figures, context = await anyio.to_thread.run_sync(editor_figures.figure_state, state)
        look = await anyio.to_thread.run_sync(
            editor_look.suggest, state, figures, context["sources"]
        )
        if look is None:
            raise NotFoundError("A suggested look is not available.")
        number = int(name.removeprefix("look-slide-"))
        html = await anyio.to_thread.run_sync(editor_look.preview, state, number, look)
        if html is None:
            raise NotFoundError("Not found.")
        return Response(html, media_type="text/html; charset=utf-8", headers=PAGE_HEADERS)
    if name.startswith("screen-"):
        state = await anyio.to_thread.run_sync(editor_service._get_run, pid)
        html = await anyio.to_thread.run_sync(editor_service.screen_page, state, name[7:])
        return Response(html, media_type="text/html; charset=utf-8", headers=PAGE_HEADERS)
    file = {
        "lesson": "s0_r1.html",
        "patch-before": "patch_before.html",
        "patch-after": "patch_after.html",
    }.get(name) or f"s{name[6:]}_r1.html"
    path = folder / file
    if not path.exists():
        raise NotFoundError("Not found.")
    return Response(path.read_bytes(), media_type="text/html; charset=utf-8", headers=PAGE_HEADERS)


@router.get("/originals/{number}", include_in_schema=False)
async def original(
    project_id: uuid.UUID,
    number: int,
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """The picture of an original slide, for "Original slide" next to the result."""
    project, run = await _owned_run(project_id, token, db, settings)
    deck = await db.get(Deck, project.deck_id) if project.deck_id else None
    if deck is None:
        raise NotFoundError("Not found.")
    path = await anyio.to_thread.run_sync(
        editor_service.original_image, deck.storage_id, number, run.pipeline_run_id
    )
    if not path.exists():
        raise NotFoundError("Not found.")
    return Response(
        path.read_bytes(),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/pictures/{slide}", include_in_schema=False)
async def slide_picture(
    project_id: uuid.UUID,
    slide: Annotated[int, Path(ge=1, le=1000)],
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """A small picture of the new slide, for the slide list. `v` in the address changes
    after an edit, so the browser may keep each version."""
    _, run = await _owned_run(project_id, token, db, settings)
    pipeline_id = str(run.pipeline_run_id)
    path = await anyio.to_thread.run_sync(editor_service.slide_picture, pipeline_id, slide)
    return Response(
        path.read_bytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/preview", include_in_schema=False)
async def preview(
    project_id: uuid.UUID,
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """The project card's picture: the first slide, or the first screen of a lecture. Opened with
    the previews token of the project list. `v` in the address changes after every edit."""
    user_id = decode_previews_token(settings, token)
    project = await db.get(Project, project_id)
    if project is None or project.owner_id != user_id:
        raise NotFoundError("Not found.")
    run = await _done_run(db, project_id)
    path = await anyio.to_thread.run_sync(
        editor_service.preview_picture, str(run.pipeline_run_id), project.mode.makes_slides
    )
    return Response(
        path.read_bytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/screen-pictures/{screen}", include_in_schema=False)
async def screen_picture(
    project_id: uuid.UUID,
    screen: Annotated[int, Path(ge=1, le=2000)],
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """A small picture of one screen of a lecture, for the screen list. `v` in the address
    changes when the lecture page is rebuilt, so the browser may keep each version."""
    _, run = await _owned_run(project_id, token, db, settings)
    pipeline_id = str(run.pipeline_run_id)
    path = await anyio.to_thread.run_sync(editor_service.screen_picture, pipeline_id, screen)
    return Response(
        path.read_bytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


# ----------------------------------------------------------------- figures

# A figure of the slide ("s3f1"), or the AI picture slot of a creative slide ("s3a1",
# pipeline/creative.py). Without "a", approving a creative picture was refused as invalid (row 197).
# f: a figure of the source, a: an AI picture place, p: a picture or chart PDF to Slides added (s12p1). With
# [fa] every edit of a PDF to Slides chart or picture was refused, size and crop included (4 December 2026).
FIGURE_ID = r"^s\d{1,3}[fap]\d{1,3}$"
FIGURE_VERSION = re.compile(r"^(original|diagram|image:[A-Za-z0-9]{1,20}_[a-f0-9]{8}\.(png|gif))$")
FigureId = Annotated[str, Path(pattern=FIGURE_ID)]
TextId = Annotated[str, Path(pattern=r"^[a-f0-9]{16}$")]


@router.post("/editor/figures/{figure_id}/choice", response_model=EditorOut)
async def choose_figure(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureChoiceIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """Which version of a figure is on the page. Rebuilt and checked again, no model call."""
    return await EditorService(db, user, settings).choose_figure(project_id, figure_id, body)


@router.post("/editor/figures/{figure_id}/numbers", response_model=EditorOut)
async def figure_numbers(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureNumbersIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    return await EditorService(db, user, settings).figure_numbers(project_id, figure_id, body)


@router.post("/editor/figures/{figure_id}/crop", response_model=EditorOut)
async def crop_figure(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureCropIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """Keep a part of one picture of a figure. Rebuilt and checked again, no model call."""
    return await EditorService(db, user, settings).crop_figure(project_id, figure_id, body)


@router.post("/editor/figures/{figure_id}/cut", response_model=EditorOut)
async def cut_figure(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureCutIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """Cut the figure again from its original slide (row 347). Rebuilt, no model call."""
    return await EditorService(db, user, settings).cut_figure(project_id, figure_id, body)


@router.post("/editor/slides/{number}/explain", response_model=EditorOut)
async def explain_slide(
    project_id: uuid.UUID,
    number: Annotated[int, Path(ge=1, le=2000)],
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
    style: Annotated[Literal["transform", "illustrate"], Query()] = "transform",
) -> EditorOut:
    """Transform slide (style transform: the slide's own lines rebuilt as a diagram,
    explain_scene.py) or Explain
    with an animation (style illustrate: a drawing of the slide's concept, explain_drawing.py). Both
    are timed
    builds shown on the slide with Keep, Try again and Discard."""
    return await EditorService(db, user, settings).explain_slide(project_id, number, style)


@router.post("/editor/figures/{figure_id}/animate", response_model=EditorOut)
async def animate_figure(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureAnimateIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """A looping GIF of one picture of the figure, made by code. No model call, no cost. Kept as a
    version (Animated) to preview and choose, not put on the page."""
    return await EditorService(db, user, settings).animate_figure(project_id, figure_id, body)


@router.post("/editor/figures/{figure_id}/background", response_model=EditorOut)
async def figure_background(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureBackgroundIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """Remove the flat background of one picture, or put it back. Rebuilt, no model call."""
    return await EditorService(db, user, settings).figure_background(project_id, figure_id, body)


@router.post("/editor/figures/{figure_id}/redraw", response_model=EditorOut)
async def redraw_figure(
    project_id: uuid.UUID, figure_id: FigureId, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    return await EditorService(db, user, settings).redraw_figure(project_id, figure_id)


@router.post("/editor/figures/{figure_id}/look", response_model=EditorOut)
async def figure_look(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigureLookIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """The size of one picture, or where the slide's pictures go. Rebuilt, no model call."""
    return await EditorService(db, user, settings).figure_look(project_id, figure_id, body)


@router.post("/editor/checks/accept", response_model=EditorOut)
async def accept_check(
    project_id: uuid.UUID,
    body: AcceptCheckIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """Accept anyway what a check found on one slide or screen, or take it back. No rebuild."""
    return await EditorService(db, user, settings).accept_check(project_id, body)


@router.post("/editor/figures/{figure_id}/checked", response_model=EditorOut)
async def check_figure(
    project_id: uuid.UUID,
    figure_id: FigureId,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """The lecturer compared the diagram with the original and it is right. Rebuilt, no model
    call."""
    return await EditorService(db, user, settings).check_figure(project_id, figure_id)


@router.post("/editor/figures/{figure_id}/picture", response_model=EditorOut)
async def new_picture(
    project_id: uuid.UUID,
    figure_id: FigureId,
    body: FigurePictureIn,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> EditorOut:
    """One paid call to the image model. The picture becomes a version to choose, not a change."""
    return await EditorService(db, user, settings).new_picture(project_id, figure_id, body)


@router.post("/editor/figures/{figure_id}/picture-prompt", response_model=PictureDraftOut)
async def picture_prompt(
    project_id: uuid.UUID,
    figure_id: FigureId,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> PictureDraftOut:
    """Write it for me: a first prompt for a new picture, from the text model. Nothing changes."""
    return await EditorService(db, user, settings).picture_draft(project_id, figure_id)


@router.get("/figures/{figure_id}/{version}", include_in_schema=False)
async def figure_version(
    project_id: uuid.UUID,
    figure_id: FigureId,
    version: str,
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """One version of a figure for the figure editor, opened with the page token."""
    if not FIGURE_VERSION.match(version):
        raise NotFoundError("Not found.")
    project, _ = await _owned_run(project_id, token, db, settings)
    user = await db.get(User, project.owner_id)
    if user is None:
        raise NotFoundError("Not found.")
    data, media = await EditorService(db, user, settings).figure_file(
        project_id, figure_id, version
    )
    headers = (
        PAGE_HEADERS
        if media.startswith("text/html")
        else {
            "Cache-Control": "private, max-age=600",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return Response(data, media_type=media, headers=headers)


# ----------------------------------------------------------------- AI text

ScreenKey = Annotated[str, Path(pattern=r"^s\d{1,4}$")]


@router.post("/editor/screens/{key}/reviewed", response_model=EditorOut)
async def mark_reviewed(
    project_id: uuid.UUID, key: ScreenKey, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """The lecturer compared a screen whose slide text was reworded and says it is fine."""
    return await EditorService(db, user, settings).mark_reviewed(project_id, key, True)


@router.post("/editor/screens/{key}/unreviewed", response_model=EditorOut)
async def unmark_reviewed(
    project_id: uuid.UUID, key: ScreenKey, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    return await EditorService(db, user, settings).mark_reviewed(project_id, key, False)


@router.post("/editor/ai-text/{text_id}/approve", response_model=EditorOut)
async def approve_text(
    project_id: uuid.UUID, text_id: TextId, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    """The lecturer approves one piece of text the model wrote. Nothing on the page changes."""
    return await EditorService(db, user, settings).approve_text(project_id, text_id, True)


@router.post("/editor/ai-text/{text_id}/revoke", response_model=EditorOut)
async def revoke_text(
    project_id: uuid.UUID, text_id: TextId, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EditorOut:
    return await EditorService(db, user, settings).approve_text(project_id, text_id, False)


# ------------------------------------------------ Academic & Scientific Verification

ItemId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


@router.get("/academic-review")
async def get_academic_review(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep
) -> dict[str, Any]:
    """Return persisted academic verification claims, equations, evidence, summary counts, and
    revision history."""
    return await AcademicReviewService(db, user).get_review(project_id)


@router.post("/academic-review/items/{item_id}/decide")
async def decide_academic_item(
    project_id: uuid.UUID,
    item_id: ItemId,
    body: AcademicDecisionIn,
    user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    """Accept, reject, keep original, edit, restore, undo, or redo a verification proposal and
    live-rebuild the affected slide."""
    return await AcademicReviewService(db, user).decide(project_id, item_id, body)


@router.post("/academic-review/items/{item_id}/reverify")
async def reverify_academic_item(
    project_id: uuid.UUID,
    item_id: ItemId,
    user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    """Request further external academic evidence retrieval for one specific claim or equation."""
    return await AcademicReviewService(db, user).reverify_item(project_id, item_id)


@router.get("/academic-review/report")
async def download_academic_report(project_id: uuid.UUID, user: CurrentUser, db: DbDep) -> Response:
    """Download the Academic & Scientific Verification and Modification Report (Markdown)."""
    data, filename = await AcademicReviewService(db, user).build_verification_report_md(project_id)
    return Response(
        data,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
