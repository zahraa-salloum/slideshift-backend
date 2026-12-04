"""Versioned scene data for source-grounded systems drawn by Papermorph.

The source review supplies evidence. This module recognizes supported mechanisms,
reconstructs their state, and compiles narration cues. The renderer owns layout.
"""
from __future__ import annotations

import math
import re

from . import board_math, illustrated_video, network_scene, video_render
from .checks.narration import spoken

VERSION = 1
SERIES = "series_charge"
FIFO = "bounded_fifo"
NETWORK = network_scene.NETWORK
PROMPTS = {
    NETWORK: network_scene.PROMPT,
    SERIES: (
        "Introduce the connected circuit and the initially uncharged capacitor. Say when the switch closes, "
        "how current and capacitor voltage change, and when the curve reaches one time constant. Explain "
        "the source equation and the gradual approach to the source voltage. These actions can drive the drawing. "
        "Speak in complete explanatory sentences. A bare equality is never a narrated beat. Let the screen show "
        "the expression while you explain what its quantities measure and why the graph changes. For the time "
        "constant, use the original source statement that relates it to the voltage along the curve."
    ),
    FIFO: (
        "Describe the producer, queue and consumer. Say when a message enters the tail and when the consumer "
        "removes the head. Explain the full and empty cases separately where possible, including who waits "
        "and what lets them resume. Connect each action to the source claim it demonstrates."
    ),
}
_SCALE = ("zero", "one", "two", "three", "four", "five", "six")
_EXP = re.compile(r"(?<!\w)v_?c\(t\)\s*=\s*v_?s\s*\(1\s*[-−]\s*exp\(-t\s*/\s*\(r\s*c\)\)\)", re.I)
_INITIAL = re.compile(r"\binitially uncharged\b|\bv_?c\s*\(0\)\s*=\s*0\b", re.I)
_SWITCH = r"\b(?:clos(?:e|es|ed|ing)\s+(?:the\s+)?switch|switch\s+(?:then\s+)?clos(?:es|ed))\b"
_TAU = r"\b(?:at\s+(?:one\s+)?time constant|at\s+t\s*(?:=|equals)\s*tau|at\s+tau|one\s+time constant)\b"
_FULL = r"\b(?:queue is full|full queue)\b"
_EMPTY = r"\b(?:queue is empty|empty queue|when empty)\b"
_RESUME = r"\bproducer\b.{0,34}\b(?:resumes?|can proceed|can continue|tries again)\b"
_TAIL = r"\b(?:puts?|places?|adds?|insert(?:s|ed)?|enqueues?|enters?)\b.{0,55}\b(?:tail|queue)\b|\bat the tail\b"
_HEAD = r"\b(?:remov(?:e|es|ed)|tak(?:e|es)|dequeues?|leaves?|empties)\b.{0,48}\b(?:head|slot|message)\b|\b(?:longest|oldest)\s+.{0,24}\bleaves? first\b"


def _text(value: str) -> str:
    return " ".join(spoken(value).replace("−", "-").casefold().split())


