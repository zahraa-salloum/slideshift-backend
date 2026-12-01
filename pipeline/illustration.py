"""An illustration on every beat (VIDEO_QUALITY_PLAN phase 5, general).

The network drawing showed what a video should do: the screen explains the step, it does not repeat the slide.
Only a feed-forward network had one; every other subject got book lines, a generic icon or nothing, and a Physics
Atoms video scored 2.3 of 5 (1 December 2026). Here every beat gets a drawing, for any subject:

* plan(): one text call per chapter chooses, for each beat, a layout and its parts, labelled in the source's own
  words: structure (a centre with rings and parts: an atom, a cell), process (steps with arrows), cycle, comparison
  (two sides), layers (stacked bands), hub (a concept with its parts), or "figure" when the page's own figure says
  it better. The model plans; it never draws or places anything.
* validate(): code checks each plan. Every label must be from the source (or an approved claim), every number an
  approved one, the parts and links consistent, the counts sensible. A plan that fails is replaced by a hub that
  code builds from the beat's own words, so no beat is left with text or an icon.
* scene(): the declarative envelope the fixed renderer (papermorph/semantic.js, system "illustration") draws in the
  theme colours, revealing each part when the narration names it.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import replies
from .checks.closeness import number_set, numbers

SYSTEM = "illustration"
VERSION = 1
LAYOUTS = ("structure", "process", "cycle", "comparison", "layers", "hub")
MAX_ITEMS = 8
MAX_LABEL_WORDS = 6
LEAD = 0.2

PROMPT = """You plan the illustration of each beat of a narrated lesson video. The screen must EXPLAIN the idea the
voice is teaching, as a teacher draws it on a board: its structure, its steps, what changes into what, what is
compared. It must never repeat the sentences of the slide.

For each beat choose one layout:
- "structure": a centre with rings or parts around it (an atom: nucleus and electron shells; a cell: nucleus and
  organelles; an object and its components). Items: one "center", then "ring" items (inside out) and "part" items
  attached to the centre or a ring (give "parent"). A ring may have "count": how many dots sit on it, only when the
  source states that number.
- "process": 2 to 6 steps in order, each turning into the next (role "step").
- "cycle": 3 to 6 steps that return to the first (role "step").
- "comparison": two sides (roles "side_a" and "side_b", the first item of each side its heading) with 1 to 3
  matching points under each.
- "layers": 2 to 6 stacked bands from top to bottom (role "layer").
- "hub": one "center" concept with 2 to 6 "part" items around it.
- "figure": the page's own figure (listed under figures) shows this better than any drawing.

Rules:
- Every label is 1 to 5 words copied from the source text or the approved claims. No new facts, no new numbers.
- Links (optional) go between item ids: {"from", "to", "label"}; a label, if any, is 1 to 3 source words.
- Order the items as the narration names them, so each appears when it is said.
- Plan only the beats listed.

