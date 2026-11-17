import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.security import create_previews_token
from app.schemas.project import (
    ProjectCreated,
    ProjectOut,
    ProjectPage,
    ProjectQuery,
    ProjectUpdate,
    with_previews,
)
from app.schemas.run import RunOut
from app.schemas.wizard import EstimateOut, EstimateRequest, ProjectCreate
from app.services.model_service import ModelService
from app.services.project_service import ProjectService
from app.services.run_service import RunService
from app.services.wizard_service import WizardService, estimate

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=ProjectPage)
async def list_projects(
    query: Annotated[ProjectQuery, Query()], user: CurrentUser, db: DbDep, settings: SettingsDep
) -> ProjectPage:
    page = await ProjectService(db, user.id).list_page(query)
    with_previews(page.items, create_previews_token(settings, user.id))
    return page


@router.post("", response_model=ProjectCreated, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> ProjectCreated:
    """Create the project and queue its first run. The worker does the model calls."""
    project, run_id = await WizardService(db, user, settings).create(body)
    return ProjectCreated(project=project, run_id=run_id)


@router.post("/estimate", response_model=EstimateOut)
async def estimate_run(
    body: EstimateRequest, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> EstimateOut:
    model = await ModelService(db, settings).run_model(user)
    return estimate(body, settings, model)


@router.get("/{project_id}/run", response_model=RunOut)
async def get_run(project_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    return await RunService(db, user.id).get(project_id)


@router.post("/{project_id}/run/cancel", response_model=RunOut)
async def cancel_run(project_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    return await RunService(db, user.id).cancel(project_id)


@router.get("/{project_id}/setup", response_model=ProjectCreate)
async def project_setup(
    project_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> ProjectCreate:
    """The wizard choices of a project, for "Generate again". Never calls the model."""
    return await WizardService(db, user, settings).setup(project_id)


@router.post(
    "/{project_id}/rerun", response_model=ProjectCreated, status_code=status.HTTP_201_CREATED
)
async def rerun_project(
    project_id: uuid.UUID,
    body: ProjectCreate,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> ProjectCreated:
    """Queue a new run of a failed project with these choices. The worker does the calls."""
    project, run_id = await WizardService(db, user, settings).rerun(project_id, body)
    return ProjectCreated(project=project, run_id=run_id)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, user: CurrentUser, db: DbDep) -> ProjectOut:
    # Opening a project only reads stored results. It never calls the model.
    return await ProjectService(db, user.id).get(project_id)


@router.patch("/{project_id}", response_model=ProjectOut)
async def rename_project(
    project_id: uuid.UUID, body: ProjectUpdate, user: CurrentUser, db: DbDep
) -> ProjectOut:
    return await ProjectService(db, user.id).rename(project_id, body.title)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    await ProjectService(db, user.id).delete(project_id)
