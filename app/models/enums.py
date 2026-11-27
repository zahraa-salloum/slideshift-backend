from enum import StrEnum


class Role(StrEnum):
    LECTURER = "lecturer"
    ADMIN = "admin"


class ThemePreference(StrEnum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class ProjectMode(StrEnum):
    """Slides is template mode (PDF or PowerPoint). Lesson is the interactive lecture. Creative is
    template slides too, but new ones: written from the text of the deck, with AI pictures. Video is
    a narrated video for each chapter of a book or deck, each chapter planned as a lesson first."""

    SLIDES = "slides"
    LESSON = "lesson"
    CREATIVE = "creative"
    VIDEO = "video"

    @property
    def makes_slides(self) -> bool:
        """Slides and creative slides are both template slides: same editor, checks, downloads."""
        return self in (ProjectMode.SLIDES, ProjectMode.CREATIVE)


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


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DeckKind(StrEnum):
    PDF = "pdf"
    PPTX = "pptx"
