"""Admin pages. Every route needs an admin (AdminUser), checked on each request."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app.api.deps import AdminUser, DbDep, SettingsDep
from app.models import ProjectMode
from app.schemas.admin import (
    AdminSettingsIn,
    AdminSettingsOut,
    AdminUserPage,
    AdminUserRow,
    AdminUserUpdate,
    CostsOut,
    ErrorsOut,
    Month,
    Months,
    ResultFilter,
    RunDetail,
    RunPage,
)
from app.services.admin_service import AdminService, month_of

router = APIRouter(prefix="/admin", tags=["admin"])

Page = Annotated[int, Query(ge=1, le=10_000)]
Search = Annotated[str | None, Query(max_length=100)]


def _month(month: Month | None) -> str:
    return month or month_of(datetime.now(UTC))


@router.get("/months", response_model=Months)
async def months(admin: AdminUser, db: DbDep, settings: SettingsDep) -> Months:
    return await AdminService(db, settings, admin).months()


@router.get("/costs", response_model=CostsOut)
async def costs(
    admin: AdminUser, db: DbDep, settings: SettingsDep, month: Month | None = None
) -> CostsOut:
    return await AdminService(db, settings, admin).costs(_month(month))


@router.get("/errors", response_model=ErrorsOut)
async def errors(
    admin: AdminUser, db: DbDep, settings: SettingsDep, month: Month | None = None
) -> ErrorsOut:
    return await AdminService(db, settings, admin).errors(_month(month))


@router.get("/runs", response_model=RunPage)
async def runs(
    admin: AdminUser,
    db: DbDep,
    settings: SettingsDep,
    month: Month | None = None,
    page: Page = 1,
    q: Search = None,
    result: ResultFilter | None = None,
    mode: ProjectMode | None = None,
    owner: uuid.UUID | None = None,
    model: Annotated[str | None, Query(max_length=120)] = None,
) -> RunPage:
    return await AdminService(db, settings, admin).runs(
        _month(month), page, (q or "").strip() or None, result, mode, owner, model
    )


@router.get("/runs/{run_id}", response_model=RunDetail)
async def run_detail(
    run_id: uuid.UUID, admin: AdminUser, db: DbDep, settings: SettingsDep
) -> RunDetail:
    return await AdminService(db, settings, admin).run_detail(run_id)


@router.get("/runs/{run_id}/file")
async def run_file(
    run_id: uuid.UUID, admin: AdminUser, db: DbDep, settings: SettingsDep
) -> FileResponse:
    """The pipeline's full record of the run (prompts, replies, checks), for debugging."""
    path, name = await AdminService(db, settings, admin).run_file(run_id)
    return FileResponse(
        path,
        media_type="application/json",
        filename=name,
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/users", response_model=AdminUserPage)
async def users(
    admin: AdminUser,
    db: DbDep,
    settings: SettingsDep,
    month: Month | None = None,
    page: Page = 1,
    q: Search = None,
) -> AdminUserPage:
    return await AdminService(db, settings, admin).users(
        _month(month), page, (q or "").strip() or None
    )


@router.patch("/users/{user_id}", response_model=AdminUserRow)
async def update_user(
    user_id: uuid.UUID, body: AdminUserUpdate, admin: AdminUser, db: DbDep, settings: SettingsDep
) -> AdminUserRow:
    return await AdminService(db, settings, admin).update_user(user_id, body)


@router.get("/settings", response_model=AdminSettingsOut)
async def model_settings(
    admin: AdminUser, db: DbDep, settings: SettingsDep, refresh: bool = False
) -> AdminSettingsOut:
    """`?refresh=true` asks Gemini for its model list again (it is kept for 15 minutes)."""
    return await AdminService(db, settings, admin).model_settings(refresh=refresh)


@router.patch("/settings", response_model=AdminSettingsOut)
async def save_model_settings(
    body: AdminSettingsIn, admin: AdminUser, db: DbDep, settings: SettingsDep
) -> AdminSettingsOut:
    return await AdminService(db, settings, admin).save_model_settings(body)
