"""Upload, the new project wizard, the cost estimate and run progress."""

import io
import uuid
import zipfile
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pymupdf
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import Course, Project, ProjectStatus, Run, RunStatus
from tests.conftest import add_usage, bearer, create_course, me_id, signup


def make_pdf(titles: list[str]) -> bytes:
    doc = pymupdf.open()
    for title in titles:
        page = doc.new_page(width=960, height=540)
        page.insert_text((60, 90), title, fontsize=32)
        page.insert_text((60, 160), f"First point about {title.lower()}", fontsize=18)
        page.insert_text((60, 200), "Second point with more detail", fontsize=18)
    data: bytes = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


async def upload(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    data: bytes,
    name: str = "ch01_algorithms.pdf",
    consent: str = "true",
) -> httpx.Response:
    return await client.post(
        "/decks",
        headers=headers,
        files={"file": (name, data, "application/octet-stream")},
        data={"consent": consent},
    )


def wizard_body(course_id: str, deck_id: str, **extra: Any) -> dict[str, Any]:
    return {
        "course_id": course_id,
        "deck_id": deck_id,
        "title": "Introduction to Algorithms",
        "mode": "slides",
        "slides": [1, 2],
        "look": {"colors": ["#8c1d40", "#d6a461", "#1f1f1f", "#ffffff"]},
        **extra,
    }


# ------------------------------------------------------------------ upload


async def test_upload_reads_slides_without_calling_a_model(
    client: httpx.AsyncClient, auth: dict[str, str], storage: Path
) -> None:
    response = await upload(client, auth, make_pdf(["Sorting", "Merge sort", "Summary"]))
    assert response.status_code == 201, response.text
    deck = response.json()
    assert deck["slide_count"] == 3
    assert [s["title"] for s in deck["slides"]] == ["Sorting", "Merge sort", "Summary"]
    assert all(s["has_text"] for s in deck["slides"])
    assert len(deck["suggested_colors"]) == 4
    assert deck["original_name"] == "ch01_algorithms.pdf"
    # Stored for the pipeline under its own short id, not under the user's file name.
    stored = list((storage / "decks").iterdir())
    assert len(stored) == 1
    assert (stored[0] / "deck.json").exists()
    assert (stored[0] / "source.pdf").exists()


async def test_pdf_to_slides_rejects_powerpoint_before_storage(
    client: httpx.AsyncClient, auth: dict[str, str], storage: Path
) -> None:
    response = await client.post(
        "/decks",
        headers=auth,
        files={"file": ("deck.pptx", b"unused data", "application/octet-stream")},
        data={"consent": "true", "mode": "pdf_slides"},
    )
    assert response.status_code == 400, response.text
    assert response.json()["code"] == "pdf_required"
    assert list((storage / "decks").iterdir()) == []


async def test_upload_requires_consent(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    response = await upload(client, auth, make_pdf(["A"]), consent="false")
    assert response.json()["code"] == "consent_required"
    missing = await client.post(
        "/decks", headers=auth, files={"file": ("a.pdf", make_pdf(["A"]), "application/pdf")}
    )
    assert missing.status_code == 422


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("notes.docx", b"PK\x03\x04", "deck_wrong_type"),
        ("old.ppt", b"\xd0\xcf\x11\xe0", "deck_old_ppt"),
        ("fake.pdf", b"<html><script>alert(1)</script>", "deck_wrong_type"),
        ("fake.pptx", b"%PDF-1.7 not a zip", "deck_wrong_type"),
        ("empty.pdf", b"", "deck_empty"),
        ("broken.pdf", b"%PDF-1.7\n garbage that is not a pdf", "deck_unreadable"),
    ],
)
async def test_upload_rejects_bad_files(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    storage: Path,
    name: str,
    data: bytes,
    code: str,
) -> None:
    response = await upload(client, auth, data, name=name)
    assert response.status_code in (400, 413), response.text
    assert response.json()["code"] == code
    assert list((storage / "decks").iterdir()) == []  # nothing left behind


