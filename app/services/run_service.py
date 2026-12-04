"""Reading a run's progress and asking it to stop. Execution is in app/worker.py."""

import re
import uuid
from typing import Any, get_args

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import Project, ProjectStatus, Run, RunStatus
from app.schemas.run import (
    CreativeProgress,
    FiguresProgress,
    LessonProgress,
    RunOut,
    RunSlide,
    SlideState,
    VideoProgress,
)
from app.services import pipeline_runner


def finished_lesson_states(run: Run) -> dict[str, str] | None:
    """The slide states of a finished lecture, worked out again from its result.

    The worker stores the states when the run ends. Runs that ended before the lecture rule
    changed stored every slide as failed when the page failed (run 63fe375f6d40), while the
    editor showed most screens passed, so a finished lecture is read again with today's rule.
    None for anything else, or when the result can not be read."""
    knobs = (run.request or {}).get("knobs", {})
    if (
        run.status is not RunStatus.DONE
        or knobs.get("output_mode") != "lesson"
        or knobs.get("video")
    ):
        return None
    if not run.pipeline_run_id:
        return None
    from pipeline import pipeline

    try:
        state = pipeline.get_run(run.pipeline_run_id)
        return pipeline_runner.slide_states(state) if state else None
    except Exception:  # a damaged result keeps the stored states
        return None


def slide_states(run: Run, known: dict[str, str] | None = None) -> list[RunSlide]:
    """Every selected slide with its state, for the grid on the processing page. Creative slides
    show the new slides instead, none until the plan is made. A video run shows its chapters."""
    video = (run.progress or {}).get("video")
    if video:
        return [RunSlide(number=c["number"], state=c["state"]) for c in video.get("chapters") or []]
    creative = bool((run.request or {}).get("knobs", {}).get("creative"))
    numbers: list[int] = list(
        (run.progress or {}).get("numbers", []) if creative else run.request.get("slides", [])
    )
    if known is None:
        known = run.progress.get("slides", {})
    per_call = int(run.request.get("knobs", {}).get("slides_per_call", 5))
    working = 0
    out: list[RunSlide] = []
    lesson = (run.progress or {}).get("lesson") or {}
    if run.status is RunStatus.RUNNING and lesson.get("first") and not known:
        # A lecture is planned part by part and checked as one page at the end. The grid once
        # showed slides 1 to 5 in progress the whole time (row 214): now the slides of finished
        # parts are planned, the part in hand is in progress, and the rest wait.
        joining = lesson.get("stage") in ("join", "done")
        first, last = int(lesson["first"]), int(lesson["last"])
        for number in numbers:
            planned = joining or number < first
            now = "planned" if planned else "working" if number <= last else "waiting"
            out.append(RunSlide(number=number, state=now))
        return out
    for number in numbers:
        state: Any = known.get(str(number))
        if state is None:
            if run.status is RunStatus.RUNNING and working < per_call:
                state, working = "working", working + 1
            else:
                state = "waiting"
        out.append(RunSlide(number=number, state=state))
    return out


# A provider whose key is missing stops the run before any model call. Its message is written for
# the admin (provider, key name, .env). The admin errors page keeps it; a lecturer never sees the
# model or its keys (THREAT_MODEL.md, row 470).
_NOT_SET_UP = re.compile(r"Provider '[^']*' is not set up\.")
NOT_SET_UP_FOR_LECTURER = (
    "The AI service is not set up on this server yet. Your administrator has to add its key, then "
    "you can start the run again. Nothing was charged."
)


def for_lecturer(text: str) -> str:
    """The run's message as a lecturer may read it."""
    return NOT_SET_UP_FOR_LECTURER if _NOT_SET_UP.search(text or "") else text


def to_out(run: Run, known: dict[str, str] | None = None) -> RunOut:
    slides = slide_states(run, known)
    count = {state: sum(1 for s in slides if s.state == state) for state in get_args(SlideState)}
    knobs = (run.request or {}).get("knobs", {})
    # AI pictures are made at the end: of the deck's figures, or new ones for creative slides.
    pictures = knobs.get("picture_mode") == "replace" or (
        bool(knobs.get("creative")) and bool(knobs.get("creative_pictures"))
    )
    return RunOut(
        id=run.id,
        project_id=run.project_id,
        status=run.status,
        done=int(run.progress.get("done", 0)),
        total=int(run.progress.get("total", len(slides))),
        message=for_lecturer(str(run.progress.get("message", ""))),
        slides=slides,
        passed=count["pass"],
        review=count["review"],
        failed=count["fail"],
        cost_usd=run.cost_usd,
        error=for_lecturer(run.error),
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        ai_pictures=pictures,
        creative=CreativeProgress(**run.progress["creative"])
        if (run.progress or {}).get("creative")
        else None,
        lesson=LessonProgress(**run.progress["lesson"])
        if (run.progress or {}).get("lesson")
        else None,
        figures=FiguresProgress(**run.progress["figures"])
        if (run.progress or {}).get("figures")
        else None,
        video=VideoProgress(**run.progress["video"]) if (run.progress or {}).get("video") else None,
    )


class RunService:
    def __init__(self, db: AsyncSession, owner_id: uuid.UUID) -> None:
        self.db = db
        self.owner_id = owner_id

    async def latest(self, project_id: uuid.UUID) -> Run:
        project = await self.db.get(Project, project_id)
        if project is None or project.owner_id != self.owner_id:
            raise NotFoundError("Project not found.", code="project_not_found")
        run = (
            await self.db.execute(
                select(Run)
                .where(Run.project_id == project_id)
                .order_by(Run.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if run is None:
            raise NotFoundError("This project has no run yet.", code="run_not_found")
        return run

    async def get(self, project_id: uuid.UUID) -> RunOut:
        run = await self.latest(project_id)
        return to_out(run, await anyio.to_thread.run_sync(finished_lesson_states, run))

    async def cancel(self, project_id: uuid.UUID) -> RunOut:
        run = await self.latest(project_id)
        if run.status is RunStatus.QUEUED:
            run.status = RunStatus.CANCELLED
            run.progress = {**run.progress, "message": "Stopped before it started."}
            project = await self.db.get(Project, project_id)
            if project is not None:
                project.status = ProjectStatus.FAILED
        elif run.status is RunStatus.RUNNING:
            run.cancel_requested = True  # the worker stops immediately at the next checkpoint
            run.progress = {**run.progress, "message": "Stopping…"}
        await self.db.flush()
        return to_out(run)
