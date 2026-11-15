"""Reading a run's progress and asking it to stop. Execution is in app/worker.py."""

import uuid
from typing import Any, get_args

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import Project, ProjectStatus, Run, RunStatus
from app.schemas.run import RunOut, RunSlide, SlideState


def slide_states(run: Run) -> list[RunSlide]:
    """Every selected slide with its state, for the grid on the processing page."""
    numbers: list[int] = list(run.request.get("slides", []))
    known: dict[str, str] = run.progress.get("slides", {})
    per_call = int(run.request.get("knobs", {}).get("slides_per_call", 5))
    working = 0
    out: list[RunSlide] = []
    for number in numbers:
        state: Any = known.get(str(number))
        if state is None:
            if run.status is RunStatus.RUNNING and working < per_call:
                state, working = "working", working + 1
            else:
                state = "waiting"
        out.append(RunSlide(number=number, state=state))
    return out


def to_out(run: Run) -> RunOut:
    slides = slide_states(run)
    count = {state: sum(1 for s in slides if s.state == state) for state in get_args(SlideState)}
    return RunOut(
        id=run.id,
        project_id=run.project_id,
        status=run.status,
        done=int(run.progress.get("done", 0)),
        total=int(run.progress.get("total", len(slides))),
        message=str(run.progress.get("message", "")),
        slides=slides,
        passed=count["pass"],
        review=count["review"],
        failed=count["fail"],
        cost_usd=run.cost_usd,
        error=run.error,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        ai_pictures=(run.request or {}).get("knobs", {}).get("picture_mode") == "replace",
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
        return to_out(await self.latest(project_id))

    async def cancel(self, project_id: uuid.UUID) -> RunOut:
        run = await self.latest(project_id)
        if run.status is RunStatus.QUEUED:
            run.status = RunStatus.CANCELLED
            run.progress = {**run.progress, "message": "Stopped before it started."}
            project = await self.db.get(Project, project_id)
            if project is not None:
                project.status = ProjectStatus.FAILED
        elif run.status is RunStatus.RUNNING:
            run.cancel_requested = True  # the worker stops at the next slide
        await self.db.flush()
        return to_out(run)
