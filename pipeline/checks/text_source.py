"""Text checks: nothing added, nothing lost.

added text  every visible piece of text in the output must come from the
            source slide (or be an allowed interface word such as "Next").
lost text   the words of the source slide must still be in the output.
footer      nothing in a footer or header that is not on the source slide.
            This was the instructor's second failure. A footer is a
            <footer> or <header> tag, or any element whose class or id
            names a footer or header, since raw HTML rarely uses the tags.

Numbers are compared whole and must match exactly, so a changed date or
figure fails even inside a sentence whose other words all match. A segment
that is only a page number ("3 / 12") is ignored.
"""
from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser

from .closeness import closeness, describe, is_page_number, number_set, numbers, plain

BLOCK_TAGS = {
    "p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "tr", "section", "article",
    "header", "footer", "nav", "aside", "main", "button", "br", "figcaption", "label", "summary",
    "blockquote", "pre", "dt", "dd", "caption", "text", "tspan", "option", "ul", "ol", "table",
}
SKIP_TAGS = {"script", "style", "template", "title", "noscript", "head"}
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
# "private-key" on the page is the source's "private- key" broken over two lines, which the source side
# mends to "privatekey" (mend_broken_words): the joined word counts as on the page too (row 268).
_COMPOUND = re.compile(r"([^\W\d_]+)-([^\W\d_]+)")
PLACE_TAGS = ("footer", "header", "nav", "button", "table", "svg", "aside")
_ZONE_NAME = re.compile(r"foot|head(?!ing|line)", re.IGNORECASE)   # "pagefooter", "slide-header", not "heading"
ZONES = ("footer", "header")


def on_page(token: str, page: set[str]) -> bool:
    """A source word is on the page: as it is, or as two words the page shows. The source side joins
    "word- word" as a word a PDF broke over two lines (mend_broken_words), so the author's own dash in
    "millions- even billions- of" became "millionseven", lost though the page said "millions, even
    billions" (EENG798S C2 slide 8, run e73dd14f7b4e, row 349)."""
    if token in page:
        return True
    return len(token) >= 6 and any(token[:cut] in page and token[cut:] in page for cut in range(2, len(token) - 1))


def tokens(text: str) -> list[str]:
    text = plain(text).lower()
    return _TOKEN.findall(text)


