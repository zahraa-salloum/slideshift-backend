"""The lecturer's own account: profile, photo, the usage page, and which model runs use."""

import struct
import uuid
import zlib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pymupdf
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.models import ProjectMode, Role, Run, RunStatus, UsageEvent, UsageKind, User
from app.services.account_service import redraw_photo
from tests.conftest import add_project, bearer, create_course, me_id, signup
from tests.test_wizard import make_pdf, upload, wizard_body

GEMINI = {"pipeline_provider": "gemini", "pipeline_model": "models/gemini-3.5-flash-lite"}


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


def picture(width: int, height: int, kind: str = "png") -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), 0)
    pix.clear_with(180)
    data: bytes = pix.tobytes(kind)
    return data


def png_header_only(width: int, height: int) -> bytes:
    """A tiny file that claims to be a huge picture."""

    def chunk(name: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(name + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" * 64)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


async def make_admin(factory: async_sessionmaker[AsyncSession], user_id: str) -> None:
    async with factory() as session:
        user = await session.get(User, uuid.UUID(user_id))
        assert user is not None
        user.role = Role.ADMIN
        await session.commit()


# ------------------------------------------------------------------ profile


async def test_profile_fields(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    response = await client.patch(
        "/me",
        json={"university": " American University of Beirut ", "department": "Computer Science"},
        headers=auth,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["university"] == "American University of Beirut"
    assert body["department"] == "Computer Science"
    assert body["has_photo"] is False

    cleared = await client.patch("/me", json={"department": ""}, headers=auth)
    assert cleared.json()["department"] == ""
    assert cleared.json()["university"] == "American University of Beirut"


@pytest.mark.parametrize(
    "body",
    [
        {"email": "other@mail.aub.edu"},  # the email can not be changed here
        {"role": "admin"},  # nor the role
        {"full_name": ""},
        {"department": "A" * 121},
        {"university": "AUB\x00"},
    ],
)
async def test_profile_rejects(
    client: httpx.AsyncClient, auth: dict[str, str], body: dict[str, Any]
) -> None:
    response = await client.patch("/me", json=body, headers=auth)
    assert response.status_code == 422
    me = (await client.get("/me", headers=auth)).json()
    assert me["role"] == "lecturer"
    assert me["email"] == "zahraa@mail.aub.edu"


# ------------------------------------------------------------------ photo


async def test_photo_is_redrawn_small(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    original = picture(1200, 800, "jpeg") + b"<script>alert(1)</script>"
    response = await client.post(
        "/me/photo", files={"photo": ("me.jpg", original, "image/jpeg")}, headers=auth
    )
    assert response.status_code == 200, response.text
    assert response.json()["has_photo"] is True

    photo = await client.get("/me/photo", headers=auth)
    assert photo.status_code == 200
    assert photo.headers["content-type"] == "image/png"
    assert "no-store" in photo.headers["cache-control"]
    assert photo.content.startswith(b"\x89PNG")
    assert b"<script>" not in photo.content
    with pymupdf.open(stream=photo.content, filetype="png") as doc:
        pix = doc[0].get_pixmap()
        assert max(pix.width, pix.height) <= 256

    removed = await client.delete("/me/photo", headers=auth)
    assert removed.json()["has_photo"] is False
    assert (await client.get("/me/photo", headers=auth)).status_code == 404


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"GIF89a" + b"\x00" * 100, "photo_type"),
        (b"%PDF-1.7\n", "photo_type"),
        (b"\x89PNG\r\n\x1a\n" + b"not really", "photo_unreadable"),
        (png_header_only(9_000, 9_000), "photo_too_large"),
        (png_header_only(60_000, 60_000), "photo_unreadable"),
    ],
)
async def test_bad_photos_are_refused(
    client: httpx.AsyncClient, auth: dict[str, str], data: bytes, code: str
) -> None:
    response = await client.post(
        "/me/photo", files={"photo": ("me.png", data, "image/png")}, headers=auth
    )
    assert response.status_code == 400, response.text
    assert response.json()["code"] == code
    assert (await client.get("/me", headers=auth)).json()["has_photo"] is False


def test_redraw_refuses_more_than_2_mb() -> None:
    with pytest.raises(AppError) as error:
        redraw_photo(b"\x89PNG\r\n\x1a\n" + b"\x00" * (2 * 1024 * 1024))
    assert error.value.code == "photo_too_large"


async def test_photo_body_limit(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (3 * 1024 * 1024)
    response = await client.post(
        "/me/photo", files={"photo": ("me.png", big, "image/png")}, headers=auth
    )
    assert response.status_code == 413


async def test_photo_needs_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/me/photo")).status_code == 401
    response = await client.post("/me/photo", files={"photo": ("me.png", picture(10, 10))})
    assert response.status_code == 401


# ------------------------------------------------------------------ usage


async def test_usage_details(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    course = await create_course(client, auth)
    lesson = await add_project(
        session_factory, owner, course["id"], "Graph Traversal", mode=ProjectMode.LESSON
    )
    slides = await add_project(session_factory, owner, course["id"], "Hash Tables")
    other = bearer(await signup(client, "other@mail.aub.edu", "Other Lecturer"))
    other_id = await me_id(client, other)

    now = datetime.now(UTC)
    async with session_factory() as session:
        for project, cost, states in (
            (lesson, "0.40", {"1": "pass", "2": "pass", "3": "review"}),
            (lesson, "0.20", {"1": "pass", "2": "pass", "3": "pass"}),
            (slides, "0.10", {"1": "pass"}),
        ):
            session.add(
                Run(
                    project_id=project,
                    owner_id=uuid.UUID(owner),
                    status=RunStatus.DONE,
                    request={},
                    progress={"slides": states},
                    summary={"diagrams": {"figures": 2}},
                    cost_usd=Decimal(cost),
                )
            )
            session.add(
                UsageEvent(
                    user_id=uuid.UUID(owner),
                    project_id=project,
                    kind=UsageKind.RUN,
                    model="m",
                    cost_usd=Decimal(cost),
                )
            )
        session.add(
            UsageEvent(
                user_id=uuid.UUID(owner),
                project_id=None,
                kind=UsageKind.PATCH,
                model="m",
                cost_usd=Decimal("0.05"),
            )
        )
        session.add(
            UsageEvent(
                user_id=uuid.UUID(other_id), kind=UsageKind.RUN, model="m", cost_usd=Decimal("9")
            )
        )
        await session.commit()

    response = await client.get("/me/usage/details", headers=auth)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["spent_usd"] == "0.75"
    assert body["runs"] == 3
    assert body["slides_converted"] == 7
    assert body["figures_read"] == 6
    assert body["average_per_run_usd"] == "0.23"
    assert body["per_day"] == [{"day": now.date().isoformat(), "cost_usd": "0.75"}]
    projects = {p["title"]: p for p in body["per_project"]}
    assert projects["Graph Traversal"]["runs"] == 2
    assert projects["Graph Traversal"]["cost_usd"] == "0.60"
    assert projects["Graph Traversal"]["mode"] == "lesson"
    assert projects["Graph Traversal"]["course_code"] == "CMPS 200"
    assert projects["Hash Tables"]["cost_usd"] == "0.10"
    assert projects["Deleted projects"]["cost_usd"] == "0.05"
    assert body["per_project"][0]["title"] == "Graph Traversal"


async def test_usage_details_with_nothing_spent(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    body = (await client.get("/me/usage/details", headers=auth)).json()
    assert body["runs"] == 0
    assert body["average_per_run_usd"] == "0.00"
    assert body["per_day"] == []
    assert body["per_project"] == []


# ------------------------------------------------------------------ model and limit


async def test_runs_use_the_lecturers_own_model_then_the_admin_default(
    app: FastAPI,
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    app.state.settings = app.state.settings.model_copy(update=GEMINI)
    admin = bearer(await signup(client, "admin@mail.aub.edu", "Admin"))
    await make_admin(session_factory, await me_id(client, admin))
    lecturer = await me_id(client, auth)
    course = await create_course(client, auth)

    async def new_run_model() -> str:
        deck = (await upload(client, auth, make_pdf(["One", "Two"]))).json()
        body = wizard_body(course["id"], deck["id"], slides=[1, 2])
        created = (await client.post("/projects", json=body, headers=auth)).json()
        async with session_factory() as session:
            run = await session.get(Run, uuid.UUID(created["run_id"]))
            assert run is not None
            assert run.model == run.request["model"]
            return run.model

    assert await new_run_model() == "models/gemini-3.5-flash-lite"

    saved = await client.patch(
        "/admin/settings",
        json={
            "pipeline_model": "models/gemini-3.1-flash-lite",
            "image_model": "mock-image",
            "monthly_limit_usd": "25.00",
        },
        headers=admin,
    )
    assert saved.status_code == 200, saved.text
    assert await new_run_model() == "models/gemini-3.1-flash-lite"

    own = await client.patch(
        f"/admin/users/{lecturer}",
        json={"pipeline_model": "models/gemini-3.6-flash"},
        headers=admin,
    )
    assert own.status_code == 200, own.text
    assert await new_run_model() == "models/gemini-3.6-flash"

    # The estimate prices the model the lecturer's runs use.
    estimate = await client.post(
        "/projects/estimate",
        json={"mode": "slides", "slide_count": 20, "figure_count": 0, "figure_mode": "keep"},
        headers=auth,
    )
    assert estimate.status_code == 200, estimate.text
    assert Decimal(estimate.json()["low_usd"]) > 0

    back = await client.patch(
        f"/admin/users/{lecturer}", json={"pipeline_model": None}, headers=admin
    )
    assert back.json()["pipeline_model"] is None
    assert await new_run_model() == "models/gemini-3.1-flash-lite"


async def test_the_admin_limit_applies_to_everyone_without_their_own(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin = bearer(await signup(client, "admin@mail.aub.edu", "Admin"))
    await make_admin(session_factory, await me_id(client, admin))
    assert (await client.get("/me/usage", headers=auth)).json()["limit_usd"] == "20.00"

    await client.patch(
        "/admin/settings",
        json={
            "pipeline_model": "mock-model",
            "image_model": "mock-image",
            "monthly_limit_usd": "35",
        },
        headers=admin,
    )
    assert (await client.get("/me/usage", headers=auth)).json()["limit_usd"] == "35.00"

    lecturer = await me_id(client, auth)
    await client.patch(f"/admin/users/{lecturer}", json={"monthly_limit_usd": "50"}, headers=admin)
    assert (await client.get("/me/usage", headers=auth)).json()["limit_usd"] == "50.00"
