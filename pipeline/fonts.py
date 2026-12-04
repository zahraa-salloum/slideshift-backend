"""The fonts a course or project can choose (knob font), built into every page that uses one.

A page may load nothing from outside (the layout check refuses it, and a downloaded page must
work offline), so the font files are in the page itself: the latin regular and bold of the chosen
font, as data URIs, about 50 KB. A weight in between, such as 600 for headings, is drawn with
the bold.

The files are from the Fontsource packages (SIL Open Font License, see the LICENSE files here):
Inter, Plus Jakarta Sans, Source Serif 4, Atkinson Hyperlegible, Source Sans 3, Lexend,
Merriweather, Nunito and IBM Plex Sans. The choice was saved with every project but never
reached the pages, which used the system font (FAILURE_MATRIX rows 156 and 226).
"""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).with_name("fonts")
# name as chosen: (file prefix, the fallback family while it loads)
FONTS = {
    "Inter": ("inter", "sans-serif"),
    "Plus Jakarta Sans": ("plus-jakarta-sans", "sans-serif"),
    "Source Serif 4": ("source-serif-4", "serif"),
    # Added on the lecturer's request (row 227).
    "Atkinson Hyperlegible": ("atkinson-hyperlegible", "sans-serif"),
    "Source Sans 3": ("source-sans-3", "sans-serif"),
    "Lexend": ("lexend", "sans-serif"),
    "Merriweather": ("merriweather", "serif"),
    "Nunito": ("nunito", "sans-serif"),
    "IBM Plex Sans": ("ibm-plex-sans", "sans-serif"),
}
# Classic PowerPoint / academic fonts rendered via local system & metric-compatible fallbacks (zero network).
SYSTEM_FONTS = {
    "Calibri": '"Calibri","Carlito","Segoe UI",sans-serif',
    "Arial": '"Arial","Helvetica Neue",Helvetica,"Liberation Sans",sans-serif',
    "Aptos": '"Aptos","Calibri","Carlito","Segoe UI",sans-serif',
    "Times New Roman": '"Times New Roman","Liberation Serif",Times,serif',
    "Cambria": '"Cambria","Caladea",Georgia,serif',
    "Georgia": '"Georgia","Liberation Serif",serif',
    "Verdana": '"Verdana","DejaVu Sans",sans-serif',
    "Tahoma": '"Tahoma","Geneva",sans-serif',
    "Trebuchet MS": '"Trebuchet MS","Lucida Grande",sans-serif',
}
ALL_FONTS = tuple(FONTS.keys()) + tuple(SYSTEM_FONTS.keys())
WEIGHTS = (400, 700)


def family_stack(name: str) -> str:
    """CSS font-family stack for any supported bundled or Office/system font."""
    if name in SYSTEM_FONTS:
        return SYSTEM_FONTS[name]
    if name in FONTS:
        _, fallback = FONTS[name]
        return f'"{name}",{fallback}'
    return ""


@lru_cache(maxsize=24)
def font_css(name: str) -> str:
    """The CSS that builds the font into a page and uses it for all its text. Empty for no choice
    or a font that is not one of FONTS or SYSTEM_FONTS, so the page keeps its own."""
    if name in SYSTEM_FONTS:
        return f"html,body{{font-family:{SYSTEM_FONTS[name]}}}"
    if name not in FONTS:
        return ""
    prefix, fallback = FONTS[name]
    faces = []
    for weight in WEIGHTS:
        file = FOLDER / f"{prefix}-latin-{weight}-normal.woff2"
        data = base64.b64encode(file.read_bytes()).decode("ascii")
        faces.append(f'@font-face{{font-family:"{name}";font-style:normal;font-weight:{weight};'
                     f'font-display:block;src:url(data:font/woff2;base64,{data}) format("woff2")}}')
    return "".join(faces) + f'html,body{{font-family:"{name}",{fallback}}}'


def _faces(name: str) -> str:
    prefix, _ = FONTS[name]
    return "".join(
        f'@font-face{{font-family:"{name}";font-style:normal;font-weight:{weight};font-display:block;'
        f'src:url(data:font/woff2;base64,{base64.b64encode((FOLDER / f"{prefix}-latin-{weight}-normal.woff2").read_bytes()).decode("ascii")}) format("woff2")}}'
        for weight in WEIGHTS)


# PDF to Slides gives each kind of text its own font, so a student sees at once what a line is
# (Razan, 4 December 2026: one font for everything read as a page of notes). The lecturer's font
# stays the font of the text. Titles take a font of the other kind (a serif over a sans text, a sans
# over a serif text), and labels (card names, column names, table headers, step numbers) a third.
SERIF_TITLES = "Merriweather"
SANS_TITLES = "Plus Jakarta Sans"
LABELS = "IBM Plex Sans"
SERIF_BODY = frozenset({"Source Serif 4", "Merriweather", "Times New Roman", "Cambria", "Georgia"})


def type_roles(body: str) -> tuple[str, str]:
    """The title font and the label font that go with the text font `body`."""
    title = SANS_TITLES if body in SERIF_BODY else SERIF_TITLES
    label = LABELS if body != LABELS else SANS_TITLES
    return title, label


def roles_css(body: str) -> str:
    """The CSS of the type roles: after font_css, so the text keeps the lecturer's font."""
    title, label = type_roles(body)
    titles = f'"{title}",{FONTS[title][1]}'
    labels = f'"{label}",{FONTS[label][1]}'
    return (_faces(title) + _faces(label)
            + f"h1{{font-family:{titles};font-weight:700;letter-spacing:-0.01em}}"
            + f"ul.cards>li>.head,.col h2,th,ol>li::before,.cover-header,.bridge{{font-family:{labels}}}"
            + "th{letter-spacing:.02em}"
            + "b.term{font-weight:700;color:var(--primary)}")
