"""Which model a run or a new picture uses, and the monthly limit.

Order, most specific first: the lecturer's own model (Admin, Users), the admin default
(Admin, Models, stored in `app_settings`), then the server settings. Only models of the
configured provider can be chosen, so an admin can not point runs at a provider the server
has no key for.

With Gemini, the models listed are the ones Gemini offers now (`gemini_catalog`), and only
those with a price in providers.json can be chosen: spend and the limits are counted from
those prices. Without the live list (another process, or Gemini not answering) the
providers.json list is used, with the same rules.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import SETTINGS_ROW, AppSettings, User
from app.services import gemini_catalog
from app.services.gemini_catalog import ListedModel, is_image_model, is_text_model

# What the lab found, shown next to each model on the Models page. Unknown models get none.
MODEL_NOTES = {
    "models/gemini-4-hydrogen": "Newest everyday model. Not tested in the lab yet.",
    "models/gemini-4-argon": (
        "Gemini 4 reasoning, faster than Carbon. No free tier. "
        "The price doubles on 1 December 2026."
    ),
    "models/gemini-4-carbon": (
        "Strongest. No free tier. The price doubles on 1 December 2026. Not tested in the lab yet."
    ),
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
    "gemini-nano-banana-2.1": "Newer version of 3.1 Flash Image, at the Flash Lite price.",
    "gemini-3.1-flash-image": "Twice the price of Flash Lite Image.",
    "gemini-2.5-flash-image": "Older. Google shuts it down on 15 March 2027.",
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
    # False when providers.json has no price for it: listed, but it can not be chosen.
    available: bool = True


def model_label(model_id: str) -> str:
    """'models/gemini-3.5-flash-lite' -> 'Gemini 3.5 Flash Lite'. Lecturers never see this."""
    name = model_id.rsplit("/", 1)[-1]
    if not name:
        return "Unknown"
    words = [w.upper() if w in ("ai", "gpt") else w.capitalize() for w in name.split("-")]
    return " ".join(words)


NO_PRICE = "No price in providers.json yet, so its spend could not count. Add one to use it."


def text_models(settings: Settings) -> list[ModelInfo]:
    from pipeline import config

    provider = config.get_provider(settings.pipeline_provider)
    priced = {m["id"]: m for m in provider.get("models", [])}
    if settings.pipeline_provider != "gemini":
        return [_text_info(m["id"], m) for m in priced.values()]
    catalog = gemini_catalog.current()
    listed = (
        catalog.models
        if catalog
        else tuple(ListedModel(id=i, methods=frozenset({"generateContent"})) for i in priced)
    )
    found = [_text_info(m.id, priced.get(m.id)) for m in listed if is_text_model(m)]
    return _ordered(found)


def image_models(settings: Settings) -> list[ModelInfo]:
    from pipeline import config

    provider = config.get_provider(settings.image_provider)
    priced = {m["id"]: m for m in provider.get("image_models", [])}
    if settings.image_provider != "gemini":
        return [_image_info(m["id"], m) for m in priced.values()]
    catalog = gemini_catalog.current()
    listed = (
        catalog.models
        if catalog
        else tuple(
            ListedModel(id=f"models/{i}", methods=frozenset({"generateContent"})) for i in priced
        )
    )
    # Image model ids go to the image API without "models/", as in providers.json.
    found = [_image_info(m.name, priced.get(m.name)) for m in listed if is_image_model(m)]
    return _ordered(found)


def _text_info(model_id: str, entry: dict[str, Any] | None) -> ModelInfo:
    available = entry is not None and entry.get("input_price") is not None
    return ModelInfo(
        id=model_id,
        label=model_label(model_id),
        input_price=entry.get("input_price") if entry else None,
        output_price=entry.get("output_price") if entry else None,
        note=MODEL_NOTES.get(model_id, "") if available else NO_PRICE,
        available=available or model_id.startswith("mock"),
    )


def _image_info(model_id: str, entry: dict[str, Any] | None) -> ModelInfo:
    available = entry is not None and entry.get("price_per_image") is not None
    return ModelInfo(
        id=model_id,
        label=model_label(model_id),
        price_per_image=entry.get("price_per_image") if entry else None,
        note=IMAGE_NOTES.get(model_id, "") if available else NO_PRICE,
        available=available or model_id.startswith("mock"),
    )


def _ordered(models: list[ModelInfo]) -> list[ModelInfo]:
    """Models that can be chosen first, newest name first within each group."""
    ready = sorted((m for m in models if m.available), key=lambda m: m.id, reverse=True)
    rest = sorted((m for m in models if not m.available), key=lambda m: m.id, reverse=True)
    return ready + rest


def prices(settings: Settings, model_id: str) -> tuple[float, float]:
    """USD per million input and output tokens, 0 when the model has no price."""
    from pipeline import config

    for model in config.get_provider(settings.pipeline_provider).get("models", []):
        if model["id"] == model_id:
            return float(model.get("input_price") or 0), float(model.get("output_price") or 0)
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
        known = {m.id for m in image_models(self.settings) if m.available}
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
        known = {m.id for m in text_models(self.settings) if m.available}
        return model_id if model_id in known else None
