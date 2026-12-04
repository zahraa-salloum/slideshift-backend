"""Who a document says it is: whether its first page is a cover, and the course code it names.

A PDF that opens with its own cover (a title, the course, the authors, the university, the term) needs no
second, generic cover before it, and its footer names the course the document names. The SlideShift defense
PDF (EECE 503P/798S) was given a generic cover and footer with the course the project was filed under
(BMEN 610), and its own cover followed as slide 2 (3 December 2026).
"""
from __future__ import annotations

import re

from .schemas import SlideIR

COURSE_CODE = re.compile(r"\b([A-Z]{2,5})\s?(\d{3}[A-Z]?)(?:\s*/\s*(\d{3}[A-Z]?))?\b")
_UNIVERSITY = re.compile(r"\b(?:university|universit[eé]|college|institute|school of|faculty of|department of)\b", re.I)
_TERM = re.compile(r"\b(?:fall|spring|summer|winter|autumn|semester|term)\b[^\n]{0,12}\b(?:19|20)\d\d\b", re.I)
# Only the role word ignores case: with re.I on the whole pattern, "lecturer can" counted as a person.
_PEOPLE = re.compile(r"\b(?i:dr\.|prof\.|professor|instructor|lecturer|presented by|by)\s+[A-Z]")
# "Razan Al Moughrabi, with Zahraa Salloum" names people too (Razan's document, 4 December 2026, row 481).
_AND_NAMES = re.compile(r"\b[A-Z][a-z]+ [A-Z][a-z]+(?: [A-Z][a-z]+)?,? (?:and|with|&) [A-Z][a-z]+ [A-Z][a-z]+")
COVER_CUES = 2
COVER_WORDS = 220            # a cover is short: past this it is a content page that happens to name the course
_BOUNDARY = re.compile(r"^(?:chapter|part|section|module|unit|topic|t\s+o\s+p\s+i\s+c)\s+(?:\d[\d.]*|[ivxlcdm]+)(?=$|[\s:.\-–—])", re.I)


BYLINE_WORDS = 40


def byline_elements(slide: SlideIR) -> list:
    """The text elements right under the page's title that only name the course, the term, the university or the
    authors ("SlideShift, EECE 503P/798S Agentic Systems, Fall 2026" / "Razan Al Moughrabi, with Zahraa Salloum"),
    before any content. Every line of such an element must be one of those."""
    cues = (COURSE_CODE, _UNIVERSITY, _TERM, _PEOPLE, _AND_NAMES)
    found = []
    for element in slide.elements:
        if element.kind == "title":
            continue
        lines = [line for line in element.text.splitlines() if line.strip()]
        if (element.kind != "text" or not lines or len(element.text.split()) > BYLINE_WORDS
                or not all(any(cue.search(line) for cue in cues) for line in lines)):
            break
        found.append(element)
    return found


def course_code(slide: SlideIR) -> str:
    """The first course code the page names, as written ("EECE 503P / 798S"), or ""."""
    text = " ".join([slide.title or "", *slide.source_texts(False)])
    match = COURSE_CODE.search(text)
    return " ".join(match.group(0).split()) if match else ""


def is_cover(slide: SlideIR) -> bool:
    """The page is the document's own cover: short, with at least two of a course code, a university, a term
    with its year, and named people."""
    lines = [slide.title or "", *slide.source_texts(False)]
    text = "\n".join(lines)
    if len(text.split()) > COVER_WORDS:
        return False
    cues = sum(bool(pattern.search(text)) for pattern in (COURSE_CODE, _UNIVERSITY, _TERM))
    cues += bool(_PEOPLE.search(text) or _AND_NAMES.search(text))
    return cues >= COVER_CUES or (
        len(text.split()) <= 48 and bool(_PEOPLE.search(text))
        and any(_BOUNDARY.fullmatch(line.strip()) for line in lines[1:])
    )


def is_divider(slide: SlideIR) -> bool:
    """An explicitly labeled divider, even without access to the source page shape."""
    return divider_subtitle(slide, slide_shaped=False) is not None


def _title_and_body(slide: SlideIR) -> tuple[str, list[str]]:
    title = " ".join(slide.title.split())
    lines = [" ".join(line.split()) for line in slide.source_texts(False)]
    return title, list(dict.fromkeys(line for line in lines if line and line != title))


def _has_structured_body(slide: SlideIR) -> bool:
    return bool(slide.worked_stage) or any(
        element.kind == "table" or any(paragraph.bullet for paragraph in element.paragraphs)
        for element in slide.elements
    )


def _short_heading(line: str, limit: int) -> bool:
    return (len(line.split()) <= limit and not line.endswith((".", "?", "!"))
            and not any(mark in line for mark in ("=", "→")))


