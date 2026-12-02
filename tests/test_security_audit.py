"""Consolidated security audit through the API (assessment criterion 10, 2 December 2026).

Every route the app serves is found from the app itself, so a route added later is audited too.
Two lecturers sign up; the owner has a course, a deck, a video project and its run.
Then, for every route:

* an anonymous caller (no token, no cookie) is refused, except on the public routes listed below;
* the other lecturer is refused on every route that names the owner's course, deck, project,
  run or user, and on every admin route;
* after all of that, the owner's rows and files are byte for byte unchanged;
* and the owner's own legitimate actions still work.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    Course,
    Deck,
    DeckKind,
    Project,
    ProjectMode,
    ProjectStatus,
    Run,
    RunStatus,
    User,
)
from tests.conftest import add_project, bearer, create_course, me_id, signup

# Set to a path to write the audit table there (docs/SECURITY_AUDIT.md).
REPORT = "SECURITY_AUDIT_REPORT"

# Public by design: the service's health, signing in and up, password reset, and the colour
# helpers the sign-up wizard uses before an account exists. Anything else needs a signed in
# lecturer.
PUBLIC = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/signup"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/forgot-password"),
    ("POST", "/api/v1/auth/reset-password"),
    # The example lecture of a built-in or published template, for the preview frame: fixed
    # content, four colours checked as hex, served sandboxed (templates.lesson_page). It holds
    # nobody's work.
    ("GET", "/api/v1/templates/lesson/{template_id}/page"),
}
DOCS = {"/api/v1/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
# A route naming one of these is about someone's own work: the other lecturer must never reach it.
OWNED = ("project_id", "course_id", "deck_id", "run_id", "user_id", "draft_id")
REFUSED = {401, 403, 404, 405, 422}


def routes(app: FastAPI) -> list[tuple[str, str, bool]]:
    """(method, path, shown in the API docs) for every route, through included routers."""

    def walk(items: list[Any], prefix: str = ""):
        for item in items:
            if hasattr(item, "original_router"):
                yield from walk(
                    item.original_router.routes, prefix + (item.include_context.prefix or "")
                )
            elif hasattr(item, "methods") and getattr(item, "endpoint", None):
                for method in sorted(item.methods - {"HEAD"}):
                    yield method, prefix + item.path, bool(getattr(item, "include_in_schema", True))

    return sorted(set(walk(app.routes)), key=lambda row: (row[1], row[0]))


def fill(path: str, ids: dict[str, str]) -> str:
    return re.sub(r"{(\w+)(?::\w+)?}", lambda m: ids.get(m.group(1), "1"), path)


async def owner_world(
    client: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession], storage: Path
) -> dict[str, Any]:
    """The owner's account and work: a course, a deck, a video project with a finished run."""
    owner = bearer(await signup(client, email="owner@mail.aub.edu", name="Owner Lecturer"))
    owner_id = await me_id(client, owner)
    course = await create_course(client, owner)
    storage_id = uuid.uuid4().hex[:12]
    run_dir = uuid.uuid4().hex[:12]
    async with factory() as session:
        deck = Deck(
            owner_id=uuid.UUID(owner_id),
            storage_id=storage_id,
            original_name="private.pdf",
            kind=DeckKind.PDF,
            size_bytes=10,
            slide_count=1,
            slides=[{"number": 1, "title": "Private"}],
            warnings=[],
            suggested_colors=[],
        )
        session.add(deck)
        await session.commit()
        deck_id = deck.id
    project_id = await add_project(
        factory, owner_id, course["id"], "Private lecture", ProjectStatus.READY, ProjectMode.VIDEO
    )
    async with factory() as session:
        project = await session.get(Project, project_id)
        project.deck_id = deck_id
        run = Run(
            project_id=project_id,
            owner_id=uuid.UUID(owner_id),
            status=RunStatus.DONE,
            request={},
            pipeline_run_id=run_dir,
        )
        session.add(run)
        await session.commit()
        run_id = run.id
    (storage / "decks" / storage_id).mkdir(parents=True)
    (storage / "decks" / storage_id / "deck.json").write_text(
        '{"secret": "deck"}', encoding="utf-8"
    )
    chapter = storage / "runs" / run_dir / "chapters" / "ch01"
    chapter.mkdir(parents=True)
    (storage / "runs" / run_dir / "run.json").write_text(
        json.dumps({"id": run_dir, "status": "done"}), encoding="utf-8"
    )
    (chapter / "video.html").write_text("<p>private video</p>", encoding="utf-8")
    (chapter / "video.mp4").write_bytes(b"private mp4")
    return {
        "headers": owner,
        "ids": {
            "project_id": str(project_id),
            "course_id": course["id"],
            "deck_id": str(deck_id),
            "run_id": str(run_id),
            "user_id": owner_id,
            "draft_id": str(uuid.uuid4()),
            "number": "1",
            "slide": "1",
            "screen": "1",
            "name": "index.html",
            "figure_id": "s1f1",
            "version": "1",
            "key": "s1",
            "text_id": "t1",
            "item_id": "i1",
            "decision": "approve",
            "kind": "mp4",
            "template_id": "classic",
        },
    }


