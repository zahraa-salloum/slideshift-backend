"""Paths, environment variables and the provider list."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DECKS_DIR = DATA_DIR / "decks"
RUNS_DIR = DATA_DIR / "runs"
STATIC_DIR = Path(__file__).resolve().parent / "static"
PROVIDERS_FILE = ROOT / "providers.json"

SLIDE_WIDTH = 1280
SLIDE_HEIGHT = 720
MAX_UPLOAD_BYTES = 80 * 1024 * 1024
VIDEO_STRUCTURED_PROVIDERS = frozenset({"gemini", "azure_openai"})
# A safety cap on what is read at upload (row 280): cost and time follow the slides chosen for a
# project, not the deck. 150 came from the lab and refused EECE 490 C3 (157 pages).
MAX_SLIDES = 300

ID_PATTERN = re.compile(r"^[a-f0-9]{12}$")
_PLACEHOLDER = re.compile(r"\{([A-Z0-9_]+)\}")


def ensure_dirs() -> None:
    DECKS_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)


def load_env() -> None:
    # override=True so editing .env and pressing "Reload providers" picks up new keys.
    load_dotenv(ROOT / ".env", override=True)


def load_providers() -> list[dict]:
    """Read providers.json and resolve keys and base URLs from the environment."""
    load_env()
    raw = json.loads(PROVIDERS_FILE.read_text(encoding="utf-8"))
    providers = []
    for entry in raw.get("providers", []):
        provider = dict(entry)
        missing: list[str] = []

        def substitute(match: re.Match) -> str:
            value = os.environ.get(match.group(1), "").strip()
            if not value:
                missing.append(match.group(1))
            return value

        for key in ("base_url", "models_url"):
            if provider.get(key):
                provider[key] = _PLACEHOLDER.sub(substitute, provider[key]).rstrip("/")
        key_env = provider.get("api_key_env")
        provider["api_key"] = os.environ.get(key_env, "").strip() if key_env else ""
        # Free tier keys tried first for pictures (images._gemini); the paid key when their quota is used.
        provider["free_keys"] = [value for name in provider.get("free_key_envs") or []
                                 if (value := os.environ.get(name, "").strip())]
        if key_env and not provider["api_key"]:
            missing.append(key_env)
        provider["missing"] = list(dict.fromkeys(missing))      # each name once
        provider["ready"] = not missing
        provider.setdefault("models", [])
        providers.append(provider)
    return providers


def get_provider(provider_id: str) -> dict:
    for provider in load_providers():
        if provider["id"] == provider_id:
            return provider
    raise KeyError(f"Unknown provider '{provider_id}'. Check providers.json.")


def public_provider(provider: dict) -> dict:
    """Provider info that is safe to send to the browser (no key)."""
    return {
        "id": provider["id"],
        "label": provider.get("label", provider["id"]),
        "type": provider["type"],
        "ready": provider["ready"],
        "missing": provider["missing"],
        "models": provider["models"],
        "reference_tasks": provider.get("reference_tasks", []),
        "image_api": provider.get("image_api", ""),
        "image_models": provider.get("image_models", []),
    }
