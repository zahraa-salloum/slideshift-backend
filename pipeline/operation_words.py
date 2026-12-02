"""What a worked step does, in words written by code (VIDEO_QUALITY_PLAN phase 6, row R116).

Teacher narration that only reads an equation ("This yields a1(2) = 1 / (1 + e^(-0.48)) = 0.6177.") fails the
math narration check, and in a worked exercise nearly every beat is like that: 16 beats of a backpropagation rerun
failed and the chapter made no video. When such a beat has no explanation, code adds one sentence naming the
operation. The sentences are fixed, carry no numbers and no names, and are shown as an added explanation, so they
can not change or invent a value.
"""
from __future__ import annotations

import re

from .network_scene import normal

# Most specific first. Each pattern reads the normalised equation (network_scene.normal).
OPERATIONS = [
    ("sigmoid_slope", r"\(?(\d*\.?\d+)\)?\s*\*\s*\(\s*1\s*-\s*\1\s*\)|σ\([^)]*\)\s*\*\s*\(?\s*1\s*-\s*σ",
     "This is the slope of the sigmoid at that point: its output times one minus its output."),
    ("sigmoid", r"1\s*/\s*\(\s*1\s*\+\s*e|σ\(|sigmoid",
     "The sigmoid squashes the node's input into a value between zero and one, which becomes its activation."),
    ("error", r"\b(error|cost|loss)\s*=|(^|\s)J\s*=",
     "The error measures how far the network's output is from the target output."),
    ("update", r"Θ\d+\(\d\)\s*=\s*-?\d*\.?\d+\s*-|α|learning rate|\bupdat",
     "Gradient descent moves the weight a small step against its gradient, scaled by the learning rate."),
    ("chain", r"∂[^=]*\*[^=]*∂",
     "The chain rule multiplies these local slopes to find how the error changes with the weight."),
    ("partial", r"∂",
     "This partial derivative says how much one quantity changes when the other changes a little."),
    ("weighted_sum", r"Θ\d+\(\d\)\s*\*\s*a|\(\s*-?\d*\.?\d+\s*\*\s*-?\d*\.?\d+\s*\)\s*\+",
     "Each input is multiplied by its weight and the products are added with the bias to give the node's input."),
]
GENERIC = "This step works out the value that the next step of the method needs."


def operation(text: str) -> str:
    """The kind of worked step in the text, or '' when it holds no equation."""
    plain = normal(text)
    if "=" not in plain:
        return ""
    for name, pattern, _ in OPERATIONS:
        if re.search(pattern, plain, re.I):
            return name
    return "generic"


def sentence(text: str) -> str:
    kind = operation(text)
    return next((words for name, _, words in OPERATIONS if name == kind), GENERIC if kind else "")


def explain_bare_equations(beats: list[dict], is_dump) -> list[int]:
    """Give each beat that only reads an equation, and has no explanation, the sentence of its operation.
    Returns the beats changed (1 based). `is_dump(text)` is the math narration check's own rule."""
    changed = []
    for number, beat in enumerate(beats, 1):
        if beat.get("explain") or not is_dump(beat.get("say", "")):
            continue
        if words := sentence(beat["say"]):
            beat["explain"] = words
            beat["explained_by"] = "code"
            changed.append(number)
    return changed
