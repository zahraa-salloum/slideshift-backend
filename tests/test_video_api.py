"""Video mode in the app: the wizard, the worker, the chapter progress, the videos and approving the
explanations the model wrote in its own words. The model is the offline mock and the voice is
silent."""

import uuid
from pathlib import Path
from typing import Any

import httpx
import pymupdf
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import ProjectMode, ProjectStatus, Run, RunStatus
from app.schemas.wizard import ProjectCreate
from app.services.pipeline_runner import LabPipeline
from app.services.run_settings import build_knobs
from app.worker import Worker, video_progress
from tests.conftest import create_course
from tests.test_wizard import upload, wizard_body
from tests.test_worker import load


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


def book_pdf() -> bytes:
    """Six pages in two chapters, with bookmarks, as a real book has."""
    doc = pymupdf.open()
    for number in range(1, 7):
        page = doc.new_page(width=960, height=540)
        title = (
            "Chapter 1 Sorting"
            if number == 1
            else "Chapter 2 Graphs"
            if number == 4
            else f"Page {number}"
        )
        page.insert_text((60, 90), title, fontsize=32)
        page.insert_text((60, 160), f"First point of page {number} about algorithms", fontsize=18)
    doc.set_toc([[1, "Chapter 1 Sorting", 1], [1, "Chapter 2 Graphs", 4]])
    data: bytes = doc.tobytes()
    doc.close()
    return data


def video_body(course_id: str, deck_id: str, **video_ai: Any) -> dict[str, Any]:
    return wizard_body(
        course_id,
        deck_id,
        mode="video",
        slides=[1, 2, 3, 4, 5, 6],
        video_ai={"minutes": 3, "explanations": True, **video_ai},
    )


async def book(client: httpx.AsyncClient, auth: dict[str, str]) -> tuple[dict, dict]:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, book_pdf(), name="book.pdf")).json()
    return course, deck


