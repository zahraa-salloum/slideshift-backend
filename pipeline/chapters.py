"""Splitting a book (or a long deck) into chapters for Video mode, one video per chapter.

Code only, no model call, in the order Papermorph uses:
  1. the PDF's bookmarks (table of contents), at the level that gives chapters of a useful size;
  2. pages whose title reads as a chapter start ("Chapter 3", "Unit 2", "Part I", "3 Sorting");
  3. blocks of BLOCK pages.
The lecturer sees the list in the wizard and can rename, merge or leave out chapters before the run.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import config
from .schemas import Deck

MIN_PAGES = 3
MAX_PAGES = 60
BLOCK = 15
MAX_TITLE = 120
_START = re.compile(r"^\s*(chapter|unit|part|lecture|module|section|week)\s+([0-9]+|[ivxlc]+)\b", re.IGNORECASE)
_NUMBERED = re.compile(r"^\s*\d{1,2}(\.)?\s+[A-Z][A-Za-z]")


def _clean(title: str, fallback: str) -> str:
    title = " ".join(str(title or "").split())[:MAX_TITLE]
    return title or fallback


def ranges(starts: list[tuple[int, str]], last_page: int) -> list[dict]:
    """[(first page, title)] in page order → [{"number", "title", "first", "last"}], each ending
    before the next one starts. Pages before the first start join the first chapter."""
    # Several starts on one page (a one page sheet with bookmarks "1. What Is a Logarithm?", "2. ...", "3. Common
    # Special Bases"): the first names the chapter. The last one did, and every scene of chapter 1 said "3. Common
    # Special Bases" (logarithms sheet, 29 November 2026).
    first_title: dict[int, str] = {}
    for page, title in starts:
        if 1 <= page <= last_page:
            first_title.setdefault(page, title)
    starts = sorted(first_title.items())
    if not starts:
        return []
    chapters = []
    for index, (page, title) in enumerate(starts):
        first = 1 if index == 0 else page
        end = starts[index + 1][0] - 1 if index + 1 < len(starts) else last_page
        if end >= first:
            chapters.append({"number": len(chapters) + 1, "title": _clean(title, f"Chapter {len(chapters) + 1}"),
                             "first": first, "last": end})
    return chapters


def _sized(chapters: list[dict]) -> bool:
    """Most chapters are a sensible size for one video."""
    if len(chapters) < 2:
        return False
    good = sum(1 for c in chapters if MIN_PAGES <= c["last"] - c["first"] + 1 <= MAX_PAGES)
    return good >= 0.6 * len(chapters)


TARGET_PAGES = 20


def from_toc(toc: list, last_page: int) -> list[dict]:
    """The bookmarks [[level, title, page], ...] of PyMuPDF. Of the levels that give chapters of a
    useful size, the one whose titles say "Chapter" (or "Unit", "Lecture"...), then the one closest to
    TARGET_PAGES a chapter, so "Part I, Part II" gives way to the chapters inside them. With no such
    level, the shallowest level with more than one entry."""
    levels = sorted({entry[0] for entry in toc if len(entry) >= 3})
    fallback: list[dict] = []
    best: tuple | None = None
    for level in levels:
        chapters = ranges([(int(page), title) for lvl, title, page, *_ in toc if lvl == level], last_page)
        if not fallback and len(chapters) > 1:
            fallback = chapters
        if not _sized(chapters):
            continue
        named = sum(1 for c in chapters if re.match(r"\s*(chapter|unit|lecture|module|week)\b", c["title"], re.I))
        sizes = sorted(c["last"] - c["first"] + 1 for c in chapters)
        score = (-named / len(chapters), abs(sizes[len(sizes) // 2] - TARGET_PAGES))
        if best is None or score < best[0]:
            best = (score, chapters)
    return best[1] if best else fallback


def from_titles(deck: Deck) -> list[dict]:
    starts = [(slide.number, slide.title) for slide in deck.slides
              if slide.title and (_START.match(slide.title) or _NUMBERED.match(slide.title))]
    chapters = ranges(starts, len(deck.slides))
    return chapters if len(chapters) > 1 else []


def blocks(count: int, size: int = BLOCK) -> list[dict]:
    return [{"number": index + 1, "title": f"Pages {first} to {min(first + size - 1, count)}",
             "first": first, "last": min(first + size - 1, count)}
            for index, first in enumerate(range(1, count + 1, size))]


def _pdf_of(deck: Deck) -> Path | None:
    folder = config.DECKS_DIR / deck.id
    for name in ("source.pdf", "converted.pdf"):
        if (folder / name).exists():
            return folder / name
    return None


# ---------------------------------------------------------------------------------------------- length limit
# One video teaches at most MAX_MINUTES. A chapter of 60 pages read in six minutes was rushed: steps skipped,
# beats packed, no room for a drawing (1 December 2026). A chapter is measured by its words, not its pages, and one
# with more than a video can teach well is split into parts.
MAX_MINUTES = 10
WORDS_PER_MINUTE = 150      # source words a minute of narrated video teaches well (a voice says about 150 a minute)
MAX_VIDEOS = 30             # more parts than this and the document is too long for one project
# A listed item is explained in about this many spoken words (video.PACE_WORDS, the pace check). Counted by its own
# few words, a page of short bullets put more items in a chapter than its minutes could explain: 145 December
# sections were narrated at a median of 12.6 words an item and flagged as rushed (Razan, 3 December 2026).
ITEM_WORDS = 22
ITEM_MAX_WORDS = 20         # a line this short or shorter is a listed item, not a paragraph


def page_words(deck: Deck) -> dict[int, int]:
    """The narration each page needs, in words: its own words (title, text and speaker notes), or ITEM_WORDS for
    every short line it lists, whichever is more."""
    words = {}
    for slide in deck.slides:
        texts = [str(getattr(e, "text", "") or "") for e in slide.elements if getattr(e, "kind", "") != "title"]
        text = " ".join([slide.title or "", *texts, slide.notes or ""])
        items = sum(1 for block in texts for line in block.splitlines()
                    if 0 < len(line.split()) <= ITEM_MAX_WORDS)
        words[slide.number] = max(len(text.split()), ITEM_WORDS * items)
    return words


def fit(chapters: list[dict], deck: Deck, minutes: int = MAX_MINUTES) -> list[dict]:
    """Each chapter with its estimated minutes; one longer than `minutes` split into consecutive parts that fit
    ("Atoms (part 1 of 2)"). A single page longer than the limit stays one part: it can not be split by page."""
    words = page_words(deck)
    budget = max(1, minutes) * WORDS_PER_MINUTE
    out = []
    for chapter in chapters:
        pages = list(range(chapter["first"], chapter["last"] + 1))
        parts, current, size = [], [], 0
        for page in pages:
            count = words.get(page, 0)
            if current and size + count > budget:
                parts.append(current)
                current, size = [], 0
            current.append(page)
            size += count
        if current:
            parts.append(current)
        for k, part in enumerate(parts, 1):
            total = sum(words.get(p, 0) for p in part)
            title = chapter["title"] if len(parts) == 1 else f"{chapter['title'][:100]} (part {k} of {len(parts)})"
            out.append({**chapter, "title": title, "first": part[0], "last": part[-1],
                        "minutes": round(min(total / WORDS_PER_MINUTE, 60), 1), "split": len(parts) > 1, "part": k})
    for number, chapter in enumerate(out, 1):
        chapter["number"] = number
    return out


def detect(deck: Deck) -> tuple[list[dict], str]:
    """(chapters, how they were found: "bookmarks", "titles" or "blocks"), each short enough for one video."""
    found, how = _detect(deck)
    return fit(found, deck), how


def _detect(deck: Deck) -> tuple[list[dict], str]:
    count = len(deck.slides)
    if count == 0:
        return [], "blocks"
    path = _pdf_of(deck)
    if path is not None:
        try:
            import pymupdf
            with pymupdf.open(path) as doc:
                found = from_toc(doc.get_toc(simple=True), min(count, doc.page_count))
            if found:
                found[-1]["last"] = count
                return found, "bookmarks"
        except Exception:  # noqa: BLE001 - a damaged outline is the same as none
            pass
    found = from_titles(deck)
    if found:
        return found, "titles"
    return named(blocks(count), deck), "blocks"


_GENERIC = re.compile(r"^(introduction|intro|outline|agenda|overview|contents?|summary|conclusions?|questions\??|"
                      r"thank you|thanks|references|review|recap|objectives?|lecture.*|chapter.*|part.*)$", re.I)


def named(chapters: list[dict], deck: Deck) -> list[dict]:
    """Page blocks named by their slides' own titles ("Donnan Equilibrium, Semi-Permeable Membrane"), not "Pages 1
    to 15", which the video's cover showed as the chapter name (BMEN 610, 2 December 2026). The words are the
    deck's; a block whose slides have no usable title keeps its pages."""
    titles = {slide.number: " ".join(str(slide.title or "").split()) for slide in deck.slides}
    out = []
    for chapter in chapters:
        picked: list[str] = []
        for page in range(chapter["first"], chapter["last"] + 1):
            title = titles.get(page, "").strip(" :.-")
            if (3 <= len(title) <= 60 and not _GENERIC.match(title) and not re.search(r"\d{3,}|@|https?:", title)
                    and title.lower() not in {t.lower() for t in picked}):
                picked.append(title)
            if len(picked) == 2:
                break
        name = ", ".join(picked)
        out.append({**chapter, "title": name[:90]} if picked else chapter)
    return out


def clean(chapters: list, count: int) -> list[dict]:
    """Chapters sent back by the wizard: only numbers in range, in page order, no overlaps, short titles.
    Raises ValueError with a message for the lecturer."""
    valid: list[tuple[int, int, object]] = []
    for item in chapters or []:
        if not isinstance(item, dict):
            continue
        try:
            first, last = int(item.get("first")), int(item.get("last"))
        except (TypeError, ValueError):
            continue
        first, last = max(1, first), min(count, last)
        if last >= first:
            valid.append((first, last, item))
    kept: list[dict] = []
    for first, last, item in sorted(valid, key=lambda entry: entry[0]):
        if kept and first <= kept[-1]["last"]:
            raise ValueError(f"Chapter \"{_clean(item.get('title'), '')}\" starts inside the chapter before it.")
        kept.append({"number": len(kept) + 1, "title": _clean(item.get("title"), f"Chapter {len(kept) + 1}"),
                     "first": first, "last": last})
    if not kept:
        raise ValueError("Choose at least one chapter.")
    return kept
