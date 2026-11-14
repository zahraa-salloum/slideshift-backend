"""The models Gemini offers right now, for the admin Models page.

Gemini's model list (`GET /v1beta/models`) is free and runs nothing. It is read when an admin
opens the Models page and kept for a while, so the page shows new models without a code
change and drops models Google no longer serves.

What can be chosen still depends on `providers.json`: the list has no prices, and spend and
the monthly limits are counted from the prices there. A model without a price is shown but
can not be chosen, so no run ever costs $0 by mistake.

The key comes from the environment (GEMINI_API_KEY) and is only sent as a header to Google.
It is never logged.
"""

import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)

LIST_URL = "https://generativelanguage.googleapis.com/v1beta/models"
CACHE_SECONDS = 15 * 60
TIMEOUT_SECONDS = 10.0
MAX_PAGES = 10

# Text models from this version on. Older ones were not good enough in the lab.
MIN_TEXT_VERSION = (3, 5)
# Name parts of models that do not write text the pipeline can use.
NOT_TEXT = (
    "image",
    "banana",
    "tts",
    "audio",
    "live",
    "embedding",
    "computer-use",
    "robotics",
    "veo",
    "lyria",
    "aqa",
    "transcribe",
    "translate",
    "omni",
    "decision",
)
_VERSION = re.compile(r"^gemini-(\d+)(?:\.(\d+))?-")


@dataclass(frozen=True)
class ListedModel:
    id: str  # "models/gemini-3.5-flash-lite"
    methods: frozenset[str]

    @property
    def name(self) -> str:
        return self.id.removeprefix("models/")

    def version(self) -> tuple[int, int] | None:
        match = _VERSION.match(self.name)
        if not match:
            return None
        return int(match.group(1)), int(match.group(2) or 0)


@dataclass(frozen=True)
class Catalog:
    models: tuple[ListedModel, ...]
    listed_at: datetime


_cache: Catalog | None = None
_cached_at = 0.0
_last_error: str | None = None


def is_text_model(model: ListedModel) -> bool:
    version = model.version()
    return (
        version is not None
        and version >= MIN_TEXT_VERSION
        and "generateContent" in model.methods
        and not any(part in model.name for part in NOT_TEXT)
    )


def is_image_model(model: ListedModel) -> bool:
    """Gemini models that answer with a picture. Imagen is left out: it can not edit one."""
    return (
        model.name.startswith("gemini-")
        and "generateContent" in model.methods
        and ("image" in model.name or "banana" in model.name)
    )


def parse(pages: list[dict[str, Any]]) -> tuple[ListedModel, ...]:
    found: dict[str, ListedModel] = {}
    for page in pages:
        for item in page.get("models", []):
            name = item.get("name")
            if not isinstance(name, str) or not name.startswith("models/"):
                continue
            methods = item.get("supportedGenerationMethods") or []
            found[name] = ListedModel(
                id=name, methods=frozenset(m for m in methods if isinstance(m, str))
            )
    return tuple(sorted(found.values(), key=lambda m: m.id))


async def fetch_pages(api_key: str) -> list[dict[str, Any]]:
    """Every page of the model list. Raises httpx errors; the caller keeps the old list."""
    pages: list[dict[str, Any]] = []
    params: dict[str, str] = {"pageSize": "1000"}
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        for _ in range(MAX_PAGES):
            response = await client.get(
                LIST_URL, params=params, headers={"x-goog-api-key": api_key}
            )
            response.raise_for_status()
            page: dict[str, Any] = response.json()
            pages.append(page)
            token = page.get("nextPageToken")
            if not token:
                break
            params["pageToken"] = str(token)
    return pages


async def refresh(api_key: str, *, force: bool = False) -> None:
    """Ask Gemini again when the list is old (or `force`). A failure keeps the old list."""
    global _cache, _cached_at, _last_error
    if not api_key:
        _last_error = "No Gemini key on the server."
        return
    if not force and _cache is not None and time.monotonic() - _cached_at < CACHE_SECONDS:
        return
    try:
        models = parse(await fetch_pages(api_key))
    except (httpx.HTTPError, ValueError) as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        _last_error = f"Gemini did not answer ({status})." if status else "Gemini did not answer."
        logger.warning("gemini_model_list_failed", extra={"status": status})
        return
    _cache = Catalog(models=models, listed_at=datetime.now(UTC))
    _cached_at = time.monotonic()
    _last_error = None


def current() -> Catalog | None:
    return _cache


def last_error() -> str | None:
    return _last_error


def reset() -> None:
    """For tests."""
    global _cache, _cached_at, _last_error
    _cache, _cached_at, _last_error = None, 0.0, None
