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
