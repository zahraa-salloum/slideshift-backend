"""Select reusable illustrations by teaching relevance and embed verified local bytes."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from .checks.text_source import tokens

ROOT = Path(__file__).resolve().parent / "video_assets" / "illustrations"
ASSET_ID = re.compile(r"[a-z0-9-]+/[a-z0-9-]+")
LIMIT = 3
RUNTIME_LICENSES = {"MIT", "CC0-1.0", "Public-Domain"}


@lru_cache(maxsize=1)
def catalog() -> dict[str, dict]:
    try:
        entries = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))["assets"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return {a["id"]: a for a in entries if ASSET_ID.fullmatch(a["id"])
            and a["file"] == a["id"] + ".svg" and a["license"] in RUNTIME_LICENSES}


def _terms(text: str) -> str:
    words = tokens(text)
    return " " + " ".join(word[:-1] if len(word) > 3 and word.endswith("s")
                          and not word.endswith(("ss", "us", "is")) else word for word in words) + " "


def shortlist(text: str, limit: int = LIMIT) -> list[dict]:
    """Exact word and phrase matches prevent a shared letter or prefix from suggesting an asset."""
    words = _terms(text)
    matches = []
    for entry in catalog().values():
        # Broad words such as "nucleus" or "experiment" are insufficient by themselves.
        signals = {term for tag in entry["tags"] if len((term := _terms(tag)).split()) > 1 and term in words}
        slug_term = _terms(entry["id"].split("/")[1].replace("-", " "))
        if slug_term.strip() and slug_term in words:
            signals.add(slug_term)
        if signals:
            score = sum(len(term.split()) ** 2 for term in signals)
            matches.append((score, entry["kind"] == "diagram", entry["id"], entry))
    matches.sort(key=lambda match: (-match[0], not match[1], match[2]))
    return [entry for _, _, _, entry in matches[:limit]]


def for_sections(spec: dict) -> dict[int, list[dict]]:
    return {0: shortlist(spec.get("title") or "")} | {
            n: shortlist(" ".join([section.get("heading") or ""] * 2 +
                                [section.get("text") or "", json.dumps(section.get("items") or [], ensure_ascii=False),
                                 json.dumps(section.get("groups") or [], ensure_ascii=False)]))
            for n, section in enumerate(spec.get("sections") or [], start=1)}


def prompt_of(choices: dict[int, list[dict]]) -> str:
    lines = [f"Section {n}: " + "; ".join(f"{a['id']} ({a['kind']}: {', '.join(a['tags'])})" for a in assets)
             for n, assets in choices.items() if assets]
    return "\n".join(lines)


def choose(requested: str, offered: list[dict], narrated: str, *, fallback: bool = True) -> dict | None:
    if requested:
        return next((asset for asset in offered if asset["id"] == requested), None)
    if fallback:
        # The narration must mention the asset's subject before an automatic selection.
        spoken = {asset["id"] for asset in shortlist(narrated)}
        return next((asset for asset in offered if asset["id"] in spoken), None)
    return None


def data_uri(asset: dict, stroke: str) -> str | None:
    asset_id = asset["id"]
    if not ASSET_ID.fullmatch(asset_id) or asset["file"] != asset_id + ".svg":
        return None
    try:
        data = (ROOT / asset["file"]).read_bytes()
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != asset["sha256"]:
        return None
    if asset["kind"] == "icon":
        data = data.replace(b"currentColor", stroke.encode("ascii"))
    return "data:image/svg+xml;base64," + base64.b64encode(data).decode("ascii")

