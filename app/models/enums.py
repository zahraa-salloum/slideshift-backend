from enum import StrEnum


class Role(StrEnum):
    LECTURER = "lecturer"
    ADMIN = "admin"


class ThemePreference(StrEnum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class ProjectMode(StrEnum):
    """Slides is template mode (PDF or PowerPoint). Lesson is the interactive lecture."""

    SLIDES = "slides"
    LESSON = "lesson"


class ProjectStatus(StrEnum):
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    READY = "ready"
    FAILED = "failed"


class UsageKind(StrEnum):
    RUN = "run"
    REPAIR = "repair"
    PATCH = "patch"
    IMAGE = "image"
