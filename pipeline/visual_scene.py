"""Explanatory visuals composed from a few reusable parts (the general illustration engine).

The target is the teacher's drawing, not the slide: an atom shown at its scale, a nucleus built particle by
particle, an ion made by taking an electron away, the gold foil experiment with its deflected paths. Each of those
is a combination of the same parts; no topic gets its own renderer.

Parts (kind):
  particle   a circle with a sign (+, -, 0) or a short symbol inside, coloured by tone
  cluster    particles packed together (members: [{sign, tone, count}]), a nucleus or a molecule
  ring       a dashed circle; with count, that many particles sit on it (electrons on a shell)
  box        a rectangle or slab with a label (a source, a foil, a container, a stage of a process)
  label      text with an optional pointer line to another part (to)
  arrow      a straight arrow from one part to another (from, to)
  path       a curved path from a part to a point, with bend (-1 to 1) and an arrow head: a trajectory
  dimension  a measuring bar with its label (a size, a distance)
  notation   a symbol with a superscript and a subscript (7 Li 3), labels pointing at each
  card       a card with a particle or symbol and key/value rows (a comparison column)

Positions are percentages of the drawing area (x, y the centre; size the width or radius), so the model places
things roughly and code draws them precisely in the theme colours. Steps reveal, hide or change parts as the
narration speaks; each step names the words that trigger it.

    plan(beats, wanted, content, page_texts, ask) -> {beat: Visual}     # one text call per chapter
    validate(visual, source, numbers) -> problems                        # labels from the source, numbers approved
    scene(visual, clip) -> envelope for papermorph/semantic.js (system "visual")
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from . import replies
from .checks.closeness import numbers
from .illustration import _cue, label_ok

SYSTEM = "visual"
VERSION = 1
MAX_PARTS = 24
MAX_STEPS = 8

Kind = Literal["particle", "cluster", "ring", "box", "label", "arrow", "path", "dimension", "notation", "card"]
Tone = Literal["positive", "negative", "neutral", "accent", "muted"]


def _text(value) -> str:
    """Harmless shapes a model writes for a text: a list of words, a number, null."""
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(str(v) for v in value if v is not None)
    return str(value)


class Member(BaseModel):
    sign: str = Field(default="", max_length=3)
    tone: Tone = "neutral"
    count: int = Field(default=1, ge=0, le=40)


class Row(BaseModel):
    k: str = Field(max_length=40)
    v: str = Field(max_length=24)
    _texts = field_validator("k", "v", mode="before")(lambda cls, v: _text(v))


class Part(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")
    kind: Kind
    x: float = Field(default=50, ge=0, le=100)
    y: float = Field(default=50, ge=0, le=100)
    size: float = Field(default=10, ge=0, le=100)
    text: str = Field(default="", max_length=60)
    sign: str = Field(default="", max_length=3)
    tone: Tone = "neutral"
    count: int | None = Field(default=None, ge=0, le=40)
    members: list[Member] = Field(default_factory=list, max_length=4)
    to: str = ""
    source: str = Field(default="", alias="from")
    bend: float = Field(default=0, ge=-1, le=1)
    end: list[float] = Field(default_factory=list, max_length=2)       # a path's end point [x, y] when no "to"
    start: list[float] = Field(default_factory=list, max_length=2)     # a path's start point [x, y] when no "from"
    sup: str = Field(default="", max_length=8)
    sub: str = Field(default="", max_length=8)
    rows: list[Row] = Field(default_factory=list, max_length=4)
    model_config = {"populate_by_name": True}
    _texts = field_validator("text", "sign", "sup", "sub", "to", "source", mode="before")(lambda cls, v: _text(v))


class Step(BaseModel):
    words: str = Field(default="", max_length=80)        # narration words that trigger the step
    show: list[str] = Field(default_factory=list)
    hide: list[str] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)   # change a ring's or cluster's count
    caption: str = Field(default="", max_length=120)
    _texts = field_validator("words", "caption", mode="before")(lambda cls, v: _text(v))
    _ids = field_validator("show", "hide", mode="before")(lambda cls, v: [v] if isinstance(v, str) else v or [])


class Visual(BaseModel):
    beat: int
    title: str = Field(default="", max_length=80)
    parts: list[Part] = Field(default_factory=list, max_length=MAX_PARTS)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    note: str = Field(default="", max_length=120)          # schematic caveat: "Not to scale."


class Plan(BaseModel):
    beats: list[Visual] = Field(default_factory=list)


PROMPT = """You design the explanatory visual of each beat of a narrated science lesson, the way a great teacher draws
on a board. The visual must SHOW the idea (its structure, scale, change, comparison or motion), never repeat the
slide's sentences. Build it only from these parts, placed on a 100 x 100 grid (x, y = centre; size = width or radius):

