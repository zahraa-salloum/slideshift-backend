"""The check a template's CSS must pass before lecturers can use it (an admin's template).

Two parts:

lint(css, kind)   the rules that can be read from the CSS text (docs: slideshift-template-rules.md):
                  only the colour variables, nothing loaded from outside, no font, no !important, no
                  words added with `content`, nothing that can hold words hidden, and for slides no
                  fixed position and no animation.
check(css, kind)  lint, then the full example in that template (every slide layout, or a lecture with
                  every component) in three palettes, one of them dark, at 1280 by 720 for slides and
                  390, 768 and 1280 wide for a lecture. Each page goes through the same layout and
                  colour checks as a real run, and every word of the example must still be visible.

A template that passes looks like nothing the rules forbid, in any course's colours.
"""
from __future__ import annotations

import re

from . import template_examples
from .checks import LayoutChecker
from .checks.colors import check_colors
from .schemas import Theme

PALETTES = {
    "SlideShift": Theme(primary="#0B6E85", accent="#4F9EAF", text="#000000", background="#FFFFFF"),
    "Maroon": Theme(primary="#8B1A3A", accent="#D4A055", text="#1F1F1F", background="#FFFFFF"),
    "Dark": Theme(primary="#D8C4B6", accent="#3E5879", text="#F5EFE7", background="#213555"),
}
LESSON_WIDTHS = (390, 768, 1280)
MIN_FONT_PX = 14
COLOR_TOLERANCE = 24
MAX_CSS = 40_000

_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_WRAPPER = re.compile(r"@(media|supports)[^{]*\{", re.I)
_HIDE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])", re.I)
_SHAPE = re.compile(r"::?(before|after|marker)\s*$", re.I)
# .strip, .rule and .bar are empty decorations wherever they are: ".hero .rule", the line under a
# lecture's title, was refused, and Publish stayed off with no reason the admin could see (row 224).
_NO_WORDS = re.compile(r"^(?:.*[\s>+~])?(\.strip|\.rule|\.bar)$")
_CONTENT_OK = re.compile(r"""^(""|''|none|normal|counter\([^)]*\)|"(\\[0-9a-fA-F]{2,6}\s?)+"|'(\\[0-9a-fA-F]{2,6}\s?)+')$""")
NAMED = ("white", "black", "red", "blue", "green", "gray", "grey", "yellow", "orange", "purple", "pink",
         "navy", "teal", "silver", "gold", "maroon", "olive", "lime", "aqua", "fuchsia", "brown")
_NAMED = re.compile(r":\s*[^;{}]*\b(" + "|".join(NAMED) + r")\b", re.I)
_WORDS = re.compile(r"[\w']+")


def lint(css: str, kind: str) -> list[str]:
    """The rule breaks that can be read from the CSS, as sentences for the admin."""
    problems: list[str] = []
    if len(css) > MAX_CSS:
        problems.append(f"The CSS is longer than {MAX_CSS:,} characters.")
    text = _COMMENT.sub("", css)
    values = ";".join(body for _, body in _RULE.findall(_WRAPPER.sub("", text)))
    if re.search(r"#[0-9a-fA-F]{3,8}\b", values):
        problems.append("A colour code (#...) is used: use only the colour variables.")
    if re.search(r"\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\s*\(", values, re.I):
        problems.append("A colour function such as rgb() is used: use only the colour variables.")
    named = _NAMED.search(values)
    if named:
        problems.append(f'A colour name ("{named.group(1)}") is used: use only the colour variables.')
    if re.search(r"@import|url\s*\(|@font-face|image-set\s*\(", text, re.I):
        problems.append("Something is loaded from outside (@import, url() or @font-face).")
    if re.search(r"font-family", text, re.I):
        problems.append("font-family is set: the font is not part of a template.")
    if "!important" in text.lower():
        problems.append("!important is used.")
    if re.search(r"expression\s*\(|javascript:|behavior\s*:|-moz-binding", text, re.I):
        problems.append("Script inside CSS is not allowed.")
    # Only the content property itself: justify-content and align-content are layout, not words.
    for value in re.findall(r"(?<![-\w])content\s*:\s*([^;}]+)", values, re.I):
        if not _CONTENT_OK.match(value.strip()):
            problems.append(f"content adds something other than a shape, a number or an arrow: {value.strip()[:60]}")
            break
    hidden: list[str] = []
    for selectors, body in _RULE.findall(_WRAPPER.sub("", text)):
        if not _HIDE.search(body):
            continue
        hidden += [s.strip() for s in selectors.split(",")
                   if s.strip() and not _SHAPE.search(s.strip()) and not _NO_WORDS.match(s.strip())]
    if hidden:
        problems.append("Hidden, but it can hold words: " + ", ".join(hidden[:3]) + ".")
    if kind == "slides" and re.search(r"position\s*:\s*fixed", values, re.I):
        problems.append("position:fixed is not allowed on slides.")
    if kind == "slides" and re.search(r"animation|@keyframes", text, re.I):
        problems.append("Animations are not allowed on slides.")
    return problems


