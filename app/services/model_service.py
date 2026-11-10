"""Which model a run or a new picture uses, and the monthly limit.

Order, most specific first: the lecturer's own model (Admin, Users), the admin default
(Admin, Models, stored in `app_settings`), then the server settings. Only models of the
configured provider can be chosen, so an admin can not point runs at a provider the server
has no key for.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import SETTINGS_ROW, AppSettings, User

# What the lab found, shown next to each model on the Models page. Unknown models get none.
MODEL_NOTES = {
    "models/gemini-3.5-flash-lite": (
        "Tested in the lab: follows the format and plans rich lectures."
    ),
    "models/gemini-3.1-flash-lite": "Cheapest. Not tested in the lab yet.",
    "models/gemini-3.6-flash": "Stronger, costs about 2.5 times more.",
    "models/gemini-3.8-flash": "The price doubles on 1 January 2027.",
    "models/gemini-3.1-pro-preview": "Strongest. Preview model with no free tier.",
    "mock-model": "Offline fake model for development. Costs nothing.",
}
IMAGE_NOTES = {
    "gemini-3-pro-image": "Better text inside pictures.",
    "mock-image": "Offline fake image model for development.",
}


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str
    input_price: float | None = None
    output_price: float | None = None
    price_per_image: float | None = None
    note: str = ""


def model_label(model_id: str) -> str:
    """'models/gemini-3.5-flash-lite' -> 'Gemini 3.5 Flash Lite'. Lecturers never see this."""
    name = model_id.rsplit("/", 1)[-1]
    if not name:
        return "Unknown"
    words = [w.upper() if w in ("ai", "gpt") else w.capitalize() for w in name.split("-")]
    return " ".join(words)


def text_models(settings: Settings) -> list[ModelInfo]:
    from pipeline import config

    provider = config.get_provider(settings.pipeline_provider)
    return [
        ModelInfo(
            id=m["id"],
            label=model_label(m["id"]),
            input_price=m.get("input_price"),
            output_price=m.get("output_price"),
            note=MODEL_NOTES.get(m["id"], ""),
        )
        for m in provider.get("models", [])
    ]


def image_models(settings: Settings) -> list[ModelInfo]:
    from pipeline import config

    provider = config.get_provider(settings.image_provider)
    return [
        ModelInfo(
            id=m["id"],
            label=model_label(m["id"]),
            price_per_image=m.get("price_per_image"),
            note=IMAGE_NOTES.get(m["id"], ""),
        )
        for m in provider.get("image_models", [])
    ]


def prices(settings: Settings, model_id: str) -> tuple[float, float]:
    """USD per million input and output tokens, 0 when the model has no price."""
    for model in text_models(settings):
        if model.id == model_id:
            return float(model.input_price or 0), float(model.output_price or 0)
    return 0.0, 0.0


class ModelService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def row(self) -> AppSettings | None:
        return await self.db.get(AppSettings, SETTINGS_ROW)

    async def default_model(self) -> str:
        row = await self.row()
        return self._known(row.pipeline_model if row else None) or self.settings.pipeline_model

    async def run_model(self, user: User) -> str:
        """The model a new run of this lecturer is sent to."""
        return self._known(user.pipeline_model) or await self.default_model()

    async def image_model(self) -> str:
        row = await self.row()
        chosen = row.image_model if row else None
        known = {m.id for m in image_models(self.settings)}
        return chosen if chosen in known else self.settings.image_model

    async def default_limit(self) -> Decimal:
        row = await self.row()
        if row and row.monthly_limit_usd is not None:
            return row.monthly_limit_usd
        return self.settings.default_monthly_limit_usd

    async def limit_for(self, user: User) -> Decimal:
        return user.monthly_limit_usd or await self.default_limit()

    async def save(
        self,
        admin_id: uuid.UUID,
        pipeline_model: str,
        image_model: str,
        monthly_limit_usd: Decimal,
    ) -> AppSettings:
        row = await self.row()
        if row is None:
            row = AppSettings(id=SETTINGS_ROW)
            self.db.add(row)
        row.pipeline_model = pipeline_model
        row.image_model = image_model
        row.monthly_limit_usd = monthly_limit_usd
        row.updated_at = datetime.now(UTC)
        row.updated_by = admin_id
        await self.db.flush()
        return row

    def _known(self, model_id: str | None) -> str | None:
        """A stored model that the provider no longer lists is ignored, not sent."""
        if not model_id:
            return None
        return model_id if model_id in {m.id for m in text_models(self.settings)} else None
