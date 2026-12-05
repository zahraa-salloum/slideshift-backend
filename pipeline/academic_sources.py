"""What the academic review checks a slide against besides the page's text layer, and how it names
what it can not check.

Three gaps seen on BMEN 610 Lecture 4 (run 55171c01d9d5, 2 December 2026):

* The PDF's equations are set in a symbol font, so its text layer reads `Vm ¼ KT/q ln ½K^þ%_o` for
  `V_m = KT/q ln([K⁺]_o ...)`. The Goldman and Nernst equations were "unverified" though they are on the
  page. The document IR keeps the page's equations as read cleanly (`mathematical_expressions`), so an
  equation is also matched against those, ignoring spacing, sub and superscript marks.
* A line that describes a figure ("Equivalent circuit model of the Na-K pump ...") was matched against
  the page's text and failed: what it describes is inside the picture. When the line names a figure or
  table of the page, or shares the figure's labels, it is marked as describing a figure from the file.
* A sentence the model wrote to explain the slide is not a claim from the file. It was counted as
  "unverified" with real problems; it is now an "AI explanation", shown apart and not counted as a gap.

Each figure on a slide also gets its own row: an original figure from the file, a source picture with
its credit, a generated picture (accepted only after OCR found nothing but the slide's words), or a
diagram drawn by code from the slide's text.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

AI_IMAGE = "AI image"
CREDIT = "Image: "
MIN_PREFIX = 12             # a truncated source equation still matches when this much of it agrees

FIGURE_WORDS = re.compile(
    r"\b(figure|fig\.|table|diagram|graph|plot|chart|circuit|schematic|illustrat\w*|image|photo\w*|"
    r"micrograph|shows?|showing|depicts?|depicting|drawn|labell?ed)\b", re.I)
NUMBERED = re.compile(r"\b(table|figure|fig\.?)\s*(\d+(?:\.\d+)*)", re.I)
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*")
SKELETON_DROP = re.compile(r"[\s_^{}\\$]|\\left|\\right")
SUPERSCRIPTS = str.maketrans({"⁺": "+", "⁻": "-", "−": "-", "–": "-", "·": "*", "×": "*"})


def skeleton(expression: str) -> str:
    """An equation without spacing, sub and superscript marks, braces or case: `V_m = KT/q` and
    `Vm=kT/q` are the same. A trailing equation number `(12.15)` and `, or` are left out."""
    text = unicodedata.normalize("NFKC", expression).translate(SUPERSCRIPTS)
    text = re.sub(r"\(\s*\d+(?:\.\d+)+\s*\)\s*$", "", text.strip())
    text = re.sub(r"[,;]\s*(or|and)?\s*$", "", text, flags=re.I)
    return SKELETON_DROP.sub("", text).casefold()


def ir_equations(document_ir: dict | None, pages: set[int]) -> list[str]:
    """The equations the document IR read from these source pages."""
    found = []
    for expression in (document_ir or {}).get("mathematical_expressions") or []:
        if not isinstance(expression, dict):
            continue
        try:
            page = int(expression.get("source_page") or 0)
        except (TypeError, ValueError):
            continue
        if page in pages and expression.get("expression"):
            found.append(str(expression["expression"]))
    return found


def matching_equation(equation: str, candidates: list[str]) -> str | None:
    """The source equation `equation` is, read cleanly. A candidate cut short (the IR keeps the first
    part of a long equation) matches when it is at least MIN_PREFIX long and starts the equation."""
    mine = skeleton(equation)
    if not mine:
        return None
    for candidate in candidates:
        theirs = skeleton(candidate)
        if not theirs:
            continue
        if theirs == mine:
            return candidate
        if len(theirs) >= MIN_PREFIX and (mine.startswith(theirs) or theirs.startswith(mine)) \
                and min(len(theirs), len(mine)) >= 0.6 * max(len(theirs), len(mine)):
            return candidate
    return None


def figure_kind(figure: Any) -> str:
    """`source` (cropped from the file), `credited` (a source picture found online), `generated` (an
    image model's picture), `drawn` (a diagram drawn by code from the slide's text)."""
    caption = str(getattr(figure, "vision_caption", "") or "")
    figure_id = str(getattr(figure, "id", "") or "")
    if caption.startswith(CREDIT):
        return "credited"
    if caption == AI_IMAGE:
        return "generated"
    if getattr(figure, "drawn", False) or re.search(r"[vpd]\d+$", figure_id):
        return "drawn"
    return "source"


def describes_figure(line: str, source_text: str, figures: list[Any]) -> str:
    """Why `line` describes a figure from the file, or "". The line must read like a description of a
    figure, and either name a table or figure numbered on the page, or share two labels with a figure
    from the file shown on the slide."""
    if not FIGURE_WORDS.search(line):
        return ""
    source = source_text.casefold()
    for _, number in NUMBERED.findall(line):
        if re.search(rf"\b(table|figure|fig\.?)\s*{re.escape(number)}\b", source):
            return f"It describes {NUMBERED.search(line).group(0)}, which is on the page."
    own = [figure for figure in figures if figure_kind(figure) in ("source", "credited")]
    if not own:
        return ""
    words = {token.casefold() for token in TOKEN.findall(line) if len(token) > 1}
    for figure in own:
        labels = {str(label).casefold() for label in (getattr(figure, "labels", None) or []) if label}
        named = {token.casefold() for token in TOKEN.findall(str(getattr(figure, "vision_name", "") or ""))}
        shared = words & (labels | named)
        if len(shared) >= 2:
            return f"It describes the figure from the file shown on the slide ({', '.join(sorted(shared)[:4])})."
    page_words = {token.casefold() for token in TOKEN.findall(source_text) if len(token) > 1}
    if len(words & page_words) >= 3:
        return "It describes the figure from the file shown on the slide; its words are on the page."
    return ""


def relabel(items: list[dict], slide_text: dict[int, str], slide_figures: dict[int, list[Any]],
            page_by_slide: dict[int, int]) -> None:
    """A prose line still unconfirmed after every check: a description of a figure from the file, or
    the AI's own explanation. Neither is an error, and neither is counted as a gap in the file."""
    for item in items:
        if item.get("item_type") != "claim" or item.get("verification_status") != "unverified" \
                or item.get("severity") != "info" or item.get("proposed_correction"):
            continue
        slide = int(item.get("slide") or 0)
        line = str(item.get("current_generated") or item.get("original_source") or "")
        why = describes_figure(line, slide_text.get(slide, ""), slide_figures.get(slide, []))
        if why:
            item["verification_status"] = "source_figure"
            item["reason"] = why
            item["source_evidence"] = {"page": page_by_slide.get(slide, slide), "quote": "The figure on this page."}
        else:
            item["verification_status"] = "ai_explanation"
            item["reason"] = ("Written by the AI to explain the slide. It is not in your file word for word, "
                              "so read it before teaching from it."
                              + (" No outside source confirmed it either." if item.get("references") else ""))


