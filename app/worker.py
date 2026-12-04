"""The run worker: a separate process that executes queued runs.

    uv run python -m app.worker

It takes one queued run at a time from the database, starts the pipeline, copies its
progress into the run row every few seconds (also the heartbeat), honours stop requests,
and at the end records the cost against the lecturer's monthly usage and updates the
project's status. Several workers can run side by side: a run is claimed with a
conditional update, so two workers never take the same run.

A run whose worker stopped reporting (crash, machine restart) is marked failed by the next
worker, so nothing stays "processing" forever.
"""

import asyncio
import contextlib
import logging
import os
import signal
import socket
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import create_engine, create_session_factory
from app.models import (
    Project,
    ProjectMode,
    ProjectStatus,
    Run,
    RunStatus,
    UsageEvent,
    UsageKind,
    User,
)
from app.services.pipeline_runner import LabPipeline, PipelineRunner, slide_states
from app.services.usage_service import UsageService

logger = logging.getLogger("slideshift.worker")

STALE_MESSAGE = "The run stopped unexpectedly. Start it again from the project."
SHUTDOWN_MESSAGE = "The run was stopped because the worker shut down. Start it again."
RESUME_MESSAGE = "The worker stopped. The video continues from the next unfinished chapter."
# A video run whose worker stopped is queued again this many times at most, then it fails, so a
# chapter that crashes the worker every time can not keep the run going forever (row R40).
MAX_RESUMES = 2


def resumable(run: Run) -> bool:
    """A video run that started in the pipeline: its finished chapters are kept and it can go on."""
    request = run.request or {}
    knobs = request.get("knobs") or {}
    return (
        bool(run.pipeline_run_id)
        and bool(knobs.get("video"))
        and knobs.get("output_mode") == "lesson"
        and int(request.get("resumes") or 0) < MAX_RESUMES
        and not run.cancel_requested
    )


def now() -> datetime:
    return datetime.now(UTC)