- particle  {sign: "+", "-", "0" or a 1-2 letter symbol, tone}             one particle or object
- cluster   {members: [{sign, tone, count}], size}                       particles packed: a nucleus, a molecule
- ring      {size: radius, count: particles on it, tone}                  a shell, an orbit, a boundary
- box       {text, size: width}                                           a source, a foil, a container, a stage
- label     {text, to: part id}                                           a name pointing at a part
- arrow     {from, to, text}                                              a direct change or flow
- path      {from, to or end: [x, y], bend: -1..1}                         a trajectory that curves or bounces back
- dimension {text, size: width}                                           a measured size or distance
- notation  {text: symbol, sup, sub}                                      a written symbol with its numbers
- card      {text: title, sign, tone, rows: [{k, v}]}                     a column of a comparison
tones: positive, negative, neutral, accent, muted.

Then steps, in narration order: each step names the narration words that trigger it (words, copied from the
narration), and which parts it shows, hides, or which counts it changes ({"counts": {"ring1": 2}}), with an optional
caption. Build up the idea: start sparse, add one meaningful thing per step.

Rules:
- Every text, label, caption and number comes from the narration, the source or the approved claims. Never invent
  a number. If the source gives no count, do not draw a count.
- Draw the real objects: every visual has at least one particle, cluster, ring, box, notation or card that the
  narration talks about (an electron is a particle with sign "-"; properties of one thing are a card with rows).
- Keep it simple: at most 24 parts and 8 steps. Keep parts inside the grid (5 to 95). Put each label at least 15
  units from what it points at and away from other labels and paths.
- If a drawing is not to scale, say so in note ("Not to scale.").

Every part is one flat object with "id" and "kind". Example of one beat:
{"beat": 3, "title": "Building a lithium-7 atom",
 "parts": [{"id": "nuc", "kind": "cluster", "x": 50, "y": 50, "size": 14,
            "members": [{"sign": "+", "tone": "positive", "count": 3}, {"sign": "0", "tone": "neutral", "count": 4}]},
           {"id": "shell", "kind": "ring", "x": 50, "y": 50, "size": 32, "count": 3, "sign": "-", "tone": "negative"},
           {"id": "lab", "kind": "label", "x": 80, "y": 20, "text": "electrons", "to": "shell", "tone": "negative"}],
 "steps": [{"words": "three protons", "show": ["nuc"]}, {"words": "electrons", "show": ["shell", "lab"]}],
 "note": "Not to scale."}

