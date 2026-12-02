"""The videos of a Video mode project: one for each chapter (pipeline/video.py).

The lecturer sees each chapter's video, its checks and its script, and approves or takes back each
explanation the model wrote in its own words. A chapter with an explanation waiting is "review";
once every one is approved it is "pass", and the project is ready when no chapter waits or failed.
Approving never calls the model and never changes the video: the explanation is already in it,
labelled AI added.
"""

import uuid
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.core.security import create_page_token
from app.models import Deck, Project, ProjectMode, ProjectStatus, Run, RunStatus, User
from app.schemas.video import VideoAiText, VideoBeat, VideoChapterOut, VideoCheck, VideoOut

FILES = {
    "mp4": ("video.mp4", "video/mp4"),
    "srt": ("video.srt", "text/plain; charset=utf-8"),
    "html": ("video.html", "text/html; charset=utf-8"),
}


def chapter_folder(pipeline_run_id: str, number: int) -> Path:
    from pipeline import pipeline

    return Path(pipeline._run_dir(pipeline_run_id)) / "chapters" / f"ch{number:02d}"


def _state(chapter: dict[str, Any]) -> str:
    """A chapter that made its video waits for review while any explanation is not approved."""
    state = str(chapter.get("state") or "fail")
    if state in ("pass", "review"):
        waiting = any(not text.get("approved") for text in chapter.get("ai_texts") or [])
        return "review" if waiting else "pass"
    return state


def chapter_out(chapter: dict[str, Any]) -> VideoChapterOut:
    from pipeline.checks.narration import spoken

    return VideoChapterOut(
        number=int(chapter["number"]),
        title=str(chapter.get("title") or ""),
        first=int(chapter.get("first", 0)),
        last=int(chapter.get("last", 0)),
        state=_state(chapter),
        note=str(chapter.get("note") or ""),
        seconds=chapter.get("seconds"),
        has_mp4=bool(chapter.get("has_mp4")),
        has_player=bool(chapter.get("has_player")),
        checks=[
            VideoCheck(
                name=c["name"],
                label=c["label"],
                status=c["status"],
                summary=c.get("summary", ""),
                findings=[str(f.get("detail", "")) for f in c.get("findings") or []][:20],
            )
            for c in chapter.get("checks") or []
        ],
        ai_texts=[
            VideoAiText(
                id=str(t["id"]),
                beat=int(t.get("beat", 0)),
                text=str(t.get("text", "")),
                approved=bool(t.get("approved")),
            )
            for t in chapter.get("ai_texts") or []
        ],
        script=[
            VideoBeat(
                section=int(b["section"]),
                say=spoken(str(b.get("say", ""))),
                explain=str(b.get("explain") or ""),
                seconds=b.get("duration"),
                scene=b.get("scene"),
                visual_edit=b.get("visual_edit"),
            )
            for b in chapter.get("beats") or []
        ],
    )


def _chapters(pipeline_run_id: str) -> list[dict[str, Any]]:
    from pipeline import pipeline

    state = pipeline.get_run(pipeline_run_id) or {}
    from app.services.video_studio import Studio

    chapters = (state.get("video") or {}).get("chapters") or []
    return [
        Studio(chapter_folder(pipeline_run_id, chapter["number"]), chapter).current()[2]
        for chapter in chapters
    ]


def _approve(
    pipeline_run_id: str, number: int, text_id: str, approved: bool
) -> list[dict[str, Any]]:
    """Set one explanation's approval in the run's own record, which keeps it with the video."""
    from pipeline import pipeline

    state = pipeline.get_run(pipeline_run_id)
    chapters = (state or {}).get("video", {}).get("chapters") or []
    chapter = next((c for c in chapters if int(c.get("number", 0)) == number), None)
    if chapter is None:
        raise NotFoundError("No such chapter.", code="chapter_not_found")
    from app.services.video_studio import Studio

    studio = Studio(chapter_folder(pipeline_run_id, number), chapter)
    if studio.decide_text(text_id, approved):
        return _chapters(pipeline_run_id)
    text = next((t for t in chapter.get("ai_texts") or [] if t.get("id") == text_id), None)
    if text is None:
        raise NotFoundError("No such explanation.", code="ai_text_not_found")
    text["approved"] = approved
    from pipeline import edits

    edits._save(state)  # the copy kept in memory too, or the next read would not see it
    return _chapters(pipeline_run_id)


class VideoService:
    def __init__(self, db: AsyncSession, user: User, settings: Settings) -> None:
        self.db = db
        self.user = user
        self.settings = settings

    async def _project_run(self, project_id: uuid.UUID) -> tuple[Project, Run]:
        project = await self.db.get(Project, project_id)
        if project is None or project.owner_id != self.user.id:
            raise NotFoundError("Project not found.", code="project_not_found")
        if project.mode is not ProjectMode.VIDEO:
            raise AppError("This project is not a video project.", code="not_video")
        run = (
            await self.db.execute(
                select(Run)
                .where(Run.project_id == project_id, Run.status == RunStatus.DONE)
                .order_by(Run.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if run is None or not run.pipeline_run_id:
            raise NotFoundError("This project has no finished videos yet.", code="result_not_ready")
        return project, run

    def _out(self, project: Project, chapters: list[dict[str, Any]]) -> VideoOut:
        return VideoOut(
            project_id=project.id,
            title=project.title,
            chapters=[chapter_out(c) for c in chapters],
            page_token=create_page_token(self.settings, self.user.id, project.id),
        )

    async def view(self, project_id: uuid.UUID) -> VideoOut:
        project, run = await self._project_run(project_id)
        chapters = await anyio.to_thread.run_sync(_chapters, str(run.pipeline_run_id))
        return self._out(project, chapters)

    async def approve(
        self, project_id: uuid.UUID, number: int, text_id: str, approved: bool
    ) -> VideoOut:
        project, run = await self._project_run(project_id)
        chapters = await anyio.to_thread.run_sync(
            _approve, str(run.pipeline_run_id), number, text_id, approved
        )
        states = [_state(c) for c in chapters]
        project.review_count = states.count("review")
        project.failed_count = states.count("fail")
        project.status = (
            ProjectStatus.FAILED
            if project.failed_count
            else ProjectStatus.NEEDS_REVIEW
            if project.review_count
            else ProjectStatus.READY
        )
        await self.db.flush()
        return self._out(project, chapters)


async def detected_chapters(
    db: AsyncSession, owner_id: uuid.UUID, deck_id: uuid.UUID
) -> tuple[list[dict[str, Any]], str]:
    """The chapters code finds in an uploaded deck, for the wizard's Chapters step. No model
    call."""
    from pipeline import chapters, pipeline

    deck = await db.get(Deck, deck_id)
    if deck is None or deck.owner_id != owner_id:
        raise NotFoundError("Deck not found.", code="deck_not_found")

    def find() -> tuple[list[dict[str, Any]], str]:
        found, how = chapters.detect(pipeline.load_deck(deck.storage_id))
        return list(found), str(how)

    return await anyio.to_thread.run_sync(find)
