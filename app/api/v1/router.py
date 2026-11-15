from fastapi import APIRouter

from app.api.v1 import (
    admin,
    admin_templates,
    auth,
    courses,
    decks,
    editor,
    health,
    looks,
    me,
    projects,
    search,
    templates,
)

api_router = APIRouter()
for module in (
    health,
    auth,
    me,
    courses,
    decks,
    looks,
    projects,
    editor,
    search,
    templates,
    admin_templates,
    admin,
):
    api_router.include_router(module.router)