class Worker:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        runner: PipelineRunner,
        worker_id: str | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.runner = runner
        self.worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}"
        self.stopping = asyncio.Event()

    async def serve(self) -> None:
        logger.info("worker_started", extra={"worker_id": self.worker_id})
        while not self.stopping.is_set():
            worked = await self.run_once()
            if not worked:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(
                        self.stopping.wait(), timeout=self.settings.worker_poll_seconds
                    )
        logger.info("worker_stopped", extra={"worker_id": self.worker_id})

    async def run_once(self) -> bool:
        """Recover stale runs, then execute the next queued run. True if one was executed."""
        await self.fail_stale_runs()
        run_id = await self.claim()
        if run_id is None:
            return False
        await self.execute(run_id)
        return True

    async def fail_stale_runs(self) -> None:
        cutoff = now() - timedelta(seconds=self.settings.run_stale_seconds)
        async with self.factory() as db:
            stale = (
                (
                    await db.execute(
                        select(Run).where(
                            Run.status == RunStatus.RUNNING, Run.heartbeat_at < cutoff
                        )
                    )
                )
                .scalars()
                .all()
            )
            for run in stale:
                if resumable(run):
                    self.requeue(run)
                else:
                    spent = await self.spent_before_stopping(run)
                    await self.finish(db, run, RunStatus.FAILED, STALE_MESSAGE, spent)
            await db.commit()

    async def spent_before_stopping(self, run: Run) -> dict[str, Any] | None:
        """What a run spent before its worker stopped, priced from the pipeline's record, so it
        counts on the run, the lecturer's monthly limit and the admin costs (row 471)."""
        if not run.pipeline_run_id:
            return None
        try:
            state = await asyncio.to_thread(self.runner.poll, run.pipeline_run_id)
        except Exception:
            logger.exception("stale_run_cost_unread", extra={"run_id": str(run.id)})
            return None
        if not state or not state.get("cost"):
            return None
        spent = state.get("spent") or {}
        return {
            "summary": {
                **(state.get("summary") or {}),
                "cost": state["cost"],
                "input_tokens": int(spent.get("input_tokens") or 0),
                "output_tokens": int(spent.get("output_tokens") or 0),
            }
        }

    def requeue(self, run: Run) -> None:
        """Queue a stopped video run again. The next worker resumes its pipeline run (execute)."""
        run.request = {
            **(run.request or {}),
            "resumes": int((run.request or {}).get("resumes") or 0) + 1,
        }
        run.status = RunStatus.QUEUED
        run.worker_id = None
        run.heartbeat_at = None
        run.error = ""
        run.progress = {**(run.progress or {}), "message": RESUME_MESSAGE}
        logger.info(
            "run_requeued", extra={"run_id": str(run.id), "resumes": run.request["resumes"]}
        )

    async def claim(self) -> Any:
        async with self.factory() as db:
            candidate = (
                await db.execute(
                    select(Run.id)
                    .where(Run.status == RunStatus.QUEUED)
                    .order_by(Run.created_at)
                    .limit(1)
                )
            ).scalar_one_or_none()
            if candidate is None:
                return None
            stamp = now()
            claimed = await db.execute(
                update(Run)
                .where(Run.id == candidate, Run.status == RunStatus.QUEUED)
                .values(
                    status=RunStatus.RUNNING,
                    worker_id=self.worker_id,
                    started_at=stamp,
                    heartbeat_at=stamp,
                )
            )
            await db.commit()
            return candidate if claimed.rowcount == 1 else None  # type: ignore[attr-defined]

    async def execute(self, run_id: Any) -> None:
        async with self.factory() as db:
            run = await db.get(Run, run_id)
            user = await db.get(User, run.owner_id) if run else None
            if run is None or user is None:
                return
            # The limit may have been reached by another run since this one was queued.
            if (await UsageService(db, self.settings).summary(user)).limit_reached:
                await self.finish(db, run, RunStatus.FAILED, "Monthly usage limit reached.", None)
                await db.commit()
                return
            try:
                if run.pipeline_run_id:
                    # Queued again after its worker stopped: go on from the first unfinished
                    # chapter.
                    pipeline_id = await asyncio.to_thread(self.runner.resume, run.pipeline_run_id)
                else:
                    pipeline_id = await asyncio.to_thread(self.runner.start, run.request)
            except Exception as exc:
                logger.exception("run_start_failed", extra={"run_id": str(run.id)})
                await self.finish(db, run, RunStatus.FAILED, _readable(exc), None)
                await db.commit()
                return
            run.pipeline_run_id = pipeline_id
            await db.commit()
            logger.info("run_started", extra={"run_id": str(run.id), "pipeline_run": pipeline_id})

            while True:
                # Poll frequently (0.4s) while a run is active so Stop/Cancel takes effect
                # immediately.
                await asyncio.sleep(min(0.4, float(self.settings.worker_poll_seconds)))
                state = await asyncio.to_thread(self.runner.poll, pipeline_id)
                await db.refresh(run)
                if state is None:
                    await self.finish(db, run, RunStatus.FAILED, STALE_MESSAGE, None)
                    await db.commit()
                    return
                self.copy_progress(run, state)
                if state.get("status") != "running":
                    status = {
                        "done": RunStatus.DONE,
                        "cancelled": RunStatus.CANCELLED,
                    }.get(str(state.get("status")), RunStatus.FAILED)
                    await self.finish(db, run, status, str(state.get("error") or ""), state)
                    await db.commit()
                    logger.info(
                        "run_finished",
                        extra={
                            "run_id": str(run.id),
                            "pipeline_run": pipeline_id,
                            "status": status,
                            "failure": state.get("failure"),
                        },
                    )
                    return
                if run.cancel_requested or self.stopping.is_set():
                    await asyncio.to_thread(self.runner.cancel, pipeline_id)
                await db.commit()

    def copy_progress(self, run: Run, state: dict[str, Any]) -> None:
        progress = state.get("progress", {})
        run.progress = {
            "done": int(progress.get("done", 0)),
            "total": int(progress.get("total", 0)),
            "message": str(progress.get("message", "")),
            "slides": slide_states(state),
        }
        lesson = progress.get("lesson")
        if isinstance(lesson, dict):
            # A lecture: its parts, for the processing page's steps (row 211).
            run.progress["lesson"] = {
                "parts": int(lesson.get("parts", 1)),
                "done": int(lesson.get("done", 0)),
                "part": int(lesson.get("part", 1)),
                "stage": str(lesson.get("stage", "plan")),
                "first": int(lesson.get("first", 0)),
                "last": int(lesson.get("last", 0)),
            }
        figures = progress.get("figures")
        if isinstance(figures, dict):
            # Figures read before any slide or lecture part (row 313).
            run.progress["figures"] = {
                "done": int(figures.get("done", 0)),
                "total": int(figures.get("total", 0)),
            }
        creative = state.get("creative")
        if creative:
            # Creative slides: the grid shows the new slides, known once the plan is made.
            lines = creative.get("lines") or []
            run.progress |= {
                "numbers": [int(n) for n in state.get("slides") or []],
                "creative": {
                    "planned": len(creative.get("slides") or []),
                    "lines": len(lines),
                    "placed": sum(1 for line in lines if line.get("new")),
                    "pictures": sum(1 for row in creative.get("slides") or [] if row.get("slot")),
                    "allowed": int(creative.get("budget") or 0),
                },
            }
        video = state.get("video")
        if isinstance(video, dict):
            # Video mode: one row for each chapter. Its state counts as a slide's does, so the
            # project
            # is ready, needs review (an explanation waits for approval) or failed, as for slides.
            chapters = video_progress(video)
            run.progress["video"] = {"chapters": chapters}
            run.progress["slides"] = {str(c["number"]): c["state"] for c in chapters}
        cost = (state.get("summary") or {}).get("cost") or state.get("cost")
        if cost is not None:
            run.cost_usd = Decimal(str(cost)).quantize(Decimal("0.0001"))
        run.heartbeat_at = now()

    async def finish(
        self,
        db: AsyncSession,
        run: Run,
        status: RunStatus,
        error: str,
        state: dict[str, Any] | None,
    ) -> None:
        if status is RunStatus.CANCELLED and self.stopping.is_set() and not run.cancel_requested:
            if resumable(run):
                # The worker is shutting down, not the lecturer stopping it: the next worker goes
                # on.
                self.requeue(run)
                return
            status, error = RunStatus.FAILED, SHUTDOWN_MESSAGE
        run.status = status
        run.error = error[:2000]
        run.finished_at = now()
        run.heartbeat_at = run.finished_at
        if state is not None:
            run.summary = _summary(state)
            cost = run.summary.get("cost")
            if cost:
                run.cost_usd = Decimal(str(cost)).quantize(Decimal("0.0001"))
                db.add(
                    UsageEvent(
                        user_id=run.owner_id,
                        project_id=run.project_id,
                        kind=UsageKind.RUN,
                        model=str(run.request.get("model", ""))[:80],
                        input_tokens=int(run.summary.get("input_tokens") or 0),
                        output_tokens=int(run.summary.get("output_tokens") or 0),
                        cost_usd=run.cost_usd,
                    )
                )
        message = {
            RunStatus.DONE: "Finished",
            RunStatus.CANCELLED: "Stopped",
        }.get(status, error or "Failed")
        run.progress = {**(run.progress or {}), "message": message}
        project = await db.get(Project, run.project_id)
        if project is not None:
            states = list((run.progress.get("slides") or {}).values())
            project.failed_count = states.count("fail")
            project.review_count = states.count("review")
            if project.mode.makes_slides and states:
                # The slides made, not the pages chosen: a full PDF page becomes several slides
                # (split.py).
                project.slide_count = len(states)
            if status is not RunStatus.DONE or project.failed_count:
                project.status = ProjectStatus.FAILED
            elif project.review_count or (
                project.mode is ProjectMode.PDF_SLIDES
                and (state or {}).get("delivery_status") == "degraded"
            ):
                project.status = ProjectStatus.NEEDS_REVIEW
            else:
                project.status = ProjectStatus.READY


