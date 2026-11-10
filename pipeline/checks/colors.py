"""Color check: every color in the output must be a theme color.

Two sources are checked.
  static    color values written in the HTML and CSS text.
  computed  colors the browser actually applied (supplied by the layout check).
A color passes when its red, green and blue are each within `tolerance` of a
theme color. Transparency is ignored, so a see through tint of a theme color
is fine.
"""
from __future__ import annotations

import colorsys
import re
from html.parser import HTMLParser

NAMED = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
    "yellow": "#ffff00", "orange": "#ffa500", "purple": "#800080", "pink": "#ffc0cb", "brown": "#a52a2a",
    "gray": "#808080", "grey": "#808080", "silver": "#c0c0c0", "gold": "#ffd700", "navy": "#000080",
    "teal": "#008080", "maroon": "#800000", "olive": "#808000", "lime": "#00ff00", "aqua": "#00ffff",
    "cyan": "#00ffff", "magenta": "#ff00ff", "fuchsia": "#ff00ff", "crimson": "#dc143c",
    "darkred": "#8b0000", "firebrick": "#b22222", "tomato": "#ff6347", "coral": "#ff7f50",
    "salmon": "#fa8072", "indigo": "#4b0082", "violet": "#ee82ee", "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9", "dimgray": "#696969",
    "gainsboro": "#dcdcdc", "whitesmoke": "#f5f5f5", "lightblue": "#add8e6", "skyblue": "#87ceeb",
    "steelblue": "#4682b4", "royalblue": "#4169e1", "dodgerblue": "#1e90ff", "darkblue": "#00008b",
    "midnightblue": "#191970", "slategray": "#708090", "darkgreen": "#006400", "seagreen": "#2e8b57",
    "forestgreen": "#228b22", "lightgreen": "#90ee90", "khaki": "#f0e68c", "beige": "#f5f5dc",
    "ivory": "#fffff0", "lightyellow": "#ffffe0", "tan": "#d2b48c", "chocolate": "#d2691e",
    "sienna": "#a0522d", "orangered": "#ff4500", "darkorange": "#ff8c00", "hotpink": "#ff69b4",
    "plum": "#dda0dd", "orchid": "#da70d6", "turquoise": "#40e0d0", "lavender": "#e6e6fa",
    "rebeccapurple": "#663399", "aliceblue": "#f0f8ff", "ghostwhite": "#f8f8ff", "snow": "#fffafa",
}
COLOR_PROPERTIES = ("color", "background", "border", "outline", "fill", "stroke", "shadow",
                    "decoration", "caret", "column-rule", "accent")

_HEX = re.compile(r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![0-9a-zA-Z_-])")
_FUNC = re.compile(r"\b(rgba?|hsla?)\(([^()]*)\)", re.IGNORECASE)
_DECLARATION = re.compile(r"([a-zA-Z-]+)\s*:\s*([^;{}]+)(?=[;}]|$)")
_WORD = re.compile(r"[a-zA-Z]+")

RGB = tuple[int, int, int]


def _channel(token: str, scale: float = 255.0) -> float:
    token = token.strip()
    if token.endswith("%"):
        return float(token[:-1]) / 100.0 * scale
    return float(token)


def parse_color(value: str) -> tuple[RGB, float] | None:
    """Parse one CSS color into ((r, g, b), alpha). Returns None if it is not a color."""
    value = value.strip().lower()
    if value in NAMED:
        value = NAMED[value]
    match = _HEX.fullmatch(value)
    if match:
        digits = match.group(1)
        if len(digits) in (3, 4):
            digits = "".join(ch * 2 for ch in digits)
        rgb = tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))
        alpha = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
        return rgb, alpha  # type: ignore[return-value]
    match = _FUNC.fullmatch(value)
    if not match:
        return None
    kind = match.group(1).lower()
    parts = [part for part in re.split(r"[\s,/]+", match.group(2).strip()) if part]
    try:
        if len(parts) < 3:
            return None
        alpha = _channel(parts[3], 1.0) if len(parts) > 3 else 1.0
        if kind.startswith("rgb"):
            rgb = tuple(int(round(max(0, min(255, _channel(part))))) for part in parts[:3])
        else:
            hue = float(parts[0].replace("deg", "")) % 360 / 360
            saturation = _channel(parts[1], 1.0) if parts[1].endswith("%") else float(parts[1])
            lightness = _channel(parts[2], 1.0) if parts[2].endswith("%") else float(parts[2])
            r, g, b = colorsys.hls_to_rgb(hue, lightness, saturation)
            rgb = tuple(int(round(channel * 255)) for channel in (r, g, b))
        return rgb, alpha  # type: ignore[return-value]
    except ValueError:
        return None


