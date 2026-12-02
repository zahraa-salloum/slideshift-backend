"""Admin templates: made, checked and published by an admin, then offered to every lecturer.

The pipeline's registry (pipeline/templates.py) holds the published ones in memory, so the
request schemas can accept their ids. It is filled when the app starts and again after every
publish, withdrawal or delete (refresh). A run keeps its template's CSS in its own knobs, so a
template that changes or goes away later never changes a lecture already made.
"""

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

import anyio
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import Course, CustomTemplate, UsageEvent, UsageKind, User
from app.schemas.course import DEFAULT_COURSE_COLORS
from app.schemas.template import (
    AdminTemplateIn,
    AdminTemplateOut,
    AdminTemplateUpdate,
    ExamplePage,
    GeneratedTemplate,
    GenerateIn,
    TemplateCheck,
)

DEFAULT_FIELD = {"slides": "slides_look", "lesson": "lesson_template"}
BUILT_IN_PREFIX = "builtin-"  # the id of a built in template here: "builtin-slides-horizon"


def css_hash(css: str) -> str:
    return hashlib.sha256(css.encode()).hexdigest()[:16]


def theme_of(colors: list[str] | None) -> Any:
    from pipeline.schemas import Theme

    main, second, text, background = (
        colors if colors and len(colors) == 4 else DEFAULT_COURSE_COLORS
    )
    return Theme(primary=main, accent=second, text=text, background=background)


async def refresh(db: AsyncSession) -> None:
    """Load the published admin templates into the pipeline's registry."""
    from pipeline import templates

    try:
        rows = (
            await db.execute(
                select(CustomTemplate).where(CustomTemplate.published_css.is_not(None))
            )
        ).scalars()
        templates.set_custom(
            [
                templates.Template(
                    row.key,
                    row.kind,
                    row.name,
                    row.description,
                    row.published_css or "",
                    custom=True,
                    colors=tuple(row.colors or ()),
                )
                for row in rows
            ]
        )
    except SQLAlchemyError:  # the table is not there yet (before the migration): built in only
        # PostgreSQL refuses every later command in a failed transaction, so end it here, or the
        # request's next query fails too ("current transaction is aborted").
        await db.rollback()
        templates.set_custom([])


