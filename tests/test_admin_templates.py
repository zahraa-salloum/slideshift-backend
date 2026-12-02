"""Admin templates: drafts, the check, publishing to lecturers, and runs that keep their CSS."""

from typing import Any

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Role, User
from app.services.run_settings import build_knobs
from tests.conftest import create_course, signup

GOOD = """
.content>h1{border-bottom:6px solid var(--accent);padding-bottom:8px}
ul li::before{border-radius:50%}
"""


async def _admin(
    client: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession]
) -> dict[str, str]:
    body = await signup(client, email="admin@example.com")
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    async with factory() as db:
        await db.execute(
            update(User).where(User.email == "admin@example.com").values(role=Role.ADMIN)
        )
        await db.commit()
    return headers


async def _make(client: httpx.AsyncClient, admin: dict[str, str], **extra: Any) -> dict[str, Any]:
    body = {"kind": "slides", "key": "ribbon", "name": "Ribbon", "css": GOOD, **extra}
    made = await client.post("/admin/templates", json=body, headers=admin)
    assert made.status_code == 201, made.text
    result: dict[str, Any] = made.json()
    return result


async def test_only_admins_reach_templates(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    assert (await client.get("/admin/templates", headers=auth)).status_code == 403


async def test_a_checked_template_is_published_to_lecturers(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin = await _admin(client, session_factory)
    made = await _make(client, admin)
    assert made["published"] is False
    assert made["check"] is None
    listed = (await client.get("/templates?kind=slides", headers=auth)).json()
    assert "ribbon" not in [t["id"] for t in listed]  # a draft is not offered

    refused = await client.post(f"/admin/templates/{made['id']}/publish", headers=admin)
    assert refused.json()["code"] == "not_checked"

    checked = (await client.post(f"/admin/templates/{made['id']}/check", headers=admin)).json()
    assert checked["check"]["passed"] is True, checked["check"]["problems"]
    assert checked["check"]["current"] is True
    published = await client.post(f"/admin/templates/{made['id']}/publish", headers=admin)
    assert published.json()["published"] is True

    listed = (await client.get("/templates?kind=slides", headers=auth)).json()
    assert "ribbon" in [t["id"] for t in listed]
    course = await create_course(client, auth, defaults={"slides_look": "ribbon"})
    assert course["defaults"]["slides_look"] == "ribbon"

    # Editing the draft does not change what lecturers get until it is checked and published.
    await client.patch(
        f"/admin/templates/{made['id']}", json={"css": GOOD + ".rule{width:40px}"}, headers=admin
    )
    again = (await client.get(f"/admin/templates/{made['id']}", headers=admin)).json()
    assert again["changed_since_publish"] is True
    assert again["check"]["current"] is False
    from pipeline import templates

    assert templates.slide_css("ribbon") == GOOD

    await client.post(f"/admin/templates/{made['id']}/unpublish", headers=admin)
    listed = (await client.get("/templates?kind=slides", headers=auth)).json()
    assert "ribbon" not in [t["id"] for t in listed]


async def test_a_template_that_breaks_the_rules_can_not_be_published(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await _admin(client, session_factory)
    bad = '.callout{visibility:hidden}\n.content>h1{color:white}\nul li::before{content:"Hi"}'
    made = await _make(client, admin, key="broken", css=bad)
    checked = (await client.post(f"/admin/templates/{made['id']}/check", headers=admin)).json()
    problems = " ".join(checked["check"]["problems"])
    assert checked["check"]["passed"] is False
    assert "white" in problems
    assert "Hidden" in problems
    assert '"Hi"' in problems
    refused = await client.post(f"/admin/templates/{made['id']}/publish", headers=admin)
    assert refused.json()["code"] == "check_failed"


async def test_ids_of_built_in_templates_are_refused(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await _admin(client, session_factory)
    for key in ("horizon", "classic", "modern"):
        made = await client.post(
            "/admin/templates",
            json={"kind": "slides", "key": key, "name": "X", "css": ""},
            headers=admin,
        )
        assert made.status_code == 409, key


async def test_preview_and_the_draft_lecture_page(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await _admin(client, session_factory)
    pages = await client.post(
        "/admin/templates/preview",
        json={"kind": "slides", "css": ".rule{width:200px}"},
        headers=admin,
    )
    assert pages.status_code == 200
    examples = pages.json()
    assert len(examples) == 20
    diagrams = {page["key"]: page for page in examples if page["label"].endswith("(SmartArt)")}
    assert diagrams.keys() == {
        "process",
        "hexagons",
        "blocks",
        "timeline",
        "cycle",
        "hub",
        "pyramid",
        "matrix",
    }
    assert all(".rule{width:200px}" in page["html"] for page in diagrams.values())
    made = await _make(client, admin, kind="lesson", key="notebook", css=".card{border-radius:4px}")
    page = await client.get(f"/templates/drafts/{made['id']}/page")
    assert page.status_code == 200
    assert page.headers["content-security-policy"].startswith("sandbox allow-scripts")
    assert ".card{border-radius:4px}" in page.text


def test_a_run_keeps_the_css_of_its_template() -> None:
    from app.schemas.wizard import ProjectCreate
    from pipeline import templates
    from tests.test_wizard import wizard_body

    templates.set_custom([templates.Template("ribbon", "slides", "Ribbon", "", GOOD, custom=True)])
    try:
        data = ProjectCreate.model_validate(
            wizard_body(
                "00000000-0000-0000-0000-000000000001",
                "00000000-0000-0000-0000-000000000002",
                look={
                    "colors": ["#8c1d40", "#d6a461", "#1f1f1f", "#ffffff"],
                    "slides_look": "ribbon",
                },
            )
        )
        knobs = build_knobs(data)
        assert knobs["slide_template"] == "ribbon"
        assert knobs["slide_template_css"] == GOOD
    finally:
        templates.set_custom([])


async def test_a_built_in_template_can_be_opened_read_only(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await _admin(client, session_factory)
    listed = (await client.get("/admin/templates", headers=admin)).json()
    horizon = next(t for t in listed if t["key"] == "horizon")
    assert horizon["id"] == "builtin-slides-horizon"
    opened = (await client.get(f"/admin/templates/{horizon['id']}", headers=admin)).json()
    assert opened["built_in"] is True
    assert ".strip{display:none}" in opened["css"]
    missing = await client.get("/admin/templates/builtin-slides-nope", headers=admin)
    assert missing.status_code == 404


async def test_the_model_writes_an_idea_and_the_css_and_nothing_is_saved(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await _admin(client, session_factory)
    made = await client.post("/admin/templates/generate", json={"kind": "slides"}, headers=admin)
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["name"] == "Mock Ribbon"
    assert body["key"] == "mock-ribbon"
    assert "diagonal ribbon" in body["idea"]
    assert "var(--accent)" in body["css"]
    assert body["check"]["passed"] is True
    listed = (await client.get("/admin/templates", headers=admin)).json()
    assert not any(t["key"] == "mock-ribbon" for t in listed)  # a draft to look at, not saved

    own = await client.post(
        "/admin/templates/generate",
        json={"kind": "lesson", "idea": "Soft and round", "name": "Pebble"},
        headers=admin,
    )
    assert own.json()["key"] == "pebble"
    assert own.json()["idea"] == "Soft and round"  # the admin's own idea is used as it is


def test_a_generated_template_breaking_a_rule_is_repaired_once(monkeypatch) -> None:
    from pipeline import template_ai

    replies = iter(
        [
            '{"description": "x", "css": ".content>h1{color:white}"}',
            '{"description": "y", "css": ".content>h1{color:var(--primary)}"}',
        ]
    )
    seen: list[str] = []

    def fake_call(system, user, temperature, provider_id, model, context, total=None):  # type: ignore[no-untyped-def]
        seen.append(user)
        import json

        return json.loads(next(replies)), {"input_tokens": 10, "output_tokens": 5, "cost": None}

    monkeypatch.setattr(template_ai, "_call", fake_call)
    made = template_ai.generate(
        "slides", "mock", "mock", idea="plain", name="Plain", full_check=False
    )
    assert made["css"] == ".content>h1{color:var(--primary)}"
    assert made["calls"] == 2
    assert '"white"' in seen[1]  # the broken rule was sent back


def test_layout_properties_named_content_are_not_added_words() -> None:
    from pipeline.template_check import lint

    css = ".cols{justify-content:flex-start;align-content:center;place-content:center}"
    assert lint(css, "slides") == []
    assert lint('.x::before{content:"Hi"}', "slides")  # the real content property still counts


def test_a_new_template_from_an_idea_gets_its_name_from_the_model(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Row 223: Generate again on a new template, with the idea already written, came back as
    "New template" / new-template. The model now names it with its CSS, in the same call."""
    from pipeline import template_ai

    seen: list[str] = []
    reply = {
        "css": ".content>h1{color:var(--primary)}",
        "description": "Arcade cabinet.",
        "name": "Arcade Cabinet",
        "id": "arcade-cabinet",
    }

    def fake_call(system, user, temperature, provider_id, model, context, total=None):  # type: ignore[no-untyped-def]
        seen.append(user)
        return dict(reply), {"input_tokens": 10, "output_tokens": 5, "cost": None}

    monkeypatch.setattr(template_ai, "_call", fake_call)
    made = template_ai.generate(
        "lesson", "mock", "mock", idea="An 80s arcade cabinet", full_check=False
    )
    assert (made["name"], made["key"], made["calls"]) == ("Arcade Cabinet", "arcade-cabinet", 1)
    assert template_ai.NAME_IT in seen[0]
    kept = template_ai.generate(
        "lesson", "mock", "mock", idea="An 80s arcade cabinet", name="Neon", full_check=False
    )
    assert kept["name"] == "Neon"
    assert template_ai.NAME_IT not in seen[1]


def test_an_empty_decoration_may_be_hidden_wherever_it_is() -> None:
    """Row 224: ".hero .rule", the line under a lecture's title, was refused as hidden words, so
    the template could not be published."""
    from pipeline.template_check import lint

    assert lint(".hero .rule{display:none}\n.slides.js .bar{display:none}", "lesson") == []
    assert lint(".content > .rule,.strip{display:none}", "slides") == []
    assert lint(".hero h1{display:none}", "lesson")  # a title holds words
    assert lint(".rule-text{display:none}", "lesson")


async def test_the_instructions_for_any_ai_chat_are_a_markdown_file(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Row 225: the rules, worked examples and an example prompt for each kind, to download."""
    assert (await client.get("/admin/templates/instructions", headers=auth)).status_code == 403
    admin = await _admin(client, session_factory)
    got = await client.get("/admin/templates/instructions", headers=admin)
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("text/markdown")
    assert "slideshift-template-instructions.md" in got.headers["content-disposition"]
    text = got.text
    assert text.startswith("# Make a SlideShift template with any AI chat")
    assert "### A slide template" in text
    assert "### A lesson template" in text
    assert "### Colours: the most important rule" in text
    assert "<!--" not in text


async def test_a_template_card_shows_the_palette_saved_with_it(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Row 232: the admin saves a palette with a template; its card in the lists shows it."""
    admin = await _admin(client, session_factory)
    palette = ["#840132", "#bdbe5e", "#1f1f1f", "#ffffff"]
    made = await _make(client, admin, colors=palette)
    assert made["colors"] == palette
    checked = (await client.post(f"/admin/templates/{made['id']}/check", headers=admin)).json()
    assert checked["check"]["passed"] is True, checked["check"]["problems"]
    published = await client.post(f"/admin/templates/{made['id']}/publish", headers=admin)
    assert published.status_code == 200, published.text
    listed = (await client.get("/templates?kind=slides", headers=auth)).json()
    assert next(t for t in listed if t["id"] == "ribbon")["colors"] == palette
    cleared = await client.patch(
        f"/admin/templates/{made['id']}", json={"colors": None}, headers=admin
    )
    assert cleared.json()["colors"] is None
    renamed = await client.patch(
        f"/admin/templates/{made['id']}", json={"name": "Ribbon two"}, headers=admin
    )
    assert renamed.json()["colors"] is None  # not sent: unchanged
    listed = (await client.get("/templates?kind=slides", headers=auth)).json()
    assert next(t for t in listed if t["id"] == "ribbon")["colors"] is None


def test_white_words_on_a_light_hero_fail_the_check_and_the_rules_say_so() -> None:
    """Row 235: a generated lesson hero on --primary-soft kept the hero's --background text, so the
    title was white on white, and the check passed it because the words were still in the page."""
    from pipeline import template_ai, template_check
    from pipeline.checks import LayoutChecker

    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
    assert template_check.check("", "lesson")["passed"]
    assert template_check.check("", "slides")["passed"]  # the course line over the cover reads fine
    bad = template_check.check(".hero{background:var(--primary-soft)}", "lesson")
    assert not bad["passed"]
    assert any("hard to read" in p and "How a web page reaches you" in p for p in bad["problems"])
    fixed = template_check.check(
        ".hero{background:var(--primary-soft);color:var(--text)}.hero h1{color:var(--text)}",
        "lesson",
    )
    assert fixed["passed"], fixed["problems"]
    assert "change its text colour too" in template_ai.instructions_md()


def test_the_generator_sets_readable_text_colours_itself_and_names_light_text_up_front() -> None:
    """Row 236: generated templates kept giving a light background to an element whose built-in
    text is light (the flip card back, a table header, the cover's course line) or white text to an
    --accent badge. The rules now list those elements, the check names each one once with its
    selector, and the generator sets their text colour itself, with no model call."""
    from pipeline import template_ai, template_check
    from pipeline.checks import LayoutChecker

    assert ".foot-course.cover-pageno" in template_ai.light_text_selectors("slides")
    assert {".hero", ".back", "th"} <= set(template_ai.light_text_selectors("lesson"))
    assert "`.back`" in template_ai.RULES
    assert "`.foot-course.cover-pageno`" in template_ai.instructions_md()
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
    css = (
        ".back{background:var(--background)}\nth{background:var(--primary-soft)}\n"
        ".sec>h2 .n{background:var(--accent);color:var(--background)}"
    )
    first = template_check.check(css, "lesson")
    assert not first["passed"]
    assert len(first["problems"]) == 3  # one line per element, not per width
    assert any(
        "(.n)" in p and "and 11 more" in p for p in first["problems"]
    )  # 14 sections (code, row 271)
    written, check = template_ai._readable({"css": css, "description": ""}, first, "lesson")
    assert check["passed"], check["problems"]
    assert "html:root:root:root body .n{color:var(--text)}" in written["css"]
    assert template_check.lint(written["css"], "lesson") == []


def test_words_on_a_shape_drawn_with_before_are_read_on_its_pixels() -> None:
    """Row 289: editorial_slide's page number sits on a band drawn with .cover::before and reads
    well,
    but the colour behind it was taken from the elements only, so it was found faint. And a light
    cover's course line in the cover's light footer colour is really faint, and still found."""
    from pipeline import template_check

    band = (
        ".cover{position:relative;background:var(--background)}"
        ".cover::before{content:'';position:absolute;right:0;top:0;bottom:0;width:240px;background:var(--primary)}"
        ".cover h1,.cover .subtitle,.foot-course.cover-pageno{color:var(--text)}"
    )
    assert template_check.check(band, "slides")["passed"]
    faint = template_check.check(
        ".cover{background:var(--background)}.cover h1,.cover .subtitle{color:var(--text)}",
        "slides",
    )
    assert not faint["passed"]
    assert any(".foot-course.cover-pageno" in p for p in faint["problems"])
