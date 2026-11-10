from datetime import date
from decimal import Decimal

from pydantic import field_serializer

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
