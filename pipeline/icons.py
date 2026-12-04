"""Tabler icons (MIT, 5,509 outline icons) for the storyboard scenes (row R47).

The pack in video_assets/tabler/icons.json was built from the Tabler package by keeping only plain
shapes (path, circle, rect, line, polyline, polygon, ellipse) and number values, so nothing from the
download runs. An icon is drawn as a small SVG picture in a theme colour; the model only names one,
from a shortlist matched to the scene's words.
"""
from __future__ import annotations

import base64
import json
import math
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
# Literal/commercial icons that falsely match academic/scientific words ("gas exchange" -> gas-station,
# "delivery to cells" -> truck-delivery, "coordinate planes" -> plane, "differential volume" -> audio volume).
_BLOCKED_ICON_PREFIXES = (
    "gas-station", "truck", "plane", "airplane", "helicopter", "volume", "speaker",
    "car-", "bus", "bike", "brand-", "mood-", "shopping-", "burger", "pizza", "beer", "coffee",
)
_BLOCKED_ICON_EXACT = {"plane", "truck", "car", "volume", "gas-station", "fuel", "speakerphone"}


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


@lru_cache(maxsize=1)
def _index() -> tuple[tuple[str, frozenset[str], frozenset[str]], ...]:
    """(name, stemmed name parts, stemmed tag words) of every icon that can be picked, worked out once:
    doing it on every call made one slide template's example take 10 s when the page asked for six."""
    index = []
    for name, info in pack().items():
        if name.endswith("-off"):
            continue                             # "crossed out" variants confuse more than they help
        if name in _BLOCKED_ICON_EXACT or name.startswith(_BLOCKED_ICON_PREFIXES):
            continue
        parts = frozenset(_stem(p) for p in name.split("-"))
        tags = frozenset(_stem(t) for tag in info.get("tags") or [] for t in tag.lower().split())
        index.append((name, parts, tags))
    return tuple(index)


def shortlist(text: str, limit: int = 25) -> list[str]:
    """Icon names that match the words of `text`, best first: a word in the name counts most, then a tag."""
    words = {_stem(w) for w in tokens(text) if len(w) > 2 and w not in _STOP}
    if not words:
        return []
    scored = []
    for name, parts, tags in _index():
        score = 3 * len(words & parts) + len(words & tags)
        if score:
            scored.append((-score, len(name), name))
    return [name for _, _, name in sorted(scored)[:limit]]


ALLOWED_TAGS = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}
ALLOWED_ATTRS = re.compile(r"(d|cx|cy|r|rx|ry|x|y|x1|y1|x2|y2|width|height|points)")


def inline_svg(name: str, css_class: str = "icon") -> str:
    """The icon as inline SVG drawn in the text's colour (stroke currentColor), so a slide template's colours
    apply; empty when there is no such icon. Only plain shapes and their geometry are written, escaped; it is a
    picture, never text (aria-hidden), so the text checks do not read it."""
    info = pack().get(name) if NAME.fullmatch(name or "") else None
    if not info:
        return ""
    shapes = "".join(f"<{tag} " + " ".join(f'{key}="{escape(str(value))}"' for key, value in attrs.items()
                                            if ALLOWED_ATTRS.fullmatch(key)) + "/>"
                     for tag, attrs in info["shapes"] if tag in ALLOWED_TAGS)
    return (f'<svg class="{escape(css_class)}" aria-hidden="true" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{shapes}</svg>')


def pick(name: str, text: str) -> str:
    """The model's icon when it exists, otherwise the best match for the point's own words, or none."""
    if exists(name):
        return name
    # Code's own pick only when a word of the point names the icon ("atom", "robot"): a match on a tag alone
    # drew a leaf for "Perceive the environment".
    words = {_stem(w) for w in tokens(text) if len(w) > 2 and w not in _STOP}
    for found in shortlist(text, 5):
        if words & {_stem(part) for part in found.split("-")}:
            return found
    return ""


_SIGNAL_TITLE = re.compile(r"\b(?:eeg|ecg|ekg|electroencephalogra\w*|electrocardiogra\w*|waveform\w*|signal\w*)\b", re.I)


def title_mark(title: str) -> str:
    if _SIGNAL_TITLE.search(title):
        return "activity"
    return pick("", title) or "book-2"


def cover_trace(title: str) -> str:
    """A decorative line for signal topics. It has no axes, data or clinical meaning."""
    if not _SIGNAL_TITLE.search(title):
        return ""
    points = []
    for x in range(0, 961, 4):
        strength = 2.5 + 23 * math.exp(-((x - 715) / 92) ** 2)
        y = 32 + strength * math.sin(x * 0.38) + 1.8 * math.sin(x * 0.17)
        points.append(f"{x},{y:.1f}")
    return ('<svg class="cover-trace" aria-hidden="true" viewBox="0 0 960 64" preserveAspectRatio="none">'
            '<polyline fill="none" stroke="var(--accent)" stroke-opacity=".55" stroke-width="2" '
            f'points="{" ".join(points)}"/></svg>')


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
