"""The templates made with the admin template maker and kept in the project
(pipeline/template_layers):
built in, with the palette saved for each, and passing the rules like the others."""

import re

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import CustomTemplate
from pipeline import template_check, templates
from tests.test_admin_templates import _admin

HEX = re.compile(r"^#[0-9a-f]{6}$")


def _layers(kind: str) -> list[templates.Template]:
    return [
        t
        for t in templates.catalog(kind)
        if not t.custom and t.id not in ("classic", "horizon", "studio")
    ]


def test_the_kept_templates_are_built_in_with_their_saved_colours() -> None:
    slides, lesson = _layers("slides"), _layers("lesson")
    assert len(slides) == 12
    assert len(lesson) == 15
    for t in slides + lesson:
        assert templates.is_built_in(t.kind, t.id), t.id
        assert not t.custom, t.id
        assert t.css.strip(), t.id
        assert t.name, t.id
        assert t.description, t.id
        assert len(t.colors) == 4, t.id
        assert all(HEX.match(c) for c in t.colors), t.id
    ember = next(t for t in slides if t.id == "ember")
    assert ember.colors == ("#113a5d", "#ff7a8a", "#062743", "#ede8e8")
    # Memphis Pop: main and second swapped, its light orange main was unreadable on its background.
    memphis = next(t for t in slides if t.id == "memphis_pop")
    assert memphis.colors == ("#3e5879", "#ec9151", "#2c2b2b", "#f2f2f2")
    assert templates.slide_css("ember") == ember.css
    assert (
        templates.lesson_css("field_notes") == next(t for t in lesson if t.id == "field_notes").css
    )


def test_every_kept_template_follows_the_rules_read_from_its_css() -> None:
    for t in _layers("slides") + _layers("lesson"):
        assert template_check.lint(t.css, t.kind) == [], t.id
        assert templates.closed(t.css) == t.css, t.id  # no rule left open


def test_a_published_record_with_the_id_of_a_kept_template_does_not_replace_it() -> None:
    kept = templates.slide_css("ember")
    templates.set_custom(
        [templates.Template("ember", "slides", "Ember", "", ".strip{display:none}", custom=True)]
    )
    try:
        assert templates.slide_css("ember") == kept
    finally:
        templates.set_custom([])


async def test_the_admin_lists_a_kept_template_once_as_built_in(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await _admin(client, session_factory)
    async with session_factory() as db:
        db.add(
            CustomTemplate(
                kind="slides",
                key="ember",
                name="Ember",
                description="",
                css=".x{}",
                published_css=".x{}",
                colors=["#113a5d", "#ff7a8a", "#062743", "#ede8e8"],
            )
        )
        await db.commit()
    listed = (await client.get("/admin/templates", headers=admin)).json()
    ember = [t for t in listed if t["key"] == "ember"]
    assert len(ember) == 1
    assert ember[0]["built_in"] is True
    assert ember[0]["colors"] == ["#113a5d", "#ff7a8a", "#062743", "#ede8e8"]
