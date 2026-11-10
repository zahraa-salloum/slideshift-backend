"""Reading the JSON object out of a model reply.

A model sometimes writes something after a complete JSON object: a stray closing
brace, or a sentence. The object itself is whole, so it is used and the extra text is
reported as a warning. A reply that was cut off never forms a complete object, so it
still fails.
"""
from __future__ import annotations

import json

EXTRA_TEXT = "Extra text after the JSON was ignored"      # errors.py counts this as "extra_text"
POINTS_MOVED = "Points written as text were turned into a list by code"     # and this as "points_moved"
COMPONENT_NAMED = "Missing component names were filled in by code"         # and this as "component_named"
FIGURE_DROPPED = "Figure ids that are not figures of these slides were left out by code"   # "figure_dropped"
FIGURE_PLACED = "Figures the plan left out were placed by code with their slide"     # "figure_placed"
LEAD_DROPPED = "A lead in line that is not on the slides was left out by code"     # "lead_dropped"
COLUMN_RESTORED = "A rank column the plan left out was put back from the slide by code"  # "column_restored"
FULL_PLAN = "The repair returned the whole plan instead of only its changes, so the whole plan was used"  # "full_plan"
BAD_PATCH = "The repair changes can not be applied"                          # and this as "bad_patch"
WRONG_MARKER = "Wrong slide mark"                                            # "wrong_marker"
NO_MARKER = "Slide mark missing"                                             # "no_marker"
MISSING_FIELDS = "Sections without the source slides or reason the prompt asks for"   # "missing_fields"


def read_object(text: str) -> tuple[object, str]:
    """The first JSON value that starts at the first "{", and the text left after it.

    Raises ValueError when there is no "{" and json.JSONDecodeError when the JSON is broken.
    """
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object")
    data, end = json.JSONDecoder().raw_decode(text, start)
    return data, text[end:].strip()


def extra_note(rest: str) -> list[str]:
    """The warning for the text after the object, or nothing when there is none."""
    return [f'{EXTRA_TEXT}: "{rest[:60]}"'] if rest else []
