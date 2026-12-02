"""Text checks for a lesson page.

A lesson reorganises the slides, so text is sorted into six kinds by the
data-role the renderer put on it. The role comes from the plan field the
text was in, never from anything the model claims.

  source text   everything with no role. It must come from the slides.
  heading       titles, section headings, group labels. The model writes
                these. Allowed when short, and listed for the lecturer.
  ai            quiz questions and explanations. Allowed only in the places
                the lecturer ticked, labelled on the page, listed for approval.
  ui            fixed interface words from the renderer. Ignored.
  figure        labels of a diagram rebuilt from a picture. Ignored here,
                the diagrams check verifies them against the figure.
  label         card and flip card titles. Slide words when they match the
                slides. Otherwise the model wrote them: allowed up to
                MAX_LABEL_WORDS words and listed for the lecturer.

Words are compared without small joining words and without plural endings,
because a regrouped sentence loses a "the" or turns "encompasses" into
"encompass" without losing any content. Numbers are the exception: in
source text they must match the slides exactly (see closeness.py).
"""
from __future__ import annotations

from html.parser import HTMLParser

from .closeness import closeness, describe, number_set, numbers
from .text_source import _COMPOUND, BLOCK_TAGS, SKIP_TAGS, flat, glued_share, on_page, tokens

STOPWORDS = frozenset(
    "a an the of and or to in on at by for with as is are was were be been it its this that these those "
    "from into such can may will not but if than then so also which who whose what when where how why "
    "we you they he she his her their our your i do does did has have had "
    # Words that only introduce a list. They disappear when a sentence becomes a list or a set of cards.
    "include includes including well following follows namely like etc".split())
VOID_TAGS = {"br", "img", "hr", "meta", "link", "input", "wbr"}


def stem(token: str) -> str:
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def content_words(text: str) -> list[str]:
    """Words that carry meaning, stemmed. Falls back to every word for very short text."""
    words = tokens(text)
    kept = [stem(word) for word in words if word not in STOPWORDS]
    return kept or [stem(word) for word in words]


class Source:
    """The source slides, prepared once for many lookups."""

    def __init__(self, texts: list[str], strictness: float) -> None:
        self.texts = texts
        self.strictness = strictness
        self.words = {word for text in texts for word in content_words(text)}
        self.joined = " ".join(tokens(" ".join(texts)))
        self.numbers = number_set(texts)

    def coverage(self, text: str) -> float:
        words = content_words(text)
        if not words:
            return 1.0
        if " ".join(tokens(text)) in self.joined:
            return 1.0
        return sum(1 for word in words if word in self.words) / len(words)

    def covers(self, text: str) -> bool:
        return self.coverage(text) >= self.strictness


