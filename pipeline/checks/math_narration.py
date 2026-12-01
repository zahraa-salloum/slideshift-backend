"""Checks for math mistakes the source wording check cannot catch."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from . import equations
from .narration import spoken

_NUM = r"(?:0|[1-9]\d*)(?:\.\d+)?"
_ARITHMETIC = re.compile(rf"(?<![\w.])(?P<terms>{_NUM}(?:\s*[+\u2212-]\s*{_NUM})+)"
                         rf"\s*(?:=|\u2248)\s*(?P<result>{_NUM})(?![\w]|\.\d)")
_SPOKEN_ADD = re.compile(rf"\badd\s+(?P<left>{_NUM})\s+and\s+(?P<right>{_NUM})\s+"
                         rf"(?:to get|to give|which gives|to reach)\s+(?P<result>{_NUM})\b", re.I)
_FUNCTION = re.compile(r"\b([A-Za-z])(?:\s*\(\s*([0-9]+)\s*\)|\s+of\s+([0-9]+))")
_MATH_SOUND = re.compile(r"[\x00-\x08\x0b-\x1f\ue000-\uf8ff\ufffd\ua74e\ua74f]|"
                         r"\u222b[\u2070-\u209f]*(?:[a-z\u1d00-\u1d7f]){2,}", re.I)


@dataclass(frozen=True)
class Conflict:
    terms: str
    printed: str
    expected: str
    functions: tuple[tuple[str, str], ...]

    @property
    def calculation(self) -> str:
        return f"{self.terms} = {self.expected}"


def _functions(text: str) -> tuple[tuple[str, str], ...]:
    # Capital F (a cumulative distribution) and small f (a probability mass function) are distinct.
    return tuple(sorted((name, argument or spoken_argument) for name, argument, spoken_argument in _FUNCTION.findall(text)))


def source_conflicts(texts: list[str]) -> list[Conflict]:
    """Find independently computable disagreements in the source's simple sums and differences."""
    conflicts = []
    for text in texts:
        normalized = unicodedata.normalize("NFKC", text)
        for match in _ARITHMETIC.finditer(normalized):
            terms, result = match.group("terms", "result")
            if not equations.false(f"{terms} = {result}"):
                continue
            value = equations.value(terms)
            if value is not None:
                conflicts.append(Conflict(terms, result, format(value, ".12g"), _functions(normalized[:match.start()])))
    return list(dict.fromkeys(conflicts))


_SUPPORT_RANGE = re.compile(rf"(-?{_NUM})\s*(?:<=?|\u2264)\s*([xy])\s*(?:<=?|\u2264)\s*(-?{_NUM})", re.I)
_CONDITION = re.compile(
    rf"(?:\bf\s*\([^)]*?[/|]\s*|\b(?:given|condition(?:ed|ing) on)\s+)([xy])\s*"
    rf"(?:=|equals?\b|is(?:\s+equal\s+to)?\b)\s*(-?{_NUM})\b", re.I)


def rectangular_support(texts: list[str]) -> dict[str, tuple[float, float]]:
    """Bounds from an unambiguous joint density definition in the source section."""
    candidates = set()
    for text in texts:
        normalized = unicodedata.normalize("NFKC", text)
        if re.search(r"\bf\s*\(\s*x\s*,\s*y\s*\)\s*=", normalized, re.I):
            cells = tuple(sorted((axis.lower(), float(low), float(high))
                                 for low, axis, high in _SUPPORT_RANGE.findall(normalized)))
            if len(cells) == 2 and {cell[0] for cell in cells} == {"x", "y"}:
                candidates.add(cells)
    return {axis: (low, high) for axis, low, high in next(iter(candidates))} if len(candidates) == 1 else {}


def check(text: str, conflicts: list[Conflict], *, explain: bool = True,
          support: dict[str, tuple[float, float]] | None = None) -> tuple[str, str] | None:
    plain = spoken(text)
    if _MATH_SOUND.search(plain):
        return "unreadable_notation", "Replace corrupt equation symbols with a short explanation of the operation."

    normalized = unicodedata.normalize("NFKC", plain)
    if support and ("density" in normalized.lower() or re.search(r"\bf\s*\([^)]*[/|]", normalized, re.I)):
        if match := _CONDITION.search(normalized):
            axis, value = match.groups()
            low, high = support[axis.lower()]
            if (not low <= float(value) <= high and
                    not re.search(r"\bundefined\b|\bcannot\s+(?:be defined|condition|evaluate)\b", normalized, re.I)):
                return "outside_support", (f"{axis} = {value} lies outside the stated support [{low:g}, {high:g}]. "
                                           "Explain why the conditional density is undefined there.")
    numeric = re.sub(r"\b(?:plus|added to)\b", "+", normalized, flags=re.I)
    numeric = re.sub(r"\bminus\b", "-", numeric, flags=re.I)
    numeric = re.sub(r"\b(?:equals|is(?: about)?|gives|to get)\b", "=", numeric, flags=re.I)
    for match in _ARITHMETIC.finditer(numeric):
        terms, result = match.group("terms", "result")
        if equations.false(f"{terms} = {result}"):
            expected = equations.value(terms)
            return "arithmetic", f"The result {result} is inconsistent. Recompute {terms} (it gives {expected:.12g})."
    for match in _SPOKEN_ADD.finditer(normalized):
        left, right, result = match.group("left", "right", "result")
        if equations.false(f"{left} + {right} = {result}"):
            expected = equations.value(f"{left} + {right}")
            return "arithmetic", f"Adding {left} and {right} gives {expected:.12g}. Explain the operation with the checked result."
    functions = _functions(normalized)
    for conflict in conflicts:
        if (conflict.functions and functions == conflict.functions
                and re.search(rf"(?<![\d.]){re.escape(conflict.printed)}(?!\d|\.\d)", normalized)):
            return "arithmetic", f"The source lists two inconsistent results. Use the independently checked {conflict.calculation}."
    if explain and equation_dump(plain):
        return "equation_dump", "Explain what the calculation measures and why the operation is used. Let the screen show the formula."
    return None


def equation_dump(text: str) -> bool:
    """An equation read out with fewer than five real words around it."""
    plain = spoken(text)
    return ("=" in plain or "\u222b" in plain) and len(re.findall(r"\b[a-zA-Z]{3,}\b", plain)) < 5


def explains(text: str) -> bool:
    """An explanation in words (five or more real words), so the beat's equation is explained."""
    return len(re.findall(r"\b[a-zA-Z]{3,}\b", spoken(text or ""))) >= 5