VIDEO_STAGES = ("plan", "script", "voice", "animation", "video", "done")


def video_progress(video: dict[str, Any]) -> list[dict[str, Any]]:
    """The chapters of a video run, for the processing page: only what it shows, never the
    script."""
    rows = []
    for chapter in video.get("chapters") or []:
        state = str(chapter.get("state") or "waiting")
        stage = str(chapter.get("stage") or "")
        rows.append(
            {
                "number": int(chapter.get("number", 0)),
                "title": str(chapter.get("title") or "")[:120],
                "first": int(chapter.get("first", 0)),
                "last": int(chapter.get("last", 0)),
                "state": state
                if state in ("waiting", "working", "pass", "review", "fail")
                else "fail",
                "stage": stage if stage in VIDEO_STAGES else "",
            }
        )
    return rows


def _summary(state: dict[str, Any]) -> dict[str, Any]:
    """The parts of the pipeline summary worth keeping on the run row, plus repair counts.

    The admin pages read only this, so they never open the pipeline's run folders to list
    or count runs.
    """
    summary = state.get("summary") or {}
    keep = (
        "slides",
        "passed",
        "failed",
        "errors",
        "cost",
        "cost_per_pass",
        "input_tokens",
        "output_tokens",
        "checks",
        "error_types",
        "calls",
        "diagrams",
        "wall_seconds",
        "model_seconds",
        "render_seconds",
        "browser_seconds",
        "browser_start_seconds",
        "check_seconds",
        "other_seconds",
    )
    kept = {key: summary.get(key) for key in keep if key in summary}
    results = state.get("results") or []
    repaired = [
        r for r in results if any(a.get("kind") == "repair" for a in r.get("attempts") or [])
    ]
    kept["repairs"] = sum(
        1 for r in results for a in r.get("attempts") or [] if a.get("kind") == "repair"
    )
    kept["repair_needed"] = len(repaired)
    kept["repair_fixed"] = sum(1 for r in repaired if r.get("status") == "pass")
    return kept


def _readable(exc: Exception) -> str:
    text = str(exc).strip() or type(exc).__name__
    return text.splitlines()[0][:300]


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    worker = Worker(create_session_factory(engine), settings, LabPipeline())
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        # Windows has no signal handlers in asyncio: Ctrl+C raises KeyboardInterrupt instead.
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, worker.stopping.set)
    try:
        await worker.serve()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