class _RoleCollector(HTMLParser):
    """Splits visible text into (text, role) segments. A role is inherited from the nearest ancestor."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.segments: list[tuple[str, str]] = []
        self.sections: list[str] = []       # for each segment, the lesson section it is in (data-section), or ""
        self._buffer: list[str] = []
        self._stack: list[tuple[str, str, str]] = []
        self._skip = 0
        self._expression_depth = 0

    def _role(self) -> str:
        return self._stack[-1][1] if self._stack else ""

    def _section(self) -> str:
        return self._stack[-1][2] if self._stack else ""

    def _flush(self) -> None:
        text = " ".join("".join(self._buffer).split())
        if text:
            self.segments.append((text, self._role()))
            self.sections.append(self._section())
        self._buffer = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self._skip += 1
        attributes = dict(attrs)
        if tag == "span":
            if self._expression_depth:
                self._expression_depth += 1
            elif not self._skip and "data-source-expression" in attributes:
                # The renderer stores the expression before MathML splits its tokens into nodes.
                self._buffer.append(attributes["data-source-expression"])
                self._expression_depth = 1
        own = attributes.get("data-role")
        if tag in BLOCK_TAGS or own is not None:
            self._flush()
        if tag not in VOID_TAGS:
            self._stack.append((tag, own if own is not None else self._role(),
                                attributes.get("data-section") or self._section()))

    def handle_endtag(self, tag):
        if tag == "span" and self._expression_depth:
            self._expression_depth -= 1
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        if not any(entry[0] == tag for entry in self._stack):
            return
        self._flush()
        while self._stack and self._stack.pop()[0] != tag:
            pass

    def handle_data(self, data):
        if not self._skip and not self._expression_depth:
            self._buffer.append(data)

    def close(self):
        super().close()
        self._flush()


def _collect(html: str) -> _RoleCollector:
    collector = _RoleCollector()
    try:
        collector.feed(html)
        collector.close()
    except Exception:  # noqa: BLE001 - malformed markup must not crash a check
        pass
    return collector


def role_segments(html: str) -> list[tuple[str, str]]:
    return _collect(html).segments


MAX_LABEL_WORDS = 6      # a card title the model wrote must stay this short, so no content hides in it


def check_lesson_text(html: str, source_texts: list[str], strictness: float, ui_words: list[str],
                      max_heading_words: int, title_texts: list[str] | None = None,
                      slide_of: dict[str, int] | None = None, glued: str = "") -> list[dict]:
    """Return three check results: added text, lost text and AI written text.

    `title_texts` are the slide titles. The model replaces them with its own headings, so a
    title that did not survive is reported but does not fail the check.
    `slide_of` gives the slide each source text is from, so lost text can say where it belongs.
    `glued` is the text read from the slide's pictures with no spaces (text_source.glued_share).
    Added text names the lesson section it is in, when the page numbers its sections.
    """
    slide_of = slide_of or {}
    titles = set(title_texts or [])
    source = Source(source_texts, strictness)
    allowed_ui = {" ".join(tokens(word)) for word in ui_words if word.strip()}
    added: list[dict] = []
    written: list[dict] = []
    page_words: set[str] = set()
    page_raw: set[str] = set()                     # the page's words as written, not stemmed
    page_texts: list[str] = []      # everything a number may survive in
    content: list[str] = []         # source text only, for the closeness score
    ai_blocks = 0

    added_in: set[int] = set()      # every section with added text, past the findings shown
    collector = _collect(html)
    for (text, role), section in zip(collector.segments, collector.sections):
        at = f"Section {section}: " if section else ""
        words = tokens(text)
        if role in ("ui", "figure"):        # a rebuilt diagram's labels are verified by the diagrams check
            continue
        if role != "ai":
            page_texts.append(text)
        if not role:
            content.append(text)
        changed = [number for number in dict.fromkeys(numbers(text)) if number not in source.numbers]
        if not role and changed:
            if section:
                added_in.add(int(section))
            added.append({"kind": "changed_number",
                          "detail": f'{at}"{text[:160]}" has the number(s) {", ".join(changed[:5])}, '
                                    "which are not on the slides."})
            continue
        page_words.update(content_words(text))
        page_raw.update(tokens(text))
        # "private-key" for the source's "private- key", mended to "privatekey" (rows 268, 273).
        page_words.update(a.lower() + b.lower() for a, b in _COMPOUND.findall(text))
        # A piece that is only numbers (a table cell such as "1" or "1705") is on the page, so it
        # counts for lost text above. It has no words to check as added text.
        if not any(not word.isdigit() for word in words):
            continue
        if " ".join(words) in allowed_ui:
            continue
        coverage = source.coverage(text)
        if role == "heading":
            if len(words) > max_heading_words:
                if section:
                    added_in.add(int(section))
                added.append({"kind": "added_text",
                              "detail": f'{at}The heading "{text[:140]}" has {len(words)} words. Headings are '
                                        f"labels, so they must stay under {max_heading_words}."})
            elif coverage < strictness:
                written.append({"kind": "heading", "detail": f'Heading written by the model: "{text[:140]}"'})
        elif role == "label":
            if coverage >= strictness:
                continue
            if len(words) > MAX_LABEL_WORDS:
                if section:
                    added_in.add(int(section))
                added.append({"kind": "added_text",
                              "detail": f'{at}The card title "{text[:140]}" is not from the slides and has '
                                        f"{len(words)} words. A title the model writes must stay at "
                                        f"{MAX_LABEL_WORDS} words or fewer."})
            else:
                written.append({"kind": "label", "detail": f'Card title written by the model: "{text[:140]}"'})
        elif coverage >= strictness:
            continue
        elif role == "ai":
            ai_blocks += 1
            written.append({"kind": "ai", "detail": f'New text, labelled AI added: "{text[:180]}"'})
        elif glued and glued_share(text, glued) >= strictness:
            continue                    # read from a picture, whose words lost their spaces (row 346)
        else:
            if section:
                added_in.add(int(section))
            added.append({"kind": "added_text",
                          "detail": f'{at}"{text[:160]}" is not in the source slides '
                                    f"({coverage:.0%} of its words match) and is not in a place where "
                                    "AI written text is allowed."})

    lost: list[dict] = []
    lost_from: set[int] = set()     # every slide with lost text, past the findings shown
    retitled: list[dict] = []
    total = kept = 0
    per_slide: dict[int, list[int]] = {}           # slide number: [words kept, words]
    # The same letters spaced differently are on the page: slide 17 of ch02 reads
    # "a bcdefgh i j k lmnopqr" from the PDF, and the lecture shows "a b c d e f g h" (row 273).
    page_flat = flat(" ".join(page_texts))
    for original in source_texts:
        words = content_words(original)
        if not words or all(word.isdigit() for word in tokens(original)):
            continue                            # a block that is only a number is the old page number
        present = sum(1 for word in words if word in page_words or on_page(word, page_raw))
        if present / len(words) < strictness and len(flat(original)) >= 6 and flat(original) in page_flat:
            present = len(words)
        total += len(words)
        kept += present
        if original in slide_of:
            counts = per_slide.setdefault(slide_of[original], [0, 0])
            counts[0] += present
            counts[1] += len(words)
        if present / len(words) < strictness:
            if original in titles:
                retitled.append({"kind": "title",
                                 "detail": f'The slide title "{original[:160]}" was replaced by a heading '
                                           "the model wrote. Check that nothing important was in it."})
                continue
            where = f"slide {slide_of[original]}" if original in slide_of else "the slides"
            if original in slide_of:
                lost_from.add(slide_of[original])
            lost.append({"kind": "lost_text",
                         "detail": f'"{original[:160]}" from {where} is missing or changed '
                                   f"({present / len(words):.0%} of its words survive)."})
    recall = kept / total if total else 1.0
    # Numbers inside sentences. A slide title is replaced by a heading, so its numbers may go too.
    shown = number_set(page_texts)
    missing: dict[str, str] = {}
    for original in source_texts:
        if original in titles or all(word.isdigit() for word in tokens(original)):
            continue
        for number in numbers(original):
            if number not in shown:
                missing.setdefault(number, f"slide {slide_of[original]}" if original in slide_of else "the slides")
                if original in slide_of:
                    lost_from.add(slide_of[original])
    lost += [{"kind": "lost_number", "detail": f"The number {number} from {where} is missing or changed."}
             for number, where in missing.items()]
    score = closeness([text for text in source_texts if text not in titles], content)

    headings = sum(1 for item in written if item["kind"] == "heading")
    labels = sum(1 for item in written if item["kind"] == "label")
    return [
        {
            "name": "added_text", "label": "No unapproved added text",
            "status": "fail" if added else "pass",
            "summary": f"{len(added)} piece(s) of text that are neither from the slides nor allowed AI text"
                       if added else "All content text comes from the slides",
            "findings": added[:25],
            # Every section the check failed, also past the findings shown, so each section of
            # the lecture can pass or fail on its own (app pipeline_runner.lesson_trace).
            "where": {"sections": sorted(added_in)},
        },
        {
            "name": "lost_text", "label": "No lost text",
            "status": "fail" if lost else "pass",
            "summary": (f"{len(lost)} source block(s) or number(s) missing or changed. " if lost else "")
                       + f"{recall:.0%} of source words kept"
                       + (f". {len(retitled)} slide title(s) replaced by new headings" if retitled else "")
                       + f". {describe(score)}",
            "findings": (lost + retitled)[:25], "recall": round(recall, 4), "closeness": score,
            "slide_recall": {number: round(k / n, 4) for number, (k, n) in per_slide.items()},
            "where": {"slides": sorted(lost_from)},
        },
        {
            "name": "ai_text", "label": "AI written text",
            "status": "warn" if ai_blocks else "pass",
            "summary": (f"{ai_blocks} piece(s) of new AI text need lecturer approval. " if ai_blocks else "")
                       + (f"{headings} heading(s) were written by the model." if headings else "")
                       + (f"{' ' if headings else ''}{labels} card title(s) were written by the model." if labels else "")
                       + ("" if ai_blocks or headings or labels else "The model wrote no text of its own"),
            "findings": written[:40],
        },
    ]
