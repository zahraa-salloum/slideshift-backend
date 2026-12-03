"""Video mode: the chapter videos of a project, their files, and approving explanations."""

import json
import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

import anyio
from fastapi import APIRouter, Path, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.api.v1.editor import PAGE_CSP, _owned_run
from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.models import ProjectMode, Run, UsageEvent, UsageKind, User
from app.schemas.video import ChaptersOut, DetectedChapter, VideoOut
from app.services import video_service, video_studio
from app.services.usage_service import UsageService
from app.services.video_service import VideoService
from pipeline.video_opening import enhance_player
from pipeline.video_scene_edit import VisualEdit

router = APIRouter(tags=["video"])

# The player page plays its voice, which is inside the page as data, like its pictures.
PLAYER_HEADERS = {
    "Content-Security-Policy": PAGE_CSP + "; media-src data:",
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}
TEXT_ID = (
    r"^(?:b|t|img)\d{1,4}$"  # an AI explanation (b3), teacher narration (t3) or an AI image (img3)
)


@router.get("/decks/{deck_id}/chapters", response_model=ChaptersOut)
async def deck_chapters(deck_id: uuid.UUID, user: CurrentUser, db: DbDep) -> ChaptersOut:
    """The chapters of an uploaded deck, found by code, for the wizard's Chapters step."""
    found, how = await video_service.detected_chapters(db, user.id, deck_id)
    from pipeline import chapters as limits

    return ChaptersOut(
        chapters=[DetectedChapter(**c) for c in found],
        found_by=how,
        max_minutes=limits.MAX_MINUTES,
        max_videos=limits.MAX_VIDEOS,
    )