Reply with JSON only:
{"beats": [{"beat": 3, "layout": "structure", "title": "Bohr model",
  "items": [{"id": "n", "label": "nucleus", "role": "center"},
            {"id": "s1", "label": "first shell", "role": "ring", "parent": "n", "count": 2}],
  "links": []}]}"""


class Item(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")
    label: str = Field(min_length=1, max_length=80)
    role: Literal["center", "ring", "part", "step", "side_a", "side_b", "layer"] = "part"
    parent: str = ""
    count: int | None = Field(default=None, ge=0, le=32)


class Link(BaseModel):
    model_config = {"populate_by_name": True}
    source: str = Field(alias="from")
    target: str = Field(alias="to")
    label: str = Field(default="", max_length=40)


class BeatPlan(BaseModel):
    beat: int
    layout: Literal["structure", "process", "cycle", "comparison", "layers", "hub", "figure"]
    title: str = Field(default="", max_length=80)
    items: list[Item] = Field(default_factory=list, max_length=12)
    links: list[Link] = Field(default_factory=list, max_length=12)


class Plan(BaseModel):
    beats: list[BeatPlan] = Field(default_factory=list)


# ------------------------------------------------------------------------------------------------------------ plan
def plan(beats: list[dict], wanted: list[int], content: dict | None, page_texts: dict[int, str],
         figures: dict[int, list[str]], ask) -> tuple[dict[int, BeatPlan], list[dict]]:
    """The model's plan for the beats in `wanted` (1 based). Returns ({beat: plan}, attempts). Never raises."""
    if not wanted:
        return {}, []
    approved = (content or {}).get("approved") or {}
    request = {"beats": []}
    for n in wanted:
        beat = beats[n - 1]
        ids = (beat.get("scene") or {}).get("claim_ids") or []
        refs = [e for cid in ids for e in approved.get(cid, {}).get("sources") or []]
        pages = sorted({int(m.group(1)) for e in refs if (m := re.match(r"p(\d+)", e))})
        request["beats"].append({
            "beat": n, "narration": re.sub(r"\[\[\w\]\]", "", beat.get("say", ""))[:600],
            "claims": [approved[cid].get("statement", "")[:240] for cid in ids if cid in approved],
            "source": " ".join(page_texts.get(p, "") for p in pages)[:1200] or None,
            "figures": [f for p in pages for f in figures.get(p, [])][:3]})
    attempts = []
    try:
        from .llm import LLMError, lifecycle
        result = ask(PROMPT, json.dumps(request, ensure_ascii=False), {"mode": "video_illustration", "effort": "low"})
        attempts.append({"kind": "video_illustration", "input_tokens": result.input_tokens,
                         "output_tokens": result.output_tokens, "latency": result.latency, **lifecycle(result)})
        root, _ = replies.read_object(result.text)
        parsed = Plan.model_validate(replies.unescape_literal(root))
        return {p.beat: p for p in parsed.beats if p.beat in wanted}, attempts
    except (ValidationError, ValueError, TypeError, KeyError) as error:
        attempts.append({"kind": "video_illustration", "error": str(error)[:300]})
    except Exception as error:                       # LLMError and anything else: code draws the hubs
        attempts.append({"kind": "video_illustration", "error": f"{type(error).__name__}: {str(error)[:200]}"})
    return {}, attempts


# -------------------------------------------------------------------------------------------------------- validate
def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def label_ok(label: str, source: str) -> bool:
    """A short label whose words are all in the source (case, punctuation and plural s aside)."""
    words = _norm(label).split()
    if not words or len(words) > MAX_LABEL_WORDS:
        return False
    vocabulary = set(_norm(source).split())
    return all(w in vocabulary or w.rstrip("s") in vocabulary or w + "s" in vocabulary for w in words)


def validate(p: BeatPlan, source: str, allowed_numbers: set[str]) -> list[str]:
    """Problems of one plan; empty when it can be drawn."""
    problems = []
    if p.layout == "figure":
        return problems
    ids = [i.id for i in p.items]
    if len(set(ids)) != len(ids):
        problems.append("item ids repeat")
    if not 2 <= len(p.items) <= MAX_ITEMS:
        problems.append(f"{len(p.items)} items; a drawing has 2 to {MAX_ITEMS}")
    for item in p.items:
        if not label_ok(item.label, source):
            problems.append(f"label '{item.label}' is not in the source")
        if item.parent and item.parent not in ids:
            problems.append(f"'{item.id}' has an unknown parent")
        if item.count is not None and str(item.count) not in allowed_numbers:
            problems.append(f"count {item.count} of '{item.label}' is not a number of the source")
        for n in numbers(item.label):
            if n not in allowed_numbers:
                problems.append(f"'{item.label}' shows {n}, not a number of the source")
    for link in p.links:
        if link.source not in ids or link.target not in ids:
            problems.append("a link joins unknown items")
        if link.label and not label_ok(link.label, source):
            problems.append(f"link label '{link.label}' is not in the source")
    roles = [i.role for i in p.items]
    need = {"structure": lambda: roles.count("center") == 1 and len(roles) >= 2,
            "process": lambda: roles.count("step") >= 2 and len(roles) <= 6,
            "cycle": lambda: 3 <= roles.count("step") <= 6,
            "comparison": lambda: roles.count("side_a") >= 2 and roles.count("side_b") >= 2,
            "layers": lambda: 2 <= roles.count("layer") <= 6,
            "hub": lambda: roles.count("center") == 1 and 2 <= roles.count("part") <= 6}
    if not need[p.layout]():
        problems.append(f"the {p.layout} layout needs other roles than {sorted(set(roles))}")
    return problems