def source_system(entries: dict, review: dict, earlier: dict | None = None) -> dict:
    """Recognize one system supported by entries cited in the approved content review. `earlier`: the approved
    claims of the earlier parts of the same chapter, so a backward pass part keeps its network."""
    if net := network_scene.recognize(review, earlier):  # phase 5: a network rebuilt from its formulas and values
        return net
    approved_refs = {ref for claim in review["approved"].values() for ref in claim["sources"]}
    evidence = {ref: _text(row["text"]) for ref, row in entries.items()
                if ref in approved_refs and row.get("text") and row.get("kind") != "figure"}
    series = [ref for ref, text in evidence.items()
              if all(word in text for word in ("resistor", "capacitor", "series", "dc source"))
              and not re.search(r"\b(?:parallel|not|discharg\w*)\b", text)]
    switch = [ref for ref, text in evidence.items() if re.search(_SWITCH, text) and "current" in text
              and not re.search(r"\b(?:does not|prevents|reverses)\b", text)]
    initial = [ref for ref, text in evidence.items() if _INITIAL.search(text)]
    formulas = [(ref, match.group()) for ref, row in entries.items() if ref in evidence
                for match in _EXP.finditer(" ".join(row["text"].split()))]
    if series and switch and initial:
        unique = {re.sub(r"\s+", "", formula).casefold() for _, formula in formulas}
        formula_ref, formula = formulas[0] if len(unique) == 1 else ("", "")
        related = [ref for ref, text in evidence.items()
                   if re.search(r"\b(?:capacitor|charging curve|time constant)\b", text)]
        tau = [(ref, match.group()) for ref, row in entries.items() if ref in evidence
               for match in re.finditer(r"\b(?:tau|τ)\s*=\s*R\s*C\b", " ".join(row["text"].split()), re.I)]
        initial_equation = next((match.group() for ref in initial
                                 if (match := re.search(r"\bv_?c\s*\(0\)\s*=\s*0\b",
                                                        " ".join(entries[ref]["text"].split()), re.I))), "")
        return {"system": SERIES, "source_refs": sorted(set(series + switch + initial + related + ([formula_ref] if formula_ref else []))),
                "equation": formula, "tau": tau[0][1] if tau else "", "initial_equation": initial_equation,
                "printed_reference": any(re.search(r"\b(?:about\s+)?63\s*(?:%|percent)", _text(row["text"]))
                                         and re.search(r"\b(?:tau|time constant)\b", _text(row["text"]))
                                         for row in entries.values() if row.get("text"))}

    book = " ".join(evidence.values())
    if not (re.search(r"\bfirst[ -]in[ ,\-]+first[ -]out\b|\bfifo\b", book)
            and re.search(r"\bproducer\b.{0,75}\btail\b", book)
            and re.search(r"\bconsumer\b.{0,75}\bhead\b", book)):
        return {}
    capacities = set()
    for text in evidence.values():
        pattern = r"\bqueue\s+(?:with|has|of)\s+(\w+)\s+slots?\b|\bqueue\b.{0,28}\bcapacity of (\w+)\b"
        for match in re.finditer(pattern, text):
            count = next(g for g in match.groups() if g is not None)
            if count in _SCALE:
                capacities.add(_SCALE.index(count))
            elif count.isascii() and count.isdecimal() and len(count) <= 2:
                capacities.add(int(count))
    if len(capacities) != 1 or not 2 <= next(iter(capacities)) <= 6:
        return {}
    related = [ref for ref, text in evidence.items() if re.search(r"\b(?:queue|message|fifo)\b", text)]
    return {"system": FIFO, "source_refs": sorted(related), "capacity": capacities.pop(),
            "full_waits": bool(re.search(r"\b(?:queue is full|full queue)\b.{0,65}\b(?:wait|waits|waiting)\b", book)),
            "empty_waits": bool(re.search(r"\b(?:queue is empty|empty queue)\b.{0,65}\b(?:wait|waits|waiting)\b", book))}


def _cue(pattern: str, clip: dict) -> float | None:
    if clip.get("estimated_timing"):
        return None
    words = clip.get("words") or []
    text = ""
    offsets = []
    for word, start, _ in words:
        offsets.append((len(text), start))
        text += _text(word) + " "
    match = re.search(pattern, text)
    if not match:
        return None
    start = next(at for pos, at in reversed(offsets) if pos <= match.start())
    if not math.isfinite(start) or not 0 <= start < clip["voice"]:
        return None
    return round(start, 4)


def charge(elapsed: float) -> dict:
    """Ideal capacitor voltage Vc/Vs and current I/I0 at elapsed time in units of RC."""
    return {"voltage": -math.expm1(-elapsed), "current": math.exp(-elapsed)}


def queue_event(state: list[str], action: str, capacity: int, next_message: str = "") -> tuple[str, list[str], bool]:
    """Apply an enqueue/dequeue while preserving FIFO order and capacity on a blocked action."""
    if action == "enqueue":
        message = next_message or (chr(ord(state[-1]) + 1) if state else "A")
        return (message, [*state, message], True) if len(state) < capacity else (message, list(state), False)
    if action == "dequeue":
        return (state[0], state[1:], True) if state else ("", [], False)
    raise ValueError("Unknown queue action")


