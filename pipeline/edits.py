"""Editing a result after its run: the lecturer deletes a section or a slide, edits the numbers of a
chart, asks an image model for a new picture of a figure, and chooses what each figure shows: the
original picture, the rebuilt diagram or one of the new pictures. A change made through a prompt
(patches.py) is accepted into the same list, as the sections or slide spec the model returned.

An edit never touches the HTML. It changes the saved plan (lesson mode) or the list of slides
(template mode), then code builds the page again and runs every check again, with no model call.
Each edit is kept as an action in run["edits"], and a page is always built from the result's
original plan with every action applied in order, so undo is the same list without its last action.

The run's summary is not changed by an edit: it stays the evidence for what the model did. Each
edited result keeps its first version in "original" and is marked "edited".
"""
from __future__ import annotations

import base64
import json
import math
import re
import shutil
import uuid
from datetime import datetime
from typing import Callable

from pydantic import ValidationError

from . import animate, background, config, creative, diagram_render, diagrams, explain_scene, figures as figure_tools, images, lesson, logo, pipeline, text_edits
from .lesson_render import screen_sections
from .llm import LLMError
from .checks import LayoutChecker
from .checks.lesson_text import Source
from .schemas import NO_FIGURE_LAYOUTS, Figure, SlideIR, Theme

ACTIONS = ("delete_section", "delete_slide", "delete_question", "figure", "figure_data", "figure_image", "figure_check",
           "figure_crop", "figure_background", "figure_size", "figure_place", "text", "add_line", "leave_line",
           "accept_check", "figure_cut", "figure_animate", "slide_explain", "explain_show")
# explain_show: the explanation of a slide (slide_explain) takes the WHOLE slide: its title stays, and the
# animation, which draws everything the slide says, takes the place of its text and pictures. Nothing moves on
# a slide until the lecturer presses Explain with an animation; undo (Discard) brings the slide back as it was.
# Animate (the figure editor): code makes a looping GIF of one picture of a figure, its parts shown one by
# one (animate.py). Kept as a figure_image edit marked "animated", a version to choose, like a new picture.
# No model is called, so it is not marked as AI generated unless the picture it moves is an AI picture.
ANIMATE_MODEL = "animated by code"
# Explain with an animation (explain.py): the run's model plans a short explanation of one slide (a structure
# only), code checks it, lays it out, runs any algorithm and draws it as a GIF. Kept like an animation, as a
# version of the slide's figure or of a new picture place, marked as AI because the model chose what it shows.
# Cut from the slide (row 347): the lecturer draws a box on the original slide and that part of the page
# becomes a new version of the figure, kept as a figure_image edit marked "cut" and shown at once. Only
# code cuts it, so it is not marked as AI generated.
CUT_MODEL = "cut from the slide"
# Accept anyway (row 261): the lecturer accepts what a check found on one slide or screen (or the
# whole lecture page, "page"), so it no longer fails or waits for review. The page is not changed.
# A lecture's title screen (row 276): its title and subtitle are edited as the section "title".
LESSON_TITLE = "title"
TITLE_FIELDS = ("title", "subtitle")
ACCEPT_ITEM = re.compile(r"^(page|title|thank-you|\d{1,4}|s\d{1,4})$")
CHECK_NAME = re.compile(r"^[a-z_]{1,40}$")


def accepted_checks(actions: list[dict]) -> set[tuple[str, str]]:
    """(item key, check name) of every check the lecturer accepted and did not take back."""
    accepted: set[tuple[str, str]] = set()
    for action in actions:
        if action.get("action") == "accept_check":
            key = (str(action["item"]), str(action["check"]))
            if action.get("accept", True):
                accepted.add(key)
            else:
                accepted.discard(key)
    return accepted
# Creative slides (creative.py): a line on no new slide is added to one (add_line) or left out on
# purpose (leave_line). Leaving one out changes no page.
LINE_ID = re.compile(r"^\d{1,4}\.\d{1,4}$")
FIGURE_ACTIONS = ("figure", "figure_data", "figure_image", "figure_check", "figure_crop", "figure_background",
                  "figure_size", "figure_place")      # they change a figure, not the plan or slide list
# generated is the rebuilt diagram, image a new picture, none no picture at all (row 228)
FIGURE_CHOICES = ("original", "generated", "image", "none")
# The size of a picture on the page (row 248): large is the size it has always had.
FIGURE_SIZES = ("small", "medium", "large")
# Where a slide's figures go (render.PLACES); auto lets code choose again.
FIGURE_PLACES = ("auto", "right", "left", "below")
IMAGES_DIR = "images"                                   # new pictures, in the run folder
# A picture place the lecturer adds to a slide that has none (row 248): s{slide}a1, like a creative slot.
NEW_PLACE = re.compile(r"^s(\d{1,3})a(\d{1,3})$")
TOO_CROWDED = "This slide is too crowded for a picture"
IMAGE_NAME = re.compile(r"^[A-Za-z0-9]{1,20}_[a-f0-9]{8}\.(png|gif)$")     # a GIF is an animation
# A crop keeps a part of one picture of a figure: the original, or one new picture (figure_crop).
CROP_VERSION = re.compile(r"^(original|image:[A-Za-z0-9]{1,20}_[a-f0-9]{8}\.png)$")
MIN_CROP = 0.05                                         # the least share of each side a crop keeps
IMAGE_KINDS = ("flow",)         # rebuilt kinds that may also get a new picture; any picture may
CHART_KINDS = ("line_chart", "bar_chart")
MAX_VALUE = 1e12                # a typed number larger than this is a mistake, not a chart value
# The parts of a result that an edit replaces, saved once in "original" before the first edit.
KEPT = ("status", "spec", "checks", "has_html", "has_screenshot", "scale", "text")


class EditError(ValueError):
    """An edit that can not be made: a wrong target, or a run that is still going."""


# ------------------------------------------------------------- lesson mode
def section_texts(section: dict) -> list[str]:
    """Every piece of text a section shows, for telling which slide text went with it."""
    texts = [section.get(key) or "" for key in ("heading", "text", "note", "attribution")]
    for item in section.get("items") or []:
        texts += [item.get("title") or "", item.get("text") or "", item.get("detail") or "", *(item.get("sub") or [])]
    for group in section.get("groups") or []:
        texts += [group.get("label") or "", *(group.get("items") or [])]
    texts += [*(section.get("headers") or []), *(cell for row in section.get("rows") or [] for cell in row)]
    for question in section.get("questions") or []:
        texts += [question.get("question") or "", *(question.get("options") or []), question.get("explanation") or ""]
    return [text for text in texts if str(text).strip()]


def slide_of(sections: list[dict], numbers: list[int]) -> list[int | None]:
    """The slide each section is shown with, as lesson_render.group_by_slide decides: the first of its
    source slides that is in `numbers`, or the slide of the section above."""
    owners: list[int | None] = []
    current = numbers[0] if numbers else None
    for section in sections:
        own = next((number for number in section.get("source_slides") or [] if number in numbers), None)
        current = own if own is not None else current
        owners.append(current)
    return owners


def _without(slide: SlideIR, gone) -> SlideIR:
    """The slide without the text `gone(text)` says the lecturer deleted, so the checks no longer
    ask for it. The rest of the slide is unchanged."""
    elements = []
    for element in slide.elements:
        if element.paragraphs:
            kept = [paragraph for paragraph in element.paragraphs if not gone(paragraph.text)]
            if kept:
                elements.append(element.model_copy(update={
                    "paragraphs": kept, "text": "\n".join(paragraph.text for paragraph in kept)}))
        elif element.kind == "table":
            rows = [row for row in element.text.splitlines() if row.strip() and not gone(row)]
            if rows:
                elements.append(element.model_copy(update={"text": "\n".join(rows)}))
        elif element.kind == "notes" or not gone(element.text):
            elements.append(element)
    return slide.model_copy(update={"elements": elements})