FIGURE_REASONS = {
    "source": ("source_supported", "The original figure from page {page} of your file."),
    "credited": ("externally_supported", "A known figure from a public source ({credit}). OCR found the "
                                         "slide's terms in it before it was used."),
    "generated": ("figure_checked", "A picture made by the image model. OCR read it and found only words "
                                    "from this part of your file before it was used."),
    "drawn": ("figure_checked", "A diagram drawn by code from the slide's own text, in the course colours."),
}


def figure_items(results: list[dict], deck: Any, page_by_slide: dict[int, int], *,
                 outside: bool = True) -> list[dict]:
    """One row per figure shown on a slide. `outside` False (source only): a picture found online is
    still listed with its credit, but not as outside support."""
    by_number = {slide.number: slide for slide in getattr(deck, "slides", []) or []}
    rows = []
    for entry in results:
        if entry.get("deleted") or not entry.get("spec"):
            continue
        number = int(entry["slide"])
        slide = by_number.get(number)
        figures = {figure.id: figure for figure in (getattr(slide, "figures", None) or [])}
        for figure_id in entry["spec"].get("figures") or []:
            figure = figures.get(figure_id)
            if figure is None or getattr(figure, "logo", False) or getattr(figure, "cover", False):
                continue
            kind = figure_kind(figure)
            status, reason = FIGURE_REASONS[kind]
            if kind == "credited" and not outside:
                status = "figure_checked"
            page = page_by_slide.get(number, number)
            credit = str(getattr(figure, "vision_caption", "") or "")[len(CREDIT):]
            rows.append({
                "id": f"fig_s{number}_{figure_id}",
                "slide": number,
                "source_page": page,
                "item_type": "figure",
                "figure_origin": kind,
                "severity": "info",
                "verification_status": status,
                "approval_status": "not_needed",
                "original_source": str(getattr(figure, "vision_name", "") or getattr(figure, "vision_caption", "")
                                       or f"Figure {figure_id}"),
                "current_generated": figure_id,
                "proposed_correction": "",
                "original_html_eq": "",
                "proposed_html_eq": "",
                "reason": reason.format(page=page, credit=credit or "credited on the slide"),
                "source_evidence": {"page": page, "quote": "The figure on this page."} if kind == "source" else None,
                "math_verification": {"verifiable": False, "equivalent": None},
                "dimensional_verification": {"status": "not_applicable", "detail": "Figure."},
                "scientific_verification": {"status": "not_checked", "detail": "Figure provenance."},
                "references": [],
                "assumptions": [],
                "limitations": [],
            })
    return rows


