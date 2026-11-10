"""Import every model here so Alembic and `Base.metadata` see all tables."""

from app.models.course import Course
from app.models.deck import Deck
from app.models.enums import (
    DeckKind,
    ProjectMode,
    ProjectStatus,
    Role,
    RunStatus,
    ThemePreference,
    UsageKind,
)
from app.models.project import Project, UsageEvent
from app.models.run import Run
from app.models.user import PasswordResetToken, RefreshToken, User

__all__ = [
    "Course",
    "Deck",
    "DeckKind",
    "PasswordResetToken",
    "Project",
    "ProjectMode",
    "ProjectStatus",
    "RefreshToken",
    "Role",
    "Run",
    "RunStatus",
    "ThemePreference",
    "UsageEvent",
    "UsageKind",
    "User",
]