def lesson_state(spec: dict, slides: list[SlideIR], actions: list[dict], strictness: float
                 ) -> tuple[dict, list[SlideIR], list[str]]:
    """(plan, slides to check against, notes) after `actions`, in order, on the original `spec`.

    delete_section removes one section by id. delete_slide removes every section shown with that
    slide, takes the slide out of the lesson and out of every other section's source slides.
    Slide text that only a deleted section showed is taken out of the slides the checks compare
    against, since the lecturer chose to remove it. Text a remaining section still shows stays.
    """
    sections = lesson.with_ids(list(spec.get("sections") or []))
    numbers = [slide.number for slide in slides]
    edited_text: list[tuple[dict, list[tuple[str, str]]]] = []
    removed: list[dict] = []
    dropped: set[int] = set()
    notes: list[str] = []
    head = {field: str(spec.get(field) or "") for field in TITLE_FIELDS}
    for action in actions:
        if action["action"] == "text" and action.get("section") == LESSON_TITLE:
            try:
                head, done = text_edits.apply(head, action["fields"], saved=True)
            except text_edits.TextEditError as error:
                raise EditError(str(error)) from None
            # Counted as source text of the first slide, so the lecturer's words are not "AI written".
            edited_text.append(({"source_slides": []}, [(old, new) for _, old, new in done]))
            notes.append("Title screen text changed by the lecturer.")
            continue
        if action["action"] == "delete_question":
            # One question of a lecture's quiz (row 278), found by its text: the rest are numbered again.
            index = next((i for i, section in enumerate(sections) if section["id"] == action["section"]), None)
            questions = list((sections[index].get("questions") or []) if index is not None else [])
            kept_questions = [q for q in questions if str(q.get("question", "")).strip() != action["question"]]
            if index is None or len(kept_questions) == len(questions):
                raise EditError("This quiz question is not in the lecture any more.")
            if not kept_questions:
                raise EditError("This is the last question of the quiz. Delete the screen instead.")
            sections[index] = {**sections[index], "questions": kept_questions}
            notes.append(f"A question of section {action['section']} deleted.")
            continue
        if action["action"] == "delete_section":
            index = next((i for i, section in enumerate(sections) if section["id"] == action["section"]), None)
            if index is None:
                raise EditError(f"The lesson has no section {action['section']}.")
            removed.append(sections.pop(index))
            notes.append(f"Section {action['section']} deleted.")
        elif action["action"] == "delete_slide":
            number = action["slide"]
            shown = [n for n in numbers if n not in dropped]
            if number not in shown:
                raise EditError(f"Slide {number} is not in this lesson.")
            owners = slide_of(sections, shown)
            removed += [section for section, owner in zip(sections, owners) if owner == number]
            sections = [{**section, "source_slides": [n for n in section.get("source_slides") or [] if n != number]}
                        for section, owner in zip(sections, owners) if owner != number]
            dropped.add(number)
            notes.append(f"Slide {number} deleted.")
        elif action["action"] == "patch":
            targets = action["sections"]
            if not targets or any(all(s["id"] != target for s in sections) for target in targets):
                raise EditError("A change made through a prompt names a section the lesson no longer has.")
            first = next(i for i, section in enumerate(sections) if section["id"] in targets)
            others = [section for section in sections if section["id"] not in targets]
            before = sum(1 for section in sections[:first] if section["id"] not in targets)
            sections = lesson.with_ids(others[:before] + list(action["replacement"]) + others[before:])
            where = f"slide {action['slide']}" if "slide" in action else f"section {action.get('section')}"
            notes.append(f"The sections of {where} changed through a prompt: {action['prompt']}")
        elif action["action"] == "text":
            index = next((i for i, section in enumerate(sections) if section["id"] == action.get("section")), None)
            if index is None:
                raise EditError(f"The lesson has no section {action.get('section')}.")
            try:
                sections[index], done = text_edits.apply(sections[index], action["fields"], saved=True)
            except text_edits.TextEditError as error:
                raise EditError(str(error)) from None
            edited_text.append((sections[index], [(old, new) for _, old, new in done]))
            notes.append(f"Text of section {action['section']} changed by the lecturer.")
        # An accepted check changes no section (row 261): in a lecture it was an unknown edit, so every
        # text change after an Accept anyway failed (run c01dbf2648a9, screen 13, row 275).
        elif action["action"] not in FIGURE_ACTIONS + ("accept_check",):
            raise EditError(f"Unknown edit {action['action']}.")
    if not sections:
        raise EditError("This would delete every section of the lesson.")
    # A slide whose sections were all deleted leaves the lesson too.
    named = {number for section in sections for number in section.get("source_slides") or []}
    dropped |= {number for section in removed for number in section.get("source_slides") or []} - named
    remaining = Source([text for section in sections for text in section_texts(section)], strictness)
    deleted = Source([text for section in removed for text in section_texts(section)], strictness)

    def gone(text: str) -> bool:
        return bool(text.strip()) and deleted.covers(text) and not remaining.covers(text)

    kept = [_without(slide, gone) if removed else slide for slide in slides if slide.number not in dropped]
    # Words the lecturer wrote count as the source of the slides their section was made from.
    for section, pairs in edited_text:
        own = [n for n in section.get("source_slides") or [] if n in {slide.number for slide in kept}]
        first = own[0] if own else (kept[0].number if kept else None)
        kept = [text_edits.edited_slide(slide, pairs, add_missing=slide.number == first)
                if slide.number in own or slide.number == first else slide for slide in kept]
    return {**spec, **head, "sections": sections}, kept, notes


# ----------------------------------------------------------------- figures
def chart_values(spec: dict, values: list) -> dict:
    """The chart `spec` with new numbers, one list per series, checked as a model reply would be.
    Only the numbers change: the categories, the series names and the kind stay as they were read."""
    if spec.get("kind") not in CHART_KINDS:
        raise EditError("Only the numbers of a line or bar chart can be edited.")
    series = spec.get("series") or []
    if not isinstance(values, list) or len(values) != len(series):
        raise EditError(f"Give one list of numbers for each of the {len(series)} series.")
    rows = []
    for own, given in zip(series, values):
        if not isinstance(given, list) or len(given) != len(spec.get("categories") or []):
            raise EditError(f"Series '{own.get('name', '')}' needs one value for each of the "
                            f"{len(spec.get('categories') or [])} categories.")
        clean = []
        for value in given:
            if value is None or value == "":
                clean.append(None)
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise EditError(f'"{str(value)[:20]}" is not a number.') from None
            if not math.isfinite(number) or abs(number) > MAX_VALUE:
                raise EditError(f"{str(value)[:20]} is not a number a chart can show.")
            clean.append(number)
        rows.append({**own, "values": clean})
    edited = {**spec, "series": rows}
    try:
        chart = diagrams._ADAPTER.validate_python(edited)
    except ValidationError as error:
        raise EditError(f"The chart is not valid: {error.errors()[0]['msg']}.") from None
    if chart.problems():
        raise EditError("The chart is not valid: " + "; ".join(chart.problems()) + ".")
    return chart.model_dump(by_alias=True)


def can_have_image(figure: dict) -> bool:
    """A new picture is offered for a figure shown as a picture (never rebuilt, kept by the model, or put
    back after a problem) and for a rebuilt flow diagram. Charts, equations and plots are drawn by code
    from what the model read, which a new picture could only make less exact."""
    record = figure.get("record") or {}
    return not figure.get("diagram") or record.get("kind") in IMAGE_KINDS


def figure_choices(sources: dict[str, dict], actions: list[dict], show_original: bool = True,
                   load_image: Callable[[str], bytes] | None = None,
                   include_drafts: bool = False) -> tuple[dict[str, dict], list[tuple[str, str]]]:
    """(sources, notes) with the lecturer's edits to each figure. A note is (figure id, text).

    figure_data gives a chart new numbers: the diagram is drawn again from the edited spec, and its
    record says the numbers are the lecturer's, since they can no longer be checked against the picture.
    For the choice, the last one counts. "original" shows the picture from the slide in place of the
    rebuilt diagram, and its record says so, so the diagrams check does not warn about a picture the
    lecturer chose. "generated" shows the diagram again. Only a figure that was rebuilt has both.
    "image" shows one of the new pictures made for that figure (figure_image), marked as AI generated,
    and its record says so. The lecturer chose it, so the diagrams check passes and only says the
    page has an AI generated picture.
    figure_check is the lecturer saying they compared a diagram whose labels could not be checked
    with the original and it is right. Its record says "checked", so the diagrams check no longer
    warns about it. Numbers the lecturer edited stay "edited", which already says they are theirs."""
    updated = dict(sources)
    notes = []
    for action in actions:
        if action["action"] != "figure_data":
            continue
        figure = updated.get(action["figure"])
        if not figure or not figure.get("diagram") or not figure.get("record", {}).get("spec"):
            raise EditError(f"Figure {action['figure']} was not rebuilt as a chart, so it has no numbers to edit.")
        spec = chart_values(figure["record"]["spec"], action["values"])
        drawn = diagrams._ADAPTER.validate_python(spec)
        try:
            diagram = diagram_render.render(drawn, action["figure"], figure, show_original)
        except diagram_render.DiagramError as error:
            raise EditError(f"The chart can not be drawn with these numbers: {error}") from None
        updated[action["figure"]] = {**figure, "diagram": diagram, "fits_slide": diagram_render.fits_fixed_slide(drawn),
                                     "record": {**figure["record"], "spec": spec, "labels": "edited"}}
        notes.append((action["figure"], f"Figure {action['figure']}: numbers edited by the lecturer."))
    for action in actions:
        if action["action"] != "figure_check":
            continue
        figure = updated.get(action["figure"])
        if figure and not figure.get("diagram") and (figure.get("record") or {}).get("status") == "fallback":
            # A diagram that could not be made: the original is shown, and the lecturer has looked at it
            # (row 242), so the diagrams check no longer warns about it.
            updated[action["figure"]] = {**figure, "record": {**figure["record"], "seen": True}}
            notes.append((action["figure"], f"Figure {action['figure']}: original picture looked at by the lecturer."))
            continue
        if not figure or not figure.get("diagram") or not figure.get("record"):
            raise EditError(f"Figure {action['figure']} was not rebuilt as a diagram, so there is nothing to check.")
        if figure["record"].get("labels") != "unverified":
            continue
        updated[action["figure"]] = {**figure, "record": {**figure["record"], "labels": "checked"}}
        notes.append((action["figure"], f"Figure {action['figure']}: checked against the original by the lecturer."))
    made = {action["image"]: action for action in actions if action["action"] == "figure_image"}
    chosen = {action["figure"]: action for action in actions if action["action"] == "figure"}
    # Size and place: the last of each counts, whichever picture is shown (row 248).
    looks: dict[str, dict] = {}
    for action in actions:
        if action["action"] == "figure_size":
            looks.setdefault(action["figure"], {})["size"] = action["size"]
        elif action["action"] == "figure_place":
            looks.setdefault(action["figure"], {})["place"] = action["place"]
    slots = {image["figure"]: image for image in made.values() if image.get("slot")}
    for figure_id, action in chosen.items():
        choice = action["choice"]
        figure = updated.get(figure_id)
        if choice == "none" and figure is not None:
            # No picture: the figure is left off the page, and the figures check does not ask for it.
            updated[figure_id] = {**figure, "hidden": True}
            notes.append((figure_id, f"Figure {figure_id}: no picture, left off by the lecturer."))
            continue
        if figure is None and figure_id in slots:
            # The place for an AI picture on a creative slide has no picture of its own. With
            # "original" or "none" it stays empty; with "image" it gets the chosen picture.
            if choice in ("original", "none"):
                notes.append((figure_id, f"Figure {figure_id}: no picture on the slide."))
                continue
            figure = {"alt": slots[figure_id].get("alt") or "", "width": 1, "height": 1}
        if choice == "image":
            image = made.get(action.get("image") or "")
            if not figure or not image or image["figure"] != figure_id or load_image is None:
                raise EditError(f"There is no such new picture for figure {figure_id}.")
            if image.get("animated"):
                updated[figure_id] = _animation_on_page(figure, figure_id, image, made, load_image(image["image"]))
                notes.append((figure_id, f"Figure {figure_id} shown animated (made by code from "
                                         f"{'a new picture' if updated[figure_id].get('ai_image') else 'its picture'})."))
                continue
            png, width, height = images.clean_picture(load_image(image["image"]))
            base = {key: value for key, value in figure.items() if key not in ("diagram", "ai_image", "cut", "animated")}
            src = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            if image.get("cut"):
                # Cut from the slide by the lecturer (row 347): their own picture, checked by them.
                record = {"figure": figure_id, "slide": 0, "kind": "", "labels": "", **(figure.get("record") or {}),
                          "status": "kept", "seen": True, "reason": "the lecturer cut it from the slide"}
                updated[figure_id] = {**base, "src": src, "width": width, "height": height, "cut": image["image"],
                                      "record": record}
                notes.append((figure_id, f"Figure {figure_id} cut from the slide by the lecturer."))
                continue
            record = {"figure": figure_id, "slide": 0, "kind": "", "labels": "", **(figure.get("record") or {}),
                      "status": "image", "image_model": image["model"],
                      "reason": f"the lecturer chose a new picture made by {image['model']}"}
            updated[figure_id] = {**base, "src": src, "width": width, "height": height, "ai_image": True,
                                  "record": record}
            notes.append((figure_id, f"Figure {figure_id} shown as a new picture made by {image['model']} "
                                     "(AI generated, not checked)."))
            continue
        if figure and choice == "original" and not figure.get("diagram"):    # back from a new picture
            notes.append((figure_id, f"Figure {figure_id} shown as the original picture."))
            continue
        if not figure or not figure.get("diagram"):
            raise EditError(f"Figure {figure_id} was not rebuilt as a diagram, so it only has its picture.")
        if choice == "original":
            record = {**figure["record"], "status": "kept", "reason": "the lecturer kept the original picture"}
            updated[figure_id] = {**{key: value for key, value in figure.items() if key != "diagram"},
                                  "record": record}
            notes.append((figure_id, f"Figure {figure_id} shown as the original picture."))
        else:
            notes.append((figure_id, f"Figure {figure_id} shown as the rebuilt diagram."))
    if not include_drafts:
        for figure_id, figure in updated.items():
            if (figure.get("record") or {}).get("draft") and figure_id not in chosen:
                updated[figure_id] = {key: value for key, value in figure.items() if key not in ("diagram", "record")}
    # Crops and removed backgrounds change the picture on the page, crop first. Each belongs to one
    # version (the original or one new picture) and waits while another version is shown.
    cut, cleared = crops(actions), backgrounds(actions)
    for figure_id in sorted(set(cut) | set(cleared)):
        figure = updated.get(figure_id)
        # A rebuilt diagram with no room on a slide (fits_slide False) is shown as its picture, so the
        # picture takes the crop: it was skipped and the page kept the whole picture (EENG798S C2
        # slide 7, run e73dd14f7b4e, row 353).
        shown_as_diagram = figure is not None and figure.get("diagram") and figure.get("fits_slide") is not False
        if not figure or shown_as_diagram or figure.get("animated"):
            continue                        # an animation was made from the cropped picture already
        chosen_image = (chosen.get(figure_id, {}).get("image")
                        if figure.get("ai_image") or figure.get("cut") else None)
        shown = f"image:{chosen_image}" if chosen_image else "original"
        box, version = cut.get(figure_id, (FULL_BOX, ""))
        crop = box if version == shown and box != FULL_BOX else None
        clear = shown in cleared.get(figure_id, set())
        if not crop and not clear:
            continue
        png = base64.b64decode(figure["src"].split(",", 1)[1])
        try:
            png, width, height = edited_png(png, crop, clear)
        except background.NotFlat as error:
            raise EditError(str(error)) from None
        record = {**(figure.get("record") or {}), **({"cropped": crop} if crop else {}),
                  **({"background": "removed"} if clear else {})}
        updated[figure_id] = {**figure, "src": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
                              "width": width, "height": height, "record": record}
        if crop:
            notes.append((figure_id, f"Figure {figure_id} cropped by the lecturer."))
        if clear:
            notes.append((figure_id, f"Figure {figure_id}: background removed by the lecturer."))
    for figure_id, look in looks.items():
        figure = updated.get(figure_id)
        if figure is None:
            continue
        look = {key: value for key, value in look.items() if value not in ("large", "auto")}
        updated[figure_id] = {**{k: v for k, v in figure.items() if k not in ("size", "place")}, **look}
        if look:
            notes.append((figure_id, f"Figure {figure_id}: " + ", ".join(
                f"{key} {value}" for key, value in look.items()) + ", chosen by the lecturer."))
    return updated, notes


