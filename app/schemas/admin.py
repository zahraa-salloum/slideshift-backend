"""The admin pages: costs, errors, runs, users and models. Admin only (app/api/v1/admin.py)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from app.models.enums import ProjectMode, Role, RunStatus
from app.schemas.common import ApiModel, Money, Money3, OutModel, _Clean

Month = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
ModelId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120), _Clean
]
LimitUsd = Annotated[Decimal, Field(gt=0, le=10_000, max_digits=7, decimal_places=2)]
Tone = Literal["ok", "warn", "error", "info"]
ResultFilter = Literal["passed", "review", "failed", "stopped", "running"]


class Months(OutModel):
    current: str
    months: list[str]


# ------------------------------------------------------------------ costs


class DayCost(OutModel):
    day: date
    lesson_usd: Money
    slides_usd: Money
    other_usd: Money


class KindCost(OutModel):
    kind: str
    label: str
    cost_usd: Money
    share: float


class LimitRow(OutModel):
    user_id: uuid.UUID
    full_name: str
    spent_usd: Money
    limit_usd: Money


class CostsOut(OutModel):
    month: str
    spend_usd: Money
    lecturers: int
    runs: int
    slide_runs: int
    lesson_runs: int
    slides_total: int
    slides_passed: int
    cost_per_passed_slide_usd: Money3 | None
    per_day: list[DayCost]
    by_kind: list[KindCost]
    closest: list[LimitRow]


# ------------------------------------------------------------------ errors


class ErrorKind(OutModel):
    kind: str
    label: str
    group: str
    count: int
    last_seen: datetime | None
    action: str


class AutoFix(OutModel):
    kind: str
    label: str
    count: int
    why: str


class ErrorsOut(OutModel):
    month: str
    failed_calls: int
    unusable_replies: int
    repair_needed: int
    repair_fixed: int
    runs_failed: int
    runs_total: int
    kinds: list[ErrorKind]
    auto_fixes: list[AutoFix]


# ------------------------------------------------------------------ runs


class Result(OutModel):
    label: str
    tone: Tone


class RunRow(OutModel):
    id: uuid.UUID
    short_id: str
    project_id: uuid.UUID
    project_title: str
    owner_id: uuid.UUID
    owner_name: str
    mode: ProjectMode
    model: str
    model_label: str
    status: RunStatus
    result: Result
    cost_usd: Money
    seconds: float | None
    created_at: datetime


class Option(OutModel):
    id: str
    label: str


class RunPage(OutModel):
    items: list[RunRow]
    total: int
    page: int
    page_size: int
    lecturers: list[Option]
    models: list[Option]


class TimeSegment(OutModel):
    key: str
    label: str
    seconds: float


class Attempt(OutModel):
    step: str
    part: str
    input_tokens: int
    output_tokens: int
    seconds: float
    result: Result


class RunDetail(RunRow):
    owner_email: str
    error: str
    input_tokens: int
    output_tokens: int
    calls: int
    calls_note: str
    time_total: float | None
    time: list[TimeSegment]
    attempts: list[Attempt]
    has_file: bool


# ------------------------------------------------------------------ users


class AdminUserRow(OutModel):
    id: uuid.UUID
    full_name: str
    email: str
    role: Role
    courses: list[str]
    spent_usd: Money
    limit_usd: Money
    own_limit: bool
    limit_reached: bool
    pipeline_model: str | None


class AdminUserPage(OutModel):
    items: list[AdminUserRow]
    total: int
    page: int
    page_size: int


class AdminUserUpdate(ApiModel):
    """Only the fields sent change. null puts the lecturer back on the default.

    `role` has no default to go back to, so it takes a role and never null.
    """

    pipeline_model: ModelId | None = None
    monthly_limit_usd: LimitUsd | None = None
    role: Role | None = None

    @field_validator("role")
    @classmethod
    def _role_is_set(cls, value: Role | None) -> Role | None:
        if value is None:
            raise ValueError("Choose lecturer or admin.")
        return value


# ------------------------------------------------------------------ models


class ModelOption(OutModel):
    id: str
    label: str
    input_price: float | None
    output_price: float | None
    price_per_image: float | None
    note: str
    recommended: bool
    # False: listed by the provider but without a price, so it can not be chosen yet.
    available: bool


class AdminSettingsOut(OutModel):
    provider: str
    image_provider: str
    # When the Gemini model list was read; null when the saved providers.json list is shown.
    listed_at: datetime | None
    # Why the live list could not be read, if it could not.
    list_error: str | None
    models: list[ModelOption]
    image_models: list[ModelOption]
    pipeline_model: str
    image_model: str
    monthly_limit_usd: Money
    users_with_own_model: int
    users_with_own_limit: int


class AdminSettingsIn(ApiModel):
    pipeline_model: ModelId
    image_model: ModelId
    monthly_limit_usd: LimitUsd
