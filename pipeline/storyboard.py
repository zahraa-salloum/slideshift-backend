"""The storyboard director (row R47): the model plans each scene as a template, code draws it.

The hand made C3 preview was clear because each scene had one idea, a visual metaphor that argues
the point ("static code" a terminal on a straight track, "agents" a robot on an adaptive one), a few
big objects and two or three word labels that change with the voice. This module asks a model for
exactly that, per beat, in a small vocabulary, and draws it with fixed templates:

    transform  A becomes B (an arrow, B's label may change with the voice)
    compare    two sides with their points
    timeline   numbered steps, "You are here"
    anatomy    a picture with its parts named, each pointed at
    picture    a picture with the camera moving to a region, the book's points beside it

Objects are an icon (Tabler, named from a shortlist), a book figure of the section, or an AI image
described in one line. Every label, note and point is checked against the book: a label's words
must be in the section's slides, a note or point must be covered by them, else code drops it or
uses the section heading. What fails is drawn as before. The model never writes colours, positions
or code.
"""
from __future__ import annotations

import hashlib
import json

from . import icons, illustrated_video, images, replies, video_render, video_visuals
from .checks.lesson_text import Source
from .checks.narration import spoken
from .checks.text_source import tokens
from .video_director import REGIONS

TEMPLATES = {"transform", "compare", "timeline", "anatomy", "picture"}
CORE_ICONS = ["robot", "user", "users", "brain", "book", "books", "school", "code", "terminal-2", "database",
              "cloud", "settings", "bulb", "target", "chart-line", "flask", "atom", "heart", "world", "clock",
              "lock", "search", "message", "rocket", "file-text", "folder", "device-desktop", "cpu", "network",
              "tools", "route", "puzzle", "list-check", "arrows-shuffle", "scale", "microscope", "building"]
MAX_LABEL_WORDS = 4
MAX_NOTE_WORDS = 20
MAX_STEPS = 7

SYSTEM_STORYBOARD = """You are the storyboard director of an animated explainer video for university students.
The lesson and its narration are written and checked. For each beat you plan one scene that makes its
idea clear and obvious at a glance, the way a good explainer video does.

Rules of a good scene:
- One idea per scene, with a short title.
- A visual metaphor that argues the point, not decoration. "From static code to intelligent agents" is a
  code icon becoming a robot icon; "where are we in the course" is a timeline with the current step marked.
- Use the assigned section anchor in every beat of that section. Show it in picture or anatomy, or on
  one side of a compare scene. Icons are small helpers. Never replace an assigned picture with icons.
- Transform means a real change from one state to another. A list of related objects is not a transform.
- Compare must give at least one useful point on both sides.
- A few big objects. Labels of two to four words, copied from the book text given for that beat.
- Things appear when the voice says them: give "at", a few words of the narration where each one comes in.

Templates (choose the one that fits the idea; every text field is copied from the book text of the beat):
- transform: {"template": "transform", "title": "...", "a": {OBJ, "label": "...", "note": "...", "at": "..."},
  "b": {OBJ, "label": "...", "note": "...", "at": "...", "cycle": [{"label": "...", "at": "..."}]}}
  A becomes, leads to or is replaced by B. "cycle": more labels for B that replace each other as the voice names them.
- compare: {"template": "compare", "title": "...", "left": {OBJ, "label": "...", "points": ["...", "..."], "at": "..."},
  "right": {...}} Two things set side by side, at most three short points each.
- timeline: {"template": "timeline", "title": "...", "steps": ["...", "..."], "here": <index or null>, "at": "..."}
  An order of steps, stages, chapters or events (at most seven). "here" marks the current one.
- anatomy: {"template": "anatomy", "title": "...", "subject": OBJ, "labels": [{"text": "...", "region": "...", "at": "..."}]}
  One picture whose parts the narration names (at most four labels), each pointing to a region of the picture.
- picture: {"template": "picture", "title": "...", "subject": OBJ, "focus": "<region>"}
  A picture the camera moves over, with the book's points of the section beside it. For a figure or a scene
  that explains itself.
OBJ is one of {"icon": "<name>"} from the icons listed for the beat, {"figure": "<id>"} from the beat's
book figures, or {"image": "one plain sentence, at most 30 words, of what a picture shows, no words or
labels in it"} when no icon or figure can show it. Use images only where they teach: they cost money.
Regions: whole, center, top-left, top, top-right, left, right, bottom-left, bottom, bottom-right.

Example (from a course on agentic AI, a scene the students found clear):
Beat 3 says "Let us trace from static code to intelligent agents and see how automation evolves. Static code
executes predefined tasks, while agents learn and adapt to their environment, with decision making,
performance improvement and autonomous systems."
{"template": "transform", "title": "From static code to intelligent agents",
 "a": {"icon": "code", "label": "Static code", "note": "Executes predefined tasks", "at": "static code"},
 "b": {"icon": "robot", "label": "Decision making", "note": "Learns and adapts to its environment", "at": "agents learn",
       "cycle": [{"label": "Performance improvement", "at": "performance"}, {"label": "Autonomous systems", "at": "autonomous"}]}}

Plan a scene for every beat listed. Vary the scenes: do not show the same icon in two beats in a row.
When no icon or book figure can show the idea (a historical model, an experiment, a process in nature, a
place, an organ), use a picture or anatomy scene with an image, within the chapter's image limit.

Reply with JSON only: {"scenes": {"<beat number>": {...}}}."""