def edited_png(png: bytes, crop: list[float] | None, clear: bool) -> tuple[bytes, int, int]:
    """The picture with its flat background removed (when `clear`), then cropped (when `crop` is a box).

    The background comes off first, from the whole picture, where its edge really is background. Cropped
    first, a crop tight around a drawing left an edge that was mostly drawing, and removing the
    background was refused (CENG415 ch1 slide 15, row 188). The crop keeps the transparency."""
    width = height = 0
    if clear:
        png, width, height = background.remove(png)
    if crop:
        png, width, height = crop_png(png, crop)
    if not width:
        import pymupdf
        pixmap = pymupdf.Pixmap(png)
        width, height = pixmap.width, pixmap.height
    return png, width, height


def backgrounds(actions: list[dict]) -> dict[str, set[str]]:
    """{figure id: the versions whose background is removed}, from the lecturer's last choice for each."""
    found: dict[str, set[str]] = {}
    for action in actions:
        if action["action"] == "figure_background":
            versions = found.setdefault(action["figure"], set())
            if action["remove"]:
                versions.add(action["version"])
            else:
                versions.discard(action["version"])
    return found


FULL_BOX = [0.0, 0.0, 1.0, 1.0]


def crops(actions: list[dict]) -> dict[str, tuple[list[float], str]]:
    """{figure id: (box, version)}: the last crop of each figure. A crop of the whole picture takes it back."""
    found: dict[str, tuple[list[float], str]] = {}
    for action in actions:
        if action["action"] == "figure_crop":
            found[action["figure"]] = (list(action["box"]), action["version"])
    return found


def crop_png(png: bytes, box: list[float]) -> tuple[bytes, int, int]:
    """The part `box` ([left, top, right, bottom] as shares of the picture) of a PNG, its own pixels
    cut out unchanged: same resolution, and a transparent background stays transparent."""
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise EditError("The picture could not be read.")
    height, width = image.shape[:2]
    left, right = round(box[0] * width), round(box[2] * width)
    top, bottom = round(box[1] * height), round(box[3] * height)
    part = image[top:max(bottom, top + 1), left:max(right, left + 1)]
    ok, encoded = cv2.imencode(".png", part)
    if not ok:
        raise EditError("The picture could not be written.")
    return encoded.tobytes(), part.shape[1], part.shape[0]


def auto_background(run: dict, made: dict) -> list[dict]:
    """With "Remove the background of AI pictures" on: the edit that removes the background of the new
    picture `made` (a figure_image action), the same one the editor's Remove background writes, so the
    picture as made stays and Restore background brings it back. None when the setting is off or the
    picture has no flat background (the image model did not draw it on white)."""
    if not run["knobs"].get("picture_remove_background"):
        return []
    path = pipeline._run_dir(run["id"]) / IMAGES_DIR / made["image"]
    try:
        background.remove(path.read_bytes(), uneven=False)
    except (background.NotFlat, OSError):
        return []
    return [{"action": "figure_background", "repeat": made["repeat"], "at": made.get("at", ""),
             "figure": made["figure"], "version": f"image:{made['image']}", "remove": True, "auto": True}]


def _check_flat(run: dict, action: dict) -> None:
    """Refuse to remove the background of a picture that has no flat one (a photo), with the reason."""
    deck, slides, _, _ = _context(run)
    figure_id, version = action["figure"], action["version"]
    owner = next((item for slide in slides for item in slide.figures if item.id == figure_id), None)
    if owner is None:
        raise EditError(f"This run has no figure {figure_id}.")
    if version == "original":
        path = config.DECKS_DIR / deck.id / owner.file
    else:
        name = version[len("image:"):]
        if not name.startswith(f"{figure_id}_"):
            raise EditError("This picture is not a version of that figure.")
        path = pipeline._run_dir(run["id"]) / IMAGES_DIR / name
    if not path.exists():
        raise EditError("That picture was not found.")
    box, cropped = crops([a for a in run.get("edits") or [] if a["repeat"] == action["repeat"]]).get(
        figure_id, (FULL_BOX, ""))
    try:
        edited_png(path.read_bytes(), box if cropped == version and box != FULL_BOX else None, True)
    except background.NotFlat as error:
        raise EditError(str(error)) from None


def _not_a_chart(run: dict, figure_id: str, version: str) -> None:
    """Refuse to crop a chart PDF to Slides drew from the slide's numbers (an SVG): it has no pixels to cut,
    and a crop of it failed with "The picture could not be read"."""
    if version != "original":
        return
    _, slides, _, _ = _context(run)
    owner = next((item for slide in slides for item in slide.figures if item.id == figure_id), None)
    if owner is not None and str(owner.file or "").endswith(".svg"):
        raise EditError("This chart is drawn from the slide's numbers, so it can not be cropped. "
                        "Change its size or its place instead.")


def _crop_box(value) -> list[float]:
    """A crop box from the editor: four numbers from 0 to 1, left < right and top < bottom, keeping at
    least MIN_CROP of each side. Anything else is refused before the run is touched."""
    if not isinstance(value, list) or len(value) != 4 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise EditError("Give the crop as four numbers: left, top, right and bottom.")
    box = [round(min(1.0, max(0.0, float(v))), 4) for v in value]
    if box[2] - box[0] < MIN_CROP or box[3] - box[1] < MIN_CROP:
        raise EditError("The crop is too small. Keep at least a twentieth of the picture each way.")
    return box


# ----------------------------------------------------------- template mode
def template_numbers(selected: list[int], deleted: set[int], closing: bool = False) -> tuple[dict[int, int], int]:
    """({deck slide number: number shown in the footer}, total) once `deleted` are gone: the slides
    the lecturer chose for the run, numbered from 1 and closed up over the deleted ones. `closing`:
    the course's Thank you counts in the total (row 294)."""
    return pipeline.footer_numbers(selected, deleted, closing)


