"""Text the lecturer changes by hand, in the editor's Edit text panel.

The lecturer types new words into a field of a slide or a screen: a title, a bullet, a step, a
table cell, a quiz answer. Only the words change. The layout, colors and font stay, and code builds
the page again with no model call, like every other edit (edits.py).

The checks compare the page with the source slide. Words the lecturer wrote are not on the slide,
so they would fail "No added text", and the words they replaced would fail "No lost text". So the
slide the checks read is edited too (edited_slide): the source line the old text came from is
replaced by the new text, and new text that came from no line (a heading the model wrote) is
added as a line of its own. The text checks then count the lecturer's words as the source, and the
"Your text" check says what was changed. Text that no longer fits keeps its place: the layout
check warns instead of failing, since the lecturer chose to save it (soften_layout).
"""
from __future__ import annotations

import re

from .checks.text_source import tokens
from .schemas import Paragraph, SlideElement, SlideIR

MAX_CHARS = 600                     # one field; a longer text is not a slide line
MAX_FIELDS = 80                     # fields in one save
COVERED = 0.8                       # share of a source line's words the old text must hold to be its source
# Keys whose strings are not text on the page: ids, names of components and layouts, reasons shown only
# to the lecturer, where a figure goes.
NOT_TEXT = {"id", "component", "layout", "kind", "reason", "figures", "source_slides", "figure", "src",
            "answer", "answer_index", "correct", "variant", "style", "icon"}
PATH = re.compile(r"^[a-z_]{1,30}(\.(\d{1,3}|[a-z_]{1,30})){0,4}$")
LABEL = "Your text"
NAME = "your_text"


class TextEditError(ValueError):
    pass


