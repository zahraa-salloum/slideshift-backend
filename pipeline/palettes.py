"""Ready made theme palettes, and the readability rule a palette must pass.

A palette only fills the four locked theme colors, so the design rule is unchanged: code still
decides how the page looks. The rule checks the color pairs our templates actually put together
(app/render.py and app/lesson_render.py), using the WCAG contrast ratio. In the main project an
admin adds palettes, and the same rule decides whether one is accepted.
"""
from __future__ import annotations

import json

from . import config
from .schemas import Theme

PALETTES_FILE = config.ROOT / "palettes.json"

# (foreground role, background role, smallest contrast ratio, where the pair is used)
PAIRS = [
    ("text", "background", 4.5, "body text on the page"),
    ("background", "primary", 4.5, "text on the header strip, cover and buttons"),
    ("text", "accent", 4.5, "text on accent badges"),
    ("accent", "background", 1.5, "accent lines and bullets on the page"),
]


def luminance(hex_color: str) -> float:
    channels = [int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def readability_problems(theme: Theme) -> list[str]:
    """Empty when every pair is readable, otherwise one sentence per pair that is not."""
    colors = theme.colors()
    problems = []
    for front, back, minimum, use in PAIRS:
        ratio = contrast(colors[front], colors[back])
        if ratio < minimum:
            problems.append(f"{front} on {back} ({use}) has contrast {ratio:.1f}, needs at least {minimum}")
    return problems


def load() -> list[dict]:
    """The palettes in palettes.json that pass the readability rule, as plain dicts for the UI."""
    if not PALETTES_FILE.exists():
        return []
    palettes = []
    for entry in json.loads(PALETTES_FILE.read_text(encoding="utf-8")).get("palettes", []):
        theme = Theme(**{role: entry[role] for role in ("primary", "accent", "background", "text")})
        if not readability_problems(theme):
            palettes.append({"id": entry["id"], "name": entry["name"], "source": entry.get("source", ""),
                             "theme": theme.colors()})
    return palettes