def template_spec(entry: dict, actions: list[dict]) -> dict | None:
    """A template slide's spec: what the model made, then every change accepted through a prompt
    and every text the lecturer changed, in order."""
    return edited_template(entry, actions)[0]


def edited_template(entry: dict, actions: list[dict]) -> tuple[dict | None, list[tuple[str, str]], list[str]]:
    """(spec, [(old text, new text)], names of the changed fields) of a template slide after `actions`."""
    spec = (entry.get("original") or entry).get("spec")
    pairs: list[tuple[str, str]] = []
    changed: list[str] = []
    for action in actions:
        if action.get("slide") != entry["slide"]:
            continue
        if action["action"] == "patch":
            spec = action["spec"]
        elif action["action"] == "text" and spec:
            try:
                spec, done = text_edits.apply(spec, action["fields"], saved=True)
            except text_edits.TextEditError as error:
                raise EditError(str(error)) from None
            pairs += [(old, new) for _, old, new in done]
            changed += [text_edits.label(path, str(spec.get("layout") or "")) + ("" if new else " (removed)")
                        for path, _, new in done]
        elif action["action"] == "add_line" and spec:
            try:
                spec = creative.add_to_spec(spec, action["text"])
            except ValueError as error:
                raise EditError(str(error)) from None
    return spec, pairs, list(dict.fromkeys(changed))


def image_loader(run: dict) -> Callable[[str], bytes]:
    folder = pipeline._run_dir(run["id"]) / IMAGES_DIR
    return lambda name: (folder / name).read_bytes()


# --------------------------------------------------------------- the edits
def with_places(run: dict, slides: list[SlideIR]) -> list[SlideIR]:
    """The slides with the picture places the lecturer added (run["picture_places"], row 248). Each is
    an AI picture place like a creative slot: empty until a picture made for it is chosen."""
    for place in run.get("picture_places") or []:
        slide = next((slide for slide in slides if slide.number == place["slide"]), None)
        if slide is not None and all(figure.id != place["figure"] for figure in slide.figures):
            slide.figures.append(_place_figure(place["figure"]))
    return slides


def _place_figure(figure_id: str) -> Figure:
    return Figure(id=figure_id, file=f"ai/{figure_id}.png", width=creative.SLOT_SIZE[0],
                  height=creative.SLOT_SIZE[1], slot=True)


def _placeholder() -> str:
    """A plain picture of the slot's size, standing in for the picture while the room is checked."""
    import io

    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", creative.SLOT_SIZE, (200, 200, 200)).save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _places_in(spec: dict, run: dict) -> dict:
    """A lecture plan with the picture places the lecturer added put in their sections (row 248)."""
    places = [place for place in run.get("picture_places") or [] if place.get("section")]
    if not places:
        return spec
    sections = []
    for section in spec.get("sections") or []:
        added = [p["figure"] for p in places if p["section"] == section.get("id")
                 and p["figure"] not in (section.get("figures") or [])]
        sections.append({**section, "figures": list(section.get("figures") or []) + added} if added else section)
    return {**spec, "sections": sections}


def _lesson_place(run: dict, number: int, figure_id: str, repeat: int, section_id: str) -> None:
    """add_place for a lecture: the screen (section) gets the picture. A page whose layout check
    passed must still pass with a plain picture there."""
    entry = next((e for e in run["results"] if e["repeat"] == repeat), None)
    original = (entry or {}).get("original", entry or {}).get("spec") if entry else None
    if not original:
        raise EditError("This lecture has no plan to add a picture to.")
    every = [action for action in run.get("edits") or [] if action["repeat"] == repeat]
    deck, slides, theme, sources = _context(run)
    actions = [action for action in every if action["action"] != "figure_image"]
    spec, kept, _ = lesson_state(original, slides, actions, run["knobs"]["text_match"])
    section = next((s for s in spec.get("sections") or [] if s.get("id") == section_id), None)
    if section is None or number not in (section.get("source_slides") or []):
        raise EditError(f"There is no screen {section_id} made from slide {number} to add a picture to.")
    if section.get("component") == "quiz":
        raise EditError("A quiz screen shows no picture.")
    current, _ = figure_choices(sources, every, run["knobs"]["show_original"], image_loader(run))
    owner = next(slide for slide in kept if slide.number == number)
    owner.figures.append(_place_figure(figure_id))
    current[figure_id] = {"src": _placeholder(), "alt": owner.title,
                          "width": creative.SLOT_SIZE[0], "height": creative.SLOT_SIZE[1]}
    spec = _places_in(spec, run)
    section = next(s for s in spec["sections"] if s.get("id") == section_id)
    section["figures"] = list(section.get("figures") or []) + [figure_id]
    before = next((c for c in entry.get("checks") or [] if c["name"] == "layout"), {})
    with LayoutChecker() as browser:
        outcome = lesson.evaluate(json.dumps(spec, ensure_ascii=False), kept, theme, run["knobs"], browser,
                                  False, current)
    layout = next((check for check in outcome["checks"] if check["name"] == "layout"), None)
    if not outcome.get("html") or (layout and layout["status"] == "fail" and before.get("status") != "fail"):
        why = (layout or {}).get("summary") or ""
        raise EditError(f"{TOO_CROWDED.replace('slide', 'screen')}: "
                        f"{why[0].lower() + why[1:] if why else 'it does not fit'}.")
    run["picture_places"] = list(run.get("picture_places") or []) + [
        {"slide": number, "figure": figure_id, "section": section_id}]


def add_place(run: dict, number: int, figure_id: str, repeat: int, section_id: str = "") -> None:
    """Gives slide `number` a place for a new AI picture, when a picture fits (row 248). The slide is
    built with a plain picture in that place and the layout check must pass: nothing overflows and
    the text stays at its least size or more. Otherwise the image model is never asked. On a lecture
    the place is on one screen, `section_id`."""
    if run["knobs"]["output_mode"] == "lesson":
        if not lesson.SECTION_ID.match(section_id or ""):
            raise EditError("Name the screen to add the picture to.")
        _lesson_place(run, number, figure_id, repeat, section_id)
        return
    if run["knobs"]["output_mode"] != "template":
        raise EditError("Raw HTML mode has no plan to add a picture to.")
    entry = next((e for e in run["results"] if e["slide"] == number and e["repeat"] == repeat
                  and not e.get("deleted")), None)
    if entry is None or not entry.get("spec"):
        raise EditError(f"There is no slide {number} to add a picture to.")
    if entry["spec"].get("layout") in NO_FIGURE_LAYOUTS:
        raise EditError("This slide is a cover or a quiz, which shows no picture. To add one, ask for "
                        "another layout in Change this slide.")
    deck, slides, theme, sources = _context(run)
    every = [action for action in run.get("edits") or [] if action["repeat"] == repeat]
    current, _ = figure_choices(sources, every, run["knobs"]["show_original"], image_loader(run))
    slide = next(slide for slide in slides if slide.number == number)
    slide.figures.append(_place_figure(figure_id))
    current[figure_id] = {"src": _placeholder(), "alt": slide.title,
                          "width": creative.SLOT_SIZE[0], "height": creative.SLOT_SIZE[1]}
    deleted = {a["slide"] for a in every if a["action"] == "delete_slide"}
    shown, total = template_numbers(run["slides"], deleted, bool(run["knobs"].get("thank_you")))
    with LayoutChecker() as browser:
        outcome = pipeline.evaluate(json.dumps(entry["spec"], ensure_ascii=False), slide, total, theme,
                                    run["knobs"], browser, False, current, shown=shown[number])
    layout = next((check for check in outcome["checks"] if check["name"] == "layout"), None)
    if not outcome.get("html") or (layout and layout["status"] == "fail"):
        why = (layout or {}).get("summary") or ""
        raise EditError(f"{TOO_CROWDED}: {why[0].lower() + why[1:] if why else 'it does not fit'}. "
                        "Shorten its text or split it first.")
    run["picture_places"] = list(run.get("picture_places") or []) + [{"slide": number, "figure": figure_id}]


def _context(run: dict, *, include_drafts: bool = False) -> tuple:
    deck = pipeline.load_deck(run["deck_id"])
    logo.mark(deck, run.get("logo_figures") or [])
    slides = with_places(run, [slide for slide in deck.slides if slide.number in run["slides"]])
    sources = figure_tools.sources(config.DECKS_DIR / deck.id, slides)
    chosen = {action["figure"]: action["choice"] for action in run.get("edits") or []
              if action["action"] == "figure" and action.get("repeat", 1) == 1}
    draft_records = [record for figure_id, record in (run.get("figure_drafts") or {}).items()
                     if record.get("status") == "rebuilt" and (include_drafts or chosen.get(figure_id) == "generated")]
    records = [*(run.get("diagrams") or []), *draft_records]
    if records:
        sources = diagrams.restore(sources, records, run["knobs"])
    return deck, slides, Theme(**run["theme"]), sources


def _snapshot(run: dict, entry: dict) -> None:
    """Saves a result's first version once, before it is built again."""
    if "original" in entry:
        return
    entry["original"] = {key: entry.get(key) for key in KEPT}
    folder = pipeline._run_dir(run["id"])
    name = f"s{entry['slide']}_r{entry['repeat']}"
    for suffix in (".html", ".png"):
        if (folder / f"{name}{suffix}").exists():
            shutil.copyfile(folder / f"{name}{suffix}", folder / f"{name}.original{suffix}")


def _restore(run: dict, entry: dict) -> None:
    """Puts a result back as the model left it, when no edit applies to it any more."""
    if "original" not in entry:
        return
    folder = pipeline._run_dir(run["id"])
    name = f"s{entry['slide']}_r{entry['repeat']}"
    for suffix in (".html", ".png"):
        if (folder / f"{name}.original{suffix}").exists():
            shutil.copyfile(folder / f"{name}.original{suffix}", folder / f"{name}{suffix}")
    entry.update(entry.pop("original"))
    entry.pop("edit_notes", None)
    entry["edited"] = False
    entry["deleted"] = False


