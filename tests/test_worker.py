"""The run worker: claiming, executing, progress, stopping, failures and cost."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import Project, ProjectStatus, Run, RunStatus, UsageEvent
from app.services.pipeline_runner import LabPipeline, result_state, slide_states
from app.worker import STALE_MESSAGE, Worker
from tests.conftest import add_usage, create_course, me_id
from tests.test_wizard import make_pdf, upload, wizard_body


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


@pytest.fixture
def fast(settings: Settings) -> Settings:
    return settings.model_copy(update={"worker_poll_seconds": 0.05})


class FakeRunner:
    """Plays back a scripted pipeline run without calling anything."""

    def __init__(self, states: list[dict[str, Any] | None], fail_start: bool = False) -> None:
        self.states = states
        self.fail_start = fail_start
        self.cancelled: list[str] = []
        self.started: list[dict[str, Any]] = []
        self.resumed: list[str] = []

    def start(self, request: dict[str, Any]) -> str:
        if self.fail_start:
            raise ValueError("Provider 'gemini' is not set up. Add GEMINI_API_KEY.")
        self.started.append(request)
        return "abcdef123456"

    def poll(self, run_id: str) -> dict[str, Any] | None:
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def cancel(self, run_id: str) -> None:
        self.cancelled.append(run_id)

    def resume(self, run_id: str) -> str:
        self.resumed.append(run_id)
        return run_id


def state(status: str, results: list[dict[str, Any]], **summary: Any) -> dict[str, Any]:
    return {
        "status": status,
        "slides": [1, 2],
        "progress": {"done": len(results), "total": 2, "message": "Generating"},
        "results": results,
        "summary": summary,
        "error": "",
    }


PASS = {"slide": 1, "status": "pass", "checks": [{"status": "pass"}]}
WARN = {"slide": 2, "status": "pass", "checks": [{"status": "warn"}]}
FAIL = {"slide": 2, "status": "fail", "checks": [{"status": "fail"}]}


async def queued_run(
    client: httpx.AsyncClient, headers: dict[str, str], *, mode: str = "slides"
) -> dict[str, Any]:
    course = await create_course(client, headers)
    deck = (await upload(client, headers, make_pdf(["Sorting", "Merge sort"]))).json()
    response = await client.post(
        "/projects", json=wizard_body(course["id"], deck["id"], mode=mode), headers=headers
    )
    created: dict[str, Any] = response.json()
    return created


async def load(factory: async_sessionmaker[AsyncSession], run_id: str) -> tuple[Run, Project]:
    async with factory() as db:
        run = await db.get(Run, uuid.UUID(run_id))
        assert run is not None
        project = await db.get(Project, run.project_id)
        assert project is not None
        return run, project


def test_result_states() -> None:
    assert result_state(PASS) == "pass"
    assert result_state(WARN) == "review"
    assert result_state(FAIL) == "fail"
    assert result_state({"status": "error", "checks": []}) == "fail"
    lesson = {"slides": [3, 4], "results": [{"slide": 0, "status": "pass", "checks": []}]}
    assert slide_states(lesson) == {"3": "pass", "4": "pass"}


async def test_run_finishes_and_records_cost(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    runner = FakeRunner(
        [
            state("running", [PASS]),
            state(
                "done",
                [PASS, WARN],
                cost=0.0123,
                input_tokens=1000,
                output_tokens=400,
                passed=2,
                slides=2,
            ),
        ]
    )
    worker = Worker(session_factory, fast, runner)
    assert await worker.run_once() is True
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.DONE
    assert run.cost_usd == Decimal("0.0123")
    assert run.progress["slides"] == {"1": "pass", "2": "review"}
    assert project.status is ProjectStatus.NEEDS_REVIEW
    assert project.review_count == 1
    async with session_factory() as db:
        spent = (await db.execute(select(func.sum(UsageEvent.cost_usd)))).scalar_one()
    assert spent == Decimal("0.0123")

    progress = (await client.get(f"/projects/{project.id}/run", headers=auth)).json()
    assert progress["status"] == "done"
    assert progress["passed"] == 1
    assert progress["review"] == 1
    assert progress["cost_usd"] == "0.01"
    # Nothing left to do.
    assert await worker.run_once() is False


async def test_failed_slides_mark_the_project_failed(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    worker = Worker(session_factory, fast, FakeRunner([state("done", [PASS, FAIL])]))
    await worker.run_once()
    _, project = await load(session_factory, created["run_id"])
    assert project.status is ProjectStatus.FAILED
    assert project.failed_count == 1


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("pdf_slides", ProjectStatus.NEEDS_REVIEW), ("slides", ProjectStatus.READY)],
)
async def test_pdf_project_status_honors_deck_level_review(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
    mode: str,
    expected: ProjectStatus,
) -> None:
    created = await queued_run(client, auth, mode=mode)
    finished = state("done", [PASS, {**PASS, "slide": 2}])
    finished["delivery_status"] = "degraded"
    worker = Worker(session_factory, fast, FakeRunner([finished]))
    assert await worker.run_once() is True
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.DONE
    assert project.failed_count == project.review_count == 0
    assert project.status is expected


async def test_a_stop_request_reaches_the_pipeline(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    project_id = created["project"]["id"]

    class StopAfterStart(FakeRunner):
        def poll(self, run_id: str) -> dict[str, Any] | None:
            if self.cancelled:
                return state("cancelled", [PASS])
            return state("running", [PASS])

    runner = StopAfterStart([])
    worker = Worker(session_factory, fast, runner)
    claimed = await worker.claim()
    assert claimed is not None
    # The lecturer presses "Stop the run" while it runs.
    assert (
        await client.post(f"/projects/{project_id}/run/cancel", headers=auth)
    ).status_code == 200
    await worker.execute(claimed)
    run, project = await load(session_factory, created["run_id"])
    assert runner.cancelled == ["abcdef123456"]
    assert run.status is RunStatus.CANCELLED
    assert project.status is ProjectStatus.FAILED


async def test_a_pipeline_that_can_not_start_fails_cleanly(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    worker = Worker(session_factory, fast, FakeRunner([], fail_start=True))
    await worker.run_once()
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.FAILED
    assert "GEMINI_API_KEY" in run.error
    assert project.status is ProjectStatus.FAILED


async def test_the_worker_checks_the_limit_again_before_starting(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    await add_usage(session_factory, await me_id(client, auth), "20.00")
    runner = FakeRunner([state("done", [PASS])])
    await Worker(session_factory, fast, runner).run_once()
    run, _ = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.FAILED
    assert runner.started == []  # nothing was sent to the model


async def test_runs_of_a_dead_worker_are_failed(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created["run_id"]))
        assert run is not None
        run.status = RunStatus.RUNNING
        run.heartbeat_at = datetime.now(UTC) - timedelta(hours=1)
        await db.commit()
    await Worker(session_factory, fast, FakeRunner([])).run_once()
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.FAILED
    assert run.error == STALE_MESSAGE
    assert project.status is ProjectStatus.FAILED


async def test_a_dead_workers_run_keeps_what_it_spent(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    """Failure case 33, run live on 4 December 2026 (row 471): the worker was stopped after the
    model calls of a run, and the failed run showed $0.00. The tokens spent were in the pipeline's
    record but never reached the run, the lecturer's monthly limit or the admin costs."""
    created = await queued_run(client, auth)
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created["run_id"]))
        assert run is not None
        run.status = RunStatus.RUNNING
        run.pipeline_run_id = "abcdef123456"
        run.heartbeat_at = datetime.now(UTC) - timedelta(hours=1)
        await db.commit()
    interrupted = {
        "status": "error",
        "cost": 0.0123,
        "spent": {"input_tokens": 1281, "output_tokens": 248},
        "summary": {},
    }
    await Worker(session_factory, fast, FakeRunner([interrupted])).run_once()
    run, _ = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.FAILED
    assert run.error == STALE_MESSAGE
    assert run.cost_usd == Decimal("0.0123")
    async with session_factory() as db:
        events = (await db.execute(select(UsageEvent))).scalars().all()
    assert [(e.input_tokens, e.output_tokens, e.cost_usd) for e in events] == [
        (1281, 248, Decimal("0.0123"))
    ]


