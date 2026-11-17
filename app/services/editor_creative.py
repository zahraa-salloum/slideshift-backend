"""Creative slides in the editor: where the text of the old slides went.

Each new slide lists the lines of the old slides it was written from, and where each of those lines
is now (on this slide, on another, or on none). For the whole deck: how many lines are on a new
slide, the lines on none that wait for the lecturer, and which new slides each old slide went to.
Adding a line back or leaving it out goes through the pipeline's edits (add_line, leave_line).
"""

from typing import Any

from app.schemas.editor import (
    CheckOut,
    CreativeOut,
    EditorItem,
    LeftOutLine,
    SlideMove,
    SourceLine,
)

REPEAT = 1


def creative_out(state: dict[str, Any]) -> CreativeOut | None:
    from pipeline import creative

    info = state.get("creative")
    if not info:
        return None
    kept, total = creative.kept_count(state)
    moves: dict[int, set[int]] = {}
    for line in info.get("lines") or []:
        moves.setdefault(int(line["slide"]), set())
        if line.get("new"):
            moves[int(line["slide"])].add(int(line["new"]))
    knobs = state.get("knobs") or {}
    pictures = state.get("pictures") or {}
    return CreativeOut(
        lines=total,
        kept=kept,
        left_out=[
            LeftOutLine(
                id=str(line["id"]),
                slide=int(line["slide"]),
                text=str(line["text"]),
                suggested=line.get("suggested"),
            )
            for line in creative.left_out(state)
        ],
        moves=[SlideMove(slide=slide, to=sorted(to)) for slide, to in sorted(moves.items())],
        pictures_allowed=int(knobs.get("creative_pictures") or 0),
        pictures_made=int(pictures.get("made") or 0),
        theme=str(knobs.get("picture_theme") or "match"),
        theme_text=str(knobs.get("picture_theme_text") or ""),
        plan_fallback=bool((info.get("plan") or {}).get("fallback")),
    )


def _left_out_check(lines: list[dict[str, Any]]) -> CheckOut:
    one = len(lines) == 1
    first = lines[0]
    summary = (
        f'A line from slide {first["slide"]} is on no new slide: "{first["text"]}"'
        if one
        else f"{len(lines)} lines from slides "
        + ", ".join(str(n) for n in sorted({int(line["slide"]) for line in lines}))
        + " are on no new slide."
    )
    return CheckOut(name="text_left_out", label="Text left out", status="warn", summary=summary)


def add_sources(state: dict[str, Any], items: list[EditorItem]) -> None:
    """Fill each new slide's source lines, title and old slides, and warn about lines of its old
    slides that are on no slide yet (they are listed for the whole deck in CreativeOut)."""
    from pipeline import creative

    info = state.get("creative")
    if not info:
        return
    rows = {int(row["number"]): row for row in info.get("slides") or []}
    lines = info.get("lines") or []
    added = {
        line_id: slide
        for line_id, slide in creative.resolved(
            [a for a in state.get("edits") or [] if a.get("repeat") == REPEAT]
        ).items()
        if slide
    }
    left = creative.left_out(state)
    waiting = {str(line["id"]) for line in left}
    for item in items:
        number = int(item.key)
        row = rows.get(number) or {}
        old = [int(n) for n in row.get("from") or []]
        own = [line for line in lines if int(line["slide"]) in old]
        item.source_slides = old
        if not item.title or item.title == f"Slide {number}":
            item.title = str(row.get("title") or item.title)
        item.sources = [
            SourceLine(
                id=str(line["id"]),
                slide=int(line["slide"]),
                text=str(line["text"]),
                where=line.get("new") or added.get(str(line["id"])),
                open=str(line["id"]) in waiting,
            )
            for line in own
        ]
        # A line on no slide is named on the one new slide it fits best, not on every slide of
        # its old slide.
        open_lines = [line for line in left if line.get("suggested") == number]
        if open_lines and not item.deleted:
            item.checks.append(_left_out_check(open_lines))
