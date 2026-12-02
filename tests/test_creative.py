"""Creative slides through the API: the wizard, the run, the editor's source lines and AI pictures.

The real copied pipeline runs with the offline mock model, which plans by joining short old slides
and gives a picture to the first new slides with no figure, up to the number allowed.
"""

import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import Run
from app.services.pipeline_runner import LabPipeline
from app.worker import Worker
from tests.conftest import create_course
from tests.test_wizard import make_pdf, upload, wizard_body

TITLES = ["Sorting", "Insertion sort", "Merge sort"]
CREATIVE = {"pictures": 1, "theme": "flat", "theme_text": 'Calm "campus"\nscenes <b>'}


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


async def creative_project(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    **extra: Any,
) -> tuple[str, str]:
    """(project id, pipeline run id) of a finished creative project."""
    course = await create_course(client, headers)
    deck = (await upload(client, headers, make_pdf(TITLES))).json()
    body = wizard_body(
        course["id"], deck["id"], mode="creative", slides=[1, 2, 3], creative_ai=CREATIVE, **extra
    )
    created = await client.post("/projects", json=body, headers=headers)
    assert created.status_code == 201, created.text
    await Worker(
        factory, settings.model_copy(update={"worker_poll_seconds": 0.2}), LabPipeline()
    ).run_once()
    pid = created.json()["project"]["id"]
    async with factory() as db:
        run = (await db.execute(select(Run).where(Run.project_id == uuid.UUID(pid)))).scalar_one()
    return pid, str(run.pipeline_run_id)


