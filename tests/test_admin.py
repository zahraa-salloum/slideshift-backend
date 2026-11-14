"""The admin pages: only admins, and the numbers they show."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import ProjectMode, Role, Run, RunStatus, UsageEvent, UsageKind, User
from app.services.admin_service import month_range, result_of
from tests.conftest import add_project, bearer, create_course, me_id, signup
from tests.test_account import make_admin
from tests.test_editor import finished_project

THIS_MONTH = datetime.now(UTC).strftime("%Y-%m")


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


@pytest.fixture
async def admin(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> dict[str, str]:
    headers = bearer(await signup(client, "admin@mail.aub.edu", "Admin Person"))
    await make_admin(session_factory, await me_id(client, headers))
    return headers


def run(
    project: uuid.UUID,
    owner: str,
    status: RunStatus = RunStatus.DONE,
    states: dict[str, str] | None = None,
    **fields: Any,
) -> Run:
    started = datetime.now(UTC) - timedelta(minutes=3)
    return Run(
        project_id=project,
        owner_id=uuid.UUID(owner),
        status=status,
        model=fields.pop("model", "models/gemini-3.5-flash-lite"),
        request={},
        progress={"slides": states or {}, **fields.pop("progress", {})},
        summary=fields.pop("summary", {}),
        cost_usd=Decimal(fields.pop("cost", "0.10")),
        started_at=started,
        finished_at=started + timedelta(seconds=90),
        **fields,
    )


ADMIN_ROUTES = [
    ("GET", "/admin/months"),
    ("GET", "/admin/costs"),
    ("GET", "/admin/errors"),
    ("GET", "/admin/runs"),
    ("GET", f"/admin/runs/{uuid.uuid4()}"),
    ("GET", f"/admin/runs/{uuid.uuid4()}/file"),
    ("GET", "/admin/users"),
    ("PATCH", f"/admin/users/{uuid.uuid4()}"),
    ("GET", "/admin/settings"),
    ("PATCH", "/admin/settings"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
async def test_only_admins(
    client: httpx.AsyncClient, auth: dict[str, str], method: str, path: str
) -> None:
    response = await client.request(method, path, json={}, headers=auth)
    assert response.status_code == 403
    assert response.json()["code"] == "admin_only"
    assert (await client.request(method, path, json={})).status_code == 401


async def test_a_month_must_be_a_month(client: httpx.AsyncClient, admin: dict[str, str]) -> None:
    for month in ("2026-13", "2026-1", "26-11", "2026-11-01", "../x"):
        response = await client.get("/admin/costs", params={"month": month}, headers=admin)
        assert response.status_code == 422, month


def test_month_range() -> None:
    start, end = month_range("2026-12")
    assert (start.year, start.month, end.year, end.month) == (2026, 12, 2027, 1)


# ------------------------------------------------------------------ costs and errors


async def test_costs(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    course = await create_course(client, auth)
    lesson = await add_project(session_factory, owner, course["id"], "L", mode=ProjectMode.LESSON)
    slides = await add_project(session_factory, owner, course["id"], "S")
    async with session_factory() as session:
        session.add(run(lesson, owner, states={"1": "pass", "2": "pass", "3": "fail"}))
        session.add(run(slides, owner, states={"1": "pass"}))
        session.add(run(slides, owner, RunStatus.RUNNING, states={"1": "pass"}))
        for project, kind, cost in (
            (lesson, UsageKind.RUN, "3.00"),
            (slides, UsageKind.RUN, "1.00"),
            (slides, UsageKind.IMAGE, "0.50"),
            (None, UsageKind.PATCH, "0.50"),
        ):
            session.add(
                UsageEvent(
                    user_id=uuid.UUID(owner),
                    project_id=project,
                    kind=kind,
                    model="m",
                    cost_usd=Decimal(cost),
                )
            )
        # Last month does not count.
        session.add(
            UsageEvent(
                user_id=uuid.UUID(owner),
                kind=UsageKind.RUN,
                model="m",
                cost_usd=Decimal("99"),
                created_at=datetime.now(UTC).replace(day=1) - timedelta(days=2),
            )
        )
        await session.commit()

    body = (await client.get("/admin/costs", headers=admin)).json()
    assert body["month"] == THIS_MONTH
    assert body["spend_usd"] == "5.00"
    assert body["lecturers"] == 1
    assert (body["runs"], body["lesson_runs"], body["slide_runs"]) == (3, 1, 2)
    # Only finished runs count towards passed slides.
    assert (body["slides_passed"], body["slides_total"]) == (3, 4)
    assert body["cost_per_passed_slide_usd"] == "1.667"
    day = body["per_day"][0]
    assert (day["lesson_usd"], day["slides_usd"], day["other_usd"]) == ("3.00", "1.50", "0.50")
    kinds = {k["kind"]: k for k in body["by_kind"]}
    assert kinds["run"]["share"] == pytest.approx(0.8)
    assert body["by_kind"][0]["kind"] == "run"
    assert body["closest"] == [
        {
            "user_id": owner,
            "full_name": "Zahraa Salloum",
            "spent_usd": "5.00",
            "limit_usd": "20.00",
        }
    ]
    months = (await client.get("/admin/months", headers=admin)).json()
    assert months["current"] == THIS_MONTH
    assert months["months"][0] == THIS_MONTH
    assert len(months["months"]) == 2


async def test_errors_are_counted_by_kind(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    course = await create_course(client, auth)
    project = await add_project(session_factory, owner, course["id"], "P")
    async with session_factory() as session:
        session.add(
            run(
                project,
                owner,
                summary={
                    "error_types": {
                        "rate_limit": {"count": 3},
                        "truncated": {"count": 2},
                        "component_named": {"count": 4},
                        "something_new": {"count": 1},
                    },
                    "repair_needed": 4,
                    "repair_fixed": 3,
                },
            )
        )
        session.add(
            run(
                project,
                owner,
                RunStatus.FAILED,
                summary={"error_types": {"rate_limit": {"count": 1}, "browser": {"count": 1}}},
            )
        )
        await session.commit()

    body = (await client.get("/admin/errors", headers=admin)).json()
    assert body["failed_calls"] == 4
    assert body["unusable_replies"] == 3  # cut off twice and the unknown kind
    assert (body["repair_fixed"], body["repair_needed"]) == (3, 4)
    assert (body["runs_failed"], body["runs_total"]) == (1, 2)
    kinds = {k["kind"]: k for k in body["kinds"]}
    assert kinds["rate_limit"]["count"] == 4
    assert kinds["rate_limit"]["group"] == "Failed call"
    assert kinds["rate_limit"]["action"] == "Waits and tries again"
    assert kinds["truncated"]["label"] == "Reply cut off"
    assert kinds["browser"]["group"] == "Our side"
    assert kinds["something_new"]["label"] == "Something new"
    assert body["kinds"][0]["kind"] == "rate_limit"
    assert body["auto_fixes"] == [
        {
            "kind": "component_named",
            "label": "Component name filled in",
            "count": 4,
            "why": "The plan left out a component name",
        }
    ]


# ------------------------------------------------------------------ runs


@pytest.mark.parametrize(
    ("status", "states", "fields", "label", "tone"),
    [
        (RunStatus.QUEUED, {}, {}, "Waiting to start", "info"),
        (RunStatus.RUNNING, {}, {"progress": {"done": 2, "total": 4}}, "Running · 2 of 4", "info"),
        (RunStatus.CANCELLED, {}, {"cancel_requested": True}, "Stopped by lecturer", "warn"),
        (
            RunStatus.FAILED,
            {},
            {"error": "Monthly usage limit reached."},
            "Failed · limit reached",
            "error",
        ),
        (RunStatus.DONE, {"1": "fail", "2": "fail"}, {}, "Failed · 2 slides", "error"),
        (RunStatus.DONE, {"1": "review"}, {}, "Needs review · 1", "warn"),
        (RunStatus.DONE, {"1": "pass"}, {"summary": {"repairs": 1}}, "Passed after 1 repair", "ok"),
        (
            RunStatus.DONE,
            {"1": "pass"},
            {"summary": {"repairs": 2}},
            "Passed after 2 repairs",
            "ok",
        ),
        (RunStatus.DONE, {"1": "pass"}, {}, "Passed", "ok"),
    ],
)
def test_result_labels(
    status: RunStatus, states: dict[str, str], fields: dict[str, Any], label: str, tone: str
) -> None:
    item = run(uuid.uuid4(), str(uuid.uuid4()), status, states, **fields)
    assert result_of(item).label == label
    assert result_of(item).tone == tone


async def test_runs_list_filters_and_pages(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    other = bearer(await signup(client, "lina@mail.aub.edu", "Lina Haddad"))
    other_id = await me_id(client, other)
    course = await create_course(client, auth)
    other_course = await create_course(client, other)
    hash_tables = await add_project(session_factory, owner, course["id"], "Hash Tables")
    graphs = await add_project(
        session_factory, other_id, other_course["id"], "Graph Traversal", mode=ProjectMode.LESSON
    )
    async with session_factory() as session:
        for _ in range(23):
            session.add(run(hash_tables, owner, states={"1": "pass"}))
        session.add(run(graphs, other_id, states={"1": "fail"}, model="models/gemini-3.6-flash"))
        session.add(run(graphs, other_id, RunStatus.CANCELLED, pipeline_run_id="abc123def456"))
        await session.commit()

    first = (await client.get("/admin/runs", headers=admin)).json()
    assert first["total"] == 25
    assert len(first["items"]) == 20
    second = (await client.get("/admin/runs", params={"page": 2}, headers=admin)).json()
    assert len(second["items"]) == 5
    assert {o["label"] for o in first["lecturers"]} == {"Zahraa Salloum", "Lina Haddad"}
    assert {o["label"] for o in first["models"]} == {"Gemini 3.5 Flash Lite", "Gemini 3.6 Flash"}
    row = first["items"][0]
    assert row["seconds"] == 90.0
    assert row["cost_usd"] == "0.10"

    async def total(**params: str) -> int:
        response = await client.get("/admin/runs", params=params, headers=admin)
        assert response.status_code == 200, response.text
        value: int = response.json()["total"]
        return value

    assert await total(result="failed") == 1
    assert await total(result="stopped") == 1
    assert await total(result="passed") == 23
    assert await total(mode="lesson") == 2
    assert await total(owner=other_id) == 2
    assert await total(model="models/gemini-3.6-flash") == 1
    assert await total(q="graph") == 2
    assert await total(q="abc123") == 1
    assert await total(q="%") == 0
    assert await total(q="_") == 0
    users = await client.get("/admin/users", params={"q": "%"}, headers=admin)
    assert users.json()["total"] == 0
    last_month = (datetime.now(UTC).replace(day=1) - timedelta(days=2)).strftime("%Y-%m")
    assert await total(month=last_month) == 0
    bad = await client.get("/admin/runs", params={"result": "exploded"}, headers=admin)
    assert bad.status_code == 422


async def test_run_details_and_file(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """A real run of the copied pipeline with the mock model, then its admin page."""
    await finished_project(client, auth, session_factory, settings)
    listed = (await client.get("/admin/runs", headers=admin)).json()["items"]
    assert len(listed) == 1
    run_id = listed[0]["id"]

    detail = await client.get(f"/admin/runs/{run_id}", headers=admin)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["owner_email"] == "zahraa@mail.aub.edu"
    assert body["result"]["tone"] in ("ok", "warn")
    assert body["has_file"] is True
    assert body["attempts"], body
    first = body["attempts"][0]
    assert first["step"] == "Write"
    assert first["part"].startswith("Slide")
    assert first["result"]["label"]

    download = await client.get(f"/admin/runs/{run_id}/file", headers=admin)
    assert download.status_code == 200
    assert "attachment" in download.headers["content-disposition"]
    assert download.headers["content-type"].startswith("application/json")
    assert "no-store" in download.headers["cache-control"]
    assert json.loads(download.content)["id"] == body["short_id"]

    missing = await client.get(f"/admin/runs/{uuid.uuid4()}", headers=admin)
    assert missing.status_code == 404


async def test_run_without_a_pipeline_file(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    course = await create_course(client, auth)
    project = await add_project(session_factory, owner, course["id"], "P")
    async with session_factory() as session:
        # An id the pipeline would never make, so nothing outside the runs folder is opened.
        item = run(project, owner, pipeline_run_id="../../etc")
        session.add(item)
        await session.commit()
        run_id = item.id
    body = (await client.get(f"/admin/runs/{run_id}", headers=admin)).json()
    assert body["has_file"] is False
    assert body["attempts"] == []
    response = await client.get(f"/admin/runs/{run_id}/file", headers=admin)
    assert response.status_code == 404


# ------------------------------------------------------------------ users and models


async def test_users_page_and_changes(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    await create_course(client, auth, code="CMPS 211")
    await create_course(client, auth, code="CMPS 200")
    async with session_factory() as session:
        session.add(
            UsageEvent(
                user_id=uuid.UUID(owner), kind=UsageKind.RUN, model="m", cost_usd=Decimal("20")
            )
        )
        await session.commit()

    page = (await client.get("/admin/users", headers=admin)).json()
    assert page["total"] == 2
    row = next(r for r in page["items"] if r["id"] == owner)
    assert row["courses"] == ["CMPS 200", "CMPS 211"]
    assert (row["spent_usd"], row["limit_usd"]) == ("20.00", "20.00")
    assert row["limit_reached"] is True
    assert row["own_limit"] is False
    assert row["pipeline_model"] is None
    found = (await client.get("/admin/users", params={"q": "ZAHRAA"}, headers=admin)).json()
    assert [r["id"] for r in found["items"]] == [owner]

    raised = await client.patch(
        f"/admin/users/{owner}",
        json={"monthly_limit_usd": "30", "pipeline_model": "mock-model"},
        headers=admin,
    )
    assert raised.status_code == 200, raised.text
    assert raised.json()["limit_usd"] == "30.00"
    assert raised.json()["limit_reached"] is False
    assert raised.json()["own_limit"] is True
    assert raised.json()["pipeline_model"] == "mock-model"

    # Only the fields sent change.
    kept = await client.patch(
        f"/admin/users/{owner}", json={"monthly_limit_usd": None}, headers=admin
    )
    assert kept.json()["pipeline_model"] == "mock-model"
    assert kept.json()["own_limit"] is False


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"pipeline_model": "models/gpt-everything"}, 400),
        ({"monthly_limit_usd": "0"}, 422),
        ({"monthly_limit_usd": "-5"}, 422),
        ({"monthly_limit_usd": "10001"}, 422),
        ({"monthly_limit_usd": "12.345"}, 422),
        ({"role": "owner"}, 422),
        ({"role": None}, 422),
        ({"pipeline_model": "mock\x00model"}, 422),
    ],
)
async def test_user_changes_are_validated(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    body: dict[str, Any],
    status: int,
) -> None:
    owner = await me_id(client, auth)
    response = await client.patch(f"/admin/users/{owner}", json=body, headers=admin)
    assert response.status_code == status, response.text
    assert (await client.get("/me", headers=auth)).json()["role"] == "lecturer"


async def test_role_changes(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner = await me_id(client, auth)
    admin_id = await me_id(client, admin)

    promoted = await client.patch(f"/admin/users/{owner}", json={"role": "admin"}, headers=admin)
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "admin"
    # Gaining rights keeps the session: the new admin can open the admin pages at once.
    assert (await client.get("/admin/users", headers=auth)).status_code == 200

    # Once an admin, always an admin: not by another admin, not by themselves.
    for target, headers in [(admin_id, auth), (owner, admin), (admin_id, admin)]:
        refused = await client.patch(
            f"/admin/users/{target}", json={"role": "lecturer"}, headers=headers
        )
        assert refused.status_code == 409, refused.text
        assert refused.json()["code"] == "admin_stays"
    assert (await client.get("/admin/users", headers=admin)).status_code == 200

    # Sending the role a person already has changes nothing.
    same = await client.patch(f"/admin/users/{owner}", json={"role": "admin"}, headers=admin)
    assert same.status_code == 200, same.text
    async with session_factory() as session:
        for user_id in (owner, admin_id):
            user = await session.get(User, uuid.UUID(user_id))
            assert user is not None
            assert user.role is Role.ADMIN


async def test_unknown_user(client: httpx.AsyncClient, admin: dict[str, str]) -> None:
    response = await client.patch(
        f"/admin/users/{uuid.uuid4()}", json={"monthly_limit_usd": "5"}, headers=admin
    )
    assert response.status_code == 404


async def test_model_settings(client: httpx.AsyncClient, admin: dict[str, str]) -> None:
    body = (await client.get("/admin/settings", headers=admin)).json()
    assert body["provider"] == "mock"
    assert [m["id"] for m in body["models"]] == ["mock-model"]
    assert body["models"][0]["recommended"] is True
    assert body["pipeline_model"] == "mock-model"
    assert body["image_model"] == "mock-image"
    assert body["monthly_limit_usd"] == "20.00"

    for bad, status in (
        ({"pipeline_model": "models/gemini-3.6-flash"}, 400),  # not this provider's model
        ({"image_model": "gemini-3-pro-image"}, 400),
        ({"monthly_limit_usd": "0"}, 422),
        ({"extra": 1}, 422),
    ):
        payload = {
            "pipeline_model": "mock-model",
            "image_model": "mock-image",
            "monthly_limit_usd": "20",
            **bad,
        }
        response = await client.patch("/admin/settings", json=payload, headers=admin)
        assert response.status_code == status, (bad, response.text)

    saved = await client.patch(
        "/admin/settings",
        json={
            "pipeline_model": "mock-model",
            "image_model": "mock-image",
            "monthly_limit_usd": "40",
        },
        headers=admin,
    )
    assert saved.status_code == 200
    assert saved.json()["monthly_limit_usd"] == "40.00"
    again = (await client.get("/admin/settings", headers=admin)).json()
    assert again["monthly_limit_usd"] == "40.00"


async def test_a_model_the_provider_dropped_is_not_sent(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    admin: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A stored model id that is no longer listed falls back to the default."""
    from app.models import User
    from app.services.model_service import ModelService

    owner = await me_id(client, auth)
    async with session_factory() as session:
        user = await session.get(User, uuid.UUID(owner))
        assert user is not None
        user.pipeline_model = "models/gone-model"
        await session.commit()
        settings = client._transport.app.state.settings  # type: ignore[attr-defined]
        assert await ModelService(session, settings).run_model(user) == "mock-model"


@pytest.mark.parametrize(
    ("attempt", "label", "tone"),
    [
        ({"errors": ["rate_limit"], "checks": {}}, "Rate limit", "error"),
        (
            {"errors": ["missing_fields"], "checks": {"lost_text": "warn"}},
            "Section without its slides",
            "warn",
        ),
        ({"errors": ["bad_json"], "checks": {"format": "fail"}}, "Failed: Format", "error"),
        ({"checks": {"a": "fail", "b": "fail"}}, "Failed: A and 1 more", "error"),
        (
            {"note": "Worse than the earlier version, so the earlier one was kept."},
            "Worse, earlier version kept",
            "warn",
        ),
        ({"checks": {"a": "warn"}}, "Passed with warnings", "warn"),
        ({"checks": {"a": "pass"}}, "All checks pass", "ok"),
    ],
)
def test_attempt_results(attempt: dict[str, Any], label: str, tone: str) -> None:
    """A page that passed never shows a red attempt; a failed call or check always does."""
    from app.services.admin_service import _attempt_result

    result = _attempt_result(attempt, {"format": "Format", "a": "A", "b": "B"})
    assert (result.label, result.tone) == (label, tone)
