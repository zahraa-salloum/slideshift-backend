import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbDep
from app.schemas.project import ProjectOut, ProjectPage, ProjectQuery, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=ProjectPage)
async def list_projects(
    query: Annotated[ProjectQuery, Query()], user: CurrentUser, db: DbDep
) -> ProjectPage:
    return await ProjectService(db, user.id).list_page(query)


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