@router.get("/projects/{project_id}/video", response_model=VideoOut)
async def view(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> VideoOut:
    return await VideoService(db, user, settings).view(project_id)


@router.post(
    "/projects/{project_id}/video/chapters/{number}/explanations/{text_id}/{decision}",
    response_model=VideoOut,
)
async def decide(
    project_id: uuid.UUID,
    number: Annotated[int, Path(ge=1, le=500)],
    text_id: Annotated[str, Path(pattern=TEXT_ID)],
    decision: Literal["approve", "revoke"],
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> VideoOut:
    """Approve, or take back, one explanation the model wrote in its own words."""
    return await VideoService(db, user, settings).approve(
        project_id, number, text_id, decision == "approve"
    )


@router.get("/projects/{project_id}/video/chapters/{number}/file.{kind}", include_in_schema=False)
async def chapter_file(
    project_id: uuid.UUID,
    number: Annotated[int, Path(ge=1, le=500)],
    kind: Literal["mp4", "srt", "html", "json"],
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
    download: bool = False,
    revision: Annotated[str | None, Query(pattern=r"^(?:original|[a-f0-9]{32})$")] = None,
    scene: Annotated[int | None, Query(ge=1, le=500)] = None,
    export: Literal["draft", "reviewed", "verified"] = "draft",
) -> Response:
    """A chapter's MP4, captions or player page. Opened with the page token, since a <video> or an
    iframe can not send the bearer token."""
    project, run = await _owned_run(project_id, token, db, settings)
    if project.mode is not ProjectMode.VIDEO:
        raise NotFoundError("Not found.")
    data, media = await anyio.to_thread.run_sync(
        _studio_file,
        str(run.pipeline_run_id),
        number,
        kind,
        revision,
        scene,
        export,
        download,
    )
    headers = (
        dict(PLAYER_HEADERS)
        if kind == "html"
        else {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    )
    if download or kind != "html":
        headers["Content-Disposition"] = (
            f'{"attachment" if download else "inline"}; filename="chapter-{number:02d}.{kind}"'
        )
    if download:
        headers["X-SlideShift-Review"] = export
    return Response(data, media_type=media, headers=headers)


def _studio_file(
    run_id: str,
    number: int,
    kind: str,
    revision: str | None,
    scene: int | None,
    export: str,
    download: bool,
) -> tuple[bytes, str]:
    run, studio = video_studio.load(run_id, number)
    active, folder, chapter = studio.current()
    if download and (revision or scene):
        raise AppError("Download from the active chapter after completing your review.")
    if kind == "json" or (download and export != "draft"):
        state = studio.view(run)
        # Review decisions and files must describe the same active version.
        if state["active"] != active or not state["exports"][export]:
            raise AppError(
                "Resolve the required evidence and technical checks for this export.",
                code="video_export_blocked",
            )
        if kind == "json":
            report = {
                "chapter": number,
                "revision": active,
                "export": export,
                "claims": state["claims"],
                "checks": chapter.get("checks", []),
            }
            return json.dumps(report, ensure_ascii=False).encode("utf-8"), "application/json"
    if revision is not None and revision != active:
        with studio.db() as storage:
            folder, chapter = studio.get(storage, revision)
    name, media = video_service.FILES[kind]
    path = folder / name
    if not path.is_file():
        raise NotFoundError("Not found.")
    if kind == "html" and scene is not None:
        from pipeline.video_revision import preview_scene

        if not 1 <= scene <= len(chapter.get("beats", [])):
            raise NotFoundError("Scene not found.")
        return preview_scene(path.read_text(encoding="utf-8"), scene).encode("utf-8"), media
    data = path.read_bytes()
    return (enhance_player(data, chapter.get("title") or "") if kind == "html" else data), media


class StudioProposal(BaseModel):
    beat: int = Field(ge=1, le=500)
    action: Literal[
        "narration", "prompt", "source_visual", "visual", "visual_prompt", "restore_claim"
    ]
    text: str = Field(default="", max_length=1200)
    visual: VisualEdit | None = None
    expected: str = Field(pattern=r"^(?:original|[a-f0-9]{32})$")


class StudioApply(BaseModel):
    revision: str = Field(pattern=r"^(?:original|[a-f0-9]{32})$")
    expected: str = Field(pattern=r"^(?:original|[a-f0-9]{32})$")
    restore: bool = False


class StudioReject(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{32}$")


@router.post("/projects/{project_id}/video/chapters/{number}/studio/reject")
async def studio_reject(
    project_id: uuid.UUID,
    number: int,
    body: StudioReject,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    _, run, studio = await _review(project_id, number, user, db, settings)
    await anyio.to_thread.run_sync(studio.reject, body.revision)
    return await anyio.to_thread.run_sync(studio.view, run)


class StudioDecision(BaseModel):
    claim: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
    status: Literal["PENDING", "APPROVED", "REJECTED", "DEFERRED"]


async def _review(
    project_id: uuid.UUID, number: int, user: User, db: AsyncSession, settings: Settings
) -> tuple[Run, dict[str, Any], video_studio.Studio]:
    _, run = await VideoService(db, user, settings)._project_run(project_id)
    data, studio = await anyio.to_thread.run_sync(
        video_studio.load, str(run.pipeline_run_id), number
    )
    return run, data, studio


@router.get("/projects/{project_id}/video/chapters/{number}/studio")
async def studio_view(
    project_id: uuid.UUID, number: int, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> dict[str, Any]:
    _, run, studio = await _review(project_id, number, user, db, settings)
    return await anyio.to_thread.run_sync(studio.view, run)


@router.post("/projects/{project_id}/video/chapters/{number}/studio/propose")
async def studio_propose(
    project_id: uuid.UUID,
    number: int,
    body: StudioProposal,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    record, run, studio = await _review(project_id, number, user, db, settings)
    if (
        body.action in {"narration", "prompt", "visual_prompt", "restore_claim"}
        and not body.text.strip()
    ):
        raise AppError("Enter a revision before requesting a preview.")
    if body.action in {"prompt", "visual_prompt"}:
        await UsageService(db, settings).ensure_within_limit(user)
    revision, (input_tokens, output_tokens) = await anyio.to_thread.run_sync(
        studio.propose,
        run,
        body.beat,
        body.action,
        body.text,
        body.expected,
        body.visual,
    )
    _record_studio_usage(db, user, record, run, input_tokens, output_tokens)
    return {"revision": revision, "studio": await anyio.to_thread.run_sync(studio.view, run)}


def _record_studio_usage(
    db: AsyncSession,
    user: User,
    record: Run,
    run: dict[str, Any],
    input_tokens: int,
    output_tokens: int,
) -> None:
    if input_tokens or output_tokens:
        from pipeline import config, pipeline

        cost = pipeline.cost_fields(
            config.get_provider(run["provider"]), run["model"], input_tokens, output_tokens, 0
        )["cost"]
        db.add(
            UsageEvent(
                user_id=user.id,
                project_id=record.project_id,
                kind=UsageKind.PATCH,
                model=run["model"][:80],
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=Decimal(str(cost or 0)).quantize(Decimal("0.0001")),
            )
        )


class StudioRecheck(BaseModel):
    claim: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")


@router.post("/projects/{project_id}/video/chapters/{number}/studio/recheck")
async def studio_recheck(
    project_id: uuid.UUID,
    number: int,
    body: StudioRecheck,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    record, run, studio = await _review(project_id, number, user, db, settings)
    await UsageService(db, settings).ensure_within_limit(user)
    used = await anyio.to_thread.run_sync(studio.recheck, run, body.claim)
    _record_studio_usage(db, user, record, run, *used)
    return await anyio.to_thread.run_sync(studio.view, run)


@router.post("/projects/{project_id}/video/chapters/{number}/studio/apply")
async def studio_apply(
    project_id: uuid.UUID,
    number: int,
    body: StudioApply,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    _, run, studio = await _review(project_id, number, user, db, settings)
    await anyio.to_thread.run_sync(
        lambda: studio.apply(body.revision, body.expected, restore=body.restore)
    )
    return await anyio.to_thread.run_sync(studio.view, run)


@router.post("/projects/{project_id}/video/chapters/{number}/studio/decision")
async def studio_decide(
    project_id: uuid.UUID,
    number: int,
    body: StudioDecision,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    _, run, studio = await _review(project_id, number, user, db, settings)
    await anyio.to_thread.run_sync(studio.decide, run, body.claim, body.status)
    return await anyio.to_thread.run_sync(studio.view, run)


class StudioLock(BaseModel):
    beat: int = Field(ge=1, le=500)
    locked: bool


@router.post("/projects/{project_id}/video/chapters/{number}/studio/lock")
async def studio_lock(
    project_id: uuid.UUID,
    number: int,
    body: StudioLock,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    _, run, studio = await _review(project_id, number, user, db, settings)
    await anyio.to_thread.run_sync(studio.lock, body.beat, body.locked)
    return await anyio.to_thread.run_sync(studio.view, run)
