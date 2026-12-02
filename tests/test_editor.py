"""The editor: review, page links, delete and undo, change through a prompt, downloads.

Every test runs the real copied pipeline with the offline mock model, so edits and checks
are the lab's own code, end to end.
"""

import os
import uuid
from pathlib import Path
from typing import Any

import httpx
import pymupdf
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.security import create_previews_token
from app.models import Run
from app.services.pipeline_runner import LabPipeline
from app.worker import Worker
from tests.conftest import bearer, create_course, signup
from tests.test_wizard import make_pdf, upload, wizard_body

TITLES = ["Sorting", "Insertion sort", "Merge sort"]


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


async def finished_project(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    mode: str = "slides",
) -> str:
    course = await create_course(client, headers)
    deck = (await upload(client, headers, make_pdf(TITLES))).json()
    body = wizard_body(course["id"], deck["id"], mode=mode, slides=[1, 2, 3])
    created = (await client.post("/projects", json=body, headers=headers)).json()
    fast = settings.model_copy(update={"worker_poll_seconds": 0.2})
    await Worker(factory, fast, LabPipeline()).run_once()
    project_id: str = created["project"]["id"]
    return project_id


async def view(client: httpx.AsyncClient, headers: dict[str, str], pid: str) -> dict[str, Any]:
    response = await client.get(f"/projects/{pid}/editor", headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_the_editor_lists_slides_with_checks(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    editor = await view(client, auth, pid)
    assert editor["mode"] == "slides"
    assert [i["number"] for i in editor["items"]] == [1, 2, 3]
    assert [i["title"] for i in editor["items"]] == TITLES
    assert all(i["checks"] for i in editor["items"])
    assert {c["name"] for c in editor["items"][0]["checks"]} >= {"colors", "lost_text"}
    assert editor["can_undo"] is False
    assert editor["patch"] is None
    assert len(editor["page_token"]) > 20


async def test_no_editor_before_the_run_finishes(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(TITLES))).json()
    created = (
        await client.post("/projects", json=wizard_body(course["id"], deck["id"]), headers=auth)
    ).json()
    response = await client.get(f"/projects/{created['project']['id']}/editor", headers=auth)
    assert response.json()["code"] == "result_not_ready"


async def test_pages_open_only_with_a_page_token_for_that_project(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    token = (await view(client, auth, pid))["page_token"]

    page = await client.get(f"/projects/{pid}/pages/slide-1", params={"token": token})
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    csp = page.headers["content-security-policy"]
    assert "sandbox allow-scripts" in csp
    assert "allow-same-origin" not in csp
    assert "default-src 'none'" in csp
    assert page.headers["x-frame-options"] == "SAMEORIGIN"
    assert "Sorting" in page.text

    image = await client.get(f"/projects/{pid}/originals/1", params={"token": token})
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"

    # No token, a forged token, a bad page name, a path trick.
    assert (await client.get(f"/projects/{pid}/pages/slide-1")).status_code == 422
    forged = await client.get(f"/projects/{pid}/pages/slide-1", params={"token": "x" * 40})
    assert forged.status_code == 401
    for name in ("../run.json", "slide-1.html", "run", "s1_r1"):
        bad = await client.get(f"/projects/{pid}/pages/{name}", params={"token": token})
        assert bad.status_code == 404, name

    # The access token is not a page token, and a page token is not an access token.
    access = auth["Authorization"].split()[1]
    assert (
        await client.get(f"/projects/{pid}/pages/slide-1", params={"token": access})
    ).status_code == 401
    as_bearer = await client.get(
        f"/projects/{pid}/editor", headers={"Authorization": f"Bearer {token}"}
    )
    assert as_bearer.status_code == 401


async def test_suggested_look_is_a_protected_read_only_preview(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.editor import SlideLookSuggestion
    from app.services import editor_look

    pid = await finished_project(client, auth, session_factory, settings)
    look = SlideLookSuggestion(
        template_id="classic",
        template_name="Classic",
        font="Inter",
        colors=["#112D4E", "#9DBAD7", "#172538", "#FFFFFF"],
        reason="An easier look for figures.",
    )
    monkeypatch.setattr(editor_look, "suggest", lambda *args: look)
    editor = await view(client, auth, pid)
    assert editor["suggested_look"]["template_id"] == "classic"
    token = editor["page_token"]
    original = f"/projects/{pid}/pages/slide-1"
    recommended = f"/projects/{pid}/pages/look-slide-1"
    before = await client.get(original, params={"token": token})
    page = await client.get(recommended, params={"token": token})
    assert page.status_code == 200
    assert "Sorting" in page.text
    assert "sandbox allow-scripts" in page.headers["content-security-policy"]
    assert (await client.get(recommended, params={"token": "x" * 40})).status_code == 401
    assert (await client.get(original, params={"token": token})).content == before.content
    assert (await view(client, auth, pid))["edit_count"] == editor["edit_count"]


async def test_page_tokens_do_not_open_other_projects(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    mine = await finished_project(client, auth, session_factory, settings)
    client.cookies.clear()
    other = bearer(await signup(client, email="razan@mail.aub.edu", name="Razan"))
    theirs = await finished_project(client, other, session_factory, settings)
    their_token = (await view(client, other, theirs))["page_token"]
    response = await client.get(f"/projects/{mine}/pages/slide-1", params={"token": their_token})
    assert response.status_code == 401
    assert (await client.get(f"/projects/{mine}/editor", headers=other)).status_code == 404


async def test_delete_and_undo_rebuild_and_recheck(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    deleted = await client.post(
        f"/projects/{pid}/editor/edits", json={"action": "delete_slide", "slide": 2}, headers=auth
    )
    assert deleted.status_code == 200, deleted.text
    items = deleted.json()["items"]
    assert [i["deleted"] for i in items] == [False, True, False]
    assert [i["number"] for i in items if not i["deleted"]] == [1, 2]  # renumbered
    assert deleted.json()["can_undo"] is True
    project = (await client.get(f"/projects/{pid}", headers=auth)).json()
    assert project["slide_count"] == 2

    undone = await client.post(f"/projects/{pid}/editor/undo", headers=auth)
    assert [i["deleted"] for i in undone.json()["items"]] == [False, False, False]
    nothing = await client.post(f"/projects/{pid}/editor/undo", headers=auth)
    assert nothing.json()["code"] == "edit_rejected"

    wrong = await client.post(
        f"/projects/{pid}/editor/edits",
        json={"action": "delete_section", "section": "s1"},
        headers=auth,
    )
    assert wrong.json()["code"] == "edit_rejected"


async def test_change_through_a_prompt_needs_acceptance(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    preview = await client.post(
        f"/projects/{pid}/editor/patch",
        json={"prompt": "Make the step titles shorter", "slide": 2},
        headers=auth,
    )
    assert preview.status_code == 200, preview.text
    patch = preview.json()["patch"]
    assert patch["prompt"] == "Make the step titles shorter"
    assert patch["target"] == "2"
    token = preview.json()["page_token"]
    assert (
        await client.get(f"/projects/{pid}/pages/patch-before", params={"token": token})
    ).status_code == 200

    rejected = await client.post(f"/projects/{pid}/editor/patch/reject", headers=auth)
    assert rejected.json()["patch"] is None
    assert rejected.json()["edit_count"] == 0

    await client.post(
        f"/projects/{pid}/editor/patch",
        json={"prompt": "Use two columns", "slide": 1},
        headers=auth,
    )
    accepted = await client.post(f"/projects/{pid}/editor/patch/accept", headers=auth)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["patch"] is None
    assert accepted.json()["edit_count"] == 1
    assert accepted.json()["can_undo"] is True

    nothing = await client.post(f"/projects/{pid}/editor/patch/accept", headers=auth)
    assert nothing.json()["code"] == "edit_rejected"


async def test_prompt_validation(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    for body in (
        {"prompt": "", "slide": 1},
        {"prompt": "x" * 501, "slide": 1},
        {"prompt": "ok then"},
    ):
        response = await client.post(f"/projects/{pid}/editor/patch", json=body, headers=auth)
        assert response.status_code in (400, 422), body


async def test_downloads(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    pdf = await client.get(f"/projects/{pid}/editor/download", params={"kind": "pdf"}, headers=auth)
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF")
    assert "attachment" in pdf.headers["content-disposition"]
    pptx = await client.get(
        f"/projects/{pid}/editor/download", params={"kind": "pptx"}, headers=auth
    )
    assert pptx.content.startswith(b"PK")
    one = await client.get(
        f"/projects/{pid}/editor/download", params={"kind": "slide_pdf", "slide": 2}, headers=auth
    )
    assert one.content.startswith(b"%PDF")
    html = await client.get(
        f"/projects/{pid}/editor/download", params={"kind": "html"}, headers=auth
    )
    assert html.json()["code"] == "edit_rejected"  # slides download as PDF or PowerPoint


@pytest.mark.parametrize("mode", ["slides", "pdf_slides"])
async def test_native_smartart_download_from_slide_editors(
    mode: str,
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    from io import BytesIO

    from pptx import Presentation

    from app.services.editor_service import run_folder
    from pipeline import smartart
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec, Theme

    pid = await finished_project(client, auth, session_factory, settings, mode=mode)
    async with session_factory() as db:
        stored = (
            await db.execute(select(Run).where(Run.project_id == uuid.UUID(pid)))
        ).scalar_one()
    assert stored.pipeline_run_id
    spec = SlideSpec(
        layout="process",
        title="Sorting",
        items=[
            {"text": "Collect values"},
            {"text": "Compare neighbors"},
            {"text": "Return sorted values"},
        ],
    )
    page = run_folder(str(stored.pipeline_run_id)) / "s1_r1.html"
    page.write_text(render_slide(spec, Theme(), 1, 3, 1.0, 16, {}), encoding="utf-8")
    response = await client.get(
        f"/projects/{pid}/editor/download",
        headers=auth,
        params={"kind": "pptx", "profile": "native_powerpoint"},
    )
    assert response.status_code == 200, response.text
    output = Presentation(BytesIO(response.content))
    _, diagram = next(smartart.diagrams(output.slides[0].shapes))
    assert [n.paragraphs[0] for n in diagram.nodes] == [
        "Collect values",
        "Compare neighbors",
        "Return sorted values",
    ]


async def test_the_aub_template_download(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """A finished run downloads in the AUB template with the lecturer's own details."""
    import io

    from pptx import Presentation

    pid = await finished_project(client, auth, session_factory, settings)
    response = await client.get(
        f"/projects/{pid}/editor/download", params={"kind": "pptx_template"}, headers=auth
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"].count(".pptx") == 1
    deck = Presentation(io.BytesIO(response.content))
    assert len(deck.slides) >= 2
    names = {slide.slide_layout.name for slide in deck.slides}
    assert names <= {layout.name for layout in deck.slide_layouts}
    cover = " ".join(
        shape.text_frame.text for shape in deck.slides[0].shapes if shape.has_text_frame
    )
    me = (await client.get("/me", headers=auth)).json()
    assert me["full_name"] in cover  # the lecturer's name is on the cover
    footers = {
        shape.text_frame.text
        for slide in list(deck.slides)[1:]
        for shape in slide.placeholders
        if shape.placeholder_format.idx == 11
    }
    assert len(footers) == 1
    assert all(footers)


async def test_the_lecture_editor(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings, mode="lesson")
    editor = await view(client, auth, pid)
    assert editor["mode"] == "lesson"
    assert editor["page_checks"]
    screens = editor["items"]
    assert screens
    assert all(s["key"].startswith("s") for s in screens)
    token = editor["page_token"]
    first = screens[0]["key"]
    screen = await client.get(f"/projects/{pid}/pages/screen-{first}", params={"token": token})
    assert screen.status_code == 200
    whole = await client.get(f"/projects/{pid}/pages/lesson", params={"token": token})
    assert whole.status_code == 200

    html = await client.get(
        f"/projects/{pid}/editor/download", params={"kind": "html"}, headers=auth
    )
    assert html.status_code == 200
    assert b"<html" in html.content.lower()

    if len(screens) > 1:
        deleted = await client.post(
            f"/projects/{pid}/editor/edits",
            json={"action": "delete_section", "section": screens[-1]["key"]},
            headers=auth,
        )
        assert deleted.status_code in (200, 400), deleted.text
    preview = await client.post(
        f"/projects/{pid}/editor/patch",
        json={"prompt": "Use cards", "section": first},
        headers=auth,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["patch"]["target"] == first


async def test_slide_list_pictures_of_the_new_slides(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    from pipeline import pipeline

    pid = await finished_project(client, auth, session_factory, settings)
    editor = await view(client, auth, pid)
    token = editor["page_token"]
    first = editor["items"][0]

    async with session_factory() as db:
        run = (await db.execute(select(Run).where(Run.project_id == uuid.UUID(pid)))).scalar_one()
        folder = Path(pipeline._run_dir(str(run.pipeline_run_id)))
    shot = folder / "s1_r1.png"
    if not first["picture"]:
        # No browser in this test run, so no picture was taken: give slide 1 one.
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 1280, 720), False)  # type: ignore[no-untyped-call]
        pixmap.set_rect(pixmap.irect, (200, 30, 60))  # type: ignore[no-untyped-call]
        shot.write_bytes(pixmap.tobytes("png"))  # type: ignore[no-untyped-call]
        state = pipeline.get_run(str(run.pipeline_run_id))
        state["results"][0]["has_screenshot"] = True
        pipeline._save(state)
        if state["id"] in pipeline.RUNS:
            pipeline.RUNS[state["id"]] = state
        first = (await view(client, auth, pid))["items"][0]
    assert first["picture"]

    url = f"/projects/{pid}/pictures/1"
    small = await client.get(url, params={"token": token, "v": first["picture"]})
    assert small.status_code == 200
    assert small.headers["content-type"] == "image/jpeg"
    assert pymupdf.Pixmap(small.content).width < 800  # type: ignore[no-untyped-call]

    # An edit writes a new picture: the version changes and a new small picture is made.
    old = first["picture"]
    shot.write_bytes(shot.read_bytes())
    os.utime(shot, ns=(shot.stat().st_atime_ns, shot.stat().st_mtime_ns + 10_000_000))
    assert (await view(client, auth, pid))["items"][0]["picture"] != old
    assert (await client.get(url, params={"token": token})).status_code == 200

    # Only with this project's page token.
    assert (await client.get(url, params={"token": "x" * 40})).status_code == 401
    missing = await client.get(f"/projects/{pid}/pictures/9", params={"token": token})
    assert missing.status_code == 404


async def test_edit_text_of_a_slide_and_a_screen(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    slide = (await view(client, auth, pid))["items"][1]
    assert slide["texts"][0]["label"] == "Title"
    assert slide["texts"][0]["was"] is None
    body = {"slide": int(slide["key"]), "fields": {"title": "Insertion sort, step by step"}}

    fits = await client.post(f"/projects/{pid}/editor/text/check", json=body, headers=auth)
    assert fits.status_code == 200, fits.text
    assert set(fits.json()) == {"fits", "shrunk", "summary"}
    assert (await view(client, auth, pid))["can_undo"] is False  # the check saves nothing

    saved = await client.post(f"/projects/{pid}/editor/text", json=body, headers=auth)
    assert saved.status_code == 200, saved.text
    item = saved.json()["items"][1]
    title = item["texts"][0]
    assert (title["value"], title["was"]) == (
        "Insertion sort, step by step",
        slide["texts"][0]["value"],
    )
    mine = next(c for c in item["checks"] if c["name"] == "your_text")
    assert mine["status"] == "pass"
    assert "Title was changed by you" in mine["summary"]
    assert saved.json()["can_undo"] is True

    for wrong in (
        {"fields": {"title": "x"}},  # no slide named
        {"slide": int(slide["key"]), "fields": {"figures.0": "x"}},
        {"section": "s1", "fields": {"title": "x"}},
    ):
        response = await client.post(f"/projects/{pid}/editor/text", json=wrong, headers=auth)
        assert response.status_code in (400, 422), response.text


async def test_edit_text_of_a_screen(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    lesson = await finished_project(client, auth, session_factory, settings, mode="lesson")
    screen = (await view(client, auth, lesson))["items"][0]
    path, value = screen["texts"][0]["path"], screen["texts"][0]["value"]
    saved = await client.post(
        f"/projects/{lesson}/editor/text",
        json={"section": screen["key"], "fields": {path: value + " again"}},
        headers=auth,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["items"][0]["texts"][0]["was"] == value


async def test_project_cards_get_a_picture_of_the_first_slide(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    pid = await finished_project(client, auth, session_factory, settings)
    listed = (await client.get("/projects", headers=auth)).json()["items"]
    token = next(p for p in listed if p["id"] == pid)["preview_token"]
    assert token

    picture = await client.get(f"/projects/{pid}/preview", params={"token": token})
    assert picture.status_code == 200, picture.text
    assert picture.headers["content-type"] == "image/jpeg"
    # Search results carry the same token.
    found = (await client.get("/search", params={"q": "Introduction"}, headers=auth)).json()
    assert all(p["preview_token"] for p in found["projects"])

    # The first slide deleted: the card shows the next one.
    await client.post(
        f"/projects/{pid}/editor/edits", json={"action": "delete_slide", "slide": 1}, headers=auth
    )
    assert (
        await client.get(f"/projects/{pid}/preview", params={"token": token})
    ).status_code == 200

    # Another lecturer's token, a page token or a forged one opens nothing.
    other = bearer(await signup(client, email="razan@mail.aub.edu", name="Razan"))
    theirs = (await client.get("/projects", headers=other)).json()
    other_token = create_previews_token(settings, uuid.uuid4())
    assert (
        await client.get(f"/projects/{pid}/preview", params={"token": other_token})
    ).status_code == 404
    page_token = (await view(client, auth, pid))["page_token"]
    assert (
        await client.get(f"/projects/{pid}/preview", params={"token": page_token})
    ).status_code == 401
    assert theirs["items"] == []  # and they do not see the project at all


async def test_a_project_still_being_made_has_no_picture(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(TITLES))).json()
    await client.post("/projects", json=wizard_body(course["id"], deck["id"]), headers=auth)
    listed = (await client.get("/projects", headers=auth)).json()["items"]
    assert listed[0]["status"] == "processing"
    assert listed[0]["preview_token"] is None


async def test_two_tabs_saving_the_same_text_do_not_undo_each_other(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    # FAILURE_TESTS case 35, row 364: two tabs saved the first bullet of a slide 11 seconds apart
    # and the later save replaced the first without a word. Each save now says what the field
    # showed.
    pid = await finished_project(client, auth, session_factory, settings)
    slide = (await view(client, auth, pid))["items"][1]
    title = slide["texts"][0]
    url = f"/projects/{pid}/editor/text"
    first = {
        "slide": int(slide["key"]),
        "fields": {title["path"]: "Saved in the first tab"},
        "was": {title["path"]: title["value"]},
    }
    assert (await client.post(url, json=first, headers=auth)).status_code == 200

    # The second tab still shows the old title.
    second = {**first, "fields": {title["path"]: "Saved in the second tab"}}
    refused = await client.post(url, json=second, headers=auth)
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "changed_elsewhere"
    assert "Saved in the first tab" in refused.json()["detail"]
    assert "Reload" in refused.json()["detail"]
    check = await client.post(f"{url}/check", json=second, headers=auth)
    assert check.status_code == 409  # the fit check says so first
    shown = (await view(client, auth, pid))["items"][1]["texts"][0]["value"]
    assert shown == "Saved in the first tab"  # the first save was kept

    # Reloaded, the second tab sees the first tab's words and may change them.
    again = {**second, "was": {title["path"]: "Saved in the first tab"}}
    assert (await client.post(url, json=again, headers=auth)).status_code == 200
    # An editor that sends no "was" saves as before.
    plain = {"slide": int(slide["key"]), "fields": {title["path"]: "No was sent"}}
    assert (await client.post(url, json=plain, headers=auth)).status_code == 200