class _TextCollector(HTMLParser):
    """Splits visible text into segments at block level tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.segments: list[tuple[str, str]] = []
        self._buffer: list[str] = []
        self._stack: list[tuple[str, str]] = []    # (tag, place it marks or "")
        self._skip_depth = 0

    def _place(self) -> str:
        for tag, place in reversed(self._stack):
            if place:
                return place
        return self._stack[-1][0] if self._stack else "body"

    @staticmethod
    def _marks(tag: str, attrs: list) -> str:
        role = dict(attrs).get("data-role")
        if role in ("figure", "bridge"):
            return "figure"
        if tag in PLACE_TAGS:
            return tag
        names = " ".join(value or "" for name, value in attrs if name in ("class", "id"))
        match = _ZONE_NAME.search(names)
        if match:
            return "footer" if match.group(0).lower() == "foot" else "header"
        return ""

    def _flush(self) -> None:
        text = " ".join("".join(self._buffer).split())
        if text:
            self.segments.append((text, self._place()))
        self._buffer = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self._skip_depth += 1
        if tag in BLOCK_TAGS:
            self._flush()
        # Keep token boundaries around MathML operators and between numerator/denominator of <mfrac>.
        if tag in ("mo", "math"):
            self._buffer.append(" ")
        elif self._stack and self._stack[-1][0] == "mfrac":
            self._buffer.append(" ")
        if tag not in ("br", "img", "hr", "meta", "link", "input", "mspace"):
            self._stack.append((tag, self._marks(tag, attrs)))
        for name, value in attrs:
            if (name in ("alt", "title", "aria-label", "placeholder") and value and not self._skip_depth
                    and not self._in_figure()):
                self.segments.append((" ".join(value.split()), f"{name} attribute"))

    def handle_endtag(self, tag):
        if tag in ("mo", "math"):
            self._buffer.append(" ")
        if tag in BLOCK_TAGS:
            self._flush()
        if tag in SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        if any(entry[0] == tag for entry in self._stack):
            while self._stack and self._stack.pop()[0] != tag:
                pass
        if self._stack and self._stack[-1][0] == "mfrac":
            self._buffer.append(" ")

    def handle_data(self, data):
        if not self._skip_depth and not self._in_figure():
            self._buffer.append(data)

    def _in_figure(self) -> bool:
        """Inside a rebuilt diagram. Its labels come from the picture and are verified by the diagrams check."""
        return any(place == "figure" for _, place in self._stack)

    def close(self):
        super().close()
        self._flush()


def visible_segments(html: str) -> list[tuple[str, str]]:
    collector = _TextCollector()
    try:
        collector.feed(html)
        collector.close()
    except Exception:
        pass
    return collector.segments


def visible_text(html: str) -> str:
    return "\n".join(text for text, _ in visible_segments(html))


def check_teaching_prose(html: str, source_texts: list[str]) -> dict | None:
    """Flag a slide that copies multiple complete passages of long source prose or leaves ion-movement vs. osmosis ambiguous."""
    src_joined = " ".join(source_texts).casefold()
    vis_raw = visible_text(html)
    vis_low = vis_raw.casefold()

    # Check Ion Movement + Osmosis conceptual clarity when grounded in the source slide:
    # 1) explain what drives ions to move (electrostatic + diffusion/concentration),
    # 2) distinguish what moves during osmosis (water),
    # 3) state osmosis once, and 4) make clear which concentration is referred to.
    if (
        re.search(r"\bosmosis\b", src_joined)
        and re.search(r"\bions?\b", src_joined)
        and re.search(r"\b(?:electrostatic|attract\w*|repel\w*)\b", src_joined)
        and re.search(r"\bdiffusion\b", src_joined)
    ):
        osmosis_hits = len(re.findall(r"\bosmosis\b", vis_low))
        has_ion_drivers = (
            bool(re.search(r"\b(?:electrostatic|attract\w*|repel\w*)\b", vis_low))
            and bool(re.search(r"\bdiffusion\b", vis_low))
        )
        has_water_distinction = "water" in vis_low
        # Check osmosis sentence(s) specifically: must name which concentration (water / solute / ion) is meant!
        osm_clauses = [s for s in re.split(r"[.!?\n]", vis_low) if "osmosis" in s]
        qualified_conc = bool(osm_clauses) and all(
            ("concentration" not in cl)
            or bool(
                re.search(
                    r"\b(?:water|solute|solvent|ion|ionic|particle)\s+concentrations?\b"
                    r"|\bconcentrations?\s+of\s+(?:water|solutes?|solvents?|ions?|particles?)\b",
                    cl,
                )
            )
            for cl in osm_clauses
        )
        has_any_conc_clarity = bool(
            re.search(
                r"\b(?:water|solute|solvent)\s+concentrations?\b"
                r"|\bconcentrations?\s+of\s+(?:water|solutes?|solvents?)\b",
                " ".join(osm_clauses),
            )
        )
        problems: list[str] = []
        if not has_ion_drivers:
            problems.append("explain what drives ions to move (electrostatic attraction/repulsion and diffusion)")
        if not has_water_distinction:
            problems.append("distinguish that water—not ions—moves during osmosis")
        if osmosis_hits != 1:
            problems.append(f"state osmosis once (currently mentioned {osmosis_hits} times)")
        if not (qualified_conc and has_any_conc_clarity):
            problems.append("make clear which concentration osmosis refers to (e.g. higher to lower water concentration)")
        if problems:
            detail = (
                "On Ion Movement, first explain what drives ions to move (electrostatic forces and diffusion down their "
                "ion concentration gradient), then distinguish osmosis once as the movement of water (not ions) and "
                "specify which concentration is meant (e.g. from higher to lower water concentration): "
                + "; ".join(problems) + "."
            )
            return {
                "name": "teaching_prose",
                "label": "Prose rewritten for teaching",
                "status": "fail",
                "summary": "Ion movement vs. osmosis explanation needs clearer distinction or single-mention precision.",
                "findings": [{"kind": "ion_osmosis_clarity", "detail": detail}],
            }

    paragraphs = {" ".join(tokens(text)) for text in source_texts
                  if not re.search(r"[=\u2248\u2261\u2211\u222B|]", text) and len(tokens(text)) >= 18}
    if len(paragraphs) < 2:
        return None
    visible = " " + " ".join(tokens(vis_raw)) + " "
    copied = [text for text in paragraphs if f" {text} " in visible]
    if len(copied) < 2:
        return None
    detail = ("Explain the same facts as short steps in plain language. Connect each step to the "
              "next and use the figure to clarify it. Keep the source terms, equations, numbers and units.")
    return {"name": "teaching_prose", "label": "Prose rewritten for teaching", "status": "fail",
            "summary": f"{len(copied)} long source passages were copied verbatim.",
            "findings": [{"kind": "copied_teaching_prose", "detail": detail}]}


class _Source:
    """The source slide, prepared once for many lookups."""

    def __init__(self, texts: list[str], strictness: float, ui_words: list[str]) -> None:
        joined = tokens(" ".join(texts))
        self.words = set(joined)
        self.joined = " ".join(joined)
        self.numbers = number_set(texts)
        self.strictness = strictness
        self.ui = {" ".join(tokens(word)) for word in ui_words if word.strip()}

    def problem(self, text: str, place: str) -> dict | None:
        """Why this piece of output text is not from the source, or None when it is."""
        if is_page_number(text):
            return None
        # "private-key" for the source's mended "privatekey" (row 268).
        text = _COMPOUND.sub(lambda m: m[0] if (m[1] + m[2]).lower() not in self.words else m[1] + m[2], text)
        seg_tokens = tokens(text)
        normalised = " ".join(seg_tokens)
        if not seg_tokens or normalised in self.ui:
            return None
        changed = [number for number in dict.fromkeys(numbers(text)) if number not in self.numbers]
        if changed:
            return {"kind": "changed_number",
                    "detail": f'"{text[:160]}" in <{place}> has the number(s) {", ".join(changed[:5])}, '
                              "which are not on the source slide."}
        if all(token.isdigit() for token in seg_tokens) or normalised in self.joined:
            return None
        coverage = sum(1 for token in seg_tokens if token in self.words) / len(seg_tokens)
        if coverage < self.strictness:
            return {"kind": "added_text",
                    "detail": f'"{text[:160]}" in <{place}> is not in the source slide '
                              f"({coverage:.0%} of its words match)."}
        return None


FROM_PICTURE = ("The source slide has no text we could read (a picture or a scanned page), so the AI read it "
                "from the slide picture. Its words can not be checked against the source: compare it with the "
                "original by eye.")


BLANK = "The source slide is blank, with nothing on it, so nothing should be on the new slide either."
_SLIDE_NUMBER = re.compile(r"^\s*\d{1,3}\s*(/\s*\d{1,3})?\s*$")


def blank_slide(html: str, ui_words: list[str]) -> list[dict]:
    """The text checks of a blank slide (row 362). It has no text to lose, and any text on the new
    slide, other than the slide number and the course footer, was made up."""
    ui = {word.strip().lower() for word in ui_words if word.strip()}
    made_up = [(text, place) for text, place in visible_segments(html)
               if not _SLIDE_NUMBER.match(text) and text.strip().lower() not in ui]
    added = {"name": "added_text", "label": "No added text", "status": "fail" if made_up else "pass",
             "summary": (f"{len(made_up)} piece(s) of text on a blank slide" if made_up
                         else "Nothing was added to a blank slide"),
             "findings": [{"kind": "added_text", "detail": f'"{text[:160]}" in <{place}> is on a slide that is blank '
                                                         "in the source."} for text, place in made_up]}
    lost = {"name": "lost_text", "label": "No lost text", "status": "pass", "summary": BLANK, "findings": []}
    return [added, lost]


def read_from_picture() -> list[dict]:
    """The text checks of a slide with no text of its own. Everything the AI read from the picture
    was counted as added text, so the scanned slide 23 of CENG415 ch1 failed with 11 findings and
    was sent for a repair, though the reading was right (row 167). Nothing can be compared, so
    the lecturer is asked to look instead of the check failing."""
    return [
        {"name": "added_text", "label": "No added text", "status": "warn", "summary": FROM_PICTURE,
         "findings": [{"kind": "read_from_picture", "detail": FROM_PICTURE}]},
        {"name": "lost_text", "label": "No lost text", "status": "skipped", "summary": FROM_PICTURE,
         "findings": []},
    ]


def flat(text: str) -> str:
    """Text with no spaces, lower case, one kind of minus: an equation from PowerPoint has no spaces
    between its parts ("A_cm(t)", "2cos²x"), the model writes "A_c m(t)" and "2 cos² x" (row 260)."""
    return re.sub(r"\s+", "", text).replace("−", "-").lower()


_ENUMERATOR = re.compile(r"^\s*(\d{1,2})[.)]\s+")


def without_counting(texts: list[str]) -> list[str]:
    """The texts with their "1.", "2.", ... taken off when the lines that start with a number count 1, 2,
    3 ... in order: a list's numbers are its markers, not its content. A lecture shows the chapter
    objectives of EECE 503P C0 slide 8 as key points with no numbers, and all eight were reported
    lost (run f0957adaa226, row 346). Numbers that do not count up stay."""
    found = [_ENUMERATOR.match(text) for text in texts]
    counted = [int(match.group(1)) for match in found if match]
    if len(counted) < 2 or counted != list(range(1, len(counted) + 1)):
        return texts
    return [text[match.end():] if match else text for text, match in zip(texts, found)]


def glued_share(text: str, glued: str) -> float:
    """The share of the words of `text` (two letters or more) found in `glued`, text read from a picture
    with its spaces gone: "manusreceivesaclearobjective" holds "Manus receives a clear objective". The
    text reader joins the words of small print in a screenshot (EECE 503P C0 slides 53 and 57, run
    f0957adaa226, row 346), and their words written out were all "added"."""
    words = [word for word in re.findall(r"[^\W_]+", text.lower()) if len(word) >= 2]
    return sum(word in glued for word in words) / len(words) if words and glued else 0.0


_ORDERED = re.compile(r"<ol\b([^>]*)>(.*?)</ol>", re.IGNORECASE | re.DOTALL)


def list_numbers(html: str) -> set[str]:
    """The numbers a numbered list draws in front of its items ("1" to "n"), which are no text of the
    page. Slide 124 of EECE 490 C3 numbered its two points "1." and "2."; shown as steps 1 and 2, both
    numbers were reported lost (run 89241de7de7a, row 303). A list whose items carry their own
    numbers (class "own") draws none."""
    found: set[str] = set()
    for attributes, inner in _ORDERED.findall(html):
        if re.search(r'class="[^"]*\bown\b', attributes):
            continue
        found.update(str(n) for n in range(1, len(re.findall(r"<li\b", inner, re.IGNORECASE)) + 1))
    return found


_MATH_SIGN = re.compile(r"[=≈≤≥≠∑∫√∂±×÷∝∞→⇒]|\b(?:d|∂)[a-zA-Z]\s*/\s*(?:d|∂)[a-zA-Z]")
PROTECTED_MAX_WORDS = 30


def is_protected(text: str) -> bool:
    """A source line that may be reworded around but never left out: a table row ("a | b | c") or a line of
    maths (an equation, a calculation, a derivative). Maths and tables of a lecture PDF were dropped as "concise
    distillation", or moved to the speaker notes (Razan, 4 December 2026)."""
    text = " ".join(str(text).split())
    if not text:
        return False
    if " | " in text:
        return True
    return bool(_MATH_SIGN.search(text)) and len(text.split()) <= PROTECTED_MAX_WORDS


