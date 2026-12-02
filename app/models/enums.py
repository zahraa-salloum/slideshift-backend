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
    # PDF to slides: Slides, but a PDF page too full for one slide (a book, lecture notes) becomes
    # several slides, planned by the model and checked by code (pipeline/split.py). Slides keeps one
    # slide a page.
    PDF_SLIDES = "pdf_slides"

    @property
    def makes_slides(self) -> bool:
        """Slides, PDF to slides and creative slides are all template slides: same editor, checks,
        downloads."""
        return self in (ProjectMode.SLIDES, ProjectMode.PDF_SLIDES, ProjectMode.CREATIVE)

    @property
    def slides_settings(self) -> bool:
        """Slides and PDF to slides share the lecturer's Slides choices (slides_ai) and course
        defaults."""
        return self in (ProjectMode.SLIDES, ProjectMode.PDF_SLIDES)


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