def _store(run: dict, entry: dict, outcome: dict, notes: list[str]) -> None:
    folder = pipeline._run_dir(run["id"])
    name = f"s{entry['slide']}_r{entry['repeat']}"
    if outcome.get("html"):
        (folder / f"{name}.html").write_text(outcome["html"], encoding="utf-8")
        if run["knobs"]["output_mode"] == "lesson":
            # The editor's screen list reads the screens from here, not from the page (row 358).
            entry["screens"] = {"page": (folder / f"{name}.html").stat().st_mtime_ns,
                                "sections": screen_sections(outcome["html"])}
    if outcome.get("screenshot"):
        (folder / f"{name}.png").write_bytes(outcome["screenshot"])
    checks = outcome["checks"]
    entry.update(status="fail" if pipeline.fail_count(checks) else "pass", spec=outcome.get("spec"), checks=checks,
                 has_html=bool(outcome.get("html")), has_screenshot=bool(outcome.get("screenshot")),
                 scale=outcome.get("scale", 1.0),
                 text=pipeline.visible_text(outcome["html"]) if outcome.get("html") else "",
                 edited=True, deleted=False, edit_notes=notes)


def _apply_lesson(run: dict, entry: dict, actions: list[dict], slides: list[SlideIR], theme: Theme,
                  sources: dict, browser: LayoutChecker, figure_notes: list[tuple[str, str]]) -> None:
    if not actions:
        _restore(run, entry)
        return
    original = (entry.get("original") or entry).get("spec")
    if not original:
        raise EditError("This result has no plan to edit, since the model reply could not be read.")
    knobs = run["knobs"]
    spec, kept, notes = lesson_state(original, slides, actions, knobs["text_match"])
    spec = _places_in(spec, run)
    _snapshot(run, entry)
    outcome = lesson.evaluate(json.dumps(spec, ensure_ascii=False), kept, theme, knobs, browser, False, sources)
    changed = list(dict.fromkeys(f"{action['section']} {text_edits.label(path).lower()}"
                                 for action in actions if action["action"] == "text" for path in action["fields"]))
    if changed:
        outcome = {**outcome, "checks": text_edits.soften_layout(outcome["checks"])
                   + [text_edits.your_text_check(changed)]}
    _store(run, entry, outcome, notes + [note for _, note in figure_notes])


def _apply_template(run: dict, entries: list[dict], actions: list[dict], deck, slides: list[SlideIR], theme: Theme,
                    sources: dict, browser: LayoutChecker, figure_notes: list[tuple[str, str]],
                    only: set[int] | None = None) -> None:
    deleted = set()
    for action in actions:
        # An accepted check changes no slide (row 261). Here it was refused as a delete, so every edit
        # after an Accept anyway failed "can only delete a whole slide" (run 9db95dd785f7, row 331), as
        # in a lecture before row 275.
        if action["action"] in FIGURE_ACTIONS or action["action"] in ("leave_line", "accept_check", "slide_explain"):
            continue
        if action["action"] in ("patch", "text", "add_line", "explain_show"):
            if all(entry["slide"] != action["slide"] for entry in entries) or action["slide"] in deleted:
                raise EditError(f"Slide {action['slide']} is not in this run.")
            continue
        if action["action"] != "delete_slide":
            raise EditError("Template mode can only delete a whole slide.")
        if action["slide"] in deleted or all(entry["slide"] != action["slide"] for entry in entries):
            raise EditError(f"Slide {action['slide']} is not in this run.")
        deleted.add(action["slide"])
    shown, total = template_numbers(run["slides"], deleted, bool(run["knobs"].get("thank_you")))
    knobs = run["knobs"]
    by_number = {slide.number: slide for slide in slides}
    for entry in entries:
        if only is not None and entry["slide"] not in only:
            continue                        # the edit did not change this slide (row 255)
        if not actions:
            _restore(run, entry)
            continue
        if entry["slide"] in deleted:
            _snapshot(run, entry)
            entry.update(deleted=True, edited=True, edit_notes=[f"Slide {entry['slide']} deleted."])
            continue
        original, pairs, changed = edited_template(entry, actions)
        if not original:                    # nothing to build again, the slide had no usable reply
            continue
        shown_explanation = explanation_on(actions, entry["slide"])
        if shown_explanation:
            # Explain with an animation (explain_scene.py): the slide's figure and its parts, built one by one.
            made = next((a for a in actions if a["action"] == "slide_explain"
                         and a.get("plan_id") == shown_explanation.get("plan")), None)
            if made is not None:
                builds = made["builds"]
                original = {"layout": "explained", "title": original.get("title") or by_number[entry["slide"]].title,
                            "items": explain_scene.items_of(builds), "builds": builds,
                            "figures": [builds["figure"]] if builds.get("figure") else []}
        _snapshot(run, entry)
        # The slide keeps its deck number, which its figures belong to. Only the footer uses `number`.
        # Text the lecturer wrote is the source now, so the checks read the slide with it.
        slide, number = text_edits.edited_slide(by_number[entry["slide"]], pairs), shown[entry["slide"]]
        # Lines the lecturer added back to a creative slide are its source from now on.
        slide = creative.with_added(slide, creative.added_lines(actions, entry["slide"]))
        # The picture place of a creative slide is put there by code, and only on a layout that shows
        # figures (pipeline.evaluate). A cover saved with one before row 247 is read without it.
        places = {figure.id for figure in slide.figures if figure.slot}
        original = {**original, "figures": [f for f in original.get("figures") or [] if f not in places]}
        outcome = pipeline.evaluate(json.dumps(original, ensure_ascii=False), slide, total, theme, knobs, browser,
                                    False, sources, shown=number)
        outcome = (pipeline.auto_nest(outcome, slide, total, theme, knobs, browser, sources, number) or outcome)
        outcome = (pipeline.auto_fit(outcome, slide, total, theme, knobs, browser, sources, number) or outcome)
        if changed:
            outcome = {**outcome, "checks": text_edits.soften_layout(outcome["checks"])
                       + [text_edits.your_text_check(changed)]}
        own = [note for figure_id, note in figure_notes
               if figure_id in {figure.id for figure in by_number[entry["slide"]].figures}]
        prompted = [f"Changed through a prompt: {action['prompt']}" for action in actions
                    if action["action"] == "patch" and action["slide"] == entry["slide"]]
        prompted += [f"Text changed by you: {', '.join(changed)}"] if changed else []
        prompted += [f"Line added back by you: {text}" for text in creative.added_lines(actions, entry["slide"])]
        _store(run, entry, outcome, ([f"Shown as slide {shown[entry['slide']]} of {total} after "
                                      f"{len(deleted)} deleted slide(s)."] if deleted else []) + prompted + own)


def touched(run: dict, action: dict) -> set[int] | None:
    """The slides an edit can change, so only they are built and checked again (row 255): a picture's
    size, place, crop, background or version changes the slides that show it, a text edit its own
    slide. None for anything else (deleting a slide numbers every footer again): every slide."""
    if run["knobs"]["output_mode"] != "template":
        return None
    if action["action"] in FIGURE_ACTIONS:
        figure_id = action.get("figure")
        found = {entry["slide"] for entry in run["results"]
                 if figure_id in ((entry.get("spec") or {}).get("figures") or [])
                 or figure_id in (((entry.get("original") or {}).get("spec") or {}).get("figures") or [])}
        found |= {place["slide"] for place in run.get("picture_places") or [] if place["figure"] == figure_id}
        deck = pipeline.load_deck(run["deck_id"])
        found |= {slide.number for slide in deck.slides for figure in slide.figures if figure.id == figure_id}
        return found & set(run["slides"]) or None
    if action["action"] in ("text", "patch", "add_line", "explain_show") and isinstance(action.get("slide"), int):
        return {action["slide"]}
    return None


def _rebuild(run: dict, repeat: int, only: set[int] | None = None) -> None:
    """Builds every result of `repeat` again from its original version and the edits that apply.
    With `only`, slides mode builds just those slides; the others keep their pages and checks."""
    every = [action for action in run.get("edits") or [] if action["repeat"] == repeat]
    # A new picture only counts once it is chosen, so a run with only new pictures is as the model left it.
    actions = [action for action in every if action["action"] != "figure_image"]
    entries = [entry for entry in run["results"] if entry["repeat"] == repeat]
    if run["knobs"]["output_mode"] not in ("lesson", "template"):
        raise EditError("Raw HTML mode has no plan to edit. It is only the baseline.")
    deck, slides, theme, sources = _context(run)
    sources, figure_notes = figure_choices(sources, every, run["knobs"]["show_original"], image_loader(run))
    sources = explained_sources(run, sources, every)
    with LayoutChecker() as browser:
        if run["knobs"]["output_mode"] == "lesson":
            for entry in entries:
                _apply_lesson(run, entry, actions, slides, theme, sources, browser, figure_notes)
        else:
            _apply_template(run, entries, actions, deck, slides, theme, sources, browser, figure_notes, only)


def _load(run_id: str) -> dict:
    run = pipeline.get_run(run_id)
    if run is None:
        raise KeyError("Run not found")
    if run["status"] == "running":
        raise EditError("Wait for the run to finish before editing it.")
    return run


