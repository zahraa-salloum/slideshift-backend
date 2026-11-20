"""Structure check: the bullets of the source slide keep their shape.

The text checks only compare words, so a slide can pass them and still be
wrong. This check catches three things they miss:

bullet mark   a leftover "•" or "o" from the old slide shown as text
flattened     a sub-bullet shown as a main bullet
extra bullet  a line with no bullet in the source shown with one. A plain line joined into the
              item of the line before it is not one: in a PDF it is often that line wrapped.
missing bullet a main bullet of the source shown as a plain line, with no bullet
split         one source paragraph cut into several items
merged        two bullets or numbered items of the source shown as one item
table lost    a slide with a table shown with no table, for example as lines of "a | b | c"
"""
from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser

from .text_source import SKIP_TAGS, tokens, visible_segments

_MARK = re.compile(r"^[•◦▪▫■□●○‣⁃∙·▸►➢➤❖–\-*]\s+\S")
MATCH = 0.8          # share of a sub-bullet's words an output item needs to count as that sub-bullet
_NUMBERED = re.compile(r"^\s*\d{1,2}[.)]\s")    # a numbered item of the source, "2. Single-key: ..."
LABEL = "Structure kept"


class _ListCollector(HTMLParser):
    """Collects every <li> with its own text (nested lists left out) and how deep its list is nested."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self._open: list[dict] = []
        self._lists = 0
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self._skip_depth += 1
        elif tag in ("ul", "ol"):
            self._lists += 1
        elif tag == "li":
            classes = (dict(attrs).get("class") or "").split()
            item = {"text": [], "depth": max(self._lists, 1), "plain": "plain" in classes}
            self.items.append(item)
            self._open.append(item)

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in ("ul", "ol") and self._lists:
            self._lists -= 1
            # an <li> may be left open; closing its list closes it too
            while self._open and self._open[-1]["depth"] > self._lists:
                self._open.pop()
        elif tag == "li" and self._open:
            self._open.pop()

    def handle_data(self, data):
        if self._open and not self._skip_depth:
            self._open[-1]["text"].append(data)


def list_items(html: str) -> list[tuple[list[str], int, bool]]:
    """Return (words, list depth, plain) for every list item.

    Depth 1 is a main bullet. Plain is true for an item the templates show with no bullet.
    """
    collector = _ListCollector()
    try:
        collector.feed(html)
        collector.close()
    except Exception:
        pass
    return [(tokens(" ".join(item["text"])), item["depth"], item["plain"]) for item in collector.items]


def _held(wanted: Counter, present: Counter) -> float:
    """The share of `wanted` words in `present`, each counted as often as it is wanted."""
    total = sum(wanted.values())
    return sum(min(count, present[word]) for word, count in wanted.items()) / total if total else 0.0


def plain_lines(outline: list[dict]) -> list[bool]:
    """For each source paragraph: is it plain text that must not get a bullet?

    Only slides that also have real bullets are judged. On a slide with no bullet
    marks at all (picture bullets, or none drawn) a missing mark proves nothing.
    """
    if not any(paragraph.get("bullet") for paragraph in outline):
        return [False] * len(outline)
    return [not paragraph["sub"] and not paragraph.get("bullet", True) for paragraph in outline]


def nest_items(items: list, outline: list[dict]) -> tuple[int, int, int]:
    """Give template items the bullet structure of the source slide.

    Moves items that are sub-bullets in the source under the bullet before them,
    takes the bullet off items that are plain text in the source, also when they
    were written as sub-bullets, and puts it back on items that are main bullets in the
    source but were written as plain lines. `items`
    (objects with .text, .sub and .bullet) are changed in place. An item is only
    moved when the item before it is its own bullet in the source.
    Returns (items moved, bullets removed, bullets put back).
    """
    sources = [tokens(paragraph["text"]) for paragraph in outline]
    parents: list[int | None] = []
    parent = None
    for index, paragraph in enumerate(outline):
        parents.append(parent if paragraph["sub"] else None)
        if not paragraph["sub"]:
            parent = index

    def source_of(text: str) -> int | None:
        # A tie on the source's share goes to a bullet, then to the source closest in length: a one
        # word plain heading ("Bandwidth") is wholly inside "some apps ... minimum amount of
        # bandwidth ...", and as the earlier line it took that bullet from its own source line, which
        # then lost its bullet and left its heading (run 8bafe4764f57, slides 17 and 23, row 191). A
        # bullet the PDF wrote as three lines ("Deter," and two plain lines) still goes to its bullet.
        words = tokens(text)
        found = set(words)
        best, best_key = None, ()
        for index, source in enumerate(sources):
            share = sum(1 for token in source if token in found) / len(source) if source else 0.0
            key = (share, bool(outline[index].get("bullet")), -abs(len(words) - len(source)))
            if share >= MATCH and (not best_key or key > best_key):
                best, best_key = index, key
        return best

    plain = plain_lines(outline)
    kept: list = []
    kept_sources: list[int | None] = []
    moved = unbulleted = bulleted = 0
    for item in items:
        index = source_of(item.text)
        if (index is not None and outline[index]["sub"] and not item.sub
                and kept and kept_sources[-1] == parents[index]):
            kept[-1].sub.append(item.text)
            moved += 1
            continue
        if index is not None and item.bullet and plain[index]:
            item.bullet = False
            unbulleted += 1
        # Run 83c64b455b2a, slide 6: "our focus is on Internet Security" is a bullet on the old slide,
        # the model wrote it with "bullet": false.
        elif index is not None and not item.bullet and outline[index].get("bullet")                 and not outline[index]["sub"]:
            item.bullet = True
            bulleted += 1
        kept.append(item)
        kept_sources.append(index)
    # A plain line of the source written as a sub-bullet goes back out as a plain line, where it was
    # (run f588302c7f3c, slide 6: "(1) Design entry" to "(6) Chip Configuration" under "the following
    # tasks:"). The model's own "bullet": false on a sub-bullet can not be kept, sub-bullets are text.
    # Sub-bullets after it stay sub-bullets, under an item with no text, so the order is kept
    # (run 58417a618495, slide 7: "(done manually ...)" sits between two sub-bullets).
    items[:] = []
    for item in kept:
        entries, item.sub = item.sub, []
        items.append(item)
        current = item
        for entry in entries:
            index = source_of(entry)
            if index is not None and plain[index]:
                items.append(type(item)(text=entry, bullet=False))
                unbulleted += 1
                current = None
                continue
            if current is None:
                current = type(item)(text="", bullet=False)
                items.append(current)
            current.sub.append(entry)
    return moved, unbulleted, bulleted


# The most a cover may hold under its title: lines like "Chapter 1", "Lecture 1-2", the lecturer's name.
COVER_LINE_WORDS = 20
COVER_WORDS = 40


def check_structure(html: str, outline: list[dict] | None, tables: int = 0) -> dict:
    """`outline` is SlideIR.outline(): the source paragraphs as {"text", "sub", "bullet"} dicts.
    `tables` is how many tables the source slide has."""
    if outline is None:
        return {"name": "structure", "label": LABEL, "status": "skipped",
                "summary": "This deck was uploaded before bullet levels were recorded. Upload it again.",
                "findings": []}
    findings: list[dict] = []
    # Run 5e0fc2abf03c, slide 17: a repair turned the table into a callout with "13 | Kernel | ..."
    # lines. Every text check passed, since the words were all there.
    if tables and "<table" not in html:
        findings.append({"kind": "table_lost",
                         "detail": "The source slide has a table, but it is not shown as one. "
                                   "Use the table layout."})
    segments = [text for text, _ in visible_segments(html)]
    sources = [tokens(paragraph["text"]) for paragraph in outline]
    # Run f7ea723fb1a9, slide 21 (row 241): "Example 2" and its question became a second cover in the
    # middle of the deck. The title layout is for a cover or a section divider: a title and a few short
    # lines, never a bullet or a paragraph.
    if 'class="cover' in html and (
            any(paragraph.get("bullet") for paragraph in outline)
            or any(len(words) > COVER_LINE_WORDS for words in sources)
            or sum(len(words) for words in sources) > COVER_WORDS):
        findings.append({"kind": "cover_misused",
                         "detail": "The title layout is only for a cover or a section divider, but this slide "
                                   "has body text. Use bullets, callout or another content layout."})
    items = list_items(html)
    # Run 27ac8a2e6150, slide 17: a bullet and its two sub-bullets became one caption under a figure.
    # With no list on the page, the checks below had nothing to compare and the slide passed.
    # Run 0babba94edc4, slide 25 (row 245): a table and two one line bullets. The table layout has no
    # list, so the lines shown as text beside the table are kept.
    beside_table = bool(tables) and "<table" in html
    if sum(1 for paragraph in outline if paragraph.get("bullet")) >= 2 and not items and not beside_table:
        findings.append({"kind": "list_lost",
                         "detail": "The source slide has bullets, but none are shown as a list. Use the "
                                   "bullets layout, which can show the slide's figures too."})

    for text in segments:
        # A mark the source line has itself is its text: the footnote "* MSS = maximum segment size ..."
        # explains the star of "CongWin = 1 MSS*" (CENG415 ch3 slide 72, row 204).
        mark = bool(_MARK.match(text)) and not any(
            paragraph["text"].lstrip().startswith(text[0]) and tokens(paragraph["text"])[:4] == tokens(text)[:4]
            for paragraph in outline)
        if not mark and text.startswith("o "):
            rest = tokens(text[2:])
            mark = any(source[:len(rest)] == rest and source[:1] != ["o"] for source in sources if rest)
        if mark:
            findings.append({"kind": "bullet_mark",
                             "detail": f'"{text[:120]}" starts with a leftover bullet mark. Remove the mark.'})

    # A main bullet shown as a heading, not a list item (ch01 slide 3 in two columns). Its sub-bullets
    # are then the items under that heading, so in the top list is where they belong.
    # A list item that only uses the line's words in a longer sentence is not the line: "Nonpersistent
    # HTTP" is the heading of a column and also inside the bullet "HTTP/1.0 uses nonpersistent HTTP"
    # (run 8bafe4764f57, slide 23, row 191).
    listed = [set(words) for words, _, _ in items]
    shown = [set(tokens(text)) for text in segments]
    as_heading: set[int] = set()
    for index, (paragraph, source) in enumerate(zip(outline, sources)):
        def close(words: set[str]) -> bool:
            return all(t in words for t in source) and len(words) <= len(source) + 2

        # A heading with exactly the line's words also wins over a list item that holds them in a few
        # more: "server:" heads a column, and "communicate with server" is a bullet of the other one
        # (run e9bf54346d5e, slide 7, row 196).
        exact = set(source)
        if source and not paragraph["sub"] and (
                (not any(close(words) for words in listed) and any(close(words) for words in shown))
                or (any(words == exact for words in shown) and not any(words == exact for words in listed))):
            as_heading.add(index)
    parent = None
    parents: list[int | None] = []
    for index, paragraph in enumerate(outline):
        parents.append(parent if paragraph["sub"] else None)
        if not paragraph["sub"]:
            parent = index
    for index, (paragraph, source, plain_line) in enumerate(zip(outline, sources, plain_lines(outline))):
        if not source:
            continue
        # The item that holds the line: most of its words, then closest in length, then the deeper one.
        # By share and depth alone, the plain label "frequency" was paired with the sub-bullet
        # "frequency division (...)" and reported as shown with a bullet (CENG415 ch1 slides 17 and
        # 29, row 183).
        best_depth, best_share, best_plain, best_words = 0, 0.0, False, []
        best_key: tuple = ()
        for words, depth, plain in items:
            share = sum(1 for token in source if token in words) / len(source)
            key = (share, -abs(len(words) - len(source)), depth)
            if share >= MATCH and (not best_key or key > best_key):
                best_key = key
                best_depth, best_share, best_plain, best_words = depth, share, plain, words
        before = sources[index - 1] if index else []
        joined = bool(before) and sum(1 for token in before if token in best_words) / len(before) >= MATCH
        if paragraph["sub"] and best_depth == 1 and parents[index] not in as_heading:
            findings.append({"kind": "flattened",
                             "detail": f'"{paragraph["text"][:120]}" is a sub-bullet in the source but is shown '
                                       "as a main bullet. Put it under its bullet."})
        elif plain_line and best_depth and not best_plain and not joined and index not in as_heading:
            findings.append({"kind": "extra_bullet",
                             "detail": f'"{paragraph["text"][:120]}" has no bullet in the source but is shown '
                                       'with one. Show it as plain text ("bullet": false).'})
        elif paragraph.get("bullet") and not paragraph["sub"] and best_depth and best_plain:
            findings.append({"kind": "missing_bullet",
                             "detail": f'"{paragraph["text"][:120]}" is a bullet in the source but is shown '
                                       'as plain text. Give it its bullet ("bullet": true).'})

    # Two bullets or numbered items of the source shown as one item (run 7bc9f5ed83f2: "2. Single-key ..."
    # and "3. Two-key ..." on slide 55). A plain line joined to the item before it is not one: in a PDF
    # it is often that line wrapped.
    starts = [bool(paragraph.get("bullet")) or bool(_NUMBERED.match(paragraph["text"])) for paragraph in outline]
    for words, _, _ in items:
        present = set(words)
        inside = [index for index, source in enumerate(sources) if len(source) >= 4
                  and sum(1 for token in source if token in present) / len(source) >= MATCH]
        # Next to each other in the source, and the item long enough to hold both: two similar bullets
        # (slide 5, "Network Security - measures to protect data ..." and "Internet Security - ...") each
        # in its own item are not merged, though one holds every word of the other.
        # The item must also hold the words of both together, each word as often as the two use it:
        # "else cache requests object from origin server, then returns object to client" shares
        # "object", "cache" and "returns" with the bullet above it, "object in cache: cache returns
        # object", but holds it only once (run 8bafe4764f57, slide 35, row 191).
        pairs = [(a, b) for a, b in zip(inside, inside[1:]) if b == a + 1 and starts[b]
                 and len(words) >= 0.8 * (len(sources[a]) + len(sources[b]))
                 and _held(Counter(sources[a]) + Counter(sources[b]), Counter(words)) >= MATCH]
        if pairs:
            first, second = outline[pairs[0][0]]["text"], outline[pairs[0][1]]["text"]
            findings.append({"kind": "merged",
                             "detail": f'"{first[:70]}" and "{second[:70]}" are separate items in the source '
                                       "but are shown as one item. Give each its own item."})

    joined = [" ".join(tokens(text)) for text in segments]
    everything = " ".join(part for part in joined if part)
    for paragraph, source in zip(outline, sources):
        if len(source) < 4:
            continue
        wanted = " ".join(source)
        if wanted in everything and not any(wanted in part for part in joined):
            findings.append({"kind": "split",
                             "detail": f'"{paragraph["text"][:120]}" is one paragraph in the source but is split '
                                       "across several items. Keep it in one item."})

    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding["kind"]] = counts.get(finding["kind"], 0) + 1
    summary = ", ".join(f"{count} {kind.replace('_', ' ')}" for kind, count in counts.items())
    return {"name": "structure", "label": LABEL, "status": "fail" if findings else "pass",
            "summary": summary or "Bullets, sub-bullets and paragraphs match the source",
            "findings": findings[:25]}
