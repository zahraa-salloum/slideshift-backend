"""Templates: the list, the example pages, and a template choice that reaches the renderer."""

from typing import Any

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Course
from app.services.run_settings import build_knobs
from tests.conftest import create_course


async def test_templates_are_listed_with_the_courses_that_use_them(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    await create_course(client, auth, code="CMPS 200")
    await create_course(client, auth, code="EECE 455", defaults={"slides_look": "horizon"})
    slides = (await client.get("/templates?kind=slides", headers=auth)).json()
    by_id = {t["id"]: t for t in slides}
    assert slides[0]["id"] == "classic"  # the default comes first
    assert by_id["classic"]["default_in"] == ["CMPS 200"]
    assert by_id["horizon"]["default_in"] == ["EECE 455"]
    lessons = (await client.get("/templates?kind=lesson", headers=auth)).json()
    assert {t["id"] for t in lessons} >= {"classic", "studio"}


async def test_an_example_shows_every_layout_in_the_chosen_colours(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    query = "colors=%238b1a3a&colors=%23d4a055&colors=%231f1f1f&colors=%23ffffff"
    slides = await client.get(f"/templates/slides/horizon/example?{query}", headers=auth)
    assert slides.status_code == 200, slides.text
    pages = slides.json()["pages"]
    assert [p["key"] for p in pages] == [
        "title",
        "section",
        "bullets",
        "steps",
        "two_column",
        "table",
        "callout",
        "cards",
        "process",
        "hexagons",
        "blocks",
        "timeline",
        "cycle",
        "hub",
        "pyramid",
        "matrix",
        "key_point",
        "figure",
        "code",  # a code panel, row 271
        "quiz",
    ]
    by_key = {page["key"]: page for page in pages}
    for key in ("process", "hexagons", "blocks", "timeline", "cycle", "hub", "pyramid", "matrix"):
        assert by_key[key]["label"].endswith("(SmartArt)")
        assert "--primary:#8B1A3A" in by_key[key]["html"]
    assert 'class="dia cycle"' in by_key["cycle"]["html"]
    assert 'class="dia hub"' in by_key["hub"]["html"]
    assert 'class="pyramid"' in by_key["pyramid"]["html"]
    assert 'class="matrix"' in by_key["matrix"]["html"]
    assert by_key["process"]["html"].count('class="pt"') == 6
    lesson = await client.get("/templates/lesson/studio/example?layout=slides", headers=auth)
    assert lesson.status_code == 200
    assert 'class="slides"' in lesson.json()["pages"][0]["html"]
    missing = await client.get("/templates/slides/nope/example", headers=auth)
    assert missing.status_code == 404


async def test_a_course_saved_with_an_old_template_name_still_loads(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    async with session_factory() as db:
        old: dict[str, Any] = {
            **course["defaults"],
            "slides_look": "modern",
            "lesson_template": "story",
        }
        await db.execute(update(Course).where(Course.code == "CMPS 200").values(defaults=old))
        await db.commit()
    loaded = (await client.get(f"/courses/{course['id']}", headers=auth)).json()
    assert loaded["defaults"]["slides_look"] == "classic"
    assert loaded["defaults"]["lesson_template"] == "classic"
    refused = await client.post(
        "/courses",
        json={
            "code": "X 1",
            "name": "X",
            "term": "Fall 2026",
            "defaults": {"slides_look": "unknown"},
        },
        headers=auth,
    )
    assert refused.status_code == 422


def test_the_chosen_templates_become_knobs() -> None:
    from app.schemas.wizard import ProjectCreate
    from tests.test_wizard import wizard_body

    slides = ProjectCreate.model_validate(
        wizard_body(
            "00000000-0000-0000-0000-000000000001",
            "00000000-0000-0000-0000-000000000002",
            look={"colors": ["#8c1d40", "#d6a461", "#1f1f1f", "#ffffff"], "slides_look": "horizon"},
        )
    )
    assert build_knobs(slides)["slide_template"] == "horizon"
    lesson = ProjectCreate.model_validate(
        wizard_body(
            "00000000-0000-0000-0000-000000000001",
            "00000000-0000-0000-0000-000000000002",
            mode="lesson",
            look={
                "colors": ["#8c1d40", "#d6a461", "#1f1f1f", "#ffffff"],
                "lesson_template": "studio",
            },
        )
    )
    assert build_knobs(lesson)["lesson_template"] == "studio"


async def test_the_example_lecture_is_its_own_sandboxed_page(client: httpx.AsyncClient) -> None:
    # No sign in: the preview frame loads it by address, and it holds only the fixed example.
    page = await client.get(
        "/templates/lesson/studio/page?colors=%238b1a3a&colors=%23d4a055&colors=%231f1f1f&colors=%23ffffff"
    )
    assert page.status_code == 200
    assert page.headers["content-security-policy"].startswith("sandbox allow-scripts")
    assert 'class="slides"' in page.text  # one screen at a time, moved by its own script
    assert "--primary:#8B1A3A" in page.text
    assert (await client.get("/templates/lesson/nope/page")).status_code == 404


async def test_an_example_is_shown_in_the_chosen_font(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    """Row 226: the wizard's example follows the font chosen next to it."""
    slides = await client.get("/templates/slides/horizon/example?font=Inter", headers=auth)
    assert '"Inter",sans-serif' in slides.json()["pages"][0]["html"]
    lesson = await client.get(
        "/templates/lesson/classic/example?font=Source%20Serif%204", headers=auth
    )
    assert '"Source Serif 4",serif' in lesson.json()["pages"][0]["html"]
    plain = await client.get("/templates/slides/horizon/example", headers=auth)
    assert "@font-face" not in plain.json()["pages"][0]["html"]
    assert (
        await client.get("/templates/slides/horizon/example?font=Comic", headers=auth)
    ).status_code == 422


async def test_a_lecturer_marks_templates_with_the_heart(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    """Row 230: favourite templates, listed on their own page and marked in the lists."""
    assert (await client.put("/templates/slides/horizon/favorite", headers=auth)).status_code == 204
    assert (await client.put("/templates/slides/horizon/favorite", headers=auth)).status_code == 204
    assert (await client.put("/templates/lesson/studio/favorite", headers=auth)).status_code == 204
    missing = await client.put("/templates/slides/nothing/favorite", headers=auth)
    assert missing.status_code == 404
    favorites = (await client.get("/templates/favorites", headers=auth)).json()
    assert [(t["kind"], t["id"]) for t in favorites] == [
        ("slides", "horizon"),
        ("lesson", "studio"),
    ]
    listed = (await client.get("/templates?kind=slides", headers=auth)).json()
    assert {t["id"]: t["favorite"] for t in listed}["horizon"] is True
    assert {t["id"]: t["favorite"] for t in listed}["classic"] is False
    removed = await client.delete("/templates/slides/horizon/favorite", headers=auth)
    assert removed.status_code == 204
    favorites = (await client.get("/templates/favorites", headers=auth)).json()
    assert [t["id"] for t in favorites] == ["studio"]
