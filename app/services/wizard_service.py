"""The last step of the wizard: create the project and queue its first run.

A failed project can be generated again: the wizard opens with its saved choices
(`setup`), and `rerun` queues a new run on the same project with the choices sent back.

Nothing calls the model here. The run is queued and the worker (app/worker.py) picks it
up. The usage limit is checked before queueing, and again by the worker before it starts.
"""

import math
import uuid
from decimal import Decimal
from typing import Any

import anyio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import (
    Course,
    Deck,
    DeckKind,
    Project,
    ProjectMode,
    ProjectStatus,
    Run,
    RunStatus,
    User,
)
from app.schemas.course import CourseDefaults, CreativeSettings
from app.schemas.project import ProjectOut
from app.schemas.wizard import EstimateOut, EstimateRequest, ProjectCreate
from app.services import course_logo, deck_service
from app.services.course_service import CourseService
from app.services.deck_service import DeckService
from app.services.model_service import ModelService, prices
from app.services.project_service import ProjectService, to_out
from app.services.run_settings import FIXED_KNOBS, build_request
from app.services.usage_service import UsageService

# Rough token counts per slide, from the lab's real runs on ch01 (Gemini 3.5 Flash Lite).
TOKENS_IN_PER_SLIDE = 900
TOKENS_OUT_PER_SLIDE = 350
TOKENS_IN_PER_CALL = 2_500  # system prompt and rules, paid on every call
TOKENS_PER_FIGURE = (1_500, 400)
TOKENS_OUT_PER_PLANNED_LINE = 60  # creative slides: the plan names each old slide's lines once


def estimate(data: EstimateRequest, settings: Settings, model: str) -> EstimateOut:
    """A price range for the run, at the prices of the model this lecturer's runs use."""
    creative = data.mode is ProjectMode.CREATIVE
    per_call = (
        int(FIXED_KNOBS["slides_per_call"])
        if data.mode.makes_slides
        else int(FIXED_KNOBS["lesson_part_size"])
    )
    # Creative slides: one planning call first, then about as many new slides as old ones at most.
    # Video: one script call for each chapter, about one chapter for each lecture part.
    calls = math.ceil(data.slide_count / per_call) * (
        2 if data.mode is ProjectMode.VIDEO else 1
    ) + (1 if creative else 0)
    figure_calls = data.figure_count if data.figure_mode == "rebuild" and not creative else 0
    price_in, price_out = prices(settings, model)
    tokens_in = calls * TOKENS_IN_PER_CALL + data.slide_count * TOKENS_IN_PER_SLIDE
    tokens_out = data.slide_count * TOKENS_OUT_PER_SLIDE
    base = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
    figures = (
        figure_calls
        * (TOKENS_PER_FIGURE[0] * price_in + TOKENS_PER_FIGURE[1] * price_out)
        / 1_000_000
    )
    repairs = int(FIXED_KNOBS["repair_loops"])
    # AI pictures: every figure is read once to sort it (unless rebuilding reads it anyway), and
    # at most one image call each. Charts and diagrams are skipped, so this is the most it costs.
    # Creative slides: at most the number of AI pictures the lecturer allows, with nothing to sort.
    if creative:
        picture_calls = data.picture_count
        base += (
            data.slide_count * TOKENS_OUT_PER_PLANNED_LINE * price_out
            + TOKENS_IN_PER_CALL * price_in
        ) / 1_000_000
    else:
        picture_calls = data.figure_count if data.picture_mode == "replace" else 0
    sorting = (
        picture_calls
        * (TOKENS_PER_FIGURE[0] * price_in + TOKENS_PER_FIGURE[1] * price_out)
        / 1_000_000
        if data.figure_mode != "rebuild" and not creative
        else 0.0
    )
    pictures = picture_calls * image_price(settings) + sorting
    low = base + figures + pictures
    high = base * (1 + repairs) + figures + pictures  # every call needs its one repair
    return EstimateOut(
        calls=calls,
        slides_per_call=per_call,
        max_repairs_per_call=repairs,
        extra_figure_calls=figure_calls,
        low_usd=f"{low:.2f}",
        high_usd=f"{max(high, low):.2f}",
        picture_calls=picture_calls,
        picture_usd=f"{pictures:.2f}",
    )


