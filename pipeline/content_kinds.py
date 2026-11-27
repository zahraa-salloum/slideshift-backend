"""What kind of content a slide holds, read from the deck by code. Used to measure the video per kind.

The kinds do not depend on the subject: a healthcare deck and a programming deck are made of the
same kinds (bullets, a definition, steps, a table, a picture, code, an equation). A video generator
that handles each kind well handles any subject, and a report per kind shows where it fails.
Detection is a few plain rules on the text and the figures, so it can be wrong; the report keeps the
reason of each kind, and `python -m pipeline.video_report` lists the slides of each kind to check.
"""
from __future__ import annotations

import re

# In the order a beat is counted under, when its slides hold several kinds: the rarer and harder
# kind first, so a slide with one equation among bullets is measured as an equation slide.
KINDS = ("scanned", "code", "equation", "table", "diagram", "picture", "steps", "comparison",
         "definition", "bullets", "text", "title")

_CODE_LINE = re.compile(
    r"^\s*(?:def |class |import |from \S+ import|return\b|if\s*\(|for\s*\(|while\s*\(|public |private |"
    r"static |void |int |#include|function\b|const |let |var |print\(|System\.out|console\.log|SELECT |"
    r"INSERT |CREATE TABLE|<\w+[^>]*>)|[;{}]\s*$|^\s*}\s*|\w+\([^)]*\)\s*[;{:]\s*$|^\s*[a-z_]\w*\s*=\s*[\w\[{(\"']",
    re.I)
_MATH_SIGN = re.compile(r"[√∛∜∑∏∫∞±≈≠≤≥∂∆∇πθλμσ²³⁴⁵⁶⁷⁸⁹⁰¹₀-₉]|\^|\\(?:frac|sqrt|sum)")
_ARITH = re.compile(r"\d\s*[×÷*/+−-]\s*\d|\b[a-zA-Z]\s*=\s*[\w(√-]|\d\s*=\s*\d")
_STEP_WORDS = re.compile(r"^\s*(?:step\s*\d|first(?:ly)?\b|second(?:ly)?\b|then\b|next\b|finally\b|lastly\b|\d+[.)]\s)", re.I)
_COMPARE = re.compile(r"\b(?:vs\.?|versus|compared (?:to|with)|comparison|advantages?|disadvantages?|pros\b|"
                      r"cons\b|differences?\b|whereas|unlike|similarit(?:y|ies))\b", re.I)
_DEFINE = re.compile(r"\b(?:is defined as|are defined as|refers? to|is called|are called|is known as|"
                     r"definition|stands for|means that)\b", re.I)
_TERM = re.compile(r"^\s*[A-Z][\w\s()/-]{1,40}:\s+\w")


def _lines(slide) -> list[str]:
    lines: list[str] = []
    for element in slide.elements:
        if element.kind in ("notes", "title"):
            continue
        lines += [line for line in element.text.splitlines() if line.strip()]
    return lines


def _math_line(line: str) -> bool:
    words = re.findall(r"[A-Za-z]{3,}", line)
    return bool(_MATH_SIGN.search(line) or _ARITH.search(line)) and len(words) <= 6


def slide_kinds(slide) -> dict[str, str]:
    """{kind: why} for one slide. Every slide gets at least one kind."""
    found: dict[str, str] = {}
    lines = _lines(slide)
    words = sum(len(line.split()) for line in lines)
    figures = [f for f in slide.figures if not (f.logo or f.cover or f.slot)]
    if slide.picture_page or any(f.scan for f in figures):
        found["scanned"] = "the page is a picture of text"
    code = [line for line in lines if _CODE_LINE.search(line)]
    if len(code) >= 2 and len(code) >= 0.3 * len(lines):
        found["code"] = f"{len(code)} of {len(lines)} lines look like code"
    math = [line for line in lines if _math_line(line)]
    if math and "code" not in found:
        found["equation"] = f"{len(math)} line(s) of mathematics, such as {math[0][:40]!r}"
    if any(e.kind == "table" for e in slide.elements):
        found["table"] = "a table"
    if any(f.drawn for f in figures) or (slide.loose_shapes or 0) >= 6:
        found["diagram"] = "a diagram drawn with shapes"
    pictures = [f for f in figures if not f.drawn and not f.scan]
    if pictures:
        found["picture"] = f"{len(pictures)} picture(s)"
    paragraphs = [p for e in slide.elements if e.kind == "text" for p in e.paragraphs]
    steps = [line for line in lines if _STEP_WORDS.search(line)] + [line for line in lines if "→" in line or "->" in line]
    if len(steps) >= 3:
        found["steps"] = f"{len(steps)} numbered or ordered lines"
    text = " ".join([slide.title] + lines)
    if _COMPARE.search(text):
        found["comparison"] = f"compares: {_COMPARE.search(text).group()!r}"
    if _DEFINE.search(text) or sum(1 for line in lines if _TERM.search(line)) >= 2:
        found["definition"] = "defines a term"
    bullets = [p for p in paragraphs if p.bullet]
    if len(bullets) >= 3:
        found["bullets"] = f"{len(bullets)} bullet points"
    if not found:
        found["text" if words >= 12 else "title"] = f"{words} words"
    return found


def primary(kinds) -> str:
    """The kind a slide or a beat is counted under."""
    return next((kind for kind in KINDS if kind in kinds), "text")


def section_kinds(section: dict | None, slides: list) -> dict[str, str]:
    """The kinds of the slides a lesson section was planned from, with the slide numbers as why."""
    numbers = set((section or {}).get("source_slides") or [])
    found: dict[str, str] = {}
    for slide in slides:
        if slide.number in numbers:
            for kind, why in slide_kinds(slide).items():
                found.setdefault(kind, f"slide {slide.number}: {why}")
    return found or {"title": "no source slide"}
