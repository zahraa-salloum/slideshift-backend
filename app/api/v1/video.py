"""Video mode: the chapter videos of a project, their files, and approving explanations."""

import uuid
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Path, Query
from fastapi.responses import Response

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.api.v1.editor import PAGE_CSP, _owned_run
from app.core.errors import NotFoundError
from app.schemas.video import ChaptersOut, DetectedChapter, VideoOut
from app.services import video_service
from app.services.video_service import VideoService

router = APIRouter(tags=["video"])

# The player page plays its voice, which is inside the page as data, like its pictures.
PLAYER_HEADERS = {
    "Content-Security-Policy": PAGE_CSP + "; media-src data:",
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}
TEXT_ID = r"^(?:b|t|img)\d{1,4}$"   # an AI explanation (b3), teacher narration (t3) or an AI image (img3)


@router.get("/decks/{deck_id}/chapters", response_model=ChaptersOut)
async def deck_chapters(deck_id: uuid.UUID, user: CurrentUser, db: DbDep) -> ChaptersOut:
    """The chapters of an uploaded deck, found by code, for the wizard's Chapters step."""
    found, how = await video_service.detected_chapters(db, user.id, deck_id)
    return ChaptersOut(chapters=[DetectedChapter(**c) for c in found], found_by=how)  # type: ignore[arg-type]


@router.get("/projects/{project_id}/video", response_model=VideoOut)
async def view(project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep) -> VideoOut:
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
    return await VideoService(db, user, settings).approve(project_id, number, text_id, decision == "approve")


@router.get("/projects/{project_id}/video/chapters/{number}/file.{kind}", include_in_schema=False)
async def chapter_file(
    project_id: uuid.UUID,
    number: Annotated[int, Path(ge=1, le=500)],
    kind: Literal["mp4", "srt", "html"],
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
    download: bool = False,
) -> Response:
    """A chapter's MP4, captions or player page. Opened with the page token, since a <video> or an
    iframe can not send the bearer token."""
    _, run = await _owned_run(project_id, token, db, settings)
    name, media = video_service.FILES[kind]
    path = video_service.chapter_folder(str(run.pipeline_run_id), number) / name
    if not await anyio.to_thread.run_sync(path.is_file):
        raise NotFoundError("Not found.")
    headers = dict(PLAYER_HEADERS) if kind == "html" else {
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if download or kind != "html":
        headers["Content-Disposition"] = (
            f'{"attachment" if download else "inline"}; filename="chapter-{number:02d}.{kind}"'
        )
    return Response(await anyio.to_thread.run_sync(path.read_bytes), media_type=media, headers=headers)