def to_hex(rgb: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def distance(a: RGB, b: RGB) -> int:
    return max(abs(a[i] - b[i]) for i in range(3))


def is_neutral(rgb: RGB) -> bool:
    return max(rgb) - min(rgb) <= 6


class _StyleCollector(HTMLParser):
    """Collects CSS text: <style> blocks, style attributes and color attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[tuple[str, str]] = []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        if tag == "style":
            self._in_style = True
        for name, value in attrs:
            if not value:
                continue
            if name == "style":
                self.chunks.append((f"style attribute on <{tag}>", value))
            elif name in ("bgcolor", "color", "fill", "stroke", "stop-color", "flood-color"):
                self.chunks.append((f"{name} attribute on <{tag}>", f"{name}: {value}"))

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.chunks.append(("style block", data))


def _colors_in_css(css: str) -> list[str]:
    # Only look inside declaration values, so an id selector such as #add is not read as a color.
    found: list[str] = []
    for prop, value in _DECLARATION.findall(css):
        found += [match.group(0) for match in _HEX.finditer(value)]
        found += [match.group(0) for match in _FUNC.finditer(value)]
        if not any(marker in prop.lower() for marker in COLOR_PROPERTIES):
            continue
        cleaned = _FUNC.sub(" ", value)
        cleaned = re.sub(r"var\([^)]*\)|url\([^)]*\)", " ", cleaned)
        found += [word for word in _WORD.findall(cleaned) if word.lower() in NAMED]
    return found


def check_colors(html: str, theme: dict[str, str], tolerance: int, allow_neutrals: bool,
                 computed: list[dict] | None = None) -> dict:
    """Return a check result dict. `computed` comes from the browser pass, if any."""
    palette = {name: parse_color(value)[0] for name, value in theme.items()}  # type: ignore[index]
    candidates: list[tuple[str, str]] = []

    collector = _StyleCollector()
    try:
        collector.feed(html)
    except Exception:  # malformed markup should never crash a check
        pass
    for where, css in collector.chunks:
        for raw in _colors_in_css(css):
            candidates.append((raw, where))
    for item in computed or []:
        candidates.append((item["color"], f"{item['prop']} of {item['where']} (as rendered)"))

    findings: list[dict] = []
    seen: set[str] = set()      # one finding per distinct color
    for raw, where in candidates:
        parsed = parse_color(raw)
        if parsed is None:
            continue
        rgb, alpha = parsed
        if alpha == 0:
            continue
        name, gap = min(((key, distance(rgb, value)) for key, value in palette.items()),
                        key=lambda pair: pair[1])
        if gap <= tolerance:
            continue
        if allow_neutrals and is_neutral(rgb):
            continue
        key = to_hex(rgb)
        if key in seen:
            continue
        seen.add(key)
        findings.append({
            "kind": "off_theme_color",
            "detail": f"{to_hex(rgb)} in {where}. Closest theme color is {name} "
                      f"{to_hex(palette[name])}, off by {gap}.",
        })

    return {
        "name": "colors",
        "label": "Only theme colors",
        "status": "fail" if findings else "pass",
        "summary": f"{len(findings)} off theme color(s)" if findings else "All colors match the theme",
        "findings": findings[:25],
    }
