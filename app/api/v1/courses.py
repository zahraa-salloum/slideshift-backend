import uuid

import anyio
from fastapi import APIRouter, File, Response, UploadFile, status

from app.api.deps import CurrentUser, DbDep
from app.core.errors import NotFoundError
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate, LogoBackgroundIn
from app.services import course_logo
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


@router.put("/{course_id}/logo", response_model=CourseOut)
async def set_logo(
    course_id: uuid.UUID, user: CurrentUser, db: DbDep, logo: UploadFile = File(...)
) -> CourseOut:
    """A PNG or JPEG up to 2 MB. The server keeps a redrawn copy (pixels only), never the file."""
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    data = await logo.read(course_logo.MAX_LOGO_BYTES + 1)
    await anyio.to_thread.run_sync(course_logo.save, course.id, data)
    return await courses.get(course.id)


@router.post("/{course_id}/logo/background", response_model=CourseOut)
async def logo_background(
    course_id: uuid.UUID, body: LogoBackgroundIn, user: CurrentUser, db: DbDep
) -> CourseOut:
    """Remove the logo's flat background, or put it back."""
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    await anyio.to_thread.run_sync(course_logo.set_background, course.id, body.remove)
    return await courses.get(course.id)


@router.get("/{course_id}/logo")
async def get_logo(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> Response:
    course = await CourseService(db, user.id).get_model(course_id)
    png = course_logo.picture(course.id)
    if png is None:
        raise NotFoundError("This course has no logo.", code="no_logo")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.delete("/{course_id}/logo", response_model=CourseOut)
async def remove_logo(course_id: uuid.UUID, user: CurrentUser, db: DbDep) -> CourseOut:
    courses = CourseService(db, user.id)
    course = await courses.get_model(course_id)
    course_logo.remove(course.id)
    return await courses.get(course.id)