async def snapshot(
    factory: async_sessionmaker[AsyncSession], storage: Path, owner_id: str
) -> dict[str, Any]:
    """The owner's rows and a fingerprint of every stored file."""
    owner = uuid.UUID(owner_id)
    rows = []
    async with factory() as session:
        for model, column in (
            (User, User.id),
            (Course, Course.owner_id),
            (Deck, Deck.owner_id),
            (Project, Project.owner_id),
            (Run, Run.owner_id),
        ):
            for row in (await session.execute(select(model).where(column == owner))).scalars():
                rows.append(
                    {key: str(value) for key, value in vars(row).items() if not key.startswith("_")}
                )
    files = sorted(
        (str(path.relative_to(storage)), hashlib.sha256(path.read_bytes()).hexdigest())
        for folder in ("decks", "runs")
        for path in (storage / folder).rglob("*")
        if path.is_file()
    )
    return {"rows": sorted(rows, key=lambda row: json.dumps(row, sort_keys=True)), "files": files}


async def audit(
    app: FastAPI,
    client: httpx.AsyncClient,
    factory: async_sessionmaker[AsyncSession],
    storage: Path,
) -> dict[str, Any]:
    world = await owner_world(client, factory, storage)
    ids = world["ids"]
    before = await snapshot(factory, storage, ids["user_id"])
    client.cookies.clear()
    other = bearer(await signup(client, email="other@mail.aub.edu", name="Other Lecturer"))
    table = []
    for method, path, shown in routes(app):
        if path in DOCS:
            continue
        url = fill(path, ids).removeprefix("/api/v1")
        client.cookies.clear()
        anonymous = (
            await client.request(
                method, url, json={} if method in ("POST", "PUT", "PATCH") else None
            )
        ).status_code
        owned = any(f"{{{name}}}" in path for name in OWNED) or path.startswith("/api/v1/admin")
        other_status = None
        if owned:
            other_status = (
                await client.request(
                    method,
                    url,
                    headers=other,
                    json={} if method in ("POST", "PUT", "PATCH") else None,
                )
            ).status_code
        table.append(
            {
                "method": method,
                "path": path,
                "documented": shown,
                "anonymous": anonymous,
                "other": other_status,
                "public": (method, path) in PUBLIC,
            }
        )
    client.cookies.clear()
    after = await snapshot(factory, storage, ids["user_id"])
    return {"table": table, "before": before, "after": after, "world": world, "other": other}


@pytest.fixture
def storage(pipeline_storage: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return pipeline_storage


async def test_every_route_refuses_strangers_and_other_lecturers(
    app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    storage: Path,
) -> None:
    result = await audit(app, client, session_factory, storage)
    table = result["table"]
    assert len(table) > 100  # every route, not a sample
    open_to_anyone = [
        (r["method"], r["path"], r["anonymous"])
        for r in table
        if not r["public"] and r["anonymous"] not in REFUSED
    ]
    assert open_to_anyone == [], open_to_anyone
    leaked = [
        (r["method"], r["path"], r["other"])
        for r in table
        if r["other"] is not None and r["other"] not in REFUSED
    ]
    assert leaked == [], leaked
    assert (
        sum(1 for r in table if r["other"] is not None) > 60
    )  # the owner-scoped routes were all tried
    assert result["before"] == result["after"], (
        "a refused request changed the owner's rows or files"
    )
    if path := os.environ.get(REPORT):
        write_report(Path(path), table, result["before"] == result["after"])


def write_report(path: Path, table: list[dict[str, Any]], unchanged: bool) -> None:
    """The audit as a Markdown table: per route, what a stranger and the other lecturer got."""
    owned = [r for r in table if r["other"] is not None]
    lines = [
        "# Security audit: every API route",
        "",
        "Written by `tests/test_security_audit.py` (set "
        "SECURITY_AUDIT_REPORT=docs/SECURITY_AUDIT.md and run it). Two lecturers sign up; the "
        "owner has a course, a deck, a video project and a finished run with files. Every route "
        "the app serves is called by an anonymous caller and, on routes naming the owner's "
        "work or an admin route, by the other lecturer.",
        "",
        f"- Routes audited: {len(table)}; public by design: {sum(r['public'] for r in table)}.",
        f"- Anonymous caller refused on every other route: "
        f"{all(r['public'] or r['anonymous'] in REFUSED for r in table)}.",
        f"- Owner-scoped or admin routes tried by the other lecturer: {len(owned)}; all refused: "
        f"{all(r['other'] in REFUSED for r in owned)}.",
        f"- Owner's database rows and stored files unchanged afterwards: {unchanged}.",
        "",
        "| Method | Route | Public | Anonymous | Other lecturer |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for r in table:
        other = "" if r["other"] is None else r["other"]
        lines.append(
            f"| {r['method']} | `{r['path']}` | {'yes' if r['public'] else ''} | "
            f"{r['anonymous']} | {other} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def test_the_owner_can_still_do_their_own_work_after_the_audit(
    app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    storage: Path,
) -> None:
    result = await audit(app, client, session_factory, storage)
    owner, ids = result["world"]["headers"], result["world"]["ids"]
    assert (await client.get(f"/courses/{ids['course_id']}", headers=owner)).status_code == 200
    assert (await client.get(f"/projects/{ids['project_id']}", headers=owner)).status_code == 200
    renamed = await client.patch(
        f"/projects/{ids['project_id']}", json={"title": "Renamed by its owner"}, headers=owner
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed by its owner"
    listed = (await client.get("/projects", headers=owner)).json()
    assert listed["total"] == 1
    # The other lecturer's own lists show none of it.
    other = result["other"]
    assert (await client.get("/projects", headers=other)).json()["total"] == 0
    assert (await client.get("/search?q=Private", headers=other)).json()["projects"] == []