def check_text(html: str, source_texts: list[str], strictness: float, ui_words: list[str],
               allowed_texts: list[str] | None = None, blank: bool = False) -> list[dict]:
    """Return two check results: added text and lost text. Lost text also carries the closeness score.
    `allowed_texts` is text the page may show but need not: the text of a picture the page shows. The
    model showed the picture of slide 25 of EECE 490 C4 and wrote its text out too, and each line was
    "added" (run 2d1f2fcecb5d, row 320)."""
    if not any(tokens(text) for text in source_texts):
        return blank_slide(html, ui_words) if blank else read_from_picture()
    known = list(dict.fromkeys([*source_texts, *(allowed_texts or [])]))
    source = _Source(known, strictness, ui_words)
    segments = visible_segments(html)
    output_set: set[str] = set()
    added: list[dict] = []
    source_flat = flat(" ".join(known))
    page_flat = flat(" ".join(text for text, _ in segments))
    for text, place in segments:
        output_set.update(tokens(text))
        output_set.update(a + b for a, b in _COMPOUND.findall(plain(text).lower()))
        problem = source.problem(text, place)
        if problem and len(flat(text)) >= 6 and flat(text) in source_flat:
            problem = None              # the same characters as the source, spaced differently
        if problem:
            added.append(problem)

    lost: list[dict] = []
    total = kept = 0
    # The numbers a numbered list draws are on the page too: "2. Describe what makes LLMs powerful",
    # shown as step 2, lost its "2" and kept only 83% of its words (EECE 503P C0 slide 8, row 344).
    output_set |= list_numbers(html)
    for text in source_texts:
        src_tokens = tokens(text)
        if not src_tokens:
            continue
        present = sum(1 for token in src_tokens if on_page(token, output_set))
        if present / len(src_tokens) < strictness and flat(text) in page_flat:
            present = len(src_tokens)   # on the page with other spacing, such as an equation
        kept += present
        if present / len(src_tokens) < strictness:
            finding = {
                "kind": "lost_text",
                "detail": f'"{text[:160]}" from the source is missing or changed '
                          f"({present / len(src_tokens):.0%} of its words survive).",
            }
            if is_protected(text):
                finding["protected"] = True
                finding["detail"] += " Equations, calculations and table rows must stay on the slide."
            lost.append(finding)
    recall = kept / total if total else 1.0
    # Numbers inside sentences. A number standing alone is the old slide's page number, or is
    # already reported above as a lost block.
    shown = number_set([text for text, _ in segments]) | list_numbers(html)
    lost_numbers = [number for text in source_texts if not all(t.isdigit() for t in tokens(text))
                    for number in numbers(text) if number not in shown]
    lost += [{"kind": "lost_number", "detail": f"The number {number} from the source is missing or changed."}
             for number in dict.fromkeys(lost_numbers)]
    score = closeness(source_texts, [text for text, _ in segments])

    return [
        {
            "name": "added_text",
            "label": "No added text",
            "status": "fail" if added else "pass",
            "summary": f"{len(added)} piece(s) of text not found in the source" if added
                       else "Every piece of text comes from the source",
            "findings": added[:25],
        },
        {
            "name": "lost_text",
            "label": "No lost text",
            "status": "fail" if lost else "pass",
            "summary": (f"{len(lost)} source block(s) or number(s) missing or changed. " if lost else "")
                       + f"{recall:.0%} of source words kept. {describe(score)}",
            "findings": lost[:25],
            "recall": round(recall, 4),
            "closeness": score,
        },
    ]