async def test_the_wizard_gets_the_chapters_found_by_code(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    _, deck = await book(client, auth)
    response = await client.get(f"/decks/{deck['id']}/chapters", headers=auth)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["found_by"] == "bookmarks"
    assert [(c["title"], c["first"], c["last"]) for c in body["chapters"]] == [
        ("Chapter 1 Sorting", 1, 3),
        ("Chapter 2 Graphs", 4, 6),
    ]


async def test_chapters_of_someone_elses_deck_are_not_found(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    response = await client.get(f"/decks/{uuid.uuid4()}/chapters", headers=auth)
    assert response.status_code == 404


def test_video_choices_map_to_the_pipeline(settings: Settings) -> None:
    data = ProjectCreate.model_validate(
        video_body(
            str(uuid.uuid4()), str(uuid.uuid4()), chapters=[{"title": "One", "first": 1, "last": 3}]
        )
    )
    knobs = build_knobs(data, settings.model_copy(update={"video_voice": "edge"}))
    assert knobs["output_mode"] == "lesson"
    assert knobs["video"] is True
    assert knobs["video_voice"] == "edge_ava"
    assert knobs["video_minutes"] == 3
    assert knobs["video_explanations"] is True
    assert '"title": "One"' in knobs["video_chapters"]
    assert not ProjectMode.VIDEO.makes_slides


@pytest.mark.parametrize(
    ("animation", "requested", "expected"),
    [
        ("model", None, True),
        ("illustrated", None, False),
        ("illustrated", True, True),
        ("model", False, False),
    ],
)
def test_video_mp4_can_be_skipped_for_a_fast_preview(settings, animation, requested, expected):
    data = ProjectCreate.model_validate(
        video_body(str(uuid.uuid4()), str(uuid.uuid4()), animation=animation, mp4=requested)
    )
    assert build_knobs(data, settings)["video_mp4"] is expected


async def test_a_video_project_is_made_chapter_by_chapter(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    course, deck = await book(client, auth)
    created = (
        await client.post("/projects", json=video_body(course["id"], deck["id"]), headers=auth)
    ).json()
    assert created["project"]["mode"] == "video"
    worker = Worker(
        session_factory, settings.model_copy(update={"worker_poll_seconds": 0.2}), LabPipeline()
    )
    await worker.run_once()
    run, project = await load(session_factory, created["run_id"])
    assert run.status is RunStatus.DONE, run.error
    chapters = run.progress["video"]["chapters"]
    assert [c["title"] for c in chapters] == ["Chapter 1 Sorting", "Chapter 2 Graphs"]
    assert set(run.progress["slides"]) == {"1", "2"}

    progress = (await client.get(f"/projects/{project.id}/run", headers=auth)).json()
    assert [c["number"] for c in progress["video"]["chapters"]] == [1, 2]
    assert [s["number"] for s in progress["slides"]] == [1, 2]

    videos = (await client.get(f"/projects/{project.id}/video", headers=auth)).json()
    made = [c for c in videos["chapters"] if c["has_player"]]
    assert made, videos["chapters"]
    chapter = made[0]
    assert chapter["script"]
    assert all(not b["say"].count("[[") for b in chapter["script"])
    token = videos["page_token"]
    studio_url = f"/projects/{project.id}/video/chapters/{chapter['number']}/studio"
    studio = await client.get(studio_url, headers=auth)
    assert studio.status_code == 200, studio.text
    assert studio.json()["active"] == "original"
    assert studio.json()["exports"] == {"draft": True, "verified": False, "reviewed": False}
    report = await client.get(
        studio_url.removesuffix("/studio") + "/file.json",
        params={"token": token, "download": "true", "export": "draft"},
    )
    assert report.status_code == 200
    assert report.json()["export"] == "draft"
    blocked = await client.get(
        studio_url.removesuffix("/studio") + "/file.html",
        params={"token": token, "download": "true", "export": "verified"},
    )
    assert blocked.status_code == 400
    assert blocked.json()["code"] == "video_export_blocked"
    player = await client.get(
        f"/projects/{project.id}/video/chapters/{chapter['number']}/file.html?token={token}"
    )
    assert player.status_code == 200
    assert "media-src data:" in player.headers["content-security-policy"]
    assert 'id="ss-video-opening"' in player.text
    captions = await client.get(
        f"/projects/{project.id}/video/chapters/{chapter['number']}/file.srt?token={token}"
    )
    assert captions.status_code == 200
    assert "-->" in captions.text
    bad = await client.get(
        f"/projects/{project.id}/video/chapters/{chapter['number']}/file.html?token={'x' * 30}"
    )
    assert bad.status_code in (401, 403, 404)

    # The mock writes one explanation in its own words for the first section of each chapter.
    waiting = [
        (c["number"], t["id"])
        for c in videos["chapters"]
        for t in c["ai_texts"]
        if not t["approved"]
    ]
    if waiting:
        assert project.status is ProjectStatus.NEEDS_REVIEW or project.failed_count
        for number, text_id in waiting:
            answer = await client.post(
                f"/projects/{project.id}/video/chapters/{number}/explanations/{text_id}/approve",
                headers=auth,
            )
            assert answer.status_code == 200, answer.text
        after = answer.json()
        assert all(t["approved"] for c in after["chapters"] for t in c["ai_texts"])
        assert all(c["state"] != "review" for c in after["chapters"])


async def test_only_the_owner_sees_the_videos(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    response = await client.get(f"/projects/{uuid.uuid4()}/video", headers=auth)
    assert response.status_code == 404


def test_chapter_progress_keeps_only_what_the_page_shows() -> None:
    rows = video_progress(
        {
            "chapters": [
                {
                    "number": 1,
                    "title": "A" * 300,
                    "first": 1,
                    "last": 3,
                    "state": "odd",
                    "stage": "script",
                    "beats": ["secret script"],
                    "checks": [],
                }
            ]
        }
    )
    assert rows == [
        {"number": 1, "title": "A" * 120, "first": 1, "last": 3, "state": "fail", "stage": "script"}
    ]


def test_a_video_run_never_reads_its_states_as_a_lecture() -> None:
    from app.services.run_service import finished_lesson_states

    run = Run(
        status=RunStatus.DONE,
        request={"knobs": {"output_mode": "lesson", "video": True}},
        pipeline_run_id="abcdef123456",
    )
    assert finished_lesson_states(run) is None