_VISIBLE_JS = "() => document.body.innerText"


def _missing_words(base: str, shown: str) -> list[str]:
    have = {word.lower() for word in _WORDS.findall(shown)}
    return [word for word in dict.fromkeys(_WORDS.findall(base)) if word.lower() not in have]


def _page_problems(data: dict, html: str, theme: Theme, where: str) -> list[str]:
    found: list[str] = []
    for key, label in (("overflow", "reaches past the edge"), ("overlaps", "overlaps"),
                       ("clipped", "is cut off"), ("small", "is smaller than 14 px")):
        if data.get(key):
            found.append(f"{where}: {label}: {data[key][0]}")
    colors = check_colors(html, theme.colors(), COLOR_TOLERANCE, False, data.get("colors"))
    if colors["status"] == "fail":
        found.append(f"{where}: a colour outside the palette: {colors['findings'][0]['detail']}")
    return found


def check(css: str, kind: str) -> dict:
    """{"passed": bool, "problems": [...], "pages": n}. Raises RuntimeError with no browser."""
    problems = lint(css, kind)
    pages = 0
    with LayoutChecker() as browser:
        if not browser.available:
            raise RuntimeError(browser.reason or "No browser is available to check the template")
        for name, theme in PALETTES.items():
            if kind == "slides":
                base = template_examples.example_slides("classic", theme, css="")
                made = template_examples.example_slides("classic", theme, css=css)
                for before, after in zip(base, made, strict=True):
                    pages += 1
                    where = f"{after['label']} slide, {name} colours"
                    data, _, _ = browser.measure(after["html"], MIN_FONT_PX)
                    if data is None:
                        continue
                    problems += _page_problems(data, after["html"], theme, where)
                    browser.measure(before["html"], MIN_FONT_PX)
                    base_text = browser._page.evaluate(_VISIBLE_JS)
                    browser.measure(after["html"], MIN_FONT_PX)
                    lost = _missing_words(base_text, browser._page.evaluate(_VISIBLE_JS))
                    if lost:
                        problems.append(f"{where}: words are no longer visible: {', '.join(lost[:5])}")
            else:
                base = template_examples.example_lesson("classic", theme, css="")
                html = template_examples.example_lesson("classic", theme, css=css)
                for width in LESSON_WIDTHS:
                    pages += 1
                    where = f"Lecture at {width} px, {name} colours"
                    data, _, _ = browser.measure(html, MIN_FONT_PX, width=width, free_height=True,
                                                 mark="checking")
                    if data is None:
                        continue
                    problems += _page_problems(data, html, theme, where)
                    shown = browser._page.evaluate(_VISIBLE_JS)
                    browser.measure(base, MIN_FONT_PX, width=width, free_height=True, mark="checking")
                    lost = _missing_words(browser._page.evaluate(_VISIBLE_JS), shown)
                    if lost:
                        problems.append(f"{where}: words are no longer visible: {', '.join(lost[:5])}")
    unique = list(dict.fromkeys(problems))
    return {"passed": not unique, "problems": unique[:40], "pages": pages}