IMAGE_PRICE_GUESS = 0.04  # USD per picture when the image model has no listed price


def image_price(settings: Settings) -> float:
    from pipeline import config, images

    try:
        provider = config.get_provider(settings.image_provider)
    except KeyError:
        return IMAGE_PRICE_GUESS
    price = images.model_entry(provider, settings.image_model).get("price_per_image")
    return float(price) if price is not None else IMAGE_PRICE_GUESS


class WizardService:
    def __init__(self, db: AsyncSession, user: User, settings: Settings) -> None:
        self.db = db
        self.user = user
        self.settings = settings

    async def create(self, data: ProjectCreate) -> tuple[ProjectOut, uuid.UUID]:
        course, deck = await self._checked(data)
        project = Project(owner_id=self.user.id)
        self._fill(project, data)
        self.db.add(project)
        await self.db.flush()
        run_id = await self._queue(project, course, deck, data)
        await self.db.refresh(project)
        return to_out(project, course), run_id

    async def setup(self, project_id: uuid.UUID) -> ProjectCreate:
        """The choices a project was made with, to open the wizard again with them."""
        project, _ = await ProjectService(self.db, self.user.id).get_pair(project_id)
        deck = await self.db.get(Deck, project.deck_id) if project.deck_id else None
        if deck is None or deck.owner_id != self.user.id:
            raise NotFoundError(
                "The deck of this project is gone. Upload it again in a new project.",
                code="deck_not_found",
            )
        return ProjectCreate.model_validate(
            {
                **project.settings,
                "course_id": project.course_id,
                "deck_id": deck.id,
                "title": project.title,
                "save_as_course_default": False,
            }
        )

    async def rerun(
        self, project_id: uuid.UUID, data: ProjectCreate
    ) -> tuple[ProjectOut, uuid.UUID]:
        """Generate a failed project again, with the choices sent (changed or not).

        Only a failed project: a finished one has a result, and edits, that a new run would
        hide. The old run stays in the history.
        """
        project, _ = await ProjectService(self.db, self.user.id).get_pair(project_id)
        if project.status is not ProjectStatus.FAILED:
            raise ConflictError(
                "Only a project that failed can be generated again.", code="rerun_not_failed"
            )
        course, deck = await self._checked(data)
        self._fill(project, data)
        project.review_count = 0
        project.failed_count = 0
        await self.db.flush()
        run_id = await self._queue(project, course, deck, data)
        await self.db.refresh(project)
        return to_out(project, course), run_id

    async def _checked(self, data: ProjectCreate) -> tuple[Course, Deck]:
        course = await CourseService(self.db, self.user.id).get_model(data.course_id)
        deck = await DeckService(self.db, self.user.id).get_model(data.deck_id)
        known = {int(s["number"]) for s in deck.slides}
        unknown = sorted(set(data.slides) - known)
        if unknown:
            raise AppError(f"Slide {unknown[0]} is not in this deck.", code="slides_not_in_deck")
        # A deck uploaded for Video, or before the check at upload, may be pages: not for slides.
        if data.mode in (ProjectMode.SLIDES, ProjectMode.LESSON) and deck.kind is DeckKind.PDF:
            source = deck_service.decks_dir() / deck.storage_id / "source.pdf"
            if source.exists() and await anyio.to_thread.run_sync(
                deck_service.page_document, source
            ):
                raise AppError(deck_service.PAGES_MESSAGE, code="not_slides")
        if data.mode is ProjectMode.PDF_SLIDES and deck.kind is not DeckKind.PDF:
            # A PowerPoint slide was made as one slide: it is never split. Slides mode is for it.
            raise AppError(
                "PDF to slides needs a PDF. Use Slides for a PowerPoint.",
                code="pdf_slides_needs_pdf",
            )
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)
        return course, deck

    @staticmethod
    def _logo(course: Course, place: str | None = None) -> dict[str, Any]:
        """The course logo as it is now, kept with the run, and where it goes on slides, and
        whether the course ends its decks and lectures with a Thank you (row 222)."""
        defaults = CourseDefaults.model_validate(course.defaults)
        return course_logo.knobs(course.id, place or defaults.slides_logo) | {
            "thank_you": defaults.thank_you_slide
        }

    @staticmethod
    def _fill(project: Project, data: ProjectCreate) -> None:
        project.course_id = data.course_id
        project.deck_id = data.deck_id
        project.title = data.title
        project.mode = data.mode
        project.status = ProjectStatus.PROCESSING
        project.slide_count = len(data.slides)
        project.settings = data.model_dump(
            mode="json", exclude={"course_id", "deck_id", "title", "save_as_course_default"}
        )

    async def _queue(
        self, project: Project, course: Course, deck: Deck, data: ProjectCreate
    ) -> uuid.UUID:
        models = ModelService(self.db, self.settings)
        model = await models.run_model(self.user)
        image_model = await models.image_model()
        run = Run(
            project_id=project.id,
            owner_id=self.user.id,
            status=RunStatus.QUEUED,
            model=model,
            request=build_request(
                data,
                deck,
                self.settings,
                model,
                image_model,
                course.code,
                self._logo(
                    course,
                    data.look.logo_place
                    if data.mode.slides_settings or data.mode is ProjectMode.CREATIVE
                    else None,
                ),
                style_guide=str((course.defaults or {}).get("style_guide") or ""),
            ),
            progress={"done": 0, "total": len(data.slides), "message": "Waiting to start"},
            summary={},
            cost_usd=Decimal("0"),
        )
        self.db.add(run)

        if data.save_as_course_default:
            defaults = CourseDefaults.model_validate(course.defaults)
            # Only the choices of this project's mode: saving from a slides project once reset
            # the lecture's slide structure, and a lecture the slides' change level (row 217).
            look = {"font": data.look.font}
            if data.mode.slides_settings:
                own = {
                    "slides_look": data.look.slides_look,
                    "slides_change_level": data.slides_ai.change_level,
                    "slides_layouts": data.slides_ai.layouts,
                    "figure_mode": data.slides_ai.figure_mode,
                    "slides_pictures": data.slides_ai.pictures,
                    "slides_footer": data.slides_ai.footer,
                }
            elif data.mode is ProjectMode.VIDEO:
                # Chapters belong to this book only. Saving them, or the lecture choices this
                # project did not show, would change the course's lecture defaults.
                own = {"lesson_template": data.look.lesson_template}
            elif data.mode is ProjectMode.CREATIVE:
                own = {
                    "slides_look": data.look.slides_look,
                    "creative": CreativeSettings.model_validate(
                        data.creative_ai.model_dump(exclude={"layouts", "footer"})
                    ),
                    "creative_layouts": data.creative_ai.layouts,
                    "slides_footer": data.creative_ai.footer,
                }
            else:
                lesson = data.lesson_ai
                own = {
                    "lesson_template": data.look.lesson_template,
                    "keep_slide_structure": False,  # always regrouped
                    "lesson_components": lesson.components,
                    "lesson_ai_explanations": lesson.ai_explanations,
                    "lesson_figure_mode": lesson.figure_mode,
                    "lesson_diagram_kinds": lesson.diagram_kinds,
                    "lesson_unverified": lesson.unverified,
                    "lesson_show_original": lesson.show_original_button,
                    "lesson_pictures": lesson.pictures,
                }
            if data.look.logo_place and (
                data.mode.slides_settings or data.mode is ProjectMode.CREATIVE
            ):
                own["slides_logo"] = data.look.logo_place
            defaults = defaults.model_copy(update=look | own)
            course.defaults = defaults.model_dump()
            course.colors = list(data.look.colors)

        await self.db.flush()
        return run.id
