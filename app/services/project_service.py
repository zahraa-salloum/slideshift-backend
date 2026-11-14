"""Reading and managing a lecturer's projects. Creating a project (upload and run) comes
with the new project wizard and the pipeline."""

import uuid

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import Course, Project
from app.schemas.course import CourseRef
from app.schemas.project import ProjectOut, ProjectPage, ProjectQuery, StatusCounts

_SORTS = {
    "last_edited": Project.updated_at.desc(),
    "created": Project.created_at.desc(),
    "title": func.lower(Project.title).asc(),
}


def to_out(project: Project, course: Course) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        title=project.title,
        mode=project.mode,
        status=project.status,
        course=CourseRef(id=course.id, code=course.code),
        slide_count=project.slide_count,
        review_count=project.review_count,
        failed_count=project.failed_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


class ProjectService:
    def __init__(self, db: AsyncSession, owner_id: uuid.UUID) -> None:
        self.db = db
        self.owner_id = owner_id

    def _base(self) -> Select[Project, Course]:
        return (
            select(Project, Course)
            .join(Course, Course.id == Project.course_id)
            .where(Project.owner_id == self.owner_id)
        )

    async def list_page(self, query: ProjectQuery) -> ProjectPage:
        scoped = self._base()
        if query.course_id:
            scoped = scoped.where(Project.course_id == query.course_id)
        if query.mode:
            scoped = scoped.where(Project.mode == query.mode)

        # Tab counts ignore the status filter, so every tab shows its own number.
        counts = await self._status_counts(scoped)

        filtered = scoped.where(Project.status == query.status) if query.status else scoped
        total = (
            await self.db.execute(select(func.count()).select_from(filtered.subquery()))
        ).scalar_one()
        rows = (
            await self.db.execute(
                filtered.order_by(_SORTS[query.sort], Project.id)
                .limit(query.limit)
                .offset(query.offset)
            )
        ).all()
        course_count = (
            await self.db.execute(
                select(func.count(func.distinct(Project.course_id))).where(
                    Project.owner_id == self.owner_id
                )
            )
        ).scalar_one()
        return ProjectPage(
            items=[to_out(p, c) for p, c in rows],
            total=total,
            counts=counts,
            course_count=course_count,
        )

    async def get(self, project_id: uuid.UUID) -> ProjectOut:
        project, course = await self._get_pair(project_id)
        return to_out(project, course)

    async def rename(self, project_id: uuid.UUID, title: str) -> ProjectOut:
        project, course = await self._get_pair(project_id)
        project.title = title
        await self.db.flush()
        await self.db.refresh(project)
        return to_out(project, course)

    async def delete(self, project_id: uuid.UUID) -> None:
        project, _ = await self._get_pair(project_id)
        await self.db.delete(project)

    async def get_pair(self, project_id: uuid.UUID) -> tuple[Project, Course]:
        """The lecturer's own project and its course; not found for anyone else's."""
        return await self._get_pair(project_id)

    async def _get_pair(self, project_id: uuid.UUID) -> tuple[Project, Course]:
        row = (await self.db.execute(self._base().where(Project.id == project_id))).first()
        if row is None:
            raise NotFoundError("Project not found.", code="project_not_found")
        return row[0], row[1]

    async def _status_counts(self, scoped: Select[Project, Course]) -> StatusCounts:
        sub = scoped.with_only_columns(Project.status.label("status")).subquery()
        rows = (
            await self.db.execute(select(sub.c.status, func.count()).group_by(sub.c.status))
        ).all()
        counts = {str(status): int(n) for status, n in rows}
        return StatusCounts(all=sum(counts.values()), **counts)
