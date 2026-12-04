"""Figures and AI written text of a finished run, as the editor shows them.

Figures: every picture, chart or diagram cropped from the selected slides, with the
versions it has (the original picture, the rebuilt diagram, new pictures from an image
model), which one is on the page, and whether its labels could be checked. Changing a
figure goes through the lab's own edit actions (pipeline/edits.py: figure, figure_data,
figure_image), so the page is built and checked again.

AI text: what the pipeline's AI text check lists (headings and card titles the model
wrote, labelled notes and quiz questions). Approval is the lecturer's decision and lives
in the database (AiTextApproval), never in the pipeline's files.
"""

import hashlib
import re
from pathlib import Path
from typing import Any

from app.core.errors import NotFoundError
from app.schemas.editor import (
    AiTextOut,
    ChartData,
    ChartSeries,
    FigureOut,
    FigureVersion,
)

REPEAT = 1
CHART_KINDS = ("line_chart", "bar_chart")
_QUOTED = re.compile(r'"(.*)"\s*$', re.DOTALL)


# ------------------------------------------------------------------ figures


def _actions(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in state.get("edits") or [] if a.get("repeat") == REPEAT]


def _color_words(state: dict[str, Any]) -> str:
    """The course colours in words ("teal and blue"), never as codes, as the AI pictures step says
    them (images.picture_prompt). Black, white and grey are left out: they say nothing of a look."""
    from pipeline.images import color_name

    theme = state.get("theme") or {}
    words = [
        name
        for name in dict.fromkeys(color_name(str(v)) for v in theme.values())
        if name and name not in ("white", "black", "grey")
    ]
    return " and ".join(words[:2])


