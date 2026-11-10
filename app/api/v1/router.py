from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    courses,
    decks,
    editor,
    health,
    looks,
    me,
    projects,
    search,
)

api_router = APIRouter()
for module in (health, auth, me, courses, decks, looks, projects, editor, search, admin):
    api_router.include_router(module.router)
