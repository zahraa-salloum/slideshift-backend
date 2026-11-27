"""The check a template's CSS must pass before lecturers can use it (an admin's template).

Two parts:

lint(css, kind)   the rules that can be read from the CSS text (docs: slideshift-template-rules.md):
                  only the colour variables, nothing loaded from outside, no font, no !important, no
                  words added with `content`, nothing that can hold words hidden, and for slides no
                  fixed position and no animation.
check(css, kind)  lint, then the full example in that template (every slide layout, or a lecture with
                  every component) in three palettes, one of them dark, at 1280 by 720 for slides and
                  390, 768 and 1280 wide for a lecture. Each page goes through the same layout and
                  colour checks as a real run, every word of the example must still be visible, and
                  readable on the colour it sits on.

A template that passes looks like nothing the rules forbid, in any course's colours.
"""
from __future__ import annotations

import re

from . import template_examples, templates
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
_FIGURE = re.compile(r"\.figs?\b(?![-\w])|\bimg\b|\bfigure\.fig\b")
_FRAME = re.compile(r"(?<![-\w])(border(-(top|right|bottom|left))?(-(width|style|color))?|outline|box-shadow)\s*:"
                    r"(?!\s*(0|none)\s*(;|$))", re.I)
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


# The variables both renderers define (render._variables, lesson_render), and --fig-max.
RENDER_VARIABLES = {"primary", "accent", "background", "text", "surface", "primary-soft", "primary-line",
                    "accent-soft", "line", "muted", "fig-max"}


def lint(css: str, kind: str) -> list[str]:
    """The rule breaks that can be read from the CSS, as sentences for the admin."""
    problems: list[str] = []
    if len(css) > MAX_CSS:
        problems.append(f"The CSS is longer than {MAX_CSS:,} characters.")
    if templates.closed(css).strip() != css.strip():
        # Field Notes was published ending in "top:" (row 324).
        problems.append("The CSS is cut off: its last rule is not closed.")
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
    # A variable no renderer defines falls back to an inherited colour: "vanguard" coloured the cover
    # subtitle with --muted before slides had it, and it was the background colour (row 250).
    declared = set(re.findall(r"--([a-z][\w-]*)\s*:", text))
    unknown = sorted(set(re.findall(r"var\(\s*--([a-z][\w-]*)\s*\)", text)) - RENDER_VARIABLES - declared)
    if unknown:
        problems.append("Unknown variable: " + ", ".join(f"--{name}" for name in unknown[:3])
                        + ". Use the theme colours and their tints only.")
    framed = [s.strip() for selectors, body in _RULE.findall(_WRAPPER.sub("", text))
              if _FRAME.search(body) for s in selectors.split(",") if _FIGURE.search(s)]
    if framed:
        # The page takes the frame off again, so it would only differ from the check (row 326).
        problems.append("Figures get no frame (border, outline or box-shadow): " + ", ".join(framed[:3]) + ".")
    if kind == "slides" and re.search(r"position\s*:\s*fixed", values, re.I):
        problems.append("position:fixed is not allowed on slides.")
    if kind == "slides" and re.search(r"animation|@keyframes", text, re.I):
        problems.append("Animations are not allowed on slides.")
    return problems