_STOP = set("the a an of to for in on is are was were be as by with and or this that these those it its which can may "
            "will each their there then thus also we our you your first next now let us here so".split())


def fallback(beat: dict, heading: str, source: str) -> BeatPlan:
    """A hub code builds from the beat's own words: its heading in the centre, the longest source phrases of its
    narration around it. Used when the model's plan is missing or fails its checks."""
    text = re.sub(r"\[\[\w\]\]", "", beat.get("say", ""))
    phrases, seen = [], set()
    for chunk in re.split(r"[,.;:()]| and | or ", text):
        words = [w for w in re.findall(r"[A-Za-zΑ-Ωα-ω][\w'-]*", chunk) if w.lower() not in _STOP]
        phrase = " ".join(words[:3])
        if phrase and label_ok(phrase, source) and _norm(phrase) not in seen and _norm(phrase) != _norm(heading):
            seen.add(_norm(phrase))
            phrases.append(phrase)
    center = " ".join(heading.split()[:MAX_LABEL_WORDS]) or "Key idea"
    items = [Item(id="c", label=center, role="center")] + [
        Item(id=f"p{k}", label=phrase, role="part") for k, phrase in enumerate(phrases[:5], 1)]
    if len(items) < 3:
        items += [Item(id=f"q{k}", label=w, role="part") for k, w in enumerate(
            [w for w in dict.fromkeys(re.findall(r"[A-Za-z]{5,}", text)) if label_ok(w, source)][:3 - len(items) + 1], 1)]
    return BeatPlan(beat=0, layout="hub", title=heading[:80], items=items[:MAX_ITEMS])


# ----------------------------------------------------------------------------------------------------------- scene
def _cue(label: str, clip: dict) -> float | None:
    """When the narration says the label: its first word in the voice's word timings, else its subtitle."""
    target = _norm(label).split()
    if not target:
        return None
    words = [(_norm(w), s) for w, s, _ in clip.get("words") or [] if _norm(w)]
    if not clip.get("estimated_timing"):
        for k in range(len(words) - len(target) + 1):
            if [w for w, _ in words[k:k + len(target)]] == target:
                return round(max(0.0, words[k][1] - LEAD), 3)
    for cue in clip.get("cues") or []:
        text = _norm(cue["text"])
        if " ".join(target) in text:
            share = len(text[:text.index(" ".join(target))].split()) / max(len(text.split()), 1)
            return round(max(0.0, cue["at"] + (cue["end"] - cue["at"]) * share - LEAD), 3)
    return None


def scene(p: BeatPlan, clip: dict, source_refs: list[str] | None = None) -> dict:
    items = [{**i.model_dump(), "at": _cue(i.label, clip)} for i in p.items]
    return {"version": VERSION, "system": SYSTEM, "layout": p.layout, "title": p.title,
            "items": items, "links": [{"from": l.source, "to": l.target, "label": l.label} for l in p.links],
            "source_refs": source_refs or [],
            "timing": "word timings" if all(i["at"] is not None for i in items) else "estimated staging"}


def allowed(content: dict | None, source_texts: list[str]) -> set[str]:
    texts = list(source_texts) + [c.get("statement", "") for c in ((content or {}).get("approved") or {}).values()]
    return number_set(texts)
