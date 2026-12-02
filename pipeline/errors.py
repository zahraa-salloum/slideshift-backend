"""Error types, so every failed model call and every unreadable reply in a run can be counted by kind.

A failed call is tagged where llm.py raises LLMError. A reply problem is tagged in the
format check. A browser problem is tagged on the layout check. summarise() counts them.
"""
from __future__ import annotations

from .replies import (BAD_PATCH, CARDS_TO_POINTS, COLUMN_RESTORED, COMPONENT_NAMED, EXTRA_TEXT, FIGURE_DROPPED, FIGURE_PLACED,
                      FULL_PLAN, ITEM_DROPPED, LEAD_DROPPED, MISSING_FIELDS, PICTURE_TEXT_DROPPED, NO_MARKER, POINTS_MOVED,
                      WRONG_MARKER)

LABELS = {
    # The model call failed, so there is no reply.
    "rate_limit": "Rate limit or daily allowance used up",
    "timeout": "Timeout",
    "connection": "Provider could not be reached",
    "provider_error": "Provider error",
    "auth": "Missing or wrong key",
    "refused": "Model refused to answer",
    # There is a reply, but it can not be used as it is.
    "empty_reply": "Empty reply",
    "truncated": "Reply cut off at the token limit",
    "bad_json": "Reply is not valid JSON",
    "bad_schema": "Reply does not fit the plan or spec",
    "bad_html": "Reply is not a complete HTML page",
    "extra_text": "Extra text after the JSON (ignored, the plan was used)",
    "item_dropped": "Broken item of a list left out by code, the rest of the reply used",
    "points_moved": "Points written as text, turned into a list by code",
    "component_named": "Section had no component name, filled in by code",
    "cards_to_points": "Cards with no title, shown as key points by code",
    "figure_dropped": "Figure id not on the slides, left out by code",
    "figure_placed": "Figure left out of the plan, placed with its slide by code",
    "lead_dropped": "Lead in line not on the slides, left out by code",
    "picture_text_dropped": "List items copying a shown picture's text, left out by code",
    "column_restored": "Rank column left out of a table, put back by code",
    "missing_fields": "Section without source slides or reason",
    # A lesson repair returns only the sections it changes (lesson.apply_patch).
    "bad_patch": "Repair changes could not be applied to the plan",
    "full_plan": "Repair returned the whole plan instead of its changes (used)",
    # Template and raw HTML modes mark each slide's part of a reply with === SLIDE n ===.
    "wrong_marker": "Reply marked with another slide's number (used)",
    "no_marker": "No part of the reply marked for this slide",
    # Our own tools.
    "browser": "Browser could not render the page",
    # Figure mode "rebuild": a figure kept its original picture because its diagram failed a check.
    "diagram_fallback": "Figure could not be rebuilt, original picture used",
}

# How each reply problem written in pipeline.py and lesson.py starts. Anything else is a
# rule of the slide spec or lesson plan that was broken, so it counts as bad_schema.
_REPLY_STARTS = (
    ("The model returned nothing", "empty_reply"),
    ("The reply is empty", "empty_reply"),
    ("The reply hit the max output tokens", "truncated"),
    ("The reply does not contain a JSON", "bad_json"),
    ("The JSON is not valid", "bad_json"),
    ("The reply does not contain HTML", "bad_html"),
    ("The HTML document has no closing", "bad_html"),
    (EXTRA_TEXT, "extra_text"),
    (ITEM_DROPPED, "item_dropped"),
    (POINTS_MOVED, "points_moved"),
    (COMPONENT_NAMED, "component_named"),
    (CARDS_TO_POINTS, "cards_to_points"),
    (FIGURE_DROPPED, "figure_dropped"),
    ("A figure section with no figure and no text was left out by code", "figure_dropped"),
    ("Figure sections whose figure ids are on no slide were written by code", "figure_dropped"),
    (FIGURE_PLACED, "figure_placed"),
    (LEAD_DROPPED, "lead_dropped"),
    (PICTURE_TEXT_DROPPED, "picture_text_dropped"),
    (COLUMN_RESTORED, "column_restored"),
    (MISSING_FIELDS, "missing_fields"),
    (FULL_PLAN, "full_plan"),
    (BAD_PATCH, "bad_patch"),
    (WRONG_MARKER, "wrong_marker"),
    (NO_MARKER, "no_marker"),
)


def reply_type(problem: str) -> str:
    for start, kind in _REPLY_STARTS:
        if problem.startswith(start):
            return kind
    return "bad_schema"


def status_type(status: int) -> str:
    """The error type of an HTTP status from a provider."""
    if status == 429:
        return "rate_limit"
    if status in (401, 403):
        return "auth"
    if status in (408, 504):
        return "timeout"
    return "provider_error"


def from_checks(checks: list[dict]) -> list[str]:
    """The error types found in one attempt's checks, one entry for each problem."""
    found = []
    for check in checks:
        if check["name"] == "format":
            found += [finding["error_type"] for finding in check["findings"] if finding.get("error_type")]
        elif check.get("error_type"):
            found.append(check["error_type"])
    return found