async def test_upload_rejects_a_zip_that_is_not_a_deck_and_zip_bombs(
    client: httpx.AsyncClient, auth: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w/>")
    response = await upload(client, auth, buffer.getvalue(), name="x.pptx")
    assert response.json()["code"] == "deck_wrong_type"

    monkeypatch.setattr("app.services.deck_service.MAX_UNPACKED_BYTES", 1000)
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ppt/presentation.xml", "0" * 100_000)  # tiny packed, large unpacked
    response = await upload(client, auth, bomb.getvalue(), name="bomb.pptx")
    assert response.json()["code"] == "deck_too_large"


async def test_upload_size_limit(
    client: httpx.AsyncClient, auth: dict[str, str], settings: Settings
) -> None:
    too_big = b"%PDF-1.7\n" + b"0" * (settings.max_upload_bytes + 10)
    response = await upload(client, auth, too_big)
    assert response.status_code == 413


async def test_file_names_are_cleaned(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    response = await upload(client, auth, make_pdf(["A"]), name="../../etc/<evil>.pdf")
    assert response.status_code == 201
    assert response.json()["original_name"] == "_evil_.pdf"


async def test_decks_are_private(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    deck = (await upload(client, auth, make_pdf(["A"]))).json()
    client.cookies.clear()
    other = bearer(await signup(client, email="razan@mail.aub.edu", name="Razan"))
    assert (await client.get(f"/decks/{deck['id']}", headers=other)).status_code == 404
    assert (await client.get(f"/decks/{deck['id']}")).status_code == 401


# ------------------------------------------------------------------ wizard


async def test_create_project_queues_a_run_with_product_settings(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B", "C"]))).json()
    body = wizard_body(course["id"], deck["id"], slides=[2, 1, 2])
    response = await client.post("/projects", json=body, headers=auth)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["project"]["status"] == "processing"
    assert created["project"]["slide_count"] == 2

    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created["run_id"]))
        assert run is not None
        assert run.status is RunStatus.QUEUED
        request = run.request
    assert request["slides"] == [1, 2]
    assert request["theme"] == {
        "primary": "#8c1d40",
        "accent": "#d6a461",
        "text": "#1f1f1f",
        "background": "#ffffff",
    }
    knobs = request["knobs"]
    assert knobs["output_mode"] == "template"
    assert knobs["include_notes"] is False  # speaker notes never reach the model
    assert "figure" in knobs["components"]
    assert knobs["footer_text"] == ""  # the default footer: the slide number alone
    assert request["provider"] == "mock"

    progress = (await client.get(f"/projects/{created['project']['id']}/run", headers=auth)).json()
    assert progress["status"] == "queued"
    assert [s["state"] for s in progress["slides"]] == ["waiting", "waiting"]


async def test_lesson_settings_map_to_the_pipeline(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    body = wizard_body(
        course["id"],
        deck["id"],
        mode="lesson",
        lesson_ai={
            "structure": "keep",
            "ai_explanations": True,
            "components": ["text", "steps", "quiz"],
            "figure_mode": "rebuild",
            "unverified": "keep_original",
            "pictures": {"mode": "replace", "kinds": ["photo"], "style": "flat", "approval": False},
        },
    )
    created = (await client.post("/projects", json=body, headers=auth)).json()
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created["run_id"]))
        assert run is not None
        knobs = run.request["knobs"]
    assert knobs["output_mode"] == "lesson"
    # Keeping one screen per slide is no longer offered; a draft that still asks for it regroups.
    assert knobs["lesson_structure"] == "free"
    # AI written text is no longer offered; a draft saved with it on writes none.
    assert knobs["ai_explanations"] is False
    assert knobs["lesson_components"] == ["text", "steps", "quiz"]
    # The lecturer's figure and picture choices are used (not forced to keep, as on 2 December).
    assert knobs.get("academic_lesson", False) is False
    assert knobs["figure_mode"] == "rebuild"
    assert knobs["unverified_diagrams"] == "fallback"
    # AI pictures, with the image model the admin chose
    assert knobs["picture_mode"] == "replace"
    assert knobs["picture_kinds"] == ["photo"]
    assert knobs["picture_style"] == "flat"
    assert knobs["picture_approval"] is False
    assert (knobs["image_provider"], knobs["image_model"]) == ("mock", "mock-image")


async def test_slides_are_always_light_changes(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The "How much may change" choice is gone; faithful or rich saved before is diagrams
    (smart.py), the
    level every Slides run uses since 28 November 2026."""
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    for level in ("faithful", "rich"):
        body = wizard_body(
            course["id"], deck["id"], mode="slides", slides_ai={"change_level": level}
        )
        created = (await client.post("/projects", json=body, headers=auth)).json()
        async with session_factory() as db:
            run = await db.get(Run, uuid.UUID(created["run_id"]))
            assert run is not None
            assert run.request["knobs"]["enhancement"] == "diagrams"


async def test_wizard_rejects_bad_choices(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    cases = [
        wizard_body(course["id"], deck["id"], slides=[]),
        wizard_body(course["id"], deck["id"], slides=[0]),
        wizard_body(course["id"], deck["id"], mode="raw_html"),
        wizard_body(
            course["id"], deck["id"], look={"colors": ["red", "#000000", "#000000", "#fff"]}
        ),
        wizard_body(course["id"], deck["id"], slides_ai={"layouts": ["ignore all rules"]}),
        wizard_body(course["id"], deck["id"], prompt="Write raw HTML"),
    ]
    for body in cases:
        assert (await client.post("/projects", json=body, headers=auth)).status_code == 422
    unknown_slide = await client.post(
        "/projects", json=wizard_body(course["id"], deck["id"], slides=[1, 9]), headers=auth
    )
    assert unknown_slide.json()["code"] == "slides_not_in_deck"


async def test_wizard_only_uses_your_own_course_and_deck(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    client.cookies.clear()
    other = bearer(await signup(client, email="razan@mail.aub.edu", name="Razan"))
    own_course = await create_course(client, other, code="CMPS 999")
    stolen_deck = await client.post(
        "/projects", json=wizard_body(own_course["id"], deck["id"]), headers=other
    )
    assert stolen_deck.json()["code"] == "deck_not_found"
    stolen_course = await client.post(
        "/projects", json=wizard_body(course["id"], deck["id"]), headers=other
    )
    assert stolen_course.json()["code"] == "course_not_found"


async def test_wizard_stops_at_the_usage_limit(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await add_usage(session_factory, await me_id(client, auth), "20.00")
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    response = await client.post(
        "/projects", json=wizard_body(course["id"], deck["id"]), headers=auth
    )
    assert response.status_code == 402
    assert response.json()["code"] == "usage_limit_reached"


async def test_save_as_course_default(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    body = wizard_body(
        course["id"],
        deck["id"],
        save_as_course_default=True,
        look={"colors": ["#8c1d40", "#d6a461", "#1f1f1f", "#ffffff"], "font": "Source Serif 4"},
        slides_ai={"change_level": "faithful", "footer": "course"},
    )
    created = await client.post("/projects", json=body, headers=auth)
    assert created.status_code == 201
    async with session_factory() as db:
        saved = (
            await db.execute(select(Course).where(Course.id == uuid.UUID(course["id"])))
        ).scalar_one()
        run = await db.get(Run, uuid.UUID(created.json()["run_id"]))
        assert run is not None
        knobs = run.request["knobs"]
    assert saved.colors == ["#8c1d40", "#d6a461", "#1f1f1f", "#ffffff"]
    assert saved.defaults["font"] == "Source Serif 4"
    assert saved.defaults["slides_change_level"] == "faithful"
    # The course footer: every chapter of the course gets it, written by code from the course
    # code and the project title.
    assert saved.defaults["slides_footer"] == "course"
    assert knobs["footer_text"] == "CMPS 200 · Introduction to Algorithms"


async def test_a_lecture_saved_as_course_default_keeps_the_slides_settings(
    client: httpx.AsyncClient,
    auth: dict[str, str],
) -> None:
    """Row 217: saving defaults from a lecture once reset the slides' change level (and a slides
    project the lecture's slide structure). Only the project's own mode is saved, with every choice
    of its wizard."""
    course = await create_course(client, auth)
    defaults = {**course["defaults"], "slides_change_level": "rich", "slides_layouts": ["title"]}
    put = await client.patch(f"/courses/{course['id']}", json={"defaults": defaults}, headers=auth)
    assert put.status_code == 200, put.text
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    body = wizard_body(
        course["id"],
        deck["id"],
        mode="lesson",
        save_as_course_default=True,
        lesson_ai={
            "structure": "keep",
            "components": ["text", "quiz"],
            "ai_explanations": True,
            "figure_mode": "rebuild",
            "diagram_kinds": ["flow"],
            "unverified": "show_with_warning",
            "show_original_button": False,
        },
    )
    assert (await client.post("/projects", json=body, headers=auth)).status_code == 201
    saved = (await client.get(f"/courses/{course['id']}", headers=auth)).json()["defaults"]
    assert saved["slides_change_level"] == "rich"
    assert saved["slides_layouts"] == ["title"]
    assert saved["keep_slide_structure"] is False  # always regrouped
    assert saved["lesson_components"] == ["text", "quiz"]
    assert saved["lesson_ai_explanations"] is True
    assert saved["lesson_diagram_kinds"] == ["flow"]
    assert saved["lesson_unverified"] == "show_with_warning"
    assert saved["lesson_show_original"] is False


async def test_a_course_that_ends_with_thank_you_tells_the_run(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Row 222: the course setting reaches every run of the course, in all three modes."""
    course = await create_course(client, auth)
    defaults = {**course["defaults"], "thank_you_slide": True}
    put = await client.patch(f"/courses/{course['id']}", json={"defaults": defaults}, headers=auth)
    assert put.status_code == 200, put.text
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    for mode in ("slides", "lesson"):
        created = await client.post(
            "/projects", json=wizard_body(course["id"], deck["id"], mode=mode), headers=auth
        )
        assert created.status_code == 201, created.text
        async with session_factory() as db:
            run = await db.get(Run, uuid.UUID(created.json()["run_id"]))
            assert run is not None
            assert run.request["knobs"]["thank_you"] is True
            # Row 226: the font of the look reaches the run in every mode.
            assert run.request["knobs"]["font"] == "Inter"


async def test_estimate(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    slides = await client.post(
        "/projects/estimate", json={"mode": "slides", "slide_count": 67}, headers=auth
    )
    assert slides.json()["calls"] == 14  # 5 slides per call, as in the design
    assert slides.json()["max_repairs_per_call"] == 1
    lesson = await client.post(
        "/projects/estimate",
        json={"mode": "lesson", "slide_count": 67, "figure_count": 5, "figure_mode": "rebuild"},
        headers=auth,
    )
    assert lesson.json()["calls"] == 4
    assert lesson.json()["extra_figure_calls"] == 5
    assert Decimal(slides.json()["low_usd"]) <= Decimal(slides.json()["high_usd"])
    assert slides.json()["picture_calls"] == 0
    pictures = await client.post(
        "/projects/estimate",
        json={"mode": "slides", "slide_count": 67, "figure_count": 14, "picture_mode": "replace"},
        headers=auth,
    )
    assert pictures.json()["picture_calls"] == 14
    assert Decimal(pictures.json()["low_usd"]) >= Decimal(slides.json()["low_usd"])


async def test_palettes_and_colour_check(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    palettes = (await client.get("/palettes", headers=auth)).json()
    assert palettes
    assert all(len(p["colors"]) == 4 for p in palettes)
    good = await client.post(
        "/colors/check", json={"colors": ["#0b6e85", "#4f9eaf", "#000000", "#ffffff"]}, headers=auth
    )
    assert good.json()["readable"] is True
    bad = await client.post(
        "/colors/check", json={"colors": ["#ffffff", "#fefefe", "#eeeeee", "#ffffff"]}, headers=auth
    )
    assert bad.json()["readable"] is False
    assert bad.json()["problems"]
    assert "primary" not in " ".join(bad.json()["problems"])


async def test_cancel_a_queued_run(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    created = (
        await client.post("/projects", json=wizard_body(course["id"], deck["id"]), headers=auth)
    ).json()
    project_id = created["project"]["id"]
    stopped = await client.post(f"/projects/{project_id}/run/cancel", headers=auth)
    assert stopped.json()["status"] == "cancelled"
    assert (await client.get(f"/projects/{project_id}", headers=auth)).json()["status"] == "failed"


# ------------------------------------------------------------------ slide pictures


async def test_slide_pictures_for_choosing_slides(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    deck = (await upload(client, auth, make_pdf(["One", "Two"]))).json()
    token = deck["picture_token"]
    url = f"/decks/{deck['id']}/slides/1/picture"

    picture = await client.get(url, params={"token": token})
    assert picture.status_code == 200
    assert picture.headers["content-type"] == "image/jpeg"
    assert picture.headers["x-content-type-options"] == "nosniff"
    small = pymupdf.Pixmap(picture.content)  # type: ignore[no-untyped-call]
    assert 200 <= small.width < 800  # made smaller than the 1600 px upload picture
    # Kept after the first time: the same bytes again.
    assert (await client.get(url, params={"token": token})).content == picture.content

    # Reading the deck again gives a fresh token.
    again = (await client.get(f"/decks/{deck['id']}", headers=auth)).json()
    assert again["picture_token"]

    missing = await client.get(f"/decks/{deck['id']}/slides/3/picture", params={"token": token})
    assert missing.status_code == 404


async def test_slide_pictures_only_for_the_owner(
    client: httpx.AsyncClient, auth: dict[str, str], settings: Settings
) -> None:
    from app.core.security import create_page_token

    deck = (await upload(client, auth, make_pdf(["One"]))).json()
    url = f"/decks/{deck['id']}/slides/1/picture"

    other = await me_id(client, bearer(await signup(client, "other@mail.aub.edu", "Other")))
    stranger = create_page_token(settings, uuid.UUID(other), uuid.UUID(deck["id"]), kind="deck")
    assert (await client.get(url, params={"token": stranger})).status_code == 404

    # A page token of a project never opens a deck picture, and a deck token is for one deck.
    owner = uuid.UUID(await me_id(client, auth))
    page_kind = create_page_token(settings, owner, uuid.UUID(deck["id"]))
    assert (await client.get(url, params={"token": page_kind})).status_code == 401
    wrong_deck = create_page_token(settings, owner, uuid.uuid4(), kind="deck")
    assert (await client.get(url, params={"token": wrong_deck})).status_code == 401
    assert (await client.get(url, params={"token": "x" * 40})).status_code == 401


# ------------------------------------------------------------------ generate again


async def test_a_failed_project_can_be_generated_again(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["One", "Two", "Three"]))).json()
    body = wizard_body(course["id"], deck["id"], slides=[1, 3])
    created = (await client.post("/projects", json=body, headers=auth)).json()
    project_id = created["project"]["id"]

    # Not while it has a result (or is still running).
    early = await client.post(f"/projects/{project_id}/rerun", json=body, headers=auth)
    assert early.status_code == 409
    assert early.json()["code"] == "rerun_not_failed"

    async with session_factory() as session:
        project = await session.get(Project, uuid.UUID(project_id))
        assert project is not None
        project.status = ProjectStatus.FAILED
        project.failed_count = 2
        await session.commit()

    # The wizard opens with the same choices.
    setup = await client.get(f"/projects/{project_id}/setup", headers=auth)
    assert setup.status_code == 200, setup.text
    choices = setup.json()
    assert (choices["course_id"], choices["deck_id"], choices["title"]) == (
        course["id"],
        deck["id"],
        "Introduction to Algorithms",
    )
    assert choices["slides"] == [1, 3]
    assert choices["look"]["colors"] == body["look"]["colors"]
    assert choices["save_as_course_default"] is False

    # Sent back (here with one change), it queues a new run on the same project.
    choices["slides"] = [1, 2, 3]
    again = await client.post(f"/projects/{project_id}/rerun", json=choices, headers=auth)
    assert again.status_code == 201, again.text
    out = again.json()
    assert out["project"]["id"] == project_id
    assert out["project"]["status"] == "processing"
    assert out["project"]["slide_count"] == 3
    assert out["run_id"] != created["run_id"]
    async with session_factory() as session:
        runs = (
            (await session.execute(select(Run).where(Run.project_id == uuid.UUID(project_id))))
            .scalars()
            .all()
        )
        assert len(runs) == 2  # the failed run stays in the history
        project = await session.get(Project, uuid.UUID(project_id))
        assert project is not None
        assert project.failed_count == 0


async def test_generate_again_only_for_the_owner_and_the_deck(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    deck = (await upload(client, auth, make_pdf(["One", "Two"]))).json()
    body = wizard_body(course["id"], deck["id"])
    project_id = (await client.post("/projects", json=body, headers=auth)).json()["project"]["id"]
    async with session_factory() as session:
        project = await session.get(Project, uuid.UUID(project_id))
        assert project is not None
        project.status = ProjectStatus.FAILED
        await session.commit()

    other = bearer(await signup(client, "other@mail.aub.edu", "Other Person"))
    assert (await client.get(f"/projects/{project_id}/setup", headers=other)).status_code == 404
    stolen = await client.post(f"/projects/{project_id}/rerun", json=body, headers=other)
    assert stolen.status_code == 404

    bad = await client.post(
        f"/projects/{project_id}/rerun",
        json=wizard_body(course["id"], deck["id"], slides=[1, 9]),
        headers=auth,
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "slides_not_in_deck"


def make_pages_pdf(count: int = 3) -> bytes:
    """A PDF of document pages (A4, portrait), as a book or notes are."""
    doc = pymupdf.open()
    for number in range(1, count + 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 90), f"Chapter {number}", fontsize=24)
        page.insert_text(
            (60, 140), "A paragraph of the book with several sentences in it.", fontsize=11
        )
    data: bytes = doc.tobytes()
    doc.close()
    return data


async def test_a_pdf_of_pages_is_refused_for_slides_and_lectures(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    """Slides and interactive lectures need slides: a PDF of document pages is refused, at upload
    with the
    mode, and when a project starts from a deck uploaded without it. Video takes books."""
    for mode in ("slides", "lesson"):
        refused = await client.post(
            "/decks",
            headers=auth,
            data={"consent": "true", "mode": mode},
            files={"file": ("book.pdf", make_pages_pdf(), "application/octet-stream")},
        )
        assert refused.status_code == 400
        assert refused.json()["code"] == "not_slides"
        assert "document pages, not slides" in refused.json()["detail"]
    # The same book for Video, and slides for slides, are accepted.
    book = await client.post(
        "/decks",
        headers=auth,
        data={"consent": "true", "mode": "video"},
        files={"file": ("book.pdf", make_pages_pdf(), "application/octet-stream")},
    )
    assert book.status_code == 201
    slides = await client.post(
        "/decks",
        headers=auth,
        data={"consent": "true", "mode": "slides"},
        files={"file": ("deck.pdf", make_pdf(["A", "B"]), "application/octet-stream")},
    )
    assert slides.status_code == 201
    # A slides project from the book is refused when it starts.
    course = await create_course(client, auth)
    started = await client.post(
        "/projects",
        json=wizard_body(course["id"], book.json()["id"], mode="slides", slides=[1]),
        headers=auth,
    )
    assert started.status_code == 400
    assert started.json()["code"] == "not_slides"
