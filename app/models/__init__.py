"""Import every model here so Alembic and `Base.metadata` see all tables."""

from app.models.course import Course
from app.models.enums import ProjectMode, ProjectStatus, Role, ThemePreference, UsageKind
from app.models.project import Project, UsageEvent
from app.models.user import PasswordResetToken, RefreshToken, User

__all__ = [
    "Course",
    "PasswordResetToken",
    "Project",
    "ProjectMode",
    "ProjectStatus",
    "RefreshToken",
    "Role",
    "ThemePreference",
    "UsageEvent",
    "UsageKind",
    "User",
]
