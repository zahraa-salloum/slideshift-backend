"""Import every model here so Alembic and `Base.metadata` see all tables."""

from app.models.ai_text import AiTextApproval
from app.models.app_setting import SETTINGS_ROW, AppSettings
from app.models.course import Course
from app.models.custom_template import CustomTemplate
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
from app.models.template_favorite import TemplateFavorite
from app.models.user import PasswordResetToken, RefreshToken, User, UserPhoto

__all__ = [
    "SETTINGS_ROW",
    "AiTextApproval",
    "AppSettings",
    "Course",
    "CustomTemplate",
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
    "TemplateFavorite",
    "ThemePreference",
    "UsageEvent",
    "UsageKind",
    "User",
    "UserPhoto",
]
