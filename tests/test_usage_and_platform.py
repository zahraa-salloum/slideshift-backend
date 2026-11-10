import uuid
from datetime import date

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import UsageLimitError
from app.models import User
from app.services.usage_service import UsageService, month_bounds
from tests.conftest import add_usage, me_id


async def test_usage_summary(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    await add_usage(session_factory, owner, "3.70")
    await add_usage(session_factory, owner, "3.70")
    body = (await client.get("/me/usage", headers=auth)).json()
    assert body["spent_usd"] == "7.40"
    assert body["limit_usd"] == "20.00"
    assert body["limit_reached"] is False


async def test_limit_reached_blocks_ai_actions(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    owner = await me_id(client, auth)
    await add_usage(session_factory, owner, "20.00")
    assert (await client.get("/me/usage", headers=auth)).json()["limit_reached"] is True
    async with session_factory() as session:
        user = await session.get(User, uuid.UUID(owner))
        assert user is not None
        with pytest.raises(UsageLimitError):
            await UsageService(session, settings).ensure_within_limit(user)


@pytest.mark.parametrize(
    ("today", "resets"),
    [(date(2026, 11, 10), date(2026, 12, 1)), (date(2026, 12, 31), date(2027, 1, 1))],
)
def test_month_bounds(today: date, resets: date) -> None:
    start, resets_on = month_bounds(today)
    assert start.day == 1
    assert start.month == today.month
    assert resets_on == resets


async def test_security_headers_and_request_id(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert len(response.headers["x-request-id"]) >= 8
    echoed = await client.get("/health", headers={"X-Request-ID": "trace-12345678"})
    assert echoed.headers["x-request-id"] == "trace-12345678"
    # A request id with odd characters is replaced, not reflected into logs or headers.
    unsafe = await client.get("/health", headers={"X-Request-ID": "bad id <script>"})
    assert unsafe.headers["x-request-id"] != "bad id <script>"


async def test_readiness_checks_database(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health/ready")).json() == {"status": "ready"}


async def test_large_bodies_are_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post("/auth/login", content=b"x" * 2_000_000)
    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"


async def test_unknown_host_is_rejected(app: object) -> None:
    transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
    async with httpx.AsyncClient(transport=transport, base_url="http://evil.example") as c:
        assert (await c.get("/api/v1/health")).status_code == 400


async def test_cors_only_allows_the_web_client(client: httpx.AsyncClient) -> None:
    preflight = {"Access-Control-Request-Method": "POST"}
    ok = await client.options(
        "/auth/login", headers={**preflight, "Origin": "http://localhost:4200"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:4200"
    evil = await client.options(
        "/auth/login", headers={**preflight, "Origin": "https://evil.example"}
    )
    assert "access-control-allow-origin" not in evil.headers


async def test_unknown_route_uses_problem_json(client: httpx.AsyncClient) -> None:
    response = await client.get("/nope")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


def test_production_refuses_weak_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(_env_file=None, environment="production", frontend_origin="https://slideshift.app")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="https"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret="s" * 40,  # type: ignore[arg-type]
            frontend_origin="http://slideshift.app",  # type: ignore[arg-type]
        )
