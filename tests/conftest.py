"""Test fixtures. Tests use SQLite through the same models; no real database, network,
mail or model call is needed."""

import os
import uuid
from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.rate_limit import limiter
from app.db.base import Base
from app.main import create_app
from app.models import Project, ProjectMode, ProjectStatus, UsageEvent, UsageKind
from app.services.mailer import MemoryMailer

ORIGIN = "http://localhost:4200"
PASSWORD = "lecture2026"


@pytest.fixture(autouse=True)
def no_gemini_list(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test asks Google for its model list. Tests that need one give a fake list."""
    from app.services import gemini_catalog

    async def refuse(api_key: str) -> list[dict[str, Any]]:
        raise AssertionError("A test tried to call the Gemini model list.")

    gemini_catalog.reset()
    monkeypatch.setattr(gemini_catalog, "fetch_pages", refuse)
    yield
    gemini_catalog.reset()


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pipeline loads the developer's .env into the process environment
    (pipeline/config.py load_env). Tests start without any of those values, and the .env
    is never read again during a test, so a real key can not reach one (or its output)."""
    for name in list(os.environ):
        if name.startswith("SLIDESHIFT_") or name.endswith("_API_KEY"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("pipeline.config.load_env", lambda: None)


@pytest.fixture
def pipeline_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Decks and runs go to a temporary folder, never to the real data folder."""
    from pipeline import config

    for name in ("decks", "runs"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    return tmp_path


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # _env_file=None: tests never read a developer's .env.
    return Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        frontend_origin=ORIGIN,  # type: ignore[arg-type]
        log_level="WARNING",
    )


@pytest.fixture
def mailer() -> MemoryMailer:
    return MemoryMailer()


@pytest.fixture
async def app(settings: Settings, mailer: MemoryMailer) -> AsyncIterator[FastAPI]:
    application = create_app(settings, mailer)
    limiter.reset()
    async with application.router.lifespan_context(application):
        async with application.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver/api/v1", headers={"Origin": ORIGIN}
    ) as c:
        yield c


@pytest.fixture
def session_factory(app: FastAPI) -> async_sessionmaker[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = app.state.session_factory
    return factory


async def signup(
    client: httpx.AsyncClient, email: str = "zahraa@mail.aub.edu", name: str = "Zahraa Salloum"
) -> dict[str, Any]:
    response = await client.post(
        "/auth/signup",
        json={"full_name": name, "email": email, "password": PASSWORD, "accept_terms": True},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def bearer(token_body: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_body['access_token']}"}


@pytest.fixture
async def auth(client: httpx.AsyncClient) -> dict[str, str]:
    """Headers for a signed up lecturer. The client keeps that lecturer's refresh cookie."""
    return bearer(await signup(client))


async def create_course(
    client: httpx.AsyncClient, headers: dict[str, str], code: str = "CMPS 200", **extra: Any
) -> dict[str, Any]:
    payload = {"code": code, "name": "Introduction to Programming", "term": "Fall 2026", **extra}
    response = await client.post("/courses", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def add_project(
    factory: async_sessionmaker[AsyncSession],
    owner_id: str,
    course_id: str,
    title: str,
    status: ProjectStatus = ProjectStatus.READY,
    mode: ProjectMode = ProjectMode.SLIDES,
) -> uuid.UUID:
    async with factory() as session:
        project = Project(
            owner_id=uuid.UUID(owner_id),
            course_id=uuid.UUID(course_id),
            title=title,
            mode=mode,
            status=status,
        )
        session.add(project)
        await session.commit()
        return project.id


async def add_usage(factory: async_sessionmaker[AsyncSession], owner_id: str, cost: str) -> None:
    async with factory() as session:
        session.add(
            UsageEvent(
                user_id=uuid.UUID(owner_id),
                kind=UsageKind.RUN,
                model="test-model",
                cost_usd=Decimal(cost),
            )
        )
        await session.commit()


async def me_id(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    response = await client.get("/me", headers=headers)
    value: str = response.json()["id"]
    return value


@pytest.fixture(autouse=True)
def no_paper_search(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No test searches a paper index or touches the real evidence cache. Tests that need papers
    pass a fake `get`;
    each test starts with an empty cache of its own."""
    from pipeline import claim_evidence

    def refuse(url: str, params: dict) -> dict:
        raise ConnectionError("A test tried to search a paper index.")

    monkeypatch.setattr(claim_evidence, "_http_get", refuse)
    monkeypatch.setattr(claim_evidence, "CACHE_PATH", tmp_path / "evidence_cache.sqlite")