# ------------------------------------------------------------------ the prompt
def prompt_user(spec: dict, beats: list[dict], books: dict[int, list[str]], figures: dict[int, list[dict]],
                shortlists: dict[int, list[str]], limit: int, critique: str = "",
                anchors: dict[int, dict] | None = None) -> str:
    lines = [f'Chapter "{spec.get("title") or ""}". At most {limit} images in the whole chapter.', ""]
    for n, beat in enumerate(beats, start=1):
        section = (spec.get("sections") or [])[beat["section"] - 1] if beat["section"] else {}
        if section.get("component") == "quiz" or n not in shortlists:
            continue                              # a quiz, or a beat not planned again
        lines.append(f"Beat {n}, section {beat['section']}: {section.get('heading') or 'the chapter opening'}")
        lines.append(f"  Narration: {spoken(beat['say'])[:500]}")
        if scene := beat.get("scene"):
            lines.append(f"  Learning objective: {scene['objective']}. Visual action: {scene['visual_purpose']}. "
                         f"Transition: {scene['transition']}.")
        book = " | ".join(books.get(n) or [])[:900]
        if book:
            lines.append(f"  Book text: {book}")
        anchor = (anchors or {}).get(beat["section"])
        if anchor:
            lines.append(f"  Section anchor {anchor['figure']}: {anchor.get('about', '')}. "
                         "Use this picture in every beat of this section.")
        for figure in figures.get(n) or []:
            lines.append(f"  Book figure {figure['id']}: {figure.get('about', '')}")
        lines.append(f"  Icons: {', '.join(shortlists.get(n) or [])}")
    if critique:
        # Row R48: a reviewer looked at a picture of these scenes. Plan them again, differently.
        lines += ["", "A reviewer looked at a picture of each of these scenes and found them unclear:", critique,
                  "Plan these beats again, following the fixes, with a different template or object where it helps."]
    return "\n".join(lines) + "\n\nWrite the storyboard."


# ------------------------------------------------------------------ checking
def _words_in(text: str, source_words: set[str]) -> bool:
    words = tokens(text)
    return bool(words) and all(word in source_words for word in words)