def figure_state(state: dict[str, Any]) -> tuple[list[FigureOut], dict[str, Any]]:
    """Every figure of the run's slides, and the figure sources with numbers edited.

    The second value is what the figure files endpoint draws from.
    """
    from pipeline import config, diagrams, edits

    deck, slides, _, sources = edits._context(state, include_drafts=True)
    actions = _actions(state)
    numbers = [a for a in actions if a.get("action") in ("figure_data", "figure_check")]
    try:
        with_numbers, _ = edits.figure_choices(sources, numbers, include_drafts=True)
    except edits.EditError:
        with_numbers = sources
    images: dict[str, list[dict[str, Any]]] = {}
    for action in actions:
        if action.get("action") == "figure_image":
            images.setdefault(str(action["figure"]), []).append(action)
    chosen: dict[str, dict[str, Any]] = {}
    for action in actions:
        if action.get("action") == "figure":
            chosen[str(action["figure"])] = action
    colors = _color_words(state)
    cleared = edits.backgrounds(actions)
    looks: dict[str, dict[str, str]] = {}
    for action in actions:
        if action.get("action") in ("figure_size", "figure_place"):
            key = "size" if action["action"] == "figure_size" else "place"
            looks.setdefault(str(action["figure"]), {})[key] = str(action[key])
    crops: dict[str, dict[str, list[float]]] = {}
    for action in actions:
        if action.get("action") == "figure_crop":
            kept = crops.setdefault(str(action["figure"]), {})
            if list(action["box"]) == edits.FULL_BOX:
                kept.pop(str(action["version"]), None)
            else:
                kept[str(action["version"])] = [float(v) for v in action["box"]]
    # AI pictures made by the run itself ("auto") wait until the lecturer chooses a version.
    auto = {
        str(a["figure"]) for a in actions if a.get("action") == "figure_image" and a.get("auto")
    }
    sorted_as = {
        str(r.get("figure")): str(r.get("picture") or "")
        for r in [*(state.get("picture_reads") or []), *(state.get("diagrams") or [])]
        if r.get("status") == "kept" and r.get("picture") in ("photo", "drawing")
    }

    knobs = state.get("knobs") or {}
    fixed_page = knobs.get("output_mode") == "template" or knobs.get("lesson_layout") == "slides"
    out: list[FigureOut] = []
    for slide in slides:
        for figure in slide.figures:
            source = with_numbers.get(figure.id)
            if source is None and figure.slot:
                source = {}  # a creative slide's place for an AI picture: no picture of its own
            if source is None:
                continue
            record: dict[str, Any] = source.get("record") or {}
            has_diagram = bool(source.get("diagram"))
            # figures.on_fixed_slides shows the picture of a diagram too tall for a slide (run
            # 1643edfd195f, figure s68f1: the editor said "Diagram" while the page had the picture).
            too_tall = has_diagram and fixed_page and source.get("fits_slide") is False
            choice = chosen.get(figure.id)
            if too_tall and not (choice and choice["choice"] == "image"):
                on_page = "original"
            elif choice is None:
                on_page = "diagram" if has_diagram and not record.get("draft") else "original"
            elif choice["choice"] == "image":
                on_page = f"image:{choice.get('image')}"
            elif choice["choice"] == "generated":
                on_page = "diagram"
            elif choice["choice"] == "none" and not figure.slot:
                on_page = "none"
            else:
                on_page = "original"

            versions = [
                FigureVersion(
                    key="original",
                    label="No picture" if figure.slot else "Original",
                    on_page=on_page == "original",
                )
            ]
            if has_diagram:
                versions.append(
                    FigureVersion(
                        key="diagram",
                        label="Redraw preview" if record.get("draft") else "Diagram",
                        on_page=on_page == "diagram",
                    )
                )
            every_made = images.get(figure.id, [])
            # Cut from the slide (row 347) are the lecturer's own pictures, not AI pictures. An
            # animation is made by code from one of the pictures: not an AI picture either.
            made_images = [m for m in every_made if not m.get("cut") and not m.get("animated")]
            cuts = [m for m in every_made if m.get("cut")]
            moving = [m for m in every_made if m.get("animated")]
            for index, made in enumerate(made_images, start=1):
                key = f"image:{made['image']}"
                label = "AI picture" if len(made_images) == 1 else f"AI {index}"
                versions.append(FigureVersion(key=key, label=label, on_page=on_page == key))
            for index, made in enumerate(cuts, start=1):
                key = f"image:{made['image']}"
                label = "Cut" if len(cuts) == 1 else f"Cut {index}"
                versions.append(
                    FigureVersion(key=key, label=label, on_page=on_page == key, cut=True)
                )
            plain = [m for m in moving if not m.get("explain")]
            for index, made in enumerate(plain, start=1):
                key = f"image:{made['image']}"
                label = "Animated" if len(plain) == 1 else f"Animated {index}"
                versions.append(
                    FigureVersion(key=key, label=label, on_page=on_page == key, animated=True)
                )
            # An animation of the lecturer's own picture is theirs; of an AI picture it stays AI.
            cut_on_page = any(on_page == f"image:{m['image']}" for m in cuts) or any(
                on_page == f"image:{m['image']}"
                and not str(m.get("source") or "").startswith("image:")
                and not m.get("explain")
                for m in moving
            )
            if not figure.slot:
                # Leave the figure off the slide or screen (row 228). A creative picture place has
                # "No picture" as its original already.
                versions.append(
                    FigureVersion(key="none", label="No picture", on_page=on_page == "none")
                )

            if cut_on_page:
                status = "picture"
            elif on_page.startswith("image:"):
                status = "ai_image"
            elif figure.id in auto and choice is None and made_images:
                status = "waiting"
            elif on_page == "diagram":
                labels = record.get("labels")
                status = (
                    "edited"
                    if labels == "edited"
                    else "checked"
                    if labels == "checked"
                    else "verified"
                    if labels == "verified"
                    else "unverified"
                )
            elif record.get("status") == "fallback" and not record.get("seen"):
                # The diagram could not be made, so the original is shown: the lecturer looks at it
                # once, and Looks right ends the warning (row 242).
                status = "fallback"
            else:
                status = "picture"

            chart = None
            spec = record.get("spec") or {}
            if has_diagram and spec.get("kind") in CHART_KINDS:
                chart = ChartData(
                    kind=str(spec["kind"]),
                    categories=[str(c) for c in spec.get("categories") or []],
                    series=[
                        ChartSeries(
                            name=str(s.get("name", "")),
                            values=[None if v is None else float(v) for v in s.get("values") or []],
                        )
                        for s in spec.get("series") or []
                    ],
                )
            out.append(
                FigureOut(
                    id=figure.id,
                    slide=slide.number,
                    source_slide=diagrams.original_page(
                        state, config.DECKS_DIR / deck.id, slide.number
                    )[1],
                    kind=str(record.get("kind") or "picture")
                    if has_diagram
                    else sorted_as.get(figure.id, "picture"),
                    status=status,
                    versions=versions,
                    can_new_picture=bool(edits.can_have_image(source)),
                    can_cut=not figure.slot
                    and not state.get("creative")
                    and not edits.NEW_PLACE.match(figure.id),
                    # Animate: any picture of the figure that is a picture (not the diagram, not
                    # none).
                    can_animate=not figure.slot or bool(made_images),
                    can_redraw=figure.vision_kind in diagrams.REDRAW_KINDS and not has_diagram,
                    redraw_note=(
                        "Check the labels, values and equations against the original "
                        "before using this redraw."
                        if record.get("draft")
                        else str(
                            (state.get("figure_drafts") or {}).get(figure.id, {}).get("reason")
                            or ""
                        )
                    ),
                    chart=chart,
                    prompt=_prompt(state, figure.id, made_images),
                    too_tall=too_tall,
                    colors=colors,
                    crops=crops.get(figure.id, {}),
                    backgrounds=sorted(cleared.get(figure.id, set())),
                    slot=figure.slot,
                    size=looks.get(figure.id, {}).get("size", "large"),
                    place=looks.get(figure.id, {}).get("place", "auto"),
                    shown_place=shown_place(state, figure.id, slide.number) if fixed_page else "",
                )
            )
    return out, {"deck_id": deck.id, "slides": slides, "sources": with_numbers}