_VISIBLE_JS = "() => document.body.innerText"
MIN_CONTRAST = 3.0
# Every element holding words, against the colour it really sits on (its own and its parents'
# backgrounds, see-through ones blended): white words on a light box are "visible" to innerText,
# so a generated hero on --primary-soft that kept the hero's --background text passed (row 235).
# Words over a gradient or a picture are skipped: one colour cannot say how they read.
_CONTRAST_JS = r"""([minimum, roles]) => {
  const parse = (c) => {
    let m = c.match(/^rgba?\(([^)]+)\)/);
    if (m) { const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
             return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
    m = c.match(/^color\(srgb ([^)]+)\)/);
    if (m) { const p = m[1].split(/[\s\/]+/).filter(Boolean).map(Number);
             return [p[0] * 255, p[1] * 255, p[2] * 255, p.length > 3 ? p[3] : 1]; }
    return null;
  };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
                       return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  // What is painted under the middle of the element: itself, then whatever is behind it, which
  // is not always a parent (the course line on a title slide sits over the cover).
  const backOf = (el) => {
    el.scrollIntoView({block: 'center', inline: 'center'});
    const r = el.getBoundingClientRect();
    const x = Math.min(Math.max(r.left + r.width / 2, 0), innerWidth - 1);
    const y = Math.min(Math.max(r.top + r.height / 2, 0), innerHeight - 1);
    const stack = document.elementsFromPoint(x, y);
    const start = stack.indexOf(el);
    const layers = [];
    for (const e of start < 0 ? [el, ...stack] : stack.slice(start)) {
      const s = getComputedStyle(e);
      if (s.backgroundImage !== 'none') return null;
      const c = parse(s.backgroundColor);
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let back = [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) back = over(layers[i], back);
    return back;
  };
  const contrast = (x, y) => { const [a, b] = [lum(x), lum(y)].sort((p, q) => q - p); return (a + 0.05) / (b + 0.05); };
  const found = [];
  for (const el of document.querySelectorAll('body *')) {
    const words = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(' ').trim();
    if (!words || !el.getClientRects().length) continue;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden') continue;
    const back = backOf(el), front = parse(s.color);
    if (!back || !front) continue;
    const ratio = contrast(over(front, back), back);
    if (ratio >= minimum) continue;
    // The rule to fix it in: its classes, or its tag inside the nearest element with a class.
    const own = (e) => e.classList.length ? '.' + [...e.classList].map((c) => CSS.escape(c)).join('.') : '';
    let selector = own(el);
    if (!selector) {
      let up = el.parentElement;
      while (up && up !== document.body && !own(up)) up = up.parentElement;
      selector = (up && up !== document.body ? own(up) + ' ' : '') + el.tagName.toLowerCase();
    }
    // How each colour of the palette would read there, for the fix (row 236).
    const would = {};
    for (const [role, hex] of Object.entries(roles)) {
      const n = parseInt(hex.slice(1), 16);
      would[role] = contrast([(n >> 16) & 255, (n >> 8) & 255, n & 255, 1], back);
    }
    // Where it is on the page, so the check can look at the real pixels under it (row 289).
    el.setAttribute('data-faint', String(found.length));
    const r = el.getBoundingClientRect();
    found.push({words: words.slice(0, 40), selector, ratio, would, front: over(front, back).slice(0, 3),
                box: [r.left + scrollX, r.top + scrollY, r.width, r.height]});
  }
  return found;
}"""


FIX_ROLES = ("text", "background", "primary")


def _readable_on_screen(page, index: int, item: dict) -> bool:
    """Whether the words read well on what is really painted under them. The colour found from the
    elements behind the words misses shapes drawn with ::before and ::after: the page number of
    "editorial_slide" sits on its cover's coloured band and reads well, but was found faint (row 289).
    The words are hidden for a moment and the pixels under them are looked at."""
    import io

    from PIL import Image

    x, y, width, height = item["box"]
    if width < 1 or height < 1:
        return False
    selector = f'[data-faint="{index}"]'
    try:
        page.eval_on_selector(selector, "e => { e.dataset.color = e.style.color; e.style.color = 'transparent'; }")
        shot = page.screenshot(clip={"x": x, "y": y, "width": width, "height": height}, full_page=True)
        page.eval_on_selector(selector, "e => { e.style.color = e.dataset.color; }")
    except Exception:  # noqa: BLE001  the element went away: keep the finding
        return False
    pixels = list(Image.open(io.BytesIO(shot)).convert("RGB").getdata())
    if not pixels:
        return False
    # The most common colour under the words: their background, not the edge of a shape.
    back = max(set(pixels), key=pixels.count)
    worst = min(_contrast(item["front"], back), _contrast(item["front"], _mean(pixels)))
    return worst >= MIN_CONTRAST