def _short(value: object, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if text and len(text.split()) <= limit else ""


class _Checker:
    """Checks one beat's scene against its book text, icons, figures and the chapter's image budget."""

    def __init__(self, book: list[str], heading: str, figures: list[dict], strictness: float, budget: dict,
                 chapter: list[str] | None = None, anchor: str = ""):
        # A label's words may come from anywhere in the chapter's book text: "History" for the opening
        # and "Unstable nucleus" were refused when only the beat's own slide counted (atoms run 8db4bb4f9dbd).
        self.words = {w for text in book + (chapter or []) for w in tokens(text)} | set(tokens(heading))
        self.source = Source(book or [heading], strictness)
        self.heading = heading
        self.figures = {f["id"] for f in figures}
        self.budget = budget
        self.anchor = anchor
        self.notes: list[str] = []

    def label(self, value: object) -> str:
        text = _short(value, MAX_LABEL_WORDS)
        if text and _words_in(text, self.words):
            return text
        if value:
            self.notes.append(f'label "{str(value)[:60]}" is not in the book text, so it is left out')
        return ""

    def note(self, value: object) -> str:
        text = _short(value, MAX_NOTE_WORDS)
        if text and (self.source.covers(text) or _words_in(text, self.words)):
            return text
        if value:
            self.notes.append(f'"{str(value)[:60]}" is not from the book, so it is left out')
        return ""

    def title(self, value: object) -> str:
        text = _short(value, 10)
        return text if text and _words_in(text, self.words) else self.heading

    def obj(self, value: object) -> dict | None:
        if not isinstance(value, dict):
            return None
        if icons.exists(str(value.get("icon") or "")):
            return {"icon": value["icon"]}
        figure = value.get("figure")
        if isinstance(figure, str) and figure in self.figures:
            return {"figure": figure}
        prompt = video_visuals.picture_text(value.get("image"))
        if prompt:
            if prompt in self.budget["prompts"]:
                return {"image": prompt}            # the same picture again is free
            if self.budget["left"] <= 0:
                self.notes.append("the chapter reached its image limit, so an image is left out")
                return None
            self.budget["left"] -= 1
            self.budget["prompts"].append(prompt)
            return {"image": prompt}
        if value.get("icon"):
            self.notes.append(f'icon "{str(value["icon"])[:30]}" does not exist')
        return None


def _parse_scene(raw: object, checker: _Checker) -> dict | None:
    """One beat's scene, checked, or None when it can not be drawn as asked."""
    if not isinstance(raw, dict) or not isinstance(raw.get("template"), str) or raw["template"] not in TEMPLATES:
        return None
    kind, title = raw["template"], checker.title(raw.get("title"))
    at = lambda item: " ".join(str((item or {}).get("at") or "").split())[:60]
    if kind == "transform":
        sides = {}
        for side in ("a", "b"):
            item = raw.get(side) if isinstance(raw.get(side), dict) else {}
            obj, label = checker.obj(item), checker.label(item.get("label"))
            if not obj or not label:
                return None
            sides[side] = {**obj, "label": label, "note": checker.note(item.get("note")), "at": at(item)}
        cycle = [{"label": label, "at": at(c)} for c in (raw["b"].get("cycle") or [])[:4]
                 if isinstance(c, dict) and (label := checker.label(c.get("label")))]
        sides["b"]["cycle"] = cycle
        return {"template": kind, "title": title, **sides}
    if kind == "compare":
        sides = {}
        for side in ("left", "right"):
            item = raw.get(side) if isinstance(raw.get(side), dict) else {}
            obj, label = checker.obj(item), checker.label(item.get("label"))
            if not obj or not label:
                return None
            points = [p for p in (checker.note(x) for x in (item.get("points") or [])[:3]) if p]
            if not points:
                checker.notes.append(f"the {side} comparison column has no grounded teaching point")
                return None
            sides[side] = {**obj, "label": label, "points": points, "at": at(item)}
        return {"template": kind, "title": title, **sides}
    if kind == "timeline":
        steps = [s for s in (checker.label(x) for x in (raw.get("steps") or [])[:MAX_STEPS]) if s]
        if len(steps) < 2:
            return None
        here = raw.get("here")
        here = here if isinstance(here, int) and not isinstance(here, bool) and 0 <= here < len(steps) else None
        return {"template": kind, "title": title, "steps": steps, "here": here, "at": at(raw)}
    subject = checker.obj(raw.get("subject"))
    if not subject:
        return None
    if kind == "anatomy":
        labels = []
        for item in (raw.get("labels") or [])[:4]:
            if isinstance(item, dict) and (text := checker.label(item.get("text"))):
                region = item.get("region") if item.get("region") in REGIONS else "center"
                labels.append({"text": text, "region": region, "at": at(item)})
        if not labels:
            return None
        return {"template": kind, "title": title, "subject": subject, "labels": labels}
    focus = raw.get("focus") if raw.get("focus") in REGIONS else "whole"
    return {"template": "picture", "title": title, "subject": subject, "focus": focus}


def check_scene(raw: object, checker: _Checker) -> dict | None:
    scene = _parse_scene(raw, checker)
    if checker.anchor and scene:
        kind = scene["template"]
        parts = ("left", "right") if kind == "compare" else ("subject",) if kind in ("picture", "anatomy") else ()
        if not any(scene[part].get("figure") == checker.anchor for part in parts):
            checker.notes.append(f"the scene did not use the section anchor {checker.anchor}, so it is drawn on the anchor")
            return None
    return scene


def parse(reply: str, beats: list[dict], checkers: dict[int, _Checker]) -> tuple[dict[int, dict], list[str]]:
    from .pipeline import _strip_fences       # pipeline imports this module through video.py
    try:
        data, _ = replies.read_object(_strip_fences(reply or ""))
    except (ValueError, json.JSONDecodeError):
        return {}, ["The storyboard could not be read, so code drew every scene."]
    raw = data.get("scenes") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}, ["The storyboard has no scenes, so code drew every scene."]
    scenes, notes = {}, []
    for key, value in raw.items():
        n = int(key) if str(key).isdigit() else 0
        if n not in checkers:
            continue
        scene = check_scene(value, checkers[n])
        notes += [f"Beat {n}: {note}" for note in checkers[n].notes]
        checkers[n].notes = []
        if scene:
            scenes[n] = scene
        else:
            notes.append(f"Beat {n}: the scene could not be drawn as planned, so code drew it.")
    return scenes, notes


