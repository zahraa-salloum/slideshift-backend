"""Monthly spend per lecturer against the limit the admin sets.

At the limit, AI actions pause. Viewing, editing by hand and downloading still work, so
only endpoints that spend money call `ensure_within_limit`.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import UsageLimitError
from app.models import UsageEvent, User
from app.schemas.usage import UsageSummary
from app.services.model_service import ModelService


def month_bounds(today: date) -> tuple[datetime, date]:
    start = datetime(today.year, today.month, 1, tzinfo=UTC)
    next_month = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    return start, next_month


class UsageService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def summary(self, user: User, today: date | None = None) -> UsageSummary:
        start, resets_on = month_bounds(today or datetime.now(UTC).date())
        spent = (
            await self.db.execute(
                select(func.coalesce(func.sum(UsageEvent.cost_usd), 0)).where(
                    UsageEvent.user_id == user.id, UsageEvent.created_at >= start
                )
            )
        ).scalar_one()
        spent = Decimal(str(spent))
        limit = await ModelService(self.db, self.settings).limit_for(user)
        return UsageSummary(
            spent_usd=spent, limit_usd=limit, resets_on=resets_on, limit_reached=spent >= limit
        )

    async def ensure_within_limit(self, user: User) -> None:
        if (await self.summary(user)).limit_reached:
            raise UsageLimitError(
                "You reached this month's limit. AI changes pause until it resets, "
                "but you can still view, edit by hand and download."
            )
