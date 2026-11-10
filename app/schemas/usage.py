import uuid
from datetime import date
from decimal import Decimal

from pydantic import field_serializer

from app.models.enums import ProjectMode
from app.schemas.common import OutModel


class UsageSummary(OutModel):
    spent_usd: Decimal
    limit_usd: Decimal
    resets_on: date
    limit_reached: bool

    @field_serializer("spent_usd", "limit_usd")
    def _money(self, value: Decimal) -> str:
        # Money travels as a string so no float rounding happens in transit.
        return f"{value:.2f}"


class DaySpend(OutModel):
    day: date
    cost_usd: Decimal

    @field_serializer("cost_usd")
    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class ProjectSpend(OutModel):
    project_id: uuid.UUID | None
    title: str
    course_code: str
    mode: ProjectMode | None
    runs: int
    cost_usd: Decimal

    @field_serializer("cost_usd")
    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class UsageDetails(OutModel):
    """The Usage and plan page: this month's spend, what it bought, and where it went."""

    summary: UsageSummary
    month_start: date
    runs: int
    slides_converted: int
    figures_read: int
    average_per_run_usd: Decimal
    per_day: list[DaySpend]
    per_project: list[ProjectSpend]

    @field_serializer("average_per_run_usd")
    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"