async def view(client: httpx.AsyncClient, headers: dict[str, str], pid: str) -> dict[str, Any]:
    response = await client.get(f"/projects/{pid}/editor", headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_a_creative_project_runs_and_shows_where_the_text_went(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    from pipeline import pipeline

    pid, run_id = await creative_project(client, auth, session_factory, settings)
    state = pipeline.get_run(run_id)
    assert state is not None
    assert state["knobs"]["creative"] is True
    # The theme in the lecturer's words reaches the image model as one clean line, nothing else.
    assert state["knobs"]["picture_theme_text"] == "Calm campus scenes b"
    assert state["knobs"]["picture_theme"] == "flat"
    assert state["knobs"]["creative_pictures"] == 1

    editor = await view(client, auth, pid)
    assert editor["mode"] == "creative"
    creative = editor["creative"]
    assert creative["lines"] == creative["kept"] == 6
    assert creative["left_out"] == []
    assert creative["pictures_allowed"] == 1
    assert creative["theme"] == "flat"
    assert {move["slide"] for move in creative["moves"]} == {1, 2, 3}
    first = editor["items"][0]
    assert first["sources"]
    assert all(line["where"] for line in first["sources"])
    assert first["source_slides"] == sorted({line["slide"] for line in first["sources"]})

    # One AI picture waits: its place shows "No picture" until it is approved.
    slots = [f for f in editor["figures"] if f["slot"]]
    assert len(slots) == 1
    assert slots[0]["status"] == "waiting"
    assert [v["label"] for v in slots[0]["versions"]] == ["No picture", "AI picture"]
    owner = next(i for i in editor["items"] if slots[0]["id"] in i["figure_ids"])
    check = next(c for c in owner["checks"] if c["name"] == "ai_pictures")
    assert "has no picture" in check["summary"]


async def test_lines_left_out_are_added_back_or_left_out(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    from pipeline import pipeline

    pid, run_id = await creative_project(client, auth, session_factory, settings)
    state = pipeline.get_run(run_id)
    assert state is not None
    lines = state["creative"]["lines"]
    for line in lines[-2:]:
        line["new"] = None  # as if the plan had put the last two lines on no slide
    pipeline.RUNS.pop(run_id, None)  # read from the file from now on
    pipeline._save(state)

    editor = await view(client, auth, pid)
    left = editor["creative"]["left_out"]
    assert [line["id"] for line in left] == [lines[-2]["id"], lines[-1]["id"]]
    assert editor["creative"]["kept"] == 4
    target = left[0]["suggested"]
    owner = next(i for i in editor["items"] if int(i["key"]) == target)
    assert any(c["name"] == "text_left_out" for c in owner["checks"])

    added = await client.post(
        f"/projects/{pid}/editor/lines",
        json={"action": "add_line", "line": left[0]["id"], "slide": target},
        headers=auth,
    )
    assert added.status_code == 200, added.text
    assert added.json()["creative"]["kept"] == 5
    left_out = await client.post(
        f"/projects/{pid}/editor/lines",
        json={"action": "leave_line", "line": left[1]["id"]},
        headers=auth,
    )
    assert left_out.json()["creative"]["left_out"] == []
    assert left_out.json()["creative"]["kept"] == 5

    again = await client.post(
        f"/projects/{pid}/editor/lines",
        json={"action": "leave_line", "line": left[1]["id"]},
        headers=auth,
    )
    assert again.status_code >= 400


async def test_only_creative_projects_have_lines(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(TITLES))).json()
    created = await client.post(
        "/projects", json=wizard_body(course["id"], deck["id"], slides=[1, 2]), headers=auth
    )
    await Worker(session_factory, settings, LabPipeline()).run_once()
    pid = created.json()["project"]["id"]
    response = await client.post(
        f"/projects/{pid}/editor/lines", json={"action": "leave_line", "line": "1.1"}, headers=auth
    )
    assert response.status_code >= 400


async def test_creative_estimate_counts_the_plan_and_the_pictures(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    slides = await client.post(
        "/projects/estimate", json={"mode": "slides", "slide_count": 67}, headers=auth
    )
    creative = await client.post(
        "/projects/estimate",
        json={"mode": "creative", "slide_count": 67, "figure_count": 9, "picture_count": 8},
        headers=auth,
    )
    out = creative.json()
    assert out["calls"] == slides.json()["calls"] + 1  # the planning call
    assert out["picture_calls"] == 8
    assert out["extra_figure_calls"] == 0
    assert Decimal(out["low_usd"]) >= Decimal(slides.json()["low_usd"])


async def test_creative_choices_can_be_the_course_default(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(TITLES))).json()
    body = wizard_body(
        course["id"],
        deck["id"],
        mode="creative",
        creative_ai={**CREATIVE, "pictures": 12, "text": "main"},
        save_as_course_default=True,
    )
    assert (await client.post("/projects", json=body, headers=auth)).status_code == 201
    saved = (await client.get(f"/courses/{course['id']}", headers=auth)).json()["defaults"]
    assert saved["creative"]["pictures"] == 12
    assert saved["creative"]["text"] == "main"
    assert saved["creative"]["theme_text"] == "Calm campus scenes b"
    assert "layouts" not in saved["creative"]


async def test_too_many_pictures_are_refused(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(TITLES))).json()
    # Up to 100 AI pictures.
    body = wizard_body(course["id"], deck["id"], mode="creative", creative_ai={"pictures": 101})
    assert (await client.post("/projects", json=body, headers=auth)).status_code == 422
    body = wizard_body(course["id"], deck["id"], mode="creative", creative_ai={"pictures": 100})
    assert (await client.post("/projects", json=body, headers=auth)).status_code == 201


async def test_the_ai_picture_of_a_creative_slide_can_be_approved(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """Row 197: the slot id "s1a1" did not match the figure id rule ("s1f1"), so Approve, No picture
    and Try again were all refused with "Some fields are missing or invalid"."""
    pid, _ = await creative_project(client, auth, session_factory, settings)
    slot = next(f for f in (await view(client, auth, pid))["figures"] if f["slot"])
    made = next(v["key"] for v in slot["versions"] if v["key"].startswith("image:"))
    response = await client.post(
        f"/projects/{pid}/editor/figures/{slot['id']}/choice",
        headers=auth,
        json={"version": "image", "image": made[len("image:") :]},
    )
    assert response.status_code == 200, response.text
    approved = next(f for f in response.json()["figures"] if f["id"] == slot["id"])
    assert approved["status"] != "waiting"
    assert next(v for v in approved["versions"] if v["key"] == made)["on_page"]


def test_a_creative_deck_aims_for_at_least_80_percent_of_the_slides() -> None:
    """The wizard's "How many slides" choice was removed (17 November 2026): the target is always
    set."""
    from app.services.run_settings import creative_slide_target

    assert creative_slide_target(67) == 54
    assert creative_slide_target(2) == 3
    assert creative_slide_target(400) == 200


async def test_the_slides_own_pictures_are_always_left_out(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """Keeping the slides' own pictures is no longer offered; a draft that still asks for it
    gets only its text and AI pictures."""

    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(TITLES))).json()
    body = wizard_body(
        course["id"],
        deck["id"],
        mode="creative",
        slides=[1, 2, 3],
        creative_ai={**CREATIVE, "own_pictures": "keep"},
    )
    created = await client.post("/projects", json=body, headers=auth)
    assert created.status_code == 201, created.text
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created.json()["run_id"]))
        assert run is not None
        assert run.request["knobs"]["creative_own_pictures"] == "drop"