# ------------------------------------------------------------------ drawing
def cue(words: list, phrase: str, default: float) -> float:
    """The time the voice says `phrase` (its first two words), or `default`."""
    wanted = tokens(phrase)[:2]
    said = [(tokens(str(w[0]))[:1] or [""])[0] for w in words or []]
    if wanted:
        for i in range(len(said)):
            if said[i:i + len(wanted)] == wanted:
                return round(float(words[i][1]), 2)
    return default


def _match_anchor(label: str, anchors: dict[str, tuple[float, float]]) -> tuple[float, float] | None:
    if not anchors:
        return None
    low = label.strip().casefold()
    for key, pos in anchors.items():
        if key.strip().casefold() == low:
            return pos
    words = [w for w in tokens(label) if len(w) >= 2]
    for key, pos in anchors.items():
        klow = key.strip().casefold()
        if klow and (klow in low or any(w == klow for w in words)):
            return pos
    return None


def scene_code(scene: dict, keys: dict, words: list, length: float, points: list[str], previous: dict,
               figure_anchors: dict[str, dict[str, tuple[float, float]]] | None = None) -> str:
    """The beat's code: one template call with every key and time worked out here."""
    def key_of(obj: dict) -> str:
        return keys[("icon", obj["icon"])] if "icon" in obj else keys[("figure", obj["figure"])] if "figure" in obj \
            else keys[("image", obj["image"])]
    spread = lambda i, n: round(0.4 + i * max(0.6, length * 0.6) / max(1, n), 2)
    kind = scene["template"]
    if kind == "picture":
        from .illustrated_video import part_scene
        key = key_of(scene["subject"])
        start = previous.get(key, "whole")
        previous[key] = scene["focus"]
        return part_scene(scene["title"], key, REGIONS[start], REGIONS[scene["focus"]], key.startswith("ai:"), points)
    data: dict = {"title": scene["title"]}
    if kind == "transform":
        a_at = cue(words, scene["a"]["at"], 0.3)
        b_at = max(a_at + 1.2, cue(words, scene["b"]["at"], max(a_at + 1.2, length * 0.4)))
        data["a"] = {"key": key_of(scene["a"]), "label": scene["a"]["label"], "note": scene["a"]["note"], "at": a_at}
        cycle, last = [], b_at
        for item in scene["b"]["cycle"]:
            at = min(max(last + 1.0, cue(words, item["at"], last + 1.5)), length - .5)
            if at - last < .65:
                break
            cycle.append({"label": item["label"], "at": round(at, 2)})
            last = at
        data["b"] = {"key": key_of(scene["b"]), "label": scene["b"]["label"], "note": scene["b"]["note"], "at": b_at,
                     "cycle": cycle}
        call = "SS_TRANSFORM"
    elif kind == "compare":
        left_at = cue(words, scene["left"]["at"], 0.3)
        right_at = max(left_at + 1.2, cue(words, scene["right"]["at"], max(left_at + 1.2, length * 0.45)))
        for side, when in (("left", left_at), ("right", right_at)):
            data[side] = {"key": key_of(scene[side]), "label": scene[side]["label"], "points": illustrated_video.rich_points(scene[side]["points"]),
                          "at": when}
        call = "SS_COMPARE"
    elif kind == "timeline":
        data |= {"steps": scene["steps"], "here": scene["here"],
                 "here_at": max(0.6, cue(words, scene["at"], length * 0.5))}
        call = "SS_TIMELINE"
    else:
        region = lambda name: {"x": REGIONS[name][0], "y": REGIONS[name][1]}
        key = key_of(scene["subject"])
        is_ai = key.startswith("ai:")
        known = {} if is_ai else (figure_anchors or {}).get(key, {})
        data["subject"] = {"key": key, "ai": is_ai}
        labels_out = []
        for i, item in enumerate(scene["labels"]):
            found = None if is_ai else _match_anchor(item["text"], known)
            pos = {"x": round(found[0], 3), "y": round(found[1], 3)} if found else region(item["region"])
            # Row R54: never draw a guessed pointer on an AI image or an unlocated part of a figure.
            labels_out.append({"text": item["text"], **pos, "anchored": bool(found),
                               "at": cue(words, item["at"], spread(i, len(scene["labels"])))})
        data["labels"] = labels_out
        call = "SS_ANATOMY"
    return f"const p = panel(0);\n{call}(p, {video_render.js_json(data)}, D);"


def mock_reply(context: dict) -> str:
    """Use an anchor picture where available in the offline storyboard."""
    scenes = {}
    for n, items in context.get("shortlists", {}).items():
        book = context["books"].get(n) or context["books"].get(str(n)) or []
        words = [w for text in book for w in text.split() if w.isalpha()]
        anchor = context.get("anchor_figures", {}).get(n)
        if anchor:
            scenes[str(n)] = {"template": "picture", "subject": {"figure": anchor}, "focus": "whole"}
        elif len(items) >= 2 and len(words) >= 2:
            scenes[str(n)] = {"template": "transform", "title": words[0],
                              "a": {"icon": items[0], "label": words[0], "at": ""},
                              "b": {"icon": items[1], "label": words[1], "at": ""}}
    return json.dumps({"scenes": scenes})


def image_key(prompt: str) -> str:
    return "ai:" + hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:10]
