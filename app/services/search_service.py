import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Course, Project
from app.schemas.search import SearchResults
from app.services.course_service import CourseService
from app.services.project_service import to_out


def _like(term: str) -> str:
    # Escape LIKE wildcards so a search for "100%" matches literally.
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class SearchService:
    def __init__(self, db: AsyncSession, owner_id: uuid.UUID) -> None:
        self.db = db
        self.owner_id = owner_id

    async def search(self, query: str, limit: int = 5) -> SearchResults:
        pattern = _like(query)
        project_rows = (
            await self.db.execute(
                select(Project, Course)
                .join(Course, Course.id == Project.course_id)
                .where(Project.owner_id == self.owner_id)
                .where(Project.title.ilike(pattern, escape="\\"))
                .order_by(Project.updated_at.desc())
                .limit(limit)
            )
        ).all()
        course_ids = (
            await self.db.execute(
                select(Course.id)
                .where(Course.owner_id == self.owner_id)
                .where(
                    or_(
                        Course.code.ilike(pattern, escape="\\"),
                        Course.name.ilike(pattern, escape="\\"),
                    )
                )
                .limit(limit)
            )
        ).scalars()
        wanted = set(course_ids)
        courses = [
            c for c in await CourseService(self.db, self.owner_id).list_all() if c.id in wanted
        ]
        return SearchResults(
            query=query, projects=[to_out(p, c) for p, c in project_rows], courses=courses
        )
