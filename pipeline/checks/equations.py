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


def cut(text: str) -> bool:
    """True when the line stops inside an equation."""
    body = text.rstrip(_TRAILING)
    if not body or body.endswith(tuple(RADICAL)) or body.endswith(_ENDS_OPEN):
        return True
    # A root sign must have a number, a letter or a bracket right after it.
    return bool(re.search(rf"[{RADICAL}](?![\s]*[\w(])", body)) or bool(re.search(rf"[{RADICAL}]\s+=", body))


def _python(side: str) -> str | None:
    """`side` as a Python arithmetic expression, or None when it is not plain arithmetic."""
    expr = side.strip().rstrip(_TRAILING).replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    expr = expr.replace("∛", "³√").replace("∜", "⁴√")

    def root(match: re.Match) -> str:
        index = match[1].translate(_SUPER) if match[1] else "2"
        return f"R({match[2]},{index})"
    expr = re.sub(rf"([{_SUPERS}]*)√\s*(\d+(?:\.\d+)?|\([^()]*\))", root, expr)
    expr = re.sub(rf"([\d)])([{_SUPERS}]+)", lambda m: f"{m[1]}**({m[2].translate(_SUPER)})", expr)
    expr = re.sub(r"(\d|\))\s*(R\(|\()", r"\1*\2", expr)       # 4√3 is 4 × √3
    if re.search(r"[^\d\s.+\-*/(),R]", expr) or not re.search(r"\d", expr):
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


def _close(a: float, b: float, written: str) -> bool:
    # A side written with decimals is rounded: √79 = 8.8882 is right to four places.
    places = max((len(d) for d in re.findall(r"\d\.(\d+)", written)), default=None)
    if places is not None:
        return abs(a - b) <= 0.6 * 10 ** -places + 1e-9
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def false(text: str) -> bool:
    """True when two sides of the line are plain arithmetic and do not agree."""
    sides = [side for side in re.split(r"=|≈", text.split(",")[0]) if side.strip()]
    values = [(value(side), side) for side in sides]
    known = [(v, side) for v, side in values if v is not None]
    return any(not _close(a, b, sa + sb) for (a, sa), (b, sb) in zip(known, known[1:]))


def sound(text: str) -> bool:
    """A line the video may draw as an equation: not cut, and not false arithmetic."""
    return not cut(text) and not false(text)
