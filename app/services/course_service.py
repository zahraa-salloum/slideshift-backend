"""Courses belong to one lecturer. Another lecturer's course is reported as not found,
never as forbidden, so ids can not be probed."""

import uuid

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.models import Course, Project, ProjectStatus
from app.schemas.course import CourseCreate, CourseDefaults, CourseOut, CourseUpdate
from app.services import course_logo

DUPLICATE = "You already have a course with this code in this term."


class CourseService:
    def __init__(self, db: AsyncSession, owner_id: uuid.UUID) -> None:
        self.db = db
        self.owner_id = owner_id

    async def list_all(self) -> list[CourseOut]:
        return await self._query()

    async def get(self, course_id: uuid.UUID) -> CourseOut:
        found = await self._query(course_id)
        if not found:
            raise NotFoundError("Course not found.", code="course_not_found")
        return found[0]

    async def get_model(self, course_id: uuid.UUID) -> Course:
        course = await self.db.get(Course, course_id)
        if course is None or course.owner_id != self.owner_id:
            raise NotFoundError("Course not found.", code="course_not_found")
        return course

    async def create(self, data: CourseCreate) -> CourseOut:
        course = Course(
            owner_id=self.owner_id,
            code=data.code,
            name=data.name,
            term=data.term,
            colors=data.colors,
            defaults=data.defaults.model_dump(),
        )
        self.db.add(course)
        await self._flush_unique()
        return await self.get(course.id)

    async def update(self, course_id: uuid.UUID, data: CourseUpdate) -> CourseOut:
        course = await self.get_model(course_id)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        if "defaults" in changes and data.defaults is not None:
            changes["defaults"] = data.defaults.model_dump()
        for key, value in changes.items():
            setattr(course, key, value)
        await self._flush_unique()
        return await self.get(course.id)

    async def delete(self, course_id: uuid.UUID) -> None:
        """Delete a course and all its projects (their runs and edits go with them).

        Refused while one of its projects is still being made, so a running worker never loses
        the project it writes to."""
        course = await self.get_model(course_id)
        busy = await self.db.scalar(
            select(func.count(Project.id)).where(
                Project.course_id == course.id, Project.status == ProjectStatus.PROCESSING
            )
        )
        if busy:
            raise ConflictError(
                "A project of this course is still being made. Wait for it to finish or stop it, "
                "then delete the course.",
                code="course_busy",
            )
        projects = (
            await self.db.execute(select(Project).where(Project.course_id == course.id))
        ).scalars()
        for project in projects:
            await self.db.delete(project)
        await self.db.delete(course)
        await self.db.flush()
        course_logo.remove(course.id)

    async def _flush_unique(self) -> None:
        try:
            async with self.db.begin_nested():
                await self.db.flush()
        except IntegrityError as exc:
            raise ConflictError(DUPLICATE, code="course_exists") from exc

    async def _query(self, course_id: uuid.UUID | None = None) -> list[CourseOut]:
        counts = (
            select(
                Project.course_id.label("course_id"),
                func.count(Project.id).label("total"),
                func.sum(case((Project.status == ProjectStatus.NEEDS_REVIEW, 1), else_=0)).label(
                    "review"
                ),
                func.sum(case((Project.status == ProjectStatus.FAILED, 1), else_=0)).label(
                    "failed"
                ),
            )
            .where(Project.owner_id == self.owner_id)
            .group_by(Project.course_id)
            .subquery()
        )
        stmt = (
            select(Course, counts.c.total, counts.c.review, counts.c.failed)
            .outerjoin(counts, counts.c.course_id == Course.id)
            .where(Course.owner_id == self.owner_id)
            .order_by(Course.code, Course.term)
        )
        if course_id is not None:
            stmt = stmt.where(Course.id == course_id)
        rows = (await self.db.execute(stmt)).all()
        return [
            CourseOut(
                id=course.id,
                code=course.code,
                name=course.name,
                term=course.term,
                colors=course.colors,
                defaults=CourseDefaults.model_validate(course.defaults),
                logo=course_logo.state(course.id),
                project_count=total or 0,
                needs_review_count=review or 0,
                failed_count=failed or 0,
                created_at=course.created_at,
                updated_at=course.updated_at,
            )
            for course, total, review, failed in rows
        ]
