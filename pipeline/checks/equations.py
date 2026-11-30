"""Is a line of book text a complete, true equation? Used before the video draws one large.

The powers deck showed "√ ab = √" and "25 = 4 × 5 = 20" on screen: pieces of equations the
PDF reader had split (row R32). Words of the book, so the text checks passed them. This check
refuses an equation that is cut (a root sign or an operator with nothing after it) and one whose
sides are plain arithmetic that does not agree. An equation with letters is only checked for cuts.
"""
from __future__ import annotations

import ast
import math
import operator
import re

RADICAL = "√∛∜"
_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_SUPERS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"
_TRAILING = " .,;:"
_ENDS_OPEN = ("×", "÷", "+", "−", "-", "=", "*", "/", "^")
_BROKEN = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ue000-\uf8ff\ufffd]")
_LIST_PREFIX = re.compile(r"^\(?\d{1,2}\)\s+")
_SI_SCALE = {"G": 1e9, "M": 1e6, "k": 1e3, "K": 1e3, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "n": 1e-9, "p": 1e-12}
_UNIT = re.compile(
    r"(?<![A-Za-z_])(\d+(?:\.\d+)?)\s*"
    r"(?:(G|M|k|K)(?:Ω|ohms?|Hz|V|A|W|F|H|m)?(?![A-Za-z_])"
    r"|(m)(?:A|V|W|s|F|H|m|Ω|ohms?|Hz)(?![A-Za-z_])"
    r"|(u|µ|μ|n|p)(?:A|V|W|s|F|H|m|Ω|ohms?|Hz)?(?![A-Za-z_])"
    r"|(?:Volts?|ohms?|Hz|Ω|V|A|W|F|H)(?![A-Za-z_]))",
)


def cut(text: str) -> bool:
    """True when the line stops inside an equation or holds broken symbol-font bytes."""
    if _BROKEN.search(text):
        return True
    body = _LIST_PREFIX.sub("", text.strip()).rstrip(_TRAILING)
    if not body or body.endswith(tuple(RADICAL)) or body.endswith(_ENDS_OPEN):
        return True
    if body.count("(") != body.count(")"):
        return True
    # A root sign must have a number, a letter or a bracket right after it.
    return bool(re.search(rf"[{RADICAL}](?![\s]*[\w(])", body)) or bool(re.search(rf"[{RADICAL}]\s+=", body))


def _unit_value(match: re.Match) -> str:
    num = match.group(1)
    prefix = match.group(2) or match.group(3) or match.group(4) or ""
    if prefix:
        return f"({num}*{_SI_SCALE[prefix]})"
    return num


def _python(side: str) -> str | None:
    """`side` as a Python arithmetic expression, or None when it is not plain arithmetic."""
    expr = side.strip().rstrip(_TRAILING).replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    expr = expr.replace("∛", "³√").replace("∜", "⁴√")
    expr = _UNIT.sub(_unit_value, expr)

    def root(match: re.Match) -> str:
        index = match[1].translate(_SUPER) if match[1] else "2"
        return f"R({match[2]},{index})"
    expr = re.sub(rf"([{_SUPERS}]*)√\s*(\d+(?:\.\d+)?|\([^()]*\))", root, expr)
    expr = re.sub(rf"([\d)])([{_SUPERS}]+)", lambda m: f"{m[1]}**({m[2].translate(_SUPER)})", expr)
    expr = re.sub(r"(\d|\))\s*(R\(|\()", r"\1*\2", expr)       # 4√3 is 4 × √3
    if re.search(r"[^\d\s.+\-*/(),ReE]", expr) or not re.search(r"\d", expr):
        return None
    if re.search(r"(?<!\d)[eE]|[eE](?![+-]?\d)", expr):
        return None
    return expr


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow}


def _value(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _value(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _value(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _value(node.left), _value(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 12 or abs(left) > 1e6):
            raise ValueError("too large")
        return _OPS[type(node.op)](left, right)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "R"
            and len(node.args) == 2 and not node.keywords):
        value, index = _value(node.args[0]), _value(node.args[1])
        if value < 0 or index <= 0:
            raise ValueError("no real root")
        return value ** (1 / index)
    raise ValueError("not arithmetic")


def value(side: str) -> float | None:
    expr = _python(side)
    if expr is None:
        return None
    try:
        return _value(ast.parse(expr, mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError):
        return None


_PLAIN = re.compile(r"[-−]?\d+(?:\.\d+)?\s*[A-Za-zΩµμ%]{0,4}")


def _places(side: str) -> int | None:
    return max((len(d) for d in re.findall(r"\d\.(\d+)", side)), default=None)


def _close(a: float, b: float, left: str, right: str = "") -> bool:
    # A side written with decimals is rounded: √79 = 8.8882 is right to four places. A calculation beside one
    # written number is held to that number's places, since it is the rounded result: "2.9957 / 1.0986 ≈ 2.727"
    # is 2.72684 to three places (logarithms sheet). Two written numbers must agree to the finer one ("0.7V =
    # 0.66V" is false).
    plain = [_places(side) for side in (left, right) if _PLAIN.fullmatch(side.strip())]
    if len(plain) == 1:
        places = plain[0]
    else:
        written = [p for p in (_places(left), _places(right)) if p is not None]
        places = max(written) if written else None
    if places is not None:
        return abs(a - b) <= 0.6 * 10 ** -places + 1e-9
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def false(text: str) -> bool:
    """True when two sides of the line are plain arithmetic and do not agree."""
    sides = [side for side in re.split(r"=|≈", text.split(",")[0]) if side.strip()]
    values = [(value(side), side) for side in sides]
    known = [(v, side) for v, side in values if v is not None]
    return any(not _close(a, b, sa, sb) for (a, sa), (b, sb) in zip(known, known[1:]))


def sound(text: str) -> bool:
    """A line the video may draw as an equation: not cut, and not false arithmetic."""
    return not cut(text) and not false(text)
