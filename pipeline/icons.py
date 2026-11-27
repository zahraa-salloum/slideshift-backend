"""Tabler icons (MIT, 5,509 outline icons) for the storyboard scenes (row R47).

The pack in video_assets/tabler/icons.json was built from the Tabler package by keeping only plain
shapes (path, circle, rect, line, polyline, polygon, ellipse) and number values, so nothing from the
download runs. An icon is drawn as a small SVG picture in a theme colour; the model only names one,
from a shortlist matched to the scene's words.
"""
from __future__ import annotations

import base64
import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path

from .checks.text_source import tokens

PACK = Path(__file__).resolve().parent / "video_assets" / "tabler" / "icons.json"
NAME = re.compile(r"[a-z0-9-]{1,60}")
# Common words that match too many icons to say anything.
_STOP = {"the", "and", "for", "with", "from", "that", "this", "are", "was", "its", "into", "can", "has", "have",
         "not", "all", "one", "two", "use", "used", "using", "how", "what", "which", "when", "their", "they"}


@lru_cache(maxsize=1)
def pack() -> dict[str, dict]:
    try:
        return json.loads(PACK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def exists(name: str) -> bool:
    return bool(NAME.fullmatch(name or "")) and name in pack()


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def shortlist(text: str, limit: int = 25) -> list[str]:
    """Icon names that match the words of `text`, best first: a word in the name counts most, then a tag."""
    words = {_stem(w) for w in tokens(text) if len(w) > 2 and w not in _STOP}
    if not words:
        return []
    scored = []
    for name, info in pack().items():
        if name.endswith("-off"):
            continue                             # "crossed out" variants confuse more than they help
        parts = {_stem(p) for p in name.split("-")}
        tags = {_stem(t) for tag in info.get("tags") or [] for t in tag.lower().split()}
        score = 3 * len(words & parts) + len(words & tags)
        if score:
            scored.append((-score, len(name), name))
    return [name for _, _, name in sorted(scored)[:limit]]


def data_uri(name: str, color: str) -> str | None:
    """The icon as an SVG picture with a `color` stroke, or None when there is no such icon."""
    info = pack().get(name) if NAME.fullmatch(name or "") else None
    if not info or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color or ""):
        return None
    shapes = "".join(f"<{tag} " + " ".join(f'{key}="{escape(value)}"' for key, value in attrs.items()) + "/>"
                     for tag, attrs in info["shapes"])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">{shapes}</svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