def _mean(pixels: list[tuple[int, int, int]]) -> tuple[float, float, float]:
    return tuple(sum(p[i] for p in pixels) / len(pixels) for i in range(3))  # type: ignore[return-value]


def _contrast(a, b) -> float:
    def lum(c) -> float:
        def f(v: float) -> float:
            v /= 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])
    high, low = sorted((lum(a), lum(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class _Unreadable:
    """Words too faint on their background, gathered over every page and palette, so the admin
    reads one line per element, not one per width and palette (row 236), and the generator can fix
    the text colour of each element by itself."""

    def __init__(self) -> None:
        self.found: dict[tuple[str, str], dict] = {}

    def add(self, browser, theme: Theme, palette: str, label: str) -> None:
        colors = theme.colors()
        roles = {role: colors[role] for role in FIX_ROLES}
        for index, item in enumerate(browser._page.evaluate(_CONTRAST_JS, [MIN_CONTRAST, roles])):
            if _readable_on_screen(browser._page, index, item):
                continue
            seen = self.found.setdefault((label, item["selector"]),
                                         {"words": [], "palettes": [], "ratio": 99.0, "would": {}})
            if item["words"] not in seen["words"]:
                seen["words"].append(item["words"])
            if palette not in seen["palettes"]:
                seen["palettes"].append(palette)
            seen["ratio"] = min(seen["ratio"], item["ratio"])
            for role, ratio in item["would"].items():
                seen["would"][role] = min(seen["would"].get(role, 99.0), ratio)

    def problems(self) -> list[str]:
        out = []
        for (label, selector), seen in self.found.items():
            palettes = " and ".join(seen["palettes"]) if len(seen["palettes"]) < 3 else "all three"
            words = ", ".join(f'"{w}"' for w in seen["words"][:3]) + (
                f" and {len(seen['words']) - 3} more" if len(seen["words"]) > 3 else "")
            out.append(f'{label}: {words} ({selector}) is hard to read on its background, contrast '
                       f'{seen["ratio"]:.1f}, in {palettes} colours. Set its color to a variable that '
                       "stands out from that background.")
        return out

    def fixes(self) -> dict[str, str]:
        """{selector: role}: the palette colour that reads best on each element in every palette."""
        best: dict[str, dict[str, float]] = {}
        for (_, selector), seen in self.found.items():
            for role, ratio in seen["would"].items():
                best.setdefault(selector, {})[role] = min(best.get(selector, {}).get(role, 99.0), ratio)
        out = {}
        for selector, ratios in best.items():
            role = max(ratios, key=lambda r: ratios[r])
            if ratios[role] >= MIN_CONTRAST:
                out[selector] = role
        return out


def readable_css(css: str, fixes: dict[str, str]) -> str:
    """The CSS with the text colour of each faint element set, after everything the model wrote
    (three :root raise it above the rules it is fixing, such as ".sec>h2 .n", with no !important)."""
    if not fixes:
        return css
    lines = "\n".join(f"html:root:root:root body {selector}{{color:var(--{role})}}" for selector, role in fixes.items())
    return f"{css.rstrip()}\n/* Readable text colours, set by SlideShift's check */\n{lines}\n"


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
    """{"passed": bool, "problems": [...], "pages": n, "fixes": {selector: role}}. Raises RuntimeError with no browser."""
    problems = lint(css, kind)
    pages = 0
    unreadable = _Unreadable()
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
                    unreadable.add(browser, theme, name, f"{after['label']} slide")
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
                    unreadable.add(browser, theme, name, "Lecture")
                    shown = browser._page.evaluate(_VISIBLE_JS)
                    browser.measure(base, MIN_FONT_PX, width=width, free_height=True, mark="checking")
                    lost = _missing_words(browser._page.evaluate(_VISIBLE_JS), shown)
                    if lost:
                        problems.append(f"{where}: words are no longer visible: {', '.join(lost[:5])}")
    unique = list(dict.fromkeys(problems + unreadable.problems()))
    return {"passed": not unique, "problems": unique[:40], "pages": pages, "fixes": unreadable.fixes()}
