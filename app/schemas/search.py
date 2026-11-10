from app.schemas.common import OutModel
from app.schemas.course import CourseOut
from app.schemas.project import ProjectOut


class SearchResults(OutModel):
    query: str
    projects: list[ProjectOut]
    courses: list[CourseOut]
