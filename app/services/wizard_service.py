"""The last step of the wizard: create the project and queue its first run.

Nothing calls the model here. The run is queued and the worker (app/worker.py) picks it
up. The usage limit is checked before queueing, and again by the worker before it starts.
"""

import math
import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Project, ProjectMode, ProjectStatus, Run, RunStatus, User
from app.schemas.course import CourseDefaults
from app.schemas.project import ProjectOut
from app.schemas.wizard import EstimateOut, EstimateRequest, ProjectCreate
from app.services.course_service import CourseService
from app.services.deck_service import DeckService
from app.services.project_service import to_out
from app.services.run_settings import FIXED_KNOBS, build_request
from app.services.usage_service import UsageService

# Rough token counts per slide, from the lab's real runs on ch01 (Gemini 3.5 Flash Lite).
TOKENS_IN_PER_SLIDE = 900
TOKENS_OUT_PER_SLIDE = 350
TOKENS_IN_PER_CALL = 2_500  # system prompt and rules, paid on every call
TOKENS_PER_FIGURE = (1_500, 400)


def model_prices(settings: Settings) -> tuple[float, float]:
    """USD per million input and output tokens of the configured model, from providers.json."""
    from pipeline import config

    provider = config.get_provider(settings.pipeline_provider)
    for model in provider.get("models", []):
        if model.get("id") == settings.pipeline_model:
            return float(model.get("input_price") or 0), float(model.get("output_price") or 0)
    return 0.0, 0.0


def estimate(data: EstimateRequest, settings: Settings) -> EstimateOut:
    per_call = (
        int(FIXED_KNOBS["slides_per_call"])
        if data.mode is ProjectMode.SLIDES
        else int(FIXED_KNOBS["lesson_part_size"])
    )
    calls = math.ceil(data.slide_count / per_call)
    figure_calls = data.figure_count if data.figure_mode == "rebuild" else 0
    price_in, price_out = model_prices(settings)
    tokens_in = calls * TOKENS_IN_PER_CALL + data.slide_count * TOKENS_IN_PER_SLIDE
    tokens_out = data.slide_count * TOKENS_OUT_PER_SLIDE
    base = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
    figures = (
        figure_calls
        * (TOKENS_PER_FIGURE[0] * price_in + TOKENS_PER_FIGURE[1] * price_out)
        / 1_000_000
    )
    repairs = int(FIXED_KNOBS["repair_loops"])
    low = base + figures
    high = base * (1 + repairs) + figures  # every call needs its one repair
    return EstimateOut(
        calls=calls,
        slides_per_call=per_call,
        max_repairs_per_call=repairs,
        extra_figure_calls=figure_calls,
        low_usd=f"{low:.2f}",
        high_usd=f"{max(high, low):.2f}",
    )


class WizardService:
    def __init__(self, db: AsyncSession, user: User, settings: Settings) -> None:
        self.db = db
        self.user = user
        self.settings = settings

    async def create(self, data: ProjectCreate) -> tuple[ProjectOut, uuid.UUID]:
        courses = CourseService(self.db, self.user.id)
        course = await courses.get_model(data.course_id)
        deck = await DeckService(self.db, self.user.id).get_model(data.deck_id)
        known = {int(s["number"]) for s in deck.slides}
        unknown = sorted(set(data.slides) - known)
        if unknown:
            raise AppError(f"Slide {unknown[0]} is not in this deck.", code="slides_not_in_deck")
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)

        project = Project(
            owner_id=self.user.id,
            course_id=course.id,
            deck_id=deck.id,
            title=data.title,
            mode=data.mode,
            status=ProjectStatus.PROCESSING,
            slide_count=len(data.slides),
            settings=data.model_dump(mode="json", exclude={"course_id", "deck_id", "title"}),
        )
        self.db.add(project)
        await self.db.flush()
        run = Run(
            project_id=project.id,
            owner_id=self.user.id,
            status=RunStatus.QUEUED,
            request=build_request(data, deck, self.settings),
            progress={"done": 0, "total": len(data.slides), "message": "Waiting to start"},
            summary={},
            cost_usd=Decimal("0"),
        )
        self.db.add(run)

        if data.save_as_course_default:
            defaults = CourseDefaults.model_validate(course.defaults)
            defaults = defaults.model_copy(
                update={
                    "slides_look": data.look.slides_look,
                    "lesson_template": data.look.lesson_template,
                    "font": data.look.font,
                    "slides_change_level": data.slides_ai.change_level,
                    "lesson_page_style": data.lesson_ai.page_style,
                    "keep_slide_structure": data.lesson_ai.structure == "keep",
                    "include_quiz": "quiz" in data.lesson_ai.components
                    or "quiz" in data.slides_ai.layouts,
                    "figure_mode": (
                        data.slides_ai if data.mode is ProjectMode.SLIDES else data.lesson_ai
                    ).figure_mode,
                }
            )
            course.defaults = defaults.model_dump()
            course.colors = list(data.look.colors)

        await self.db.flush()
        await self.db.refresh(project)
        return to_out(project, course), run.id