def add(run_id: str, action: dict) -> dict:
    """Adds one edit to a finished run and builds its pages again. Returns the run."""
    run = _load(run_id)
    if action.get("action") not in ACTIONS:
        raise EditError(f"Unknown edit {action.get('action')}.")
    clean = {"action": action["action"], "repeat": int(action.get("repeat") or 1),
             "at": datetime.now().isoformat(timespec="seconds")}
    if clean["action"] == "delete_question":
        if not lesson.SECTION_ID.match(str(action.get("section") or "")) or not str(action.get("question") or "").strip():
            raise EditError("Name the quiz screen and the question to delete.")
        clean.update(section=action["section"], question=str(action["question"]).strip()[:600])
    elif clean["action"] == "delete_section":
        if not lesson.SECTION_ID.match(str(action.get("section") or "")):
            raise EditError("Name the section to delete by its id, such as s3.")
        clean["section"] = action["section"]
    elif clean["action"] == "figure":
        if action.get("choice") not in FIGURE_CHOICES or not isinstance(action.get("figure"), str):
            raise EditError("Name the figure and choose original, generated or image.")
        clean.update(figure=action["figure"][:40], choice=action["choice"])
        if action["choice"] == "image":
            if not IMAGE_NAME.match(str(action.get("image") or "")):
                raise EditError("Name the new picture to show.")
            clean["image"] = action["image"]
    elif clean["action"] == "figure_image":
        made = _new_image(run, action, clean)
        run["edits"] = list(run.get("edits") or []) + [made] + auto_background(run, made)
        _save(run)                          # a new picture changes no page until it is chosen
        return run
    elif clean["action"] == "slide_explain":
        made = _explain(run, action, clean)
        run["edits"] = list(run.get("edits") or []) + [made]
        _save(run)                          # an explanation changes no page until it is shown
        return run
    elif clean["action"] == "explain_show":
        made = next((a for a in run.get("edits") or [] if a["action"] == "slide_explain"
                     and a.get("plan_id") == action.get("plan")), None)
        if made is None:
            raise EditError("There is no such explanation to show.")
        clean.update(slide=int(made["slide"]), plan=made["plan_id"])
    elif clean["action"] == "figure_animate":
        made = _animate(run, action, clean)
        run["edits"] = list(run.get("edits") or []) + [made]
        _save(run)                          # an animation changes no page until it is chosen
        return run
    elif clean["action"] == "figure_cut":
        made = _cut_from_slide(run, action, clean)
        run["edits"] = list(run.get("edits") or []) + [made]
        clean = {**clean, "action": "figure", "figure": made["figure"], "choice": "image", "image": made["image"]}
    elif clean["action"] == "figure_data":
        values = action.get("values")
        if not isinstance(action.get("figure"), str) or not isinstance(values, list) or len(values) > 6 \
                or any(not isinstance(row, list) or len(row) > 60 for row in values):
            raise EditError("Name the figure and give its numbers, one list per series.")
        clean.update(figure=action["figure"][:40], values=values)     # checked by chart_values() when built
    elif clean["action"] == "text":
        clean.update(_text_action(run, action, clean["repeat"]))
    elif clean["action"] == "accept_check":
        item, check = str(action.get("item") or ""), str(action.get("check") or "")
        if not ACCEPT_ITEM.match(item) or not CHECK_NAME.match(check):
            raise EditError("Name the slide or screen and the check to accept.")
        clean.update(item=item, check=check, accept=bool(action.get("accept", True)))
        run["edits"] = list(run.get("edits") or []) + [clean]
        _save(run)                          # an accepted check changes no page
        return run
    elif clean["action"] in ("add_line", "leave_line"):
        line = _open_line(run, action)
        clean.update(line=line["id"])
        if clean["action"] == "leave_line":
            run["edits"] = list(run.get("edits") or []) + [clean]
            _save(run)                      # leaving a line out changes no page
            return run
        number = int(action.get("slide") or 0)
        if not any(e["slide"] == number and e["repeat"] == clean["repeat"] and not e.get("deleted")
                   for e in run["results"]):
            raise EditError(f"There is no slide {number} to add the line to.")
        clean.update(slide=number, text=line["text"])
    elif clean["action"] in ("figure_size", "figure_place"):
        key, allowed = (("size", FIGURE_SIZES) if clean["action"] == "figure_size" else ("place", FIGURE_PLACES))
        if not isinstance(action.get("figure"), str) or action.get(key) not in allowed:
            raise EditError(f"Name the figure and its {key}: {', '.join(allowed)}.")
        clean.update(figure=action["figure"][:40], **{key: action[key]})
    elif clean["action"] == "figure_check":
        if not isinstance(action.get("figure"), str):
            raise EditError("Name the figure you checked.")
        clean["figure"] = action["figure"][:40]
    elif clean["action"] == "figure_crop":
        if not isinstance(action.get("figure"), str) or not CROP_VERSION.match(str(action.get("version") or "")):
            raise EditError("Name the figure and the picture to crop: the original or one new picture.")
        clean.update(figure=action["figure"][:40], version=action["version"], box=_crop_box(action.get("box")))
        _not_a_chart(run, clean["figure"], clean["version"])
    elif clean["action"] == "figure_background":
        if not isinstance(action.get("figure"), str) or not CROP_VERSION.match(str(action.get("version") or ""))                 or not isinstance(action.get("remove"), bool):
            raise EditError("Name the figure, the picture, and whether its background is removed.")
        clean.update(figure=action["figure"][:40], version=action["version"], remove=action["remove"])
        _not_a_chart(run, clean["figure"], clean["version"])
        if clean["remove"]:
            _check_flat(run, clean)          # refused here with its reason, before anything is written
    else:
        clean["slide"] = int(action.get("slide") or 0)
    run["edits"] = list(run.get("edits") or []) + [clean]
    _rebuild(run, clean["repeat"], touched(run, clean))   # an EditError is raised before anything is written
    _save(run)
    return run


def _open_line(run: dict, action: dict) -> dict:
    """The line of a creative run that add_line or leave_line is about: on no slide, not decided yet."""
    if not run.get("creative"):
        raise EditError("Only creative slides have lines on no slide.")
    line_id = str(action.get("line") or "")
    line = creative.line_text(run, line_id) if LINE_ID.match(line_id) else None
    if line is None:
        raise EditError(f"The deck has no line {line_id[:12]}.")
    if line.get("new") or line_id in creative.resolved(run.get("edits") or []):
        raise EditError("This line is already on a slide or was left out.")
    return line


def _text_target(run: dict, action: dict, repeat: int) -> tuple[dict, dict]:
    """(spec or section the text edit changes, the target fields of the action)."""
    every = [a for a in run.get("edits") or [] if a["repeat"] == repeat]
    entries = [entry for entry in run["results"] if entry["repeat"] == repeat]
    if run["knobs"]["output_mode"] == "lesson":
        section_id = str(action.get("section") or "")
        if section_id == LESSON_TITLE and entries:
            original = (entries[0].get("original") or entries[0]).get("spec")
            if not original:
                raise EditError("This result has no plan to edit, since the model reply could not be read.")
            _, slides, _, _ = _context(run)
            spec, _, _ = lesson_state(original, slides, every, run["knobs"]["text_match"])
            return {field: str(spec.get(field) or "") for field in TITLE_FIELDS}, {"section": LESSON_TITLE}
        if not lesson.SECTION_ID.match(section_id) or not entries:
            raise EditError("Name the section whose text you change, such as s3.")
        original = (entries[0].get("original") or entries[0]).get("spec")
        if not original:
            raise EditError("This result has no plan to edit, since the model reply could not be read.")
        _, slides, _, _ = _context(run)
        spec, _, _ = lesson_state(original, slides, every, run["knobs"]["text_match"])
        section = next((s for s in spec["sections"] if s["id"] == section_id), None)
        if section is None:
            raise EditError(f"The lesson has no section {section_id}.")
        return section, {"section": section_id}
    number = int(action.get("slide") or 0)
    entry = next((e for e in entries if e["slide"] == number and not e.get("deleted")), None)
    spec = edited_template(entry, every)[0] if entry else None
    if not spec:
        raise EditError(f"Slide {number} has no text to edit.")
    return spec, {"slide": number}


def _text_action(run: dict, action: dict, repeat: int) -> dict:
    """The fields a text edit changes, with the text each one had, so the editor can show it."""
    target, where = _text_target(run, action, repeat)
    _not_changed_since(target, action.get("was"))
    try:
        edited, done = text_edits.apply(target, action.get("fields"))
    except text_edits.TextEditError as error:
        raise EditError(str(error)) from None
    if not done:
        raise EditError("No text changed.")
    if any(not new for _, _, new in done) and where.get("section") != LESSON_TITLE:
        _still_works(target, edited, where)
    return {**where, "fields": {path: new for path, _, new in done}, "old": {path: old for path, old, _ in done}}


class ChangedElsewhere(EditError):
    """The text was changed somewhere else (another tab) after the editor showed it."""


def _not_changed_since(target: dict, was: object) -> None:
    """`was` is {path: the text the editor showed}. Two tabs saved the same bullet 11 seconds apart and
    the later one replaced the first without a word (FAILURE_TESTS case 35, row 364): a text that
    changed since it was shown is not saved over."""
    if not isinstance(was, dict):
        return
    for path, shown in was.items():
        try:
            current = text_edits.get(target, str(path))
        except (KeyError, IndexError, TypeError, ValueError):
            current = None
        now = " ".join(str(current or "").split())
        if now != " ".join(str(shown or "").split()):
            raise ChangedElsewhere(
                "This text was changed in another tab or window after you opened it"
                + (f'; it now reads "{now[:80]}{"..." if len(now) > 80 else ""}"' if now else "")
                + ". Reload the page to see the latest version, then make your change again.")


def _still_works(before: dict, edited: dict, where: dict) -> None:
    """A removal must leave what the layout needs, such as two steps or two cards (row 286)."""
    from .schemas import SlideSpec

    def problems(spec: dict) -> list[str]:
        try:
            if "section" in where:
                return lesson.Section.model_validate(spec).problems(1, [str(spec.get("component"))])
            return SlideSpec.model_validate(spec).problems([str(spec.get("layout"))])
        except ValidationError:
            return ["what is left is not a complete page"]

    # Removing the last text leaves only the title, which the lecturer may want (a slide kept for its
    # picture, or to fill in later): what the layout needs no longer applies.
    if text_edits.only_title(edited):
        return
    issues = [issue for issue in problems(edited) if issue not in problems(before)]
    if issues:
        reason = issues[0].split(": ", 1)[-1].split(". ")[0].rstrip(".")
        raise EditError(f"That can not be removed, because the layout would break: {reason}.")