def plan(system: dict, beat: dict, clip: dict, review: dict, previous: dict | None = None) -> dict:
    """Select a representation and produce the same declarative envelope for either system."""
    if not system:
        return {}
    if system["system"] == NETWORK:
        return network_scene.plan(system, beat, clip, review, _cue)
    cited = {ref for key in (beat.get("scene") or {}).get("claim_ids", [])
             if (claim := review["approved"].get(key)) and claim["section"] == beat["section"]
             for ref in claim["sources"]}
    if not cited.intersection(system["source_refs"]):
        return {}
    text = _text(beat["say"])
    scene = {"version": VERSION, "system": system["system"], "source_refs": system["source_refs"],
             "beat_refs": sorted(cited.intersection(system["source_refs"]))}
    if system["system"] == SERIES:
        choices = (
            ("switch", _SWITCH),
            ("reference", _TAU),
            ("approach", r"\b(?:approaches?|approaching|gradual approach)\b.{0,70}\b(?:source voltage|v[\s_]*s)\b"),
            ("charge", r"\b(?:capacitor voltage|current|voltage difference)\b.{0,64}\b(?:rises?|falls?|increases?|decreases?|drops?|starts?)\b"),
        )
        matches = [(found.start(), step, pattern) for step, pattern in choices if (found := re.search(pattern, text))]
        if matches:
            _, step, pattern = min(matches)
            at = _cue(pattern, clip)
        elif re.search(r"\b(?:resistor|capacitor|dc source|initially uncharged)\b", text):
            step, at = "setup", None
        else:
            return {}
        if step == "reference" and not system["equation"]:
            return {}
        end = {"setup": 0, "switch": .55, "charge": .85, "reference": 1, "approach": 4}[step]
        start = (previous or {}).get("until", 0)
        if not 0 <= start < end or step in ("setup", "switch"):
            start = 0
        return {**scene, "step": step, "at": at, "timing": _timing([at], step == "setup"),
                "from": start, "until": end,
                "reference": charge(1) if system["equation"] else None,
                "samples": [charge(n / 16) for n in range(65)] if system["equation"] else [],
                "equation": system["equation"], "tau": system["tau"],
                "initial_equation": system["initial_equation"], "printed_reference": system["printed_reference"]}

    full = system["full_waits"] and bool(re.search(_FULL, text))
    empty = system["empty_waits"] and bool(re.search(_EMPTY, text))
    instructions = []
    capacity = system["capacity"]
    if full:
        initial = list("ABCDEF"[:capacity])
        instructions = [("enqueue", _FULL)]
        if head := re.search(_HEAD, text):
            instructions.append(("dequeue", _HEAD))
            if (resume := re.search(_RESUME, text)) and resume.start() > head.start():
                instructions.append(("enqueue", _RESUME))
    elif empty:
        initial = []
        instructions = [("dequeue", _EMPTY)]
    elif re.search(r"\b(?:queue|fifo|first[ -]in|message|producer|consumer)\b", text):
        initial = ["A"]
        instructions = [(action, pattern) for action, pattern in (("enqueue", _TAIL), ("dequeue", _HEAD))
                        if re.search(pattern, text)]
        if re.search(r"\b(?:fifo|first[ -]in)\b", text) and all(action != "enqueue" for action, _ in instructions):
            initial = ["A", "B"]
            if not instructions:
                instructions = [("dequeue", r"\b(?:fifo|first[ -]in)\b")]
    else:
        return {}
    instructions.sort(key=lambda item: re.search(item[1], text).start())
    events = []
    state = initial
    pending = ""
    for action, pattern in instructions:
        message, after, accepted = queue_event(state, action, capacity, pending)
        if action == "enqueue":
            pending = "" if accepted else message
        events.append({"action": action, "message": message, "accepted": accepted,
                       "before": state, "after": after, "at": _cue(pattern, clip)})
        state = after
    if full and empty:
        events.append({"action": "example", "message": "", "accepted": True, "before": state, "after": [],
                       "at": _cue(_EMPTY, clip)})
        events.append({"action": "dequeue", "message": "", "accepted": False, "before": [], "after": [],
                       "at": events[-1]["at"]})
        state = []
    return {**scene, "step": "queue", "capacity": capacity, "initial": initial,
            "events": events, "final": state, "timing": _timing([event["at"] for event in events], not events)}


def _timing(cues: list[float | None], still: bool) -> str:
    if still:
        return "static state"
    return "word timings" if all(at is not None for at in cues) else "estimated staging"


def typeset(text: str) -> str:
    """A short label of the network scene as MathML, or "" to keep it as text: a label with a word in it
    ("activation = sigmoid", "actual output = 0.03") would be typeset as a row of italic letters."""
    if not text or re.search(r"[A-Za-z]{4,}", text):
        return ""
    return board_math.mathml(text) or ""


def render(heading: str, scene: dict) -> str:
    """Serialize trusted data. Only the fixed renderer can choose graphics or positions."""
    data = scene
    if scene["system"] == NETWORK and scene.get("equation"):
        data = {**scene, "math": board_math.mathml(scene["equation"]) or board_math.inline_html(scene["equation"])}
    if scene["system"] == NETWORK:
        # The givens, the goal and each backward step's name typeset as maths, like the card under the network:
        # as plain text "(∂ J)/(∂ a₁⁽²⁾) = 0.835" ran outside the Given box (Razan, backprop part 3, 4 December 2026).
        data = {**data,
                "givens_math": [typeset(given) for given in scene.get("givens") or []],
                "goal_math": typeset(scene.get("goal_label") or ""),
                "events": [{**event, "name_math": typeset(event["name"])} if event.get("name") else event
                           for event in scene.get("events") or []]}
    if scene["system"] == SERIES:
        starts_here = scene["step"] in ("setup", "switch")
        eq = scene["initial_equation"] if starts_here else scene["equation"]
        data = {**scene, "math": (board_math.mathml(eq) or board_math.inline_html(eq)) if eq else "",
                "tau_math": board_math.inline_html(scene["tau"]) if scene["step"] == "reference" and scene["tau"] else ""}
    return (
        "const p = panel(0);\n"
        f"LINES(p, {video_render.js_string(heading)}, {{x: 800, y: 102, w: 1360, h: 78, size: 44, "
        "weight: 700, anchor: 'middle', middle: true, fill: COL.task, o: 1});\n"
        f"SS_SEMANTIC(p, {video_render.js_json(data)}, D);"
    )