async def _stopped_video_run(
    factory: async_sessionmaker[AsyncSession], run_id: str, resumes: int = 0
) -> None:
    async with factory() as db:
        run = await db.get(Run, uuid.UUID(run_id))
        assert run is not None
        run.request = {
            **run.request,
            "knobs": {**run.request.get("knobs", {}), "video": True, "output_mode": "lesson"},
            "resumes": resumes,
        }
        run.pipeline_run_id = "abcdef123456"
        run.status = RunStatus.RUNNING
        run.heartbeat_at = datetime.now(UTC) - timedelta(hours=1)
        await db.commit()


async def test_a_video_run_of_a_dead_worker_goes_on_from_its_next_chapter(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    """Row R40: the worker was restarted during a book and its last chapters were never made."""
    created = await queued_run(client, auth)
    await _stopped_video_run(session_factory, created["run_id"])
    runner = FakeRunner([state("done", [PASS, PASS])])
    assert await Worker(session_factory, fast, runner).run_once() is True
    run, project = await load(session_factory, created["run_id"])
    assert runner.resumed == ["abcdef123456"]
    assert runner.started == []
    assert run.status is RunStatus.DONE
    assert run.request["resumes"] == 1
    assert project.status is ProjectStatus.READY


async def test_a_video_run_that_keeps_stopping_fails_after_two_resumes(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    await _stopped_video_run(session_factory, created["run_id"], resumes=2)
    runner = FakeRunner([])
    await Worker(session_factory, fast, runner).run_once()
    run, _ = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.FAILED
    assert run.error == STALE_MESSAGE
    assert runner.resumed == []


async def test_a_worker_shutting_down_queues_its_video_run_again(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    created = await queued_run(client, auth)
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created["run_id"]))
        assert run is not None
        run.request = {
            **run.request,
            "knobs": {**run.request.get("knobs", {}), "video": True, "output_mode": "lesson"},
        }
        await db.commit()

    class Shutdown(FakeRunner):
        def poll(self, run_id: str) -> dict[str, Any] | None:
            worker.stopping.set()
            return state("cancelled" if self.cancelled else "running", [PASS])

    worker = Worker(session_factory, fast, Shutdown([]))
    await worker.run_once()
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.QUEUED
    assert run.pipeline_run_id == "abcdef123456"
    assert project.status is not ProjectStatus.FAILED


async def test_two_workers_never_take_the_same_run(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    await queued_run(client, auth)
    first = Worker(session_factory, fast, FakeRunner([]), worker_id="a")
    second = Worker(session_factory, fast, FakeRunner([]), worker_id="b")
    assert await first.claim() is not None
    assert await second.claim() is None


async def test_end_to_end_with_the_real_pipeline_and_the_mock_model(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    fast: Settings,
) -> None:
    """Upload, wizard, worker and the copied lab pipeline, with the offline mock model."""
    created = await queued_run(client, auth)
    worker = Worker(
        session_factory, fast.model_copy(update={"worker_poll_seconds": 0.2}), LabPipeline()
    )
    await worker.run_once()
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.DONE, run.error
    assert run.pipeline_run_id
    assert set(run.progress["slides"]) == {"1", "2"}
    assert run.summary["slides"] == 2
    assert project.status in (ProjectStatus.READY, ProjectStatus.NEEDS_REVIEW, ProjectStatus.FAILED)


def test_a_lecture_passes_its_parts_to_the_processing_page(fast: Settings) -> None:
    """Row 211: a lecture is one result, so its done/total stayed 0 of 1 while it was planned."""
    from app.schemas.run import LessonProgress

    run = Run(progress={})
    lecture = state("running", [])
    lecture["progress"]["lesson"] = {"parts": 5, "done": 2, "part": 3, "stage": "repair"}
    Worker(None, fast, FakeRunner([])).copy_progress(run, lecture)  # type: ignore[arg-type]
    assert LessonProgress(**run.progress["lesson"]).model_dump() == {
        "parts": 5,
        "done": 2,
        "part": 3,
        "stage": "repair",
        "first": 0,
        "last": 0,
    }


def test_the_grid_of_a_lecture_follows_its_parts() -> None:
    """Row 214: a lecture's grid showed slides 1 to 5 in progress the whole time, whatever part it
    was on. Slides of finished parts are planned, the part in hand in progress, the rest wait."""
    from app.services.run_service import slide_states as grid

    lesson = {"parts": 3, "done": 1, "part": 2, "stage": "repair", "first": 3, "last": 4}
    run = Run(
        status=RunStatus.RUNNING,
        request={"slides": [1, 2, 3, 4, 5, 6], "knobs": {"output_mode": "lesson"}},
        progress={"slides": {}, "lesson": lesson},
    )
    states = [slide.state for slide in grid(run)]
    assert states == ["planned", "planned", "working", "working", "waiting", "waiting"]
    run.progress = {"slides": {}, "lesson": {**lesson, "stage": "join"}}
    assert {slide.state for slide in grid(run)} == {"planned"}
