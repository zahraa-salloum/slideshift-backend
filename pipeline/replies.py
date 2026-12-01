"""Reading the JSON object out of a model reply.

A model sometimes writes something after a complete JSON object: a stray closing
brace, or a sentence. The object itself is whole, so it is used and the extra text is
reported as a warning. A reply that was cut off never forms a complete object, so it
still fails.
"""
from __future__ import annotations

import json
import re

EXTRA_TEXT = "Extra text after the JSON was ignored"      # errors.py counts this as "extra_text"
POINTS_MOVED = "Points written as text were turned into a list by code"     # and this as "points_moved"
COMPONENT_NAMED = "Missing component names were filled in by code"         # and this as "component_named"
CARDS_TO_POINTS = "Cards with no title were shown as key points by code"     # and this as "cards_to_points"
FIGURE_DROPPED = "Figure ids that are not figures of these slides were left out by code"   # "figure_dropped"
FIGURE_PLACED = "Figures the plan left out were placed by code with their slide"     # "figure_placed"
LEAD_DROPPED = "A lead in line that is not on the slides was left out by code"     # "lead_dropped"
PICTURE_TEXT_DROPPED = "List items copying the text of a picture the page shows were left out by code"  # "picture_text_dropped"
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
    try:
        data, end = json.JSONDecoder().raw_decode(text, start)
    except json.JSONDecodeError as error:
        # A backslash that is no JSON escape (LaTeX in a statement) stopped a whole chapter: an invalid escape in
        # run 3c6c74565457 (row R121). Such a backslash is kept as a backslash and the reply read again.
        if "escape" not in error.msg:
            raise
        text = _ESCAPE.sub(_keep_escape, text)
        data, end = json.JSONDecoder().raw_decode(text, start)
    return data, text[end:].strip()


_BS = chr(92)        # a backslash, built here: editors rewrite escape sequences written in source
_ESCAPE = re.compile(re.escape(_BS) + "(u[0-9a-fA-F]{4}|.)", re.S)


def _keep_escape(match: re.Match) -> str:
    """A valid JSON escape unchanged; any other backslash doubled, so it reads as a backslash."""
    tail = match.group(1)
    return match.group(0) if len(tail) == 5 or tail in '"/bfnrt' + _BS else _BS * 2 + tail


ITEM_DROPPED = "A broken item of a list was left out by code so the rest could be read"   # "item_dropped"
MAX_DROPPED = 3         # more broken items than this and the reply is too damaged to trust


def read_object_saving(text: str) -> tuple[object, str, list[str]]:
    """read_object(), and when the JSON breaks inside one item of a list (a question, a point), that
    item is left out and the rest read. The notes name each item left out.

    Gemini wrote a line with no key inside one quiz question of CENG415 ch3 part 4 (run 13084a642622),
    so the reply could not be read and slides 61 to 80 had no plan; the repair repeated the line
    (row 213). The item is found by its lines: the reply is laid out one item per line, and the item
    ends at the next line with its closing brace at the same indent. Raises as read_object() when
    nothing can be saved."""
    notes: list[str] = []
    while True:
        try:
            data, rest = read_object(text)
            return data, rest, notes
        except json.JSONDecodeError as error:
            saved = None if len(notes) >= MAX_DROPPED else _without_item(text, error.pos)
            if saved is None:
                raise
            text, item = saved
            notes.append(f'{ITEM_DROPPED}: "{item[:80]}"')


def _without_item(text: str, pos: int) -> tuple[str, str] | None:
    """`text` without the list item that holds `pos`, and the start of that item. None when `pos`
    is not inside an item of a list laid out one item per line."""
    stack: list[tuple[str, int]] = []
    in_string = escaped = False
    for index, char in enumerate(text[:pos]):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            stack.append((char, index))
        elif char in "]}" and stack:
            stack.pop()
    # The innermost object that is an item of a list.
    start = next((stack[i][1] for i in range(len(stack) - 1, 0, -1)
                  if stack[i][0] == "{" and stack[i - 1][0] == "["), None)
    if start is None:
        return None
    lines = text.split("\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    first = next(i for i in range(len(lines)) if offsets[i + 1] > start)
    if lines[first].strip() != "{":
        return None
    indent = lines[first][: len(lines[first]) - len(lines[first].lstrip())]
    broken = next(i for i in range(len(lines)) if offsets[i + 1] > pos)
    last = next((i for i in range(broken, len(lines)) if lines[i] in (indent + "}", indent + "},")), None)
    if last is None:
        return None
    item = " ".join(line.strip() for line in lines[first + 1:last])
    kept = lines[:first] + lines[last + 1:]
    if not lines[last].endswith(","):
        # The last item of its list: the item before it loses its comma.
        before = first - 1
        while before >= 0 and not kept[before].strip():
            before -= 1
        if before >= 0 and kept[before].rstrip().endswith(","):
            kept[before] = kept[before].rstrip()[:-1]
    return "\n".join(kept), item


def extra_note(rest: str) -> list[str]:
    """The warning for the text after the object, or nothing when there is none."""
    return [f'{EXTRA_TEXT}: "{rest[:60]}"'] if rest else []


_BACKSLASH = chr(92)
# A backslash, the letter u and four hex digits, written as text (no literal escape in this file: editors rewrite it).
_LITERAL_ESCAPE = re.compile(_BACKSLASH * 2 + "u([0-9a-fA-F]{4})")


def unescape_literal(value):
    """Strings with escape codes written as text (backslash, u, 0398 for Greek capital theta), decoded, in any nested
    value. Gemini double escaped Greek letters in a backpropagation plan, and a scene title showed the code as text
    (row R118)."""
    if isinstance(value, str):
        return _LITERAL_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), value) if _BACKSLASH + "u" in value else value
    if isinstance(value, list):
        return [unescape_literal(item) for item in value]
    if isinstance(value, dict):
        return {key: unescape_literal(item) for key, item in value.items()}
    return value