Reply with JSON only: {"beats": [ ...one object per beat as above... ]}"""


# ------------------------------------------------------------------------------------------------------------ plan
def plan(beats: list[dict], wanted: list[int], content: dict | None, page_texts: dict[int, str],
         ask) -> tuple[dict[int, Visual], list[dict]]:
    """The model's visuals for the beats in `wanted` (1 based), in batches of BATCH beats with one retry each. A broken
    reply loses only the beats it breaks: one malformed spot lost all 22 beats of an Atoms chapter (run a12b7fca9529).
    Never raises."""
    found: dict[int, Visual] = {}
    attempts: list[dict] = []
    for start in range(0, len(wanted), BATCH):
        batch = wanted[start:start + BATCH]
        for _ in range(2):
            todo = [n for n in batch if n not in found]
            if not todo:
                break
            got, tried = _plan_batch(beats, todo, content, page_texts, ask)
            found.update(got)
            attempts += tried
    return found, attempts


BATCH = 6


def _plan_batch(beats: list[dict], wanted: list[int], content: dict | None, page_texts: dict[int, str],
                ask) -> tuple[dict[int, Visual], list[dict]]:
    if not wanted:
        return {}, []
    approved = (content or {}).get("approved") or {}
    request = {"beats": []}
    for n in wanted:
        beat = beats[n - 1]
        ids = (beat.get("scene") or {}).get("claim_ids") or []
        refs = [e for cid in ids for e in approved.get(cid, {}).get("sources") or []]
        pages = sorted({int(m.group(1)) for e in refs if (m := re.match(r"p(\d+)", e))})
        request["beats"].append({"beat": n, "narration": re.sub(r"\[\[\w\]\]", "", beat.get("say", ""))[:600],
                                 "claims": [approved[c].get("statement", "")[:240] for c in ids if c in approved],
                                 "source": " ".join(page_texts.get(p, "") for p in pages)[:1500] or None})
    attempts = []
    try:
        from .llm import lifecycle
        result = ask(PROMPT, json.dumps(request, ensure_ascii=False), {"mode": "video_visual", "effort": "low"})
        attempts.append({"kind": "video_visual", "input_tokens": result.input_tokens,
                         "output_tokens": result.output_tokens, "latency": result.latency, **lifecycle(result)})
        root, _, notes = replies.read_object_saving(result.text)        # a broken item is left out, the rest read
        root = _flatten(replies.unescape_literal(root))
        out = {}
        for raw in (root.get("beats") or []) if isinstance(root, dict) else []:
            try:                                                        # one bad beat does not cost the others
                visual = Visual.model_validate(raw)
            except ValidationError as error:
                attempts.append({"kind": "video_visual", "error": f"beat {raw.get('beat') if isinstance(raw, dict) else '?'}: "
                                                                  f"{str(error).splitlines()[0][:200]}"})
                continue
            if visual.beat in wanted:
                out[visual.beat] = visual
        if notes:
            attempts.append({"kind": "video_visual", "error": "; ".join(notes)[:300]})
        return out, attempts
    except (ValidationError, ValueError, TypeError, KeyError) as error:
        attempts.append({"kind": "video_visual", "error": str(error)[:300]})
    except Exception as error:                        # a model error: the beat keeps its other picture
        attempts.append({"kind": "video_visual", "error": f"{type(error).__name__}: {str(error)[:200]}"})
    return {}, attempts


_KINDS = {"particle", "cluster", "ring", "box", "label", "arrow", "path", "dimension", "notation", "card"}


def _flatten(root):
    """A part written as {"id": "nuc", "cluster": {...}} (Gemini, 1 December 2026) becomes {"id", "kind": "cluster",
    ...}; other shapes are left for the schema to judge."""
    for beat in (root.get("beats") or []) if isinstance(root, dict) else []:
        for k, part in enumerate(beat.get("parts") or [] if isinstance(beat, dict) else []):
            if isinstance(part, dict) and "kind" not in part:
                key = next((key for key in part if key in _KINDS), None)
                if key is not None:
                    inner = part.pop(key)
                    part = beat["parts"][k] = {**part, "kind": key, **(inner if isinstance(inner, dict) else {})}
            # A trajectory that starts or ends at a point, written "22 50" or [22, 50] in from or to.
            if isinstance(part, dict):
                for key, point in (("from", "start"), ("to", "end")):
                    value = part.get(key)
                    xy = value if isinstance(value, list) else re.findall(r"-?\d+(?:\.\d+)?", value) if isinstance(value, str)                         and re.fullmatch(r"\s*\[?\s*-?\d+(?:\.\d+)?\s*[ ,]\s*-?\d+(?:\.\d+)?\s*\]?\s*", value) else None
                    if xy and len(xy) == 2:
                        part[point] = [float(xy[0]), float(xy[1])]
                        part[key] = ""
    return root


# -------------------------------------------------------------------------------------------------------- validate
def _texts(part: Part) -> list[str]:
    return [t for t in (part.text, *(r.k for r in part.rows)) if t]


def _values(part: Part) -> list[str]:
    return [t for t in (part.sup, part.sub, *(r.v for r in part.rows)) if t]


def validate(visual: Visual, source: str, allowed: set[str]) -> list[str]:
    """Problems of one visual; empty when it can be drawn."""
    problems = []
    ids = [p.id for p in visual.parts]
    if len(set(ids)) != len(ids):
        problems.append("part ids repeat")
    if not visual.parts:
        problems.append("no parts")
    for part in visual.parts:
        for text in _texts(part):
            if not label_ok(text, source) and not (part.kind == "notation" and len(text) <= 3):
                problems.append(f"'{text}' is not in the source")
        for text in _texts(part) + _values(part) + ([str(part.count)] if part.count else []) + \
                [str(m.count) for m in part.members if m.count > 1]:
            for n in numbers(text):
                if n not in allowed:
                    problems.append(f"{n} in '{part.id}' is not a number of the source")
        for ref in (part.to, part.source):
            if ref and ref not in ids:
                problems.append(f"'{part.id}' points at unknown part '{ref}'")
        if part.kind in ("arrow",) and not (part.source and part.to):
            problems.append(f"arrow '{part.id}' needs from and to")
        if part.kind == "path" and not (part.source or part.start):
            problems.append(f"path '{part.id}' needs a start")
    for step in visual.steps:
        for ref in [*step.show, *step.hide, *step.counts]:
            if ref not in ids:
                problems.append(f"a step uses unknown part '{ref}'")
        if step.caption and not label_ok(step.caption, source) and len(step.caption.split()) <= 6:
            problems.append(f"caption '{step.caption}' is not in the source")
        if step.caption and len(step.caption.split()) > 6:
            words = re.findall(r"[A-Za-z]{4,}", step.caption.lower())
            known = set(re.findall(r"[A-Za-z]{4,}", source.lower()))
            if words and sum(w in known or w.rstrip("s") in known for w in words) < .8 * len(words):
                problems.append(f"caption '{step.caption[:40]}' is not from the source")
        for value in step.counts.values():
            if str(value) not in allowed and value not in (0, 1):
                problems.append(f"count {value} is not a number of the source")
    return problems


# ----------------------------------------------------------------------------------------------------------- scene
def scene(visual: Visual, clip: dict) -> dict:
    steps = [{**s.model_dump(), "at": _cue(s.words, clip) if s.words else None} for s in visual.steps]
    shown_later = {ref for s in visual.steps for ref in s.show}
    parts = [{**p.model_dump(by_alias=True), "visible": p.id not in shown_later} for p in visual.parts]
    return {"version": VERSION, "system": SYSTEM, "title": visual.title, "parts": parts, "steps": steps,
            "note": visual.note, "source_refs": [],
            "timing": "word timings" if steps and all(s["at"] is not None for s in steps) else "estimated staging"}
