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
    """A short section label, with at most one tagline and no worked material."""
    if not _BOUNDARY.match(slide.title.strip()) or slide.worked_stage:
        return False
    if any(element.kind == "table" for element in slide.elements):
        return False
    title = " ".join(slide.title.split())
    lines = [" ".join(line.split()) for line in slide.source_texts(False)]
    subtitles = [line for line in lines if line and line != title]
    return len(title.split()) <= 14 and len(subtitles) <= 1 and all(len(line.split()) <= 16 for line in subtitles)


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


def cover_parts(slide: SlideIR) -> dict:
    """{"title", "header", "subtitle"} of the document's own cover, in its own words: the short capitals line
    above or under the title as the header ("FINAL PROJECT DEFENSE"), the tagline before the identity lines,
    then the people, the course, the university and the term. Shown as a list, the defense cover read as 15
    bullets (Razan, 3 December 2026); the rest of the page goes to the speaker notes (export.deck_notes)."""
    lines = [" ".join(line.split()) for line in slide.source_texts(False) if line.strip()]
    title = " ".join((slide.title or (lines[0] if lines else "")).split())
    rest = [line for line in lines if line != title]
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