def check_footer(html: str, source_texts: list[str], strictness: float, ui_words: list[str],
                 footer: str = "") -> dict:
    """The footer is the one the course set: the slide number, and the course line `footer` when the
    course asks for it (both written by code). Any other footer or header text must come from the
    source slide, so the model can not add its own footer (it once added dates and credits)."""
    source = _Source(source_texts, strictness, [*ui_words, footer])
    zoned = [(text, place) for text, place in visible_segments(html) if place in ZONES]
    findings = [problem for text, place in zoned if (problem := source.problem(text, place))]
    if findings:
        summary = f"{len(findings)} piece(s) of footer or header text that the course did not set"
    elif footer:
        summary = f"\"{footer}\" on the left and the slide number on the right, as the course set"
    else:
        summary = "The slide number on the right, as the course set"
    return {"name": "footer_text", "label": "Footer as set", "status": "fail" if findings else "pass",
            "summary": summary, "findings": findings[:25]}


def off_page(html: str, source_texts: list[str], share: float = 0.45) -> list[str]:
    """The source blocks the page does not show: fewer than `share` of their words are on it. A presentation
    keeps only its main points on the slide, and these go to the speaker notes word for word (export.deck_notes),
    so nothing the authors wrote is lost (Razan, 3 December 2026)."""
    shown: set[str] = set()
    for text, _ in visible_segments(html):
        shown.update(tokens(text))
    moved = []
    for text in source_texts:
        words = tokens(text)
        if words and sum(on_page(word, shown) for word in words) / len(words) < share:
            moved.append(" ".join(text.split()))
    return moved