def shown_place(state: dict[str, Any], figure_id: str, slide: int) -> str:
    """Where the figure is on its built slide (row 252): right, left or below, read from the page
    code
    made (render.picture_place), so Auto shows what it chose. Empty when it is not on that page."""
    from pipeline import pipeline

    if (state.get("knobs") or {}).get("output_mode") != "template":
        return ""
    page = pipeline._run_dir(str(state.get("id") or "")) / f"s{slide}_r1.html"
    try:
        html = page.read_text(encoding="utf-8")
    except OSError:
        return ""
    if f'data-figure="{figure_id}"' not in html:
        return ""
    if 'class="content below"' in html:
        return "below"
    return "left" if 'class="withfig left"' in html else "right"


def _prompt(state: dict[str, Any], figure_id: str, made: list[dict[str, Any]]) -> str:
    if not made:
        return ""
    from pipeline.pipeline import auto_picture_prompt

    if any(a.get("auto") for a in made):
        fresh = auto_picture_prompt(state, figure_id)
        if fresh:
            return str(fresh)
    return str(made[-1].get("prompt") or "")


def diagram_page(diagram: str, state: dict[str, Any]) -> str:
    """A rebuilt diagram on its own page, drawn as it is on the slide or screen.

    It needs what the real page gives it: the theme colors (the bars use them, without them they
    are black), the diagram stylesheet (it hides the number table and sizes the chart) and, on a
    fixed template slide, the rule that hides the buttons a slide can not use. A lesson keeps the
    buttons and their script, as on the page.
    """
    from pipeline.diagram_render import page_assets
    from pipeline.render import STATIC_DIAGRAMS
    from pipeline.schemas import Theme

    css, script = page_assets(diagram)
    theme = state.get("theme")
    variables = (
        ";".join(f"--{name}:{value}" for name, value in Theme(**theme).colors().items())
        if theme
        else ""
    )
    lesson = (state.get("knobs") or {}).get("output_mode") == "lesson"
    script_tag = f"<script>{script}</script>" if script and lesson else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<style>:root{{{variables}}}"
        "body{margin:0;padding:16px;font-family:system-ui,sans-serif;color:var(--text,#1f1f1f);"
        "background:var(--background,#fff)}figure{margin:0}svg{max-width:100%;height:auto}"
        f"{css}{'' if lesson else STATIC_DIAGRAMS}</style></head>"
        f"<body>{diagram}{script_tag}</body></html>"
    )


def figure_file(state: dict[str, Any], figure_id: str, version: str) -> tuple[bytes, str]:
    """One version of a figure: the original picture, a new picture (PNG), or the diagram (HTML)."""
    from pipeline import config, edits, pipeline

    _, context = figure_state(state)
    owner = next((f for s in context["slides"] for f in s.figures if f.id == figure_id), None)
    if owner is None:
        raise NotFoundError("Figure not found.", code="figure_not_found")
    if version == "original":
        if owner.slot:
            raise NotFoundError("This place has no picture of its own.", code="figure_not_found")
        path = Path(str(config.DECKS_DIR)) / context["deck_id"] / owner.file
        if path.suffix == ".svg":       # a chart PDF to Slides drew from the slide's numbers
            return path.read_bytes(), "image/svg+xml"
        return _without_background(state, figure_id, version, path.read_bytes()), "image/png"
    if version == "diagram":
        diagram = (context["sources"].get(figure_id) or {}).get("diagram")
        if not diagram:
            raise NotFoundError("This figure has no diagram.", code="figure_not_found")
        return diagram_page(diagram, state).encode("utf-8"), "text/html; charset=utf-8"
    if version.startswith("image:"):
        name = version[6:]
        if not edits.IMAGE_NAME.match(name) or not name.startswith(f"{figure_id}_"):
            raise NotFoundError("Picture not found.", code="figure_not_found")
        path = Path(pipeline._run_dir(state["id"])) / edits.IMAGES_DIR / name
        if not path.exists():
            raise NotFoundError("Picture not found.", code="figure_not_found")
        if name.endswith(".gif"):  # an animation: served as it was made
            return path.read_bytes(), "image/gif"
        return _without_background(state, figure_id, version, path.read_bytes()), "image/png"
    raise NotFoundError("Figure version not found.", code="figure_not_found")