# ------------------------------------------------------------------ fields
def fields(value: object, prefix: str = "") -> list[tuple[str, str]]:
    """(path, text) of every piece of page text in a spec or section, in reading order."""
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in NOT_TEXT:
                continue
            found += fields(child, f"{prefix}{key}" if not prefix else f"{prefix}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found += fields(child, f"{prefix}.{index}")
    elif isinstance(value, str) and prefix and value.strip():
        found.append((prefix, value))
    return found


def _parts(path: str) -> list[str | int]:
    return [int(part) if part.isdigit() else part for part in path.split(".")]


def get(spec: object, path: str) -> object:
    node = spec
    for part in _parts(path):
        try:
            node = node[part]  # type: ignore[index]
        except (KeyError, IndexError, TypeError):
            raise TextEditError(f"There is no text at {path}.") from None
    return node


def apply(spec: dict, changes: dict[str, str]) -> tuple[dict, list[tuple[str, str, str]]]:
    """(spec with the new texts, [(path, old, new)]). Only existing text fields can change."""
    import copy

    if not isinstance(changes, dict) or not changes or len(changes) > MAX_FIELDS:
        raise TextEditError("Give at least one text to change.")
    edited = copy.deepcopy(spec)
    known = dict(fields(spec))
    done: list[tuple[str, str, str]] = []
    for path, new in changes.items():
        if not isinstance(path, str) or not PATH.match(path) or path not in known:
            raise TextEditError(f"There is no text at {str(path)[:40]} on this page.")
        if not isinstance(new, str):
            raise TextEditError("A text must be a string.")
        new = " ".join(new.split())
        if not new:
            raise TextEditError("A text can not be empty. Delete the slide or ask for a change instead.")
        if len(new) > MAX_CHARS:
            raise TextEditError(f"A text can be at most {MAX_CHARS} characters.")
        old = known[path]
        if new == " ".join(old.split()):
            continue
        parts = _parts(path)
        parent = get(edited, ".".join(str(p) for p in parts[:-1])) if len(parts) > 1 else edited
        parent[parts[-1]] = new  # type: ignore[index]
        done.append((path, old, new))
    return edited, done


# --------------------------------------------------------- what the checks read
def edited_slide(slide: SlideIR, pairs: list[tuple[str, str]], add_missing: bool = True) -> SlideIR:
    """The slide as the checks should read it after the lecturer replaced `old` with `new`.

    Every source line whose words the old text holds is replaced: the first by the new text, the
    others taken out (the model often joined wrapped lines into one item). New text that came from
    no line is added as a line of its own, so it is never counted as added by the model.
    """
    if not pairs:
        return slide
    elements = [element.model_copy(deep=True) for element in slide.elements]
    extra: list[str] = []
    for old, new in pairs:
        words = set(tokens(old))
        placed = False
        for element in elements:
            if element.kind == "notes":
                continue
            paragraphs = element.paragraphs or ([Paragraph(text=element.text)] if element.text.strip() else [])
            kept: list[Paragraph] = []
            for paragraph in paragraphs:
                own = tokens(paragraph.text)
                if own and words and sum(1 for token in own if token in words) / len(own) >= COVERED:
                    if not placed:
                        kept.append(paragraph.model_copy(update={"text": new}))
                        placed = True
                    continue
                kept.append(paragraph)
            if element.paragraphs or element.text.strip():
                element.paragraphs = kept if element.paragraphs else []
                element.text = "\n".join(paragraph.text for paragraph in kept)
        if not placed:
            extra.append(new)
    if extra and add_missing:
        elements.append(SlideElement(id="lecturer", kind="text", text="\n".join(extra),
                                     paragraphs=[Paragraph(text=text) for text in extra]))
    return slide.model_copy(update={"elements": elements})


def your_text_check(changed: list[str]) -> dict:
    """A passing check that lists what the lecturer changed. The other checks count it as source."""
    count = len(changed)
    which = ", ".join(changed[:4]) + (f" and {count - 4} more" if count > 4 else "")
    return {"name": NAME, "label": LABEL, "status": "pass",
            "summary": f"{which} {'was' if count == 1 else 'were'} changed by you. "
                       f"The text checks count {'it' if count == 1 else 'them'} as yours.",
            "findings": []}


def soften_layout(checks: list[dict]) -> list[dict]:
    """The lecturer saved text that does not fit: the layout check warns, it does not fail."""
    out = []
    for check in checks:
        if check.get("name") == "layout" and check.get("status") == "fail":
            check = {**check, "status": "warn",
                     "summary": "Your text does not fit and is cut or overlaps. Shorten it to fix this. "
                                + str(check.get("summary") or "")}
        out.append(check)
    return out


def label(path: str, layout: str = "") -> str:
    """A field's name for the lecturer: "Step 2", "Bullet 1.2", "Row 3, column 2", "Card 2 title"."""
    parts = _parts(path)
    item = {"steps": "Step", "bullets": "Bullet", "callout": "Point", "title": "Line", "cards": "Card",
            "key_point": "Sub-point"}.get(layout, "Item")
    match parts:
        case ["title"]:
            return "Title"
        case ["subtitle"]:
            return "Subtitle"
        case ["text"]:
            return {"callout": "Callout text", "key_point": "Main point"}.get(layout, "Text")
        case ["items", int(i), "text"] | ["items", int(i)]:
            return f"{item} {i + 1}"
        case ["items", int(i), "sub", int(j)]:
            return f"{item} {i + 1}.{j + 1}"
        case [("left" | "right") as side, "heading"]:
            return f"{side.title()} heading"
        case [("left" | "right") as side, "items", int(i), *rest]:
            return f"{side.title()} point {i + 1}" + (f".{rest[-1] + 1}" if rest and isinstance(rest[-1], int) else "")
        case ["headers", int(i)]:
            return f"Column {i + 1} heading"
        case ["rows", int(r), int(c)]:
            return f"Row {r + 1}, column {c + 1}"
        case ["question"]:
            return "Question"
        case ["options", int(i)]:
            return f"Answer {chr(65 + i)}" if i < 26 else f"Answer {i + 1}"
        case ["explanation"]:
            return "Explanation"
    words: list[str] = []
    for part in parts:
        if isinstance(part, int):
            if words and words[-1].endswith("s") and not words[-1].endswith("ss"):
                words[-1] = words[-1][:-1]
            words.append(str(part + 1))
        else:
            words.append(part.replace("_", " "))
    text = " ".join(words)
    return text[:1].upper() + text[1:]