def text_fits(run_id: str, action: dict) -> dict:
    """Would the page fit with these texts? Builds only that slide (or the lesson) with the change,
    in the browser, and saves nothing. {"fits", "shrunk", "summary"}."""
    from .checks import has_overflow
    run = _load(run_id)
    repeat = int(action.get("repeat") or 1)
    clean = {"action": "text", "repeat": repeat, **_text_action(run, action, repeat)}
    every = [a for a in run.get("edits") or [] if a["repeat"] == repeat] + [clean]
    deck, slides, theme, sources = _context(run)
    sources, _ = figure_choices(sources, every, run["knobs"]["show_original"], image_loader(run))
    knobs = run["knobs"]
    with LayoutChecker() as browser:
        if knobs["output_mode"] == "lesson":
            entry = next(e for e in run["results"] if e["repeat"] == repeat)
            spec, kept, _ = lesson_state((entry.get("original") or entry)["spec"], slides, every, knobs["text_match"])
            outcome = lesson.evaluate(json.dumps(spec, ensure_ascii=False), kept, theme, knobs, browser, False,
                                      sources)
        else:
            entry = next(e for e in run["results"] if e["repeat"] == repeat and e["slide"] == clean["slide"])
            spec, pairs, _ = edited_template(entry, every)
            deleted = {a["slide"] for a in every if a["action"] == "delete_slide"}
            shown, total = template_numbers(run["slides"], deleted, bool(run["knobs"].get("thank_you")))
            slide = text_edits.edited_slide(next(s for s in slides if s.number == clean["slide"]), pairs)
            number = shown[clean["slide"]]
            outcome = pipeline.evaluate(json.dumps(spec, ensure_ascii=False), slide, total, theme, knobs, browser,
                                        False, sources, shown=number)
            outcome = pipeline.auto_fit(outcome, slide, total, theme, knobs, browser, sources, number) or outcome
    layout = next((check for check in outcome["checks"] if check["name"] == "layout"), None)
    if layout is None or layout["status"] == "skipped":
        return {"fits": True, "shrunk": False, "summary": "The layout could not be measured here."}
    return {"fits": not has_overflow(layout), "shrunk": float(outcome.get("scale") or 1.0) < 1.0,
            "summary": str(layout.get("summary") or "")}


def _new_image(run: dict, action: dict, clean: dict) -> dict:
    """Asks the image model for one new picture of a figure, from the prompt and the original picture,
    and keeps it in the run folder. The action records the prompt, the model and the cost."""
    figure_id = str(action.get("figure") or "")[:20]
    deck, slides, _, sources = _context(run)
    current, _ = figure_choices(sources, [a for a in run.get("edits") or []
                                          if a["repeat"] == clean["repeat"] and a["action"] == "figure_data"])
    figure = current.get(figure_id)
    slot = next((item for slide in slides for item in slide.figures if item.id == figure_id and item.slot), None)
    place = NEW_PLACE.match(figure_id)
    if not figure and slot is None and place:
        # A slide with no picture place gets one first, when a picture fits (row 248).
        add_place(run, int(place.group(1)), figure_id, clean["repeat"], str(action.get("section") or ""))
        deck, slides, _, sources = _context(run)
        slot = next(item for slide in slides for item in slide.figures if item.id == figure_id)
    if (not figure and slot is None) or not figure_id.isalnum():
        raise EditError(f"This run has no figure {figure_id}.")
    if figure and not can_have_image(figure):
        raise EditError(f"Figure {figure_id} is a rebuilt chart, equation or plot. A new picture is offered for "
                        "pictures and flow diagrams only.")
    owner = next(slide for slide in slides for item in slide.figures if item.id == figure_id)
    try:
        provider = config.get_provider(str(action.get("provider") or ""))
    except KeyError as error:
        raise EditError(str(error.args[0])) from None
    prompt = (str(action.get("prompt") or "") or (creative.picture_prompt(run, figure_id) if slot else "")
              or images.default_prompt(owner.title))
    # A creative slot has no original: its picture is made from the prompt alone.
    original = None if slot else (config.DECKS_DIR / deck.id /
                                  next(item.file for item in owner.figures if item.id == figure_id)).read_bytes()
    clear = bool(run["knobs"].get("picture_remove_background"))
    try:
        result = images.generate(provider, str(action.get("model") or ""), images.plain_background(prompt, clear),
                                 original)
    except LLMError as error:
        raise EditError(str(error)) from None
    name = f"{figure_id}_{uuid.uuid4().hex[:8]}.png"
    folder = pipeline._run_dir(run["id"]) / IMAGES_DIR
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(result.png)
    return {**clean, "figure": figure_id, "image": name, "prompt": result.sent["prompt"], "provider": provider["id"],
            "model": result.sent["model"], "width": result.width, "height": result.height, "cost": result.cost,
            "latency": result.latency, **({"slot": True, "alt": owner.title} if slot else {})}


def _animation_on_page(figure: dict, figure_id: str, image: dict, made: dict, gif: bytes) -> dict:
    """The figure on the page as its animation: the GIF as it was made (its frames are kept, never redrawn
    as one PNG). It is the lecturer's own picture moving, unless it moves an AI picture."""
    if not animate.is_animation(gif):
        raise EditError(f"The animation of figure {figure_id} could not be read. Animate it again.")
    source = str(image.get("source") or "original")
    moved = made.get(source[6:]) if source.startswith("image:") else None
    # An explanation was planned by the model: it is marked as AI like a new picture.
    ai = bool(moved and not moved.get("cut")) or bool(image.get("explain"))
    base = {key: value for key, value in figure.items() if key not in ("diagram", "ai_image", "cut", "animated")}
    record = {"figure": figure_id, "slide": 0, "kind": "", "labels": "", **(figure.get("record") or {}),
              "status": "image" if ai else "kept", "seen": True,
              "reason": "the lecturer chose an animation made by code"}
    if ai:
        record["image_model"] = str((moved or image).get("model") or "")
        if image.get("explain"):
            record["reason"] = "the lecturer chose an explanation planned by the model from the slide and drawn by code"
    return {**base, "src": "data:image/gif;base64," + base64.b64encode(gif).decode("ascii"),
            "width": int(image.get("width") or figure.get("width") or 1),
            "height": int(image.get("height") or figure.get("height") or 1),
            "animated": image["image"], **({"ai_image": True} if ai else {}), "record": record}


def explanation_on(actions: list[dict], slide: int) -> dict | None:
    """The explanation shown on `slide` (the last explain_show for it), or None."""
    return next((a for a in reversed(actions) if a["action"] == "explain_show" and a.get("slide") == slide), None)


def explained_sources(run: dict, sources: dict, every: list[dict]) -> dict:
    """The figures of slides shown as their explanation: the explanation's GIF in the figure's place."""
    shows = {a["slide"]: a for a in every if a["action"] == "explain_show"}
    if not shows:
        return sources
    made = {a["image"]: a for a in every if a["action"] == "figure_image"}
    load = image_loader(run)
    updated = dict(sources)
    for show in shows.values():
        image = made.get(show.get("image") or "")        # timed builds (explain_scene) have no GIF
        if image is None:
            continue
        base = updated.get(show["figure"]) or {"alt": "", "width": 1, "height": 1}
        base = {key: value for key, value in base.items() if key not in ("diagram", "hidden")}
        updated[show["figure"]] = _animation_on_page(base, show["figure"], image, made, load(image["image"]))
    return updated


def _explain(run: dict, action: dict, clean: dict) -> dict:
    """slide_explain: the explanation of slide `slide` as timed builds (explain_scene.py): its figure, its
    points and equations appearing one by one, circles on the figure's labels. Made by code, no model call.
    Returns the edit that keeps the plan; explain_show puts it on the slide."""
    if run["knobs"].get("output_mode") != "template":
        raise EditError("Explain with an animation works on slides for now, not on lectures.")
    number = int(action.get("slide") or 0)
    deck, slides, theme, sources = _context(run)
    slide = next((s for s in slides if s.number == number), None)
    if slide is None:
        raise EditError(f"There is no slide {number}.")
    provider = config.get_provider(run["provider"])
    ask = None
    if provider["type"] != "mock":
        def ask(system: str, user: str, context: dict):
            # The run's model plans the illustration with the slides before and after (explain_scene.SYSTEM).
            return pipeline.call_llm(provider, run["model"], system, user, [], run["knobs"], context)
    shown = shown_lines(run, number, int(action.get("repeat") or 1))
    if action.get("style") == "illustrate":
        builds = _illustrate(deck, slide, ask, shown)
    else:
        builds = explain_scene.plan(deck, slide, ask, shown)
    if builds["figure"] and builds["figure"] not in sources:
        builds["figure"] = ""                      # a figure with no picture on this run is not shown
    if not builds["parts"] and not builds.get("shapes"):
        raise EditError("This slide has no points or equations to build one by one.")
    tokens_in, tokens_out = builds.get("input_tokens", 0), builds.get("output_tokens", 0)
    cost = pipeline.cost_fields(provider, run["model"], tokens_in, tokens_out, 0)["cost"] if tokens_in else 0.0
    return {**clean, "action": "slide_explain", "slide": number, "explain": True, "plan_id": uuid.uuid4().hex[:12],
            "builds": builds, "style": "illustrate" if action.get("style") == "illustrate" else "transform",
            "cost": cost or 0.0, "model": run["model"] if tokens_in else "",
            "input_tokens": tokens_in, "output_tokens": tokens_out}


def shown_lines(run: dict, number: int, repeat: int = 1) -> list[str]:
    """The lines of slide `number` as the lecturer sees it in the editor: the lead, each point and its sub points of
    its checked spec (the original version, before an explanation took its place). Empty when the run has none."""
    entry = next((e for e in run.get("results") or [] if e.get("slide") == number and e.get("repeat", 1) == repeat), None)
    if entry is None:
        return []
    spec = ((entry.get("original") or {}).get("spec") or entry.get("spec") or {})
    if spec.get("layout") == "explained":
        return []
    lines = [spec["text"]] if isinstance(spec.get("text"), str) and spec.get("text", "").strip() else []
    for item in spec.get("items") or []:
        text = item.get("text") if isinstance(item, dict) else item
        if isinstance(text, str) and text.strip():
            lines.append(text)
        for sub in (item.get("sub") or []) if isinstance(item, dict) else []:
            if isinstance(sub, str) and sub.strip():
                lines.append(sub)
    for row in spec.get("rows") or []:
        if isinstance(row, list):
            lines.append(" | ".join(str(cell) for cell in row))
    return lines


