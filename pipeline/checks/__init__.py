"""Automatic checks run on every generated slide."""
from __future__ import annotations

import time

from .colors import check_colors
from .layout import LayoutChecker, check_layout, diagram_trouble, has_overflow
from .structure import check_structure
from ..figures import AI_IMAGE_LABEL
from .text_source import check_footer, check_teaching_prose, check_text, visible_text

__all__ = ["run_checks", "LayoutChecker", "diagram_trouble", "has_overflow", "visible_text"]


def _moved_to_notes(text_checks: list[dict], html: str, source_texts: list[str]) -> None:
    """A presentation shows its main points; a source block left off the slide is in its speaker notes word for
    word (text_source.off_page, export.deck_notes, the same share of words). Such a block, and every number in
    it, is moved, not lost, so it passes; a number missing from a block still on the slide warns (Razan,
    3 December 2026). Without the numbers rule 11 of 14 defense slides warned for numbers in their notes (run
    4e621026d633)."""
    from .closeness import numbers
    from .text_source import off_page

    lost = next((check for check in text_checks if check["name"] == "lost_text"), None)
    if not lost or lost["status"] == "pass":
        return
    gone = off_page(html, source_texts)
    in_notes = {number for block in gone for number in numbers(block)}
    # An equation or a table row is never "moved": it stays on the slide (text_source.is_protected).
    moved = [f for f in lost["findings"] if f.get("kind") == "lost_text" and not f.get("protected")]
    kept = [f for f in lost["findings"] if (f.get("kind") != "lost_text" or f.get("protected"))
            and not (f.get("kind") == "lost_number" and _finding_number(f) in in_notes)]
    if not moved and len(kept) == len(lost["findings"]):
        return
    lost["findings"] = kept
    lost["moved_to_notes"] = len(moved)
    note = f"{len(moved)} source block(s) moved to the speaker notes, word for word."
    if kept:
        lost["summary"] = f"{len(kept)} number(s) missing or changed. {note}"
    else:
        lost["status"] = "pass"
        lost["summary"] = note


def _finding_number(finding: dict) -> str:
    """The number of a lost_number finding ("The number 112 from the source is missing or changed.")."""
    words = str(finding.get("detail") or "").split()
    return words[2] if len(words) > 2 and words[:2] == ["The", "number"] else ""


def run_checks(html: str, source_texts: list[str], theme: dict[str, str], knobs: dict,
               browser: LayoutChecker | None, outline: list[dict] | None = None,
               timings: dict | None = None, tables: int = 0,
               allowed_texts: list[str] | None = None, blank: bool = False) -> tuple[list[dict], bytes | None]:
    """Run every check on one slide. Returns (check results, screenshot or None).

    `outline` is SlideIR.outline(). Without it the structure check is skipped. `tables` is how
    many tables the source slide has. `allowed_texts` may be on the page but need not be: the text of
    a picture the page shows (row 320). `blank`: the source slide has nothing on it (row 362).
    `timings`, when given, has the seconds spent added to its "browser" and "checks" keys.
    """
    started = time.perf_counter()
    data = screenshot = None
    blocked: list[str] = []
    reason = "Browser check not available"
    if browser is not None:
        reason = browser.reason
        if browser.available:
            try:
                data, screenshot, blocked = browser.measure(html, knobs["min_font_px"])
            except Exception as error:  # noqa: BLE001 - a broken page must not stop the run
                reason = f"The browser could not load this slide: {str(error).splitlines()[0]}"

    measured = time.perf_counter()
    ui_words = [word.strip() for word in str(knobs["ui_text"]).split(",")] + [AI_IMAGE_LABEL]   # written by code on a new picture
    footer = str(knobs.get("footer_text") or "")      # the course's footer, written by code (render_slide)
    pdf_enhanced = knobs.get("enhancement") == "pdf_enhance"
    strictness = min(float(knobs["text_match"]), 0.45) if pdf_enhanced else knobs["text_match"]
    text_checks = check_text(html, source_texts, strictness, ui_words + [footer], allowed_texts, blank)
    if knobs.get("_presentation") and knobs.get("speaker_notes", True):
        _moved_to_notes(text_checks, html, source_texts)
    if pdf_enhanced:
        # In PDF enhancement mode, concise distillation is intentional: keep fabricated numbers as hard
        # failures, while turning prose-rephrasing/condensation differences into soft warnings.
        for chk in text_checks:
            if chk["status"] == "fail":
                # A lost equation or table row stays a failure too, so the repair or the source fallback puts it
                # back: a dropped equation is not a concise rewording (Razan, 4 December 2026).
                has_bad_num = any(f.get("kind") == "changed_number" or f.get("protected")
                                  for f in chk.get("findings") or [])
                if not has_bad_num:
                    chk["status"] = "warn"
    results = [
        check_colors(html, theme, knobs["color_tolerance"], knobs["allow_neutrals"],
                     computed=data["colors"] if data else None),
        *text_checks,
        check_footer(html, source_texts, knobs["text_match"], ui_words, footer),
        check_structure(html, None if pdf_enhanced else outline, tables),
        check_layout(data, blocked, reason),
    ]
    if browser is not None and data is None:
        results[-1]["error_type"] = "browser"      # a browser was wanted but did not measure the page
    if pdf_enhanced and knobs.get("output_mode") == "template":
        results[-1]["figure_sizes"] = data.get("figures", []) if data else []
        # A presentation of the authors' own project keeps their sentences (subject_classifier.is_presentation).
        teaching = None if knobs.get("_presentation") else check_teaching_prose(html, source_texts)
        if teaching:
            results.append(teaching)
    if timings is not None:
        timings["browser"] = round(timings.get("browser", 0) + measured - started, 4)
        timings["checks"] = round(timings.get("checks", 0) + time.perf_counter() - measured, 4)
    return results, screenshot