def divider_subtitle(slide: SlideIR, *, slide_shaped: bool) -> str | None:
    """A source section break. An unnumbered heading needs the shape of an authored slide."""
    title, body = _title_and_body(slide)
    if not title or _has_structured_body(slide) or not _short_heading(title, 16):
        return None
    for figure in slide.figures:
        if figure.logo or figure.cover or figure.scan:
            continue
        if not figure.labels and not figure.vision_kind and figure.width >= 6 * max(figure.height, 1):
            continue  # a thin decorative rule or banner
        return None
    labeled = bool(_BOUNDARY.match(title) or any(_BOUNDARY.fullmatch(line) for line in body))
    if (not labeled and not slide_shaped) or len(body) > 1:
        return None
    if any(not _short_heading(line, 14 if labeled else 8) for line in body):
        return None
    return "\n".join(body)


def compact_cover(slide: SlideIR, *, slide_shaped: bool) -> bool:
    """Recognize a stand-alone cover whose complete source text fits the title layout."""
    title, body = _title_and_body(slide)
    if not title or _has_structured_body(slide):
        return False
    if is_cover(slide):
        return len(body) <= 9 and all(_identity_line(line) or _short_heading(line, 22) for line in body)
    return (slide_shaped and not any(not (figure.logo or figure.cover or figure.scan)
                                    for figure in slide.figures)
            and len(body) <= 1 and _short_heading(title, 24)
            and all(_short_heading(line, 10) for line in body))


def is_title_page(slide: SlideIR) -> bool:
    return is_divider(slide) or (slide.number == 1 and is_cover(slide))


COVER_LINE_WORDS = 14        # a tagline or an identity line is short; a sentence past this is content


def _identity_line(line: str) -> bool:
    return len(line.split()) <= COVER_LINE_WORDS and (
        any(p.search(line) for p in (COURSE_CODE, _TERM, _PEOPLE, _AND_NAMES))
        or (len(line.split()) <= 6 and bool(_UNIVERSITY.search(line))))


def cover_length(lines: list[str]) -> int:
    """How many of a cover page's first lines are the cover's own (its header, tagline, people, course,
    university and term). The lines after them are content that a plan put on the cover's slide: "The
    problem" and its paragraph went to the speaker notes under Razan's cover (run 5a81794c7cae, row 481)."""
    header = next((line for line in lines[:2] if line.isupper() and len(line.split()) <= 5), "")
    identity = tagline = False
    for k, line in enumerate(lines):
        if line == header:
            continue
        if _identity_line(line):
            identity = True
        elif identity or len(line.split()) > COVER_LINE_WORDS:
            return k
        elif not tagline and len(line.split()) >= 4:
            tagline = True
        else:
            return k
    return len(lines)


def cover_parts(slide: SlideIR, *, keep_all: bool = False) -> dict:
    """{"title", "header", "subtitle"} of the document's own cover, in its own words: the short capitals line
    above or under the title as the header ("FINAL PROJECT DEFENSE"), the tagline before the identity lines,
    then the people, the course, the university and the term. Shown as a list, the defense cover read as 15
    bullets (Razan, 3 December 2026); the rest of the page goes to the speaker notes (export.deck_notes)."""
    lines = [" ".join(line.split()) for line in slide.source_texts(False) if line.strip()]
    title = " ".join((slide.title or (lines[0] if lines else "")).split())
    rest = list(dict.fromkeys(line for line in lines if line != title))
    if keep_all:
        header = next((line for line in rest[:2] if line.isupper() and len(line.split()) <= 10), "")
        return {"title": title, "header": header, "subtitle": "\n".join(line for line in rest if line != header)}
    topic = next((line for line in rest[:2] if _BOUNDARY.fullmatch(line)), "")
    if topic and sum(len(line.split()) for line in rest) <= 48:
        return {"title": title[:120], "header": topic, "subtitle": "\n".join(line for line in rest if line != topic)}
    header = next((line for line in rest[:2] if line.isupper() and len(line.split()) <= 5), "")
    tagline, identity = "", []
    for line in rest:
        if line == header:
            continue
        # A university line is short ("American University of Beirut"): the tagline "An agentic workspace for
        # transforming university teaching material" is not one.
        if _identity_line(line):
            identity.append(line)
        elif identity:
            break                              # the cover's block ended: what follows is the page's content
        elif len(line.split()) > COVER_LINE_WORDS:
            continue
        elif not identity and not tagline and len(line.split()) >= 4:
            tagline = line
    rows = [tagline] if tagline else []
    if identity:
        rows.append(identity[0])
        rows.extend(" · ".join(identity[k:k + 2]) for k in range(1, len(identity), 2))
    return {"title": title[:120], "header": header[:120], "subtitle": "\n".join(rows)}
