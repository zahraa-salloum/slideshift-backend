"""The Models page lists what Gemini offers, and only priced models can be chosen.

No test calls Google: `fetch_pages` is replaced by a fake list here (and refused everywhere
else by the `no_gemini_list` fixture in conftest).
"""

import os
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services import gemini_catalog
from tests.conftest import bearer, me_id, signup
from tests.test_account import make_admin

GEMINI = {
    "pipeline_provider": "gemini",
    "pipeline_model": "models/gemini-3.5-flash-lite",
    "image_provider": "gemini",
    "image_model": "gemini-3.1-flash-lite-image",
}
GENERATE = ["generateContent", "countTokens"]


def model(name: str, methods: list[str] | None = None) -> dict[str, Any]:
    return {"name": f"models/{name}", "supportedGenerationMethods": methods or GENERATE}


# What Gemini answers, in two pages.
PAGES = [
    {
        "models": [
            model("gemini-3.5-flash-lite"),
            model("gemini-3.8-flash"),
            model("gemini-4.0-pro"),  # new, no price in providers.json yet
            model("gemini-3.1-flash-lite"),  # older than 3.5
            model("gemini-3.5-flash-tts"),
            model("gemini-3.5-transcribe"),  # speech to text
            model("gemini-3.5-flash-live", ["bidiGenerateContent"]),
            model("gemini-embedding-2", ["embedContent"]),
            model("gemini-flash-latest"),  # an alias without a version
        ],
        "nextPageToken": "two",
    },
    {
        "models": [
            model("gemini-3-pro-image"),
            model("gemini-3.1-flash-lite-image"),
            model("gemini-4-flash-image"),  # new, no price yet
            model("imagen-5.0-generate", ["predict"]),  # can not edit a picture
        ]
    },
]


@pytest.fixture
def gemini_list(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A fake model list. Returns the keys it was called with, to count the calls."""
    calls: list[str] = []

    async def fake(api_key: str) -> list[dict[str, Any]]:
        calls.append(api_key)
        return PAGES

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini_catalog, "fetch_pages", fake)
    return calls


@pytest.fixture
async def admin(
    app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> dict[str, str]:
    app.state.settings = app.state.settings.model_copy(update=GEMINI)
    headers = bearer(await signup(client, "admin@mail.aub.edu", "Admin Person"))
    await make_admin(session_factory, await me_id(client, headers))
    return headers


def ids(models: list[dict[str, Any]], *, available: bool) -> list[str]:
    return [m["id"] for m in models if m["available"] is available]


async def test_lists_what_gemini_offers(
    client: httpx.AsyncClient, admin: dict[str, str], gemini_list: list[str]
) -> None:
    body = (await client.get("/admin/settings", headers=admin)).json()
    assert gemini_list == ["test-key"]
    assert body["listed_at"] is not None
    assert body["list_error"] is None

    # Text: 3.5 and newer, only models that write text. Priced ones first.
    assert ids(body["models"], available=True) == [
        "models/gemini-3.8-flash",
        "models/gemini-3.5-flash-lite",
    ]
    assert ids(body["models"], available=False) == ["models/gemini-4.0-pro"]
    unpriced = next(m for m in body["models"] if not m["available"])
    assert "No price" in unpriced["note"]
    assert unpriced["label"] == "Gemini 4.0 Pro"

    # Pictures: every Gemini image model, without "models/", as the image API takes them.
    assert ids(body["image_models"], available=True) == [
        "gemini-3.1-flash-lite-image",
        "gemini-3-pro-image",
    ]
    assert ids(body["image_models"], available=False) == ["gemini-4-flash-image"]


async def test_only_priced_models_can_be_chosen(
    client: httpx.AsyncClient, admin: dict[str, str], gemini_list: list[str]
) -> None:
    def body(pipeline: str, image: str) -> dict[str, str]:
        return {"pipeline_model": pipeline, "image_model": image, "monthly_limit_usd": "20"}

    for pipeline, image in [
        ("models/gemini-4.0-pro", "gemini-3-pro-image"),  # no price: spend would not count
        ("models/gemini-3.1-flash-lite", "gemini-3-pro-image"),  # older than 3.5
        ("models/gemini-3.8-flash", "gemini-4-flash-image"),
    ]:
        refused = await client.patch("/admin/settings", json=body(pipeline, image), headers=admin)
        assert refused.status_code == 400, (pipeline, image)
        assert refused.json()["code"] == "unknown_model"

    saved = await client.patch(
        "/admin/settings",
        json=body("models/gemini-3.8-flash", "gemini-3-pro-image"),
        headers=admin,
    )
    assert saved.status_code == 200, saved.text
    assert (saved.json()["pipeline_model"], saved.json()["image_model"]) == (
        "models/gemini-3.8-flash",
        "gemini-3-pro-image",
    )


async def test_the_list_is_kept_and_can_be_read_again(
    client: httpx.AsyncClient, admin: dict[str, str], gemini_list: list[str]
) -> None:
    await client.get("/admin/settings", headers=admin)
    await client.get("/admin/settings", headers=admin)
    assert len(gemini_list) == 1
    await client.get("/admin/settings", params={"refresh": "true"}, headers=admin)
    assert len(gemini_list) == 2


async def test_without_an_answer_the_saved_list_is_used(
    client: httpx.AsyncClient, admin: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(api_key: str) -> list[dict[str, Any]]:
        request = httpx.Request("GET", gemini_catalog.LIST_URL)
        raise httpx.HTTPStatusError(
            "busy", request=request, response=httpx.Response(503, request=request)
        )

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini_catalog, "fetch_pages", down)
    body = (await client.get("/admin/settings", headers=admin)).json()
    assert body["listed_at"] is None
    assert body["list_error"] == "Gemini did not answer (503)."
    # The priced providers.json models from 3.5 on, still chosen with the same rules.
    assert "models/gemini-3.5-flash-lite" in ids(body["models"], available=True)
    assert "models/gemini-3.1-flash-lite" not in [m["id"] for m in body["models"]]
    assert "gemini-3-pro-image" in ids(body["image_models"], available=True)


async def test_no_key_no_call(
    client: httpx.AsyncClient, admin: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("pipeline.config.load_env", lambda: None)
    body = (await client.get("/admin/settings", headers=admin)).json()
    assert body["list_error"] == "No Gemini key on the server."
    assert body["listed_at"] is None


def test_filters() -> None:
    listed = {m.name: m for m in gemini_catalog.parse(PAGES)}
    assert gemini_catalog.is_text_model(listed["gemini-3.5-flash-lite"])
    assert not gemini_catalog.is_text_model(listed["gemini-3.1-flash-lite"])
    assert not gemini_catalog.is_text_model(listed["gemini-3.5-flash-tts"])
    assert not gemini_catalog.is_text_model(listed["gemini-3.5-transcribe"])
    assert not gemini_catalog.is_text_model(listed["gemini-flash-latest"])
    assert not gemini_catalog.is_text_model(listed["gemini-3-pro-image"])
    assert gemini_catalog.is_image_model(listed["gemini-3-pro-image"])
    assert not gemini_catalog.is_image_model(listed["imagen-5.0-generate"])
    assert not gemini_catalog.is_image_model(listed["gemini-3.8-flash"])


def test_tests_never_see_the_developers_key() -> None:
    """Regression (failure matrix row 139): the pipeline reloads the developer's .env on every
    provider lookup, which put a real Gemini key into a test and its failure output."""
    from pipeline import config

    config.load_env()
    assert "GEMINI_API_KEY" not in os.environ
    assert config.get_provider("gemini")["api_key"] == ""