def _without_background(state: dict[str, Any], figure_id: str, version: str, png: bytes) -> bytes:
    """The picture as the editor previews it: with its background removed when the lecturer removed
    it. The crop is not applied, so the crop box is still drawn on the whole picture."""
    from pipeline import background, edits

    if version not in edits.backgrounds(_actions(state)).get(figure_id, set()):
        return png
    try:
        cleared: bytes = background.remove(png)[0]
    except background.NotFlat:
        return png
    return cleared


# ------------------------------------------------------------------ AI text


def text_hash(kind: str, text: str) -> str:
    return hashlib.sha256(f"{kind}\n{' '.join(text.split())}".encode()).hexdigest()


def _written(checks: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(kind, text) of every piece of text the AI text check says the model wrote."""
    found: list[tuple[str, str]] = []
    for check in checks:
        if check.get("name") != "ai_text":
            continue
        for finding in check.get("findings") or []:
            kind = finding.get("kind")
            match = _QUOTED.search(str(finding.get("detail", "")))
            if kind in ("heading", "label", "ai") and match:
                found.append((str(kind), match.group(1).strip()))
    return list(dict.fromkeys(found))


# A shorter piece of a section is not enough to place a text there: a table cell such as "1" or
# "OS" is inside almost any sentence, so run 63fe375f6d40 put a quiz question and the quiz
# heading on the screen of the 2024 vulnerabilities table.
MIN_MATCH = 12


def _section_of(text: str, sections: list[dict[str, Any]]) -> str | None:
    """The section that shows an AI written text: the one with exactly that text, else the one
    with a piece holding it, else the one with the longest piece inside it."""
    from pipeline import edits

    wanted = text.strip()
    probe = wanted[:120]
    pieces = [
        (str(section.get("id")), str(piece).strip())
        for section in sections
        for piece in edits.section_texts(section)
    ]
    for key, piece in pieces:
        if piece == wanted:
            return key
    if len(probe) >= MIN_MATCH:
        for key, piece in pieces:
            if probe in piece:
                return key
    inside = [
        (len(piece), key) for key, piece in pieces if len(piece) >= MIN_MATCH and piece in wanted
    ]
    return max(inside)[1] if inside else None


def _quiz_questions(
    out: list[AiTextOut], sections: list[dict[str, Any]], approved: set[str]
) -> list[AiTextOut]:
    """The AI text of a quiz as one card per question (row 278): a question, its options and its
    explanation were up to four cards each, 15 for the 9 questions of run c01dbf2648a9. Every
    question has a card, in quiz order, so each can be removed; one with no AI text is marked
    "from_slides" and has nothing to approve."""
    for section in sections:
        if section.get("component") != "quiz":
            continue
        key = str(section.get("id"))
        cards: list[AiTextOut] = []
        for question in section.get("questions") or []:
            asked = str(question.get("question") or "").strip()
            if not asked:
                continue
            pieces = {asked, str(question.get("explanation") or "").strip()}
            pieces |= {str(option).strip() for option in question.get("options") or []}
            pieces.discard("")
            mine = [
                t for t in out if t.item_key == key and t.kind == "ai" and t.text.strip() in pieces
            ]
            out = [t for t in out if t not in mine]
            digest = text_hash("question", asked)
            cards.append(
                AiTextOut(
                    id=digest[:16],
                    kind="question",
                    text=asked,
                    item_key=key,
                    approved=not mine or digest in approved,
                    from_slides=not mine,
                )
            )
        out += cards
    return out


def ai_texts(state: dict[str, Any], lesson: bool, approved: set[str]) -> list[AiTextOut]:
    entries = [e for e in state.get("results", []) if e.get("repeat", 1) == REPEAT]
    out: list[AiTextOut] = []
    for entry in entries:
        if entry.get("deleted"):
            continue
        sections = (entry.get("spec") or {}).get("sections", []) if lesson else []
        for kind, text in _written(entry.get("checks") or []):
            digest = text_hash(kind, text)
            key = _section_of(text, sections) if lesson else str(entry.get("slide"))
            out.append(
                AiTextOut(
                    id=digest[:16],
                    kind=kind,
                    text=text,
                    item_key=key,
                    approved=digest in approved,
                )
            )
        if lesson:
            out = _quiz_questions(out, sections, approved)
    return out
