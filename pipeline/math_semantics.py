"""Phase 2 Final — Structured Semantic Mathematical Equivalence Verifier (SymPy).

Compares a source mathematical expression against a reconstructed/rendered expression
using symbolic simplification and numerical substitution tests to detect:
- Broken logarithm grouping: ln(a/b) vs ln(a)/b
- Wrong signs, missing exponents, changed fraction denominators, wrong constants
"""
from __future__ import annotations

import io
import math
import re
import tokenize
from typing import Any

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)


def _normalize_to_sympy(expr: str) -> str:
    """Convert common plain/LaTeX math into a clean SymPy-parseable expression string."""
    s = (expr or "").strip()
    # Keep RHS if equation has '=' (e.g. 'E_Na = 26 ln(a/b)' -> compare RHS or full LHS-RHS)
    s = s.replace("−", "-").replace("×", "*").replace("·", "*").replace("÷", "/")
    s = re.sub(r"\\left|\\right|\\,|\\;|\\:|\\!", "", s)
    s = re.sub(r"\\(?:mathrm|text)\{[^}]*\}", "", s)
    # Convert \frac{a}{b} -> ((a)/(b)) iteratively (innermost first)
    for _ in range(8):
        nxt = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", s)
        if nxt == s:
            break
        s = nxt
    s = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", s)
    s = re.sub(r"\\(ln|log|sin|cos|tan|exp)\b", r"\1", s)
    # Normalize Greek backslash commands to clean identifiers
    s = re.sub(r"\\(alpha|beta|gamma|delta|Delta|eta|theta|lambda|mu|pi|rho|sigma|tau|phi|psi|omega)\b", r"\1", s)
    # Normalize concentration brackets [Na^+]_o -> Na_o, [Cl^-]_i -> Cl_i
    s = re.sub(r"\[\s*([A-Za-z]+)(?:\^?\{?[+-]?\d*\}?)?\s*\](?:_\{?([A-Za-z0-9]+)\}?)?", lambda m: f"{m.group(1)}_{m.group(2) or 'c'}", s)
    # Normalize subscripts a_{b} -> a_b
    s = re.sub(r"([A-Za-z]+)_\{([A-Za-z0-9]+)\}", r"\1_\2", s)
    # Normalize exponents ^{2} -> **(2)
    s = re.sub(r"\^\{([^{}]+)\}", r"**(\1)", s)
    s = s.replace("^", "**")
    # Strip trailing units like mV, m/s, J/K, (12.13)
    s = re.sub(r"\(\d+\.\d+\)\s*$", "", s)
    s = re.sub(r"\b(?:mV|mL|bpm|mmHg|deg)\b", "", s)
    return s.strip()


def _parse_side(expr: str) -> sp.Expr | None:
    norm = _normalize_to_sympy(expr)
    if not norm:
        return None
    if "=" in norm:
        parts = [p.strip() for p in norm.split("=") if p.strip()]
        norm = parts[-1] if parts else norm
    allowed_ops = {"+", "-", "*", "/", "**", "(", ")"}
    # SymPy parses through Python evaluation. Keep the lexer to arithmetic and
    # named math symbols and prevent it from seeing arbitrary globals or builtins.
    constructors = {
        "Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational,
        "Symbol": sp.Symbol, "Function": sp.Function,
    }
    try:
        for token in tokenize.generate_tokens(io.StringIO(norm).readline):
            if token.type == tokenize.NAME:
                if token.string.startswith("_") or "__" in token.string or token.string in constructors:
                    return None
            elif token.type == tokenize.OP:
                if token.string not in allowed_ops:
                    return None
            elif token.type not in (tokenize.NUMBER, tokenize.NEWLINE, tokenize.ENDMARKER):
                return None
        local_dict = {
            "ln": sp.log, "log": sp.log, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
            "exp": sp.exp, "sqrt": sp.sqrt, "pi": sp.pi, "e": sp.E,
        }
        return parse_expr(
            norm, local_dict=local_dict, global_dict={"__builtins__": {}, **constructors},
            transformations=_TRANSFORMS,
        )
    except (SyntaxError, tokenize.TokenError, TypeError, ValueError, NameError):
        return None


def verify_equation_equivalence(source_expr: str, candidate_expr: str, tol: float = 1e-4) -> dict[str, Any]:
    """Verify whether `candidate_expr` is mathematically equivalent to `source_expr`
    via symbolic simplification + numerical substitution across multiple test points."""
    e1 = _parse_side(source_expr)
    e2 = _parse_side(candidate_expr)
    if e1 is None or e2 is None:
        return {
            "verifiable": False,
            "equivalent": None,
            "reason": "One or both expressions could not be parsed symbolically.",
        }

    # 1. Exact symbolic equivalence
    try:
        diff = sp.simplify(e1 - e2)
        if diff == 0:
            return {"verifiable": True, "equivalent": True, "method": "symbolic_exact"}
    except Exception:
        pass

    # 2. Numerical substitution across 3 positive prime-spaced test points
    syms = sorted(e1.free_symbols | e2.free_symbols, key=lambda x: x.name)
    test_vals = [
        {sym: 2.3 + 1.7 * i for i, sym in enumerate(syms)},
        {sym: 7.1 + 3.1 * i for i, sym in enumerate(syms)},
        {sym: 14.5 + 2.9 * i for i, sym in enumerate(syms)},
    ]
    checked = 0
    for subs in test_vals:
        try:
            v1 = complex(e1.evalf(subs=subs))
            v2 = complex(e2.evalf(subs=subs))
            if not (math.isfinite(v1.real) and math.isfinite(v2.real)):
                continue
            checked += 1
            denom = max(1.0, abs(v1), abs(v2))
            if abs(v1 - v2) / denom > tol:
                return {
                    "verifiable": True,
                    "equivalent": False,
                    "method": "numerical_substitution",
                    "source_value": round(v1.real, 4),
                    "candidate_value": round(v2.real, 4),
                    "reason": f"Semantic mismatch: source evaluates to {v1.real:.4g} vs candidate {v2.real:.4g}.",
                }
        except Exception:
            continue

    if checked == 0:
        return {"verifiable": False, "equivalent": None, "reason": "No finite numerical evaluation points."}
    return {"verifiable": True, "equivalent": True, "method": "numerical_substitution", "points_checked": checked}