class TemplateService:
    def __init__(self, db: AsyncSession, admin: User) -> None:
        self.db = db
        self.admin = admin

    async def _uses(self) -> dict[tuple[str, str], list[str]]:
        """(kind, template id) to the course codes that start new projects with it."""
        used: dict[tuple[str, str], list[str]] = {}
        for course in (await self.db.execute(select(Course))).scalars():
            for kind, field in DEFAULT_FIELD.items():
                value = str((course.defaults or {}).get(field) or "classic")
                used.setdefault((kind, value), []).append(course.code)
        return used

    def _out(self, row: CustomTemplate, used: dict[tuple[str, str], list[str]]) -> AdminTemplateOut:
        check = row.check or None
        return AdminTemplateOut(
            id=str(row.id),
            kind=row.kind,
            key=row.key,
            name=row.name,
            description=row.description,
            css=row.css,
            colors=list(row.colors) if row.colors else None,
            built_in=False,
            published=row.published_css is not None,
            changed_since_publish=row.published_css is not None and row.published_css != row.css,
            check=TemplateCheck(
                passed=bool(check["passed"]),
                problems=list(check["problems"]),
                pages=int(check.get("pages", 0)),
                current=check.get("css_hash") == css_hash(row.css),
            )
            if check
            else None,
            default_in=sorted(set(used.get((row.kind, row.key), []))),
        )

    async def list_all(self) -> list[AdminTemplateOut]:
        from pipeline import templates

        used = await self._uses()
        out: list[AdminTemplateOut] = []
        for kind in ("slides", "lesson"):
            for t in templates.catalog(kind):
                if t.custom:
                    continue
                out.append(self._built_in_out(t, used))
        try:
            rows = (
                await self.db.execute(select(CustomTemplate).order_by(CustomTemplate.created_at))
            ).scalars()
        except SQLAlchemyError as exc:
            await self.db.rollback()
            raise AppError(
                "The templates table is missing. Run `alembic upgrade head` in the backend "
                "folder, then restart the API.",
                code="migration_needed",
            ) from exc
        # A record whose template is now built in (pipeline/template_layers) is shown once, as built
        # in.
        out += [
            self._out(row, used) for row in rows if not templates.is_built_in(row.kind, row.key)
        ]
        return out

    def _built_in_out(self, t: Any, used: dict[tuple[str, str], list[str]]) -> AdminTemplateOut:
        return AdminTemplateOut(
            id=f"{BUILT_IN_PREFIX}{t.kind}-{t.id}",
            kind=t.kind,
            key=t.id,
            name=t.name,
            description=t.description,
            css=t.css,
            colors=list(t.colors) or None,
            built_in=True,
            published=True,
            changed_since_publish=False,
            check=None,
            default_in=sorted(set(used.get((t.kind, t.id), []))),
        )

    async def _row(self, template_id: uuid.UUID) -> CustomTemplate:
        row = await self.db.get(CustomTemplate, template_id)
        if row is None:
            raise NotFoundError("This template was not found.", code="template_not_found")
        return row

    async def get(self, template_id: str) -> AdminTemplateOut:
        """A template by its id: a record id, or "builtin-slides-horizon" for a built in one."""
        from pipeline import templates

        if template_id.startswith(BUILT_IN_PREFIX):
            kind, _, key = template_id[len(BUILT_IN_PREFIX) :].partition("-")
            found = (
                next((t for t in templates.catalog(kind) if t.id == key and not t.custom), None)
                if kind in DEFAULT_FIELD
                else None
            )
            if found is None:
                raise NotFoundError("This template was not found.", code="template_not_found")
            return self._built_in_out(found, await self._uses())
        try:
            record_id = uuid.UUID(template_id)
        except ValueError as exc:
            raise NotFoundError("This template was not found.", code="template_not_found") from exc
        return self._out(await self._row(record_id), await self._uses())

    async def create(self, data: AdminTemplateIn) -> AdminTemplateOut:
        from pipeline import templates

        if templates.is_built_in(data.kind, data.key) or data.key in templates.LEGACY:
            raise ConflictError("A built in template already has this id.", code="template_exists")
        taken = await self.db.execute(
            select(CustomTemplate.id).where(
                CustomTemplate.kind == data.kind, CustomTemplate.key == data.key
            )
        )
        if taken.first():
            raise ConflictError("A template already has this id.", code="template_exists")
        row = CustomTemplate(
            kind=data.kind,
            key=data.key,
            name=data.name,
            description=data.description,
            css=data.css,
            colors=list(data.colors) if data.colors else None,
            created_by=self.admin.id,
        )
        self.db.add(row)
        await self.db.flush()
        return self._out(row, await self._uses())

    async def update(self, template_id: uuid.UUID, data: AdminTemplateUpdate) -> AdminTemplateOut:
        row = await self._row(template_id)
        if data.name is not None:
            row.name = data.name
        if data.description is not None:
            row.description = data.description
        if data.css is not None:
            row.css = data.css  # the draft; lecturers keep the published CSS until it is published
        if "colors" in data.model_fields_set:
            row.colors = list(data.colors) if data.colors else None
        await self.db.flush()
        if row.published_css is not None:
            await refresh(self.db)  # a new name or description shows at once
        return self._out(row, await self._uses())

    async def check(self, template_id: uuid.UUID) -> AdminTemplateOut:
        from pipeline import template_check

        row = await self._row(template_id)
        css, kind = row.css, row.kind
        try:
            result = await anyio.to_thread.run_sync(template_check.check, css, kind)
        except RuntimeError as exc:
            raise AppError(str(exc), code="check_unavailable") from exc
        row.check = {
            **result,
            "css_hash": css_hash(css),
            "checked_at": datetime.now(UTC).isoformat(),
        }
        await self.db.flush()
        return self._out(row, await self._uses())

    async def publish(self, template_id: uuid.UUID) -> AdminTemplateOut:
        row = await self._row(template_id)
        check = row.check or {}
        if check.get("css_hash") != css_hash(row.css):
            raise ConflictError(
                "Check the template first: the CSS changed since its last check.",
                code="not_checked",
            )
        if not check.get("passed"):
            raise ConflictError("The template did not pass its check.", code="check_failed")
        row.published_css = row.css
        await self.db.flush()
        await refresh(self.db)
        return self._out(row, await self._uses())

    async def unpublish(self, template_id: uuid.UUID) -> AdminTemplateOut:
        row = await self._row(template_id)
        row.published_css = None
        await self.db.flush()
        await refresh(self.db)
        return self._out(row, await self._uses())

    async def delete(self, template_id: uuid.UUID) -> None:
        row = await self._row(template_id)
        await self.db.delete(row)
        await self.db.flush()
        await refresh(self.db)

    async def generate(self, data: GenerateIn, settings: Any) -> GeneratedTemplate:
        """The model writes an idea (unless given one) and the CSS, repaired against the rules
        and the full check (pipeline/template_ai.py). Nothing is saved."""
        from decimal import Decimal

        from app.services.model_service import ModelService
        from pipeline import template_ai
        from pipeline.llm import LLMError

        model = await ModelService(self.db, settings).run_model(self.admin)
        provider = settings.pipeline_provider
        try:
            made = await anyio.to_thread.run_sync(
                lambda: template_ai.generate(data.kind, provider, model, data.idea, data.name)
            )
        except LLMError as exc:
            raise AppError(
                f"The model could not write the template. ({exc})", code="generate_failed"
            ) from exc
        except RuntimeError as exc:
            raise AppError(str(exc), code="check_unavailable") from exc
        if made.get("cost"):
            self.db.add(
                UsageEvent(
                    user_id=self.admin.id,
                    project_id=None,
                    kind=UsageKind.PATCH,
                    model=str(model)[:80],
                    input_tokens=int(made["input_tokens"]),
                    output_tokens=int(made["output_tokens"]),
                    cost_usd=Decimal(str(made["cost"])).quantize(Decimal("0.0001")),
                )
            )
        check = made.get("check")
        return GeneratedTemplate(
            kind=data.kind,
            name=made["name"],
            key=made["key"],
            idea=made["idea"],
            description=made["description"],
            css=made["css"],
            check=TemplateCheck(
                passed=bool(check["passed"]),
                problems=list(check["problems"]),
                pages=int(check["pages"]),
                current=True,
            )
            if check
            else None,
            calls=int(made["calls"]),
        )

    async def preview(self, kind: str, css: str, colors: list[str] | None) -> list[ExamplePage]:
        """The example in a draft CSS, nothing saved. A lecture comes with every screen shown
        one under the other (no script runs in the editor's frame); Try as a student opens it
        screen by screen."""
        from pipeline import template_examples

        theme = theme_of(colors)
        if kind == "slides":
            made = await anyio.to_thread.run_sync(
                lambda: template_examples.example_slides("classic", theme, css=css)
            )
            return [ExamplePage(key=p["layout"], label=p["label"], html=p["html"]) for p in made]
        html = await anyio.to_thread.run_sync(
            lambda: template_examples.example_lesson("classic", theme, css=css)
        )
        return [ExamplePage(key="lesson", label="Example lecture", html=html)]


async def draft_page(db: AsyncSession, template_id: uuid.UUID, colors: list[str] | None) -> str:
    """The example lecture in a saved draft, as its own page (Try as a student)."""
    from pipeline import template_examples

    row = await db.get(CustomTemplate, template_id)
    if row is None or row.kind != "lesson":
        raise NotFoundError("This template was not found.", code="template_not_found")
    css, theme = row.css, theme_of(colors)
    html: str = await anyio.to_thread.run_sync(
        lambda: template_examples.example_lesson("classic", theme, css=css)
    )
    return html