def _illustrate(deck, slide, ask, shown: list[str] | None = None) -> dict:
    """Explain with an animation (explain_drawing.py): the model's drawing of the slide's concept (a decision
    tree, a network, a flow chart) built step by step, the slide's own points beside it at the same pace."""
    from . import explain_drawing

    if ask is None:
        raise EditError("Explain with an animation needs a model: the mock provider can not draw.")
    builds = explain_scene.plan(deck, slide, None, shown)   # the slide's points, every line kept
    try:
        made = explain_drawing.plan(deck, slide, ask, shown)
    except ValueError as error:
        raise EditError(str(error)) from error
    drawing = made["drawing"]
    parts = builds["parts"]
    pace = max(0.6, (drawing["seconds"] - 1.5) / max(1, len(parts)))
    for k, part in enumerate(parts):
        part["at"], part["rings"] = round(explain_scene.FIRST_AT + k * pace, 2), []
    builds.update(drawing=drawing, labels=made["labels"], findings=made["findings"], illustration="drawing",
                  seconds=round(max(drawing["seconds"], (parts[-1]["at"] + 1.5) if parts else 0), 2),
                  builds=len(drawing["nodes"]) + len(drawing["edges"]) + len(parts),
                  input_tokens=made["input_tokens"], output_tokens=made["output_tokens"])
    return builds


def _explain_gif(run: dict, action: dict, clean: dict) -> dict:
    """The earlier Explain with an animation: a GIF drawn by the Remotion kit (explain.py). Kept for reference;
    the editor uses _explain (timed builds) since 29 November 2026."""
    from . import explain

    number = int(action.get("slide") or 0)
    deck, slides, theme, sources = _context(run)
    slide = next((s for s in slides if s.number == number), None)
    if slide is None:
        raise EditError(f"There is no slide {number}.")
    figure = next((f for f in slide.figures if not f.slot and f.id in sources), None)
    place = None
    if figure is not None:
        figure_id = figure.id
    else:
        figure_id = next((f.id for f in slide.figures if f.slot), "") or f"s{number}a1"
        place = figure_id
        if not any(f.id == figure_id for f in slide.figures):
            add_place(run, number, figure_id, clean["repeat"])
    try:
        made = explain.make(run, slide, deck, theme, figure_id, pipeline._run_dir(run["id"]) / IMAGES_DIR)
    except explain.ExplainError as error:
        raise EditError(str(error)) from None
    return {**clean, "action": "figure_image", "figure": figure_id, "image": made["image"], "animated": True, "explain": True,
            "source": "explanation", "model": made["model"], "width": 960, "height": 540, "cost": made["cost"],
            "input_tokens": made["input_tokens"], "output_tokens": made["output_tokens"], "visual": made["visual"],
            "search": made["run"], "status": made["status"], "findings": made["findings"], "seconds": made["seconds"],
            **({"slot": True, "alt": slide.title} if place else {})}


def _animate(run: dict, action: dict, clean: dict) -> dict:
    """figure_animate: a looping GIF of one picture of a figure (the original or one new picture, with the
    lecturer's crop and removed background), made by code in the theme's accent colour. Returns the
    figure_image edit that keeps it. No model is called."""
    figure_id = str(action.get("figure") or "")[:40]
    version = str(action.get("version") or "original")
    if not CROP_VERSION.match(version):
        raise EditError("Name the picture to animate: the original or one new picture.")
    deck, slides, theme, sources = _context(run)
    owner = next((slide for slide in slides for item in slide.figures if item.id == figure_id), None)
    figure = next((item for item in owner.figures if item.id == figure_id), None) if owner else None
    if figure is None or not figure_id.isalnum():
        raise EditError(f"This run has no figure {figure_id}.")
    actions = [a for a in run.get("edits") or [] if a.get("repeat", 1) == clean["repeat"]]
    if version == "original":
        if figure.slot:
            raise EditError("This place has no picture of its own to animate. Choose a new picture first.")
        png = (config.DECKS_DIR / deck.id / figure.file).read_bytes()
    else:
        name = version[6:]
        made = next((a for a in actions if a.get("action") == "figure_image" and a.get("image") == name
                     and a.get("figure") == figure_id), None)
        path = pipeline._run_dir(run["id"]) / IMAGES_DIR / name
        if made is None or made.get("animated") or not path.exists():
            raise EditError("There is no such picture of this figure to animate.")
        png = path.read_bytes()
    box, cropped = crops(actions).get(figure_id, (FULL_BOX, ""))
    clear = version in backgrounds(actions).get(figure_id, set())
    crop = box if cropped == version and box != FULL_BOX else None
    if crop or clear:
        try:
            png, _, _ = edited_png(png, crop, clear)
        except background.NotFlat as error:
            raise EditError(str(error)) from None
    try:
        made_gif = animate.animate(png, theme.accent, theme.background)
    except animate.AnimateError as error:
        raise EditError(str(error)) from None
    name = f"{figure_id}_{uuid.uuid4().hex[:8]}.gif"
    folder = pipeline._run_dir(run["id"]) / IMAGES_DIR
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(made_gif.gif)
    return {**clean, "action": "figure_image", "figure": figure_id, "image": name, "animated": True,
            "source": version, "model": ANIMATE_MODEL, "width": made_gif.width, "height": made_gif.height,
            "cost": 0.0, "mode": made_gif.mode, "parts": made_gif.parts, "seconds": made_gif.seconds}


def _cut_from_slide(run: dict, action: dict, clean: dict) -> dict:
    """figure_cut: the part `box` ([left, top, right, bottom] as shares of the slide) of the original
    slide's page, drawn from the deck's PDF as it is (its text too), saved as a new picture of the figure.
    Returns the figure_image edit that keeps it. A creative slide or a picture place has no slide part."""
    import pymupdf

    figure_id = str(action.get("figure") or "")[:40]
    box = _crop_box(action.get("box"))
    if run.get("creative"):
        raise EditError("Creative slides keep only the text of your slides, so nothing is cut from them.")
    deck, slides, _, _ = _context(run)
    owner = next((slide for slide in slides for item in slide.figures if item.id == figure_id), None)
    figure = next((item for item in owner.figures if item.id == figure_id), None) if owner else None
    if figure is None or figure.slot or NEW_PLACE.match(figure_id) or not figure_id.isalnum():
        raise EditError(f"Figure {figure_id} has no original slide to cut from.")
    pdf, source_number = diagrams.original_page(run, config.DECKS_DIR / deck.id, owner.number)
    index = source_number - 1
    if index < 0 or not pdf.exists():
        raise EditError("The original slide was not found.")
    with pymupdf.open(pdf) as doc:
        if index >= doc.page_count:
            raise EditError("The original slide was not found.")
        page = doc[index]
        whole = page.rect
        area = pymupdf.Rect(whole.x0 + box[0] * whole.width, whole.y0 + box[1] * whole.height,
                            whole.x0 + box[2] * whole.width, whole.y0 + box[3] * whole.height)
        zoom = max(1.0, min(4.0, (figure_tools.MAX_WIDTH_PX - 1) / area.width))
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=area, alpha=False)
        png, width, height = pixmap.tobytes("png"), pixmap.width, pixmap.height
    name = f"{figure_id}_{uuid.uuid4().hex[:8]}.png"
    folder = pipeline._run_dir(run["id"]) / IMAGES_DIR
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(png)
    return {**clean, "action": "figure_image", "figure": figure_id, "image": name, "cut": True, "box": box,
            "model": CUT_MODEL, "width": width, "height": height, "cost": 0.0}


def redraw_figure(run_id: str, figure_id: str) -> tuple[dict, dict]:
    """Make a review draft for an existing recovered chart or calculation."""
    from . import figure_vision, llm

    run = _load(run_id)
    deck, slides, _, sources = _context(run, include_drafts=True)
    slide = next((item for item in slides if any(f.id == figure_id for f in item.figures)), None)
    figure = next((f for f in slide.figures if f.id == figure_id), None) if slide else None
    if not figure or figure.vision_kind not in diagrams.REDRAW_KINDS:
        raise EditError("Choose a recovered chart or calculation to redraw.")
    if (sources.get(figure_id) or {}).get("diagram"):
        raise EditError("This figure already has a diagram you can preview.")
    deck_dir = config.DECKS_DIR / deck.id
    pdf, page_number = diagrams.original_page(run, deck_dir, slide.number)
    reference = figure_vision.redraw_reference(pdf, page_number, figure)
    if reference is None:
        raise EditError("The original PDF page was unavailable for the redraw.")
    pictures, printed = reference
    knobs = {**run["knobs"], "diagram_kinds": diagrams.REDRAW_KINDS[figure.vision_kind],
             "unverified_diagrams": "show", "temperature": 0.1}
    provider = config.get_provider(run["provider"])
    model = run["model"]

    def call(system, user, images, context):
        user += (" The first image is the full figure area, including its visible labels. "
                 "The second image is the original PDF page for context. "
                 "Copy every series, label, value or complete equation in the first image. "
                 "If any trace, operator or value is uncertain, return keep.")
        return llm.call_llm(provider, model, system, user, images, knobs, context)

    result, = diagrams.rebuild([slide.model_copy(update={"figures": [figure]})], dict(sources),
                               provider, model, knobs, deck_dir, call,
                               references={figure_id: pictures}, source_texts={figure_id: printed})
    if result["status"] == "rebuilt":
        # Text checks alone cannot prove that equation structure or all chart samples agree.
        result.update(draft=True, labels="unverified")
    run.setdefault("figure_drafts", {})[figure_id] = result
    _save(run)
    return run, {**result, "model": model, **pipeline.cost_fields(
        provider, model, result["input_tokens"], result["output_tokens"], 1)}


def undo(run_id: str, repeat: int) -> dict:
    """Takes back the last edit of `repeat` and builds its pages again."""
    run = _load(run_id)
    edits = list(run.get("edits") or [])
    last = next((index for index in range(len(edits) - 1, -1, -1) if edits[index]["repeat"] == repeat), None)
    if last is None:
        raise EditError("There is no edit to undo.")
    run["edits"] = edits[:last] + edits[last + 1:]
    if edits[last]["action"] not in ("figure_image", "leave_line", "accept_check", "slide_explain"):   # none changed a page
        _rebuild(run, repeat, touched(run, edits[last]))
    _save(run)
    return run


def _save(run: dict) -> None:
    with pipeline._LOCK:
        if run["id"] in pipeline.RUNS:
            pipeline.RUNS[run["id"]] = run
    pipeline._save(run)