_REFERENCE_WORD = re.compile(r"[A-Za-z][A-Za-z-]{4,}")
_COMMON = {"about", "after", "before", "between", "during", "their", "there", "these", "those", "which", "while",
           "where", "other", "using", "based", "study", "system", "systems", "model", "models", "analysis",
           "results", "method", "methods", "approach", "first", "second", "every", "under", "through", "within",
           "without", "into", "from", "with", "this", "that", "have", "been", "being", "more", "most", "some",
           "such", "than", "then", "they", "them", "also", "only", "each", "many", "much", "very", "will", "would",
           "could", "should", "slide", "slides", "figure", "table", "example", "examples", "process", "review",
           "three", "seven", "eight", "input", "inputs", "output", "outputs"}
MIN_SHARED_WORDS = 2


def _words(text: str) -> set[str]:
    return {w.lower().rstrip("s") for w in _REFERENCE_WORD.findall(text or "") if w.lower() not in _COMMON}


def _about(title: str, claim: set[str]) -> bool:
    """Two distinctive words shared, and at least half of the title's: "Calculation of the vacancy formation
    energy in aluminium" shares "calculation" and "energy" with a kinetic energy slide and is still not about it."""
    words = _words(title)
    shared = words & claim
    return len(shared) >= MIN_SHARED_WORDS and len(shared) * 2 >= len(words)


def keep_relevant_references(items: list[dict], deck: Any) -> int:
    """Drop a reference that is not about the claim: kept only when an evidence check judged it (a stance), or
    when its title is about the claim and its slide (_about). A search by isolated
    keywords gave "Harry - yer a wizard" for a slide about the wizard, and "Atomic Structure and Symbolism" for
    the sodium potassium pump (defense run 2b51a1ea0fdd, 3 December 2026). Returns how many were dropped."""
    titles = {slide.number: slide.title or "" for slide in getattr(deck, "slides", []) or []}
    dropped = 0
    for item in items:
        references = item.get("references") or []
        if not references:
            continue
        claim = _words(f"{item.get('current_generated') or ''} {item.get('original_source') or ''} "
                       f"{titles.get(int(item.get('slide') or 0), '')}")
        # "related" is not a verdict: a judged abstract either supports or contradicts the claim.
        kept = [ref for ref in references
                if ref.get("stance") in ("supports", "contradicts") or _about(ref.get("title") or "", claim)]
        dropped += len(references) - len(kept)
        item["references"] = kept
        if not kept and item.get("verification_status") == "ai_explanation":
            item["reason"] = item.get("reason", "").replace(" No outside source confirmed it either.", "")
    return dropped
