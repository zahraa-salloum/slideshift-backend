from fastapi import APIRouter

from app.api.v1 import auth, courses, health, me, projects, search

api_router = APIRouter()
for module in (health, auth, me, courses, projects, search):
    api_router.include_router(module.router)
