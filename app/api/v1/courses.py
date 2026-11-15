import uuid

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbDep
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate
from app.services.course_service import CourseService

router = APIRouter(prefix="/courses", tags=["courses"])


@router.get("", response_model=list[CourseOut])
async def list_courses(user: CurrentUser, db: DbDep) -> list[CourseOut]:
    return await CourseService(db, user.id).list_all()


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
async def create_course(body: CourseCreate, user: CurrentUser, db: DbDep) -> CourseOut:
    return await CourseService(db, user.id).create(body)


@router.get("/{course_id}", response_model=CourseOut)
async def get_course(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> CourseOut:
    return await CourseService(db, user.id).get(course_id)


@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_course(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    """Delete the course and every project in it. This can not be undone."""
    await CourseService(db, user.id).delete(course_id)


@router.patch("/{course_id}", response_model=CourseOut)
async def update_course(
    course_id: uuid.UUID, body: CourseUpdate, user: CurrentUser, db: DbDep
) -> CourseOut:
    return await CourseService(db, user.id).update(course_id, body)
