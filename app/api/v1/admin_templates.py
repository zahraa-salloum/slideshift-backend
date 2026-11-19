"""Admin templates: make, check, publish and withdraw slide and lesson templates.

Every route needs an admin (AdminUser). A template reaches lecturers only once published, and it can
only be published when its check passed for exactly the CSS saved (template_service)."""

import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import AdminUser, DbDep, SettingsDep
from app.schemas.template import (
    AdminPreviewIn,
    AdminTemplateIn,
    AdminTemplateOut,
    AdminTemplateUpdate,
    ExamplePage,
    GeneratedTemplate,
    GenerateIn,
)
from app.services.template_service import TemplateService

router = APIRouter(prefix="/admin/templates", tags=["admin"])


@router.get("", response_model=list[AdminTemplateOut])
async def list_templates(admin: AdminUser, db: DbDep) -> list[AdminTemplateOut]:
    """Built in templates (read only) and every admin template, drafts included."""
    return await TemplateService(db, admin).list_all()


@router.get("/instructions")
async def instructions(admin: AdminUser) -> Response:
    """The template rules as a Markdown file, with two example prompts, to make a template with any
    AI chat and paste it into the editor (row 225)."""
    from pipeline import template_ai

    return Response(
        template_ai.instructions_md(),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="slideshift-template-instructions.md"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("", response_model=AdminTemplateOut, status_code=status.HTTP_201_CREATED)
async def create_template(body: AdminTemplateIn, admin: AdminUser, db: DbDep) -> AdminTemplateOut:
    return await TemplateService(db, admin).create(body)


@router.post("/generate", response_model=GeneratedTemplate)
async def generate_template(
    body: GenerateIn, admin: AdminUser, db: DbDep, settings: SettingsDep
) -> GeneratedTemplate:
    """The text model writes an idea (unless one is given) and the CSS, repaired against the rules
    and the full check. Nothing is saved: the editor shows the draft. Takes up to a minute."""
    return await TemplateService(db, admin).generate(body, settings)


@router.post("/preview", response_model=list[ExamplePage])
async def preview(body: AdminPreviewIn, admin: AdminUser, db: DbDep) -> list[ExamplePage]:
    """The example in a CSS being edited. Nothing is saved."""
    return await TemplateService(db, admin).preview(body.kind, body.css, body.colors)


@router.get("/{template_id}", response_model=AdminTemplateOut)
async def get_template(template_id: str, admin: AdminUser, db: DbDep) -> AdminTemplateOut:
    """A record id, or "builtin-slides-horizon" for a built in template (read only)."""
    return await TemplateService(db, admin).get(template_id[:120])


@router.patch("/{template_id}", response_model=AdminTemplateOut)
async def update_template(
    template_id: uuid.UUID, body: AdminTemplateUpdate, admin: AdminUser, db: DbDep
) -> AdminTemplateOut:
    """Saves the draft. Lecturers keep the published version until it is published again."""
    return await TemplateService(db, admin).update(template_id, body)


@router.post("/{template_id}/check", response_model=AdminTemplateOut)
async def check_template(template_id: uuid.UUID, admin: AdminUser, db: DbDep) -> AdminTemplateOut:
    """Renders the full example in three palettes (and three widths for a lecture) and runs the
    layout, colour and visible text checks on it. Takes a few seconds."""
    return await TemplateService(db, admin).check(template_id)


@router.post("/{template_id}/publish", response_model=AdminTemplateOut)
async def publish_template(template_id: uuid.UUID, admin: AdminUser, db: DbDep) -> AdminTemplateOut:
    return await TemplateService(db, admin).publish(template_id)


@router.post("/{template_id}/unpublish", response_model=AdminTemplateOut)
async def unpublish_template(
    template_id: uuid.UUID, admin: AdminUser, db: DbDep
) -> AdminTemplateOut:
    """No longer offered. Courses that start with it fall back to Classic; lectures already made
    keep their look."""
    return await TemplateService(db, admin).unpublish(template_id)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(template_id: uuid.UUID, admin: AdminUser, db: DbDep) -> None:
    await TemplateService(db, admin).delete(template_id)
