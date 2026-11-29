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
# Add text: the lecturer writes a new paragraph for the slide or screen. It is sent as the field "add"
# and added as plain text where the layout shows it (add_text).
ADD = "add"
# How a saved Add text is kept: "paragraph". Edits are built again on every rebuild, so one saved earlier
# goes where it went then, and the edits after it still find it: "add" as the last of the points, and
# "added" as a new line of the slide's text.
PARAGRAPH = "paragraph"
ADDED = "added"
ADD_KEYS = (ADD, ADDED, PARAGRAPH)
# A slide with points takes it as its first point, shown as plain text (its own paragraph, under the
# slide's text and above the points). A key point's sub-points come after its large main point, so it
# goes last there. Any other slide takes it as a new line of its text.
ADD_FIRST = ("bullets", "callout", "table")
ADD_LAST = ("key_point",)
ADD_LAST_BEFORE = ("bullets", "callout", "table", "key_point")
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


HEADS = (["title"], ["heading"], ["subtitle"])     # the page's own name, not its content


def removable(path: str) -> bool:
    """Whether the lecturer may remove this text: anything but the title and a quiz question."""
    parts = _parts(path)
    return parts not in (["title"], ["heading"]) and parts[-1] != "question"


class _Gone:
    """Marks a removed text until the lists are tidied."""


GONE = _Gone()


def apply(spec: dict, changes: dict[str, str], saved: bool = False) -> tuple[dict, list[tuple[str, str, str]]]:
    """(spec with the new texts, [(path, old, new)]). Only existing text fields can change.

    An empty text removes the field (row 286): its item leaves its list, so the items after it move
    up and their numbers follow, a removed column heading takes its column with it, and a removed
    quiz answer moves the right answer's index. The title and a quiz question stay. The last text may
    go too, leaving only the title. The field "add" adds a new paragraph (add_text); `saved` is an edit
    built again, whose "add" is from before the paragraph went above the points.
    """
    import copy

    if not isinstance(changes, dict) or not changes or len(changes) > MAX_FIELDS:
        raise TextEditError("Give at least one text to change.")
    edited = copy.deepcopy(spec)
    known = dict(fields(spec))
    done: list[tuple[str, str, str]] = []
    for path, new in changes.items():
        if path in ADD_KEYS:
            new = " ".join(new.split()) if isinstance(new, str) else ""
            if not new:
                raise TextEditError("Write the text to add.")
            if len(new) > MAX_CHARS:
                raise TextEditError(f"A text can be at most {MAX_CHARS} characters.")
            # A new one (from the editor, as "add") is a paragraph; a saved one keeps its place.
            add_text(edited, new, path if saved else PARAGRAPH)
            done.append((PARAGRAPH, "", new))
            continue
        if not isinstance(path, str) or not PATH.match(path) or path not in known:
            raise TextEditError(f"There is no text at {str(path)[:40]} on this page.")
        if not isinstance(new, str):
            raise TextEditError("A text must be a string.")
        new = " ".join(new.split())
        if not new and not removable(path):
            raise TextEditError(f"The {label(path).lower()} can not be removed. Change its words instead.")
        if len(new) > MAX_CHARS:
            raise TextEditError(f"A text can be at most {MAX_CHARS} characters.")
        old = known[path]
        if new == " ".join(old.split()):
            continue
        parts = _parts(path)
        parent = get(edited, ".".join(str(p) for p in parts[:-1])) if len(parts) > 1 else edited
        parent[parts[-1]] = new or GONE  # type: ignore[index]
        done.append((path, old, new))
    if any(not new for _, _, new in done):
        edited = _tidy(edited)
        if only_title(edited):
            edited["emptied"] = True        # kept with only its title: not a broken layout
    return edited, done


def only_title(spec: dict) -> bool:
    """Nothing is left on the page but its title (and subtitle): every other text was removed."""
    return not [path for path, _ in fields(spec) if _parts(path) not in HEADS]


def add_text(spec: dict, new: str, kind: str = PARAGRAPH) -> None:
    """Adds `new` to a slide or screen as a paragraph of plain text (`kind` says where an edit saved
    earlier put it). A title slide and a quiz have no place for it. An emptied slide or screen has
    content again, so it is not emptied."""
    spec.pop("emptied", None)
    if "component" in spec:                     # a lecture screen
        if spec.get("component") == "quiz":
            raise TextEditError("A quiz screen has no place for more text.")
        text = str(spec.get("text") or "")
        spec["text"] = f"{text.rstrip()}\n{new}" if text.strip() else new
        return
    layout = spec.get("layout")
    if layout in ("title", "quiz"):
        raise TextEditError(f"A {layout} slide has no place for more text.")
    paragraph = {"text": new, "bullet": False}
    if kind == PARAGRAPH and layout in ADD_FIRST:
        spec["items"] = [paragraph, *(spec.get("items") or [])]
        return
    if layout in (ADD_LAST_BEFORE if kind == ADD else ADD_LAST):
        spec["items"] = list(spec.get("items") or []) + [paragraph]
        return
    text = str(spec.get("text") or "")
    spec["text"] = f"{text.rstrip()}\n{new}" if text.strip() else new


def _tidy(node: object) -> object:
    """The spec without its removed texts."""
    if node is GONE:
        return ""
    if isinstance(node, list):
        kept = []
        for child in node:
            if child is GONE:
                continue
            had = isinstance(child, dict) and any(value is GONE for value in child.values())
            child = _tidy(child)
            if had and not fields(child):
                continue        # an item whose texts were all removed (a card with no title and no text)
            kept.append(child)
        return kept
    if not isinstance(node, dict):
        return node
    node = dict(node)
    headers, rows = node.get("headers"), node.get("rows")
    if isinstance(rows, list):
        gone = {i for i, header in enumerate(headers) if header is GONE} if isinstance(headers, list) else set()
        # A removed column heading takes its column. A removed cell is left empty so the columns stay
        # in line, and a row with nothing left goes.
        rows = [["" if cell is GONE else cell for i, cell in enumerate(row) if i not in gone]
                if isinstance(row, list) else row for row in rows]
        node["rows"] = [row for row in rows if not isinstance(row, list) or any(str(c).strip() for c in row)]
    options, answer = node.get("options"), node.get("answer_index")
    if isinstance(options, list) and isinstance(answer, int) and 0 <= answer < len(options):
        if options[answer] is GONE:
            raise TextEditError("The right answer can not be removed. Remove another answer or the question.")
        node["answer_index"] = answer - sum(1 for option in options[:answer] if option is GONE)
    return {key: _tidy(child) for key, child in node.items()}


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
                    # Text the lecturer removed takes its source lines with it, so it is not "lost".
                    if not placed and new:
                        kept.append(paragraph.model_copy(update={"text": new}))
                        placed = True
                    continue
                kept.append(paragraph)
            if element.paragraphs or element.text.strip():
                element.paragraphs = kept if element.paragraphs else []
                element.text = "\n".join(paragraph.text for paragraph in kept)
        if not placed and new:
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
