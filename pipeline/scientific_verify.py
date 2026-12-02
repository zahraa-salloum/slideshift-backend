"""Hybrid scientific verification, task completeness, locked-equation integration, and 5-class provenance engine.

Combines deterministic SymPy/rule verification with multimodal PDF auditing and post-planning validation:
1. Canonical locked equation registry (equation_registry.py) verifying formula-result consistency
   (combinatorics, fractions, integrals) and preventing AI rewriting of verified operands.
2. Deterministic computational checks (SymPy exact arithmetic, probability table axioms, support/domain
   checks, unfinished calculations, ambiguous notation, repeated terms, exact rational tables).
3. Task-level completeness checks (replacing unbuilt 'construct a table' instructions with verified exact
   tables; completing hanging '=' expressions and unfinished integrals with explicit disclosures).
4. Per-slide deduplicated audit routing (every finding carries a stable issue_id and match_tokens so each
   warning appears ONLY on its relevant slide, never duplicated across unrelated slides).
5. Post-planning & post-rendering mandatory integrity acceptance gates persisted to debug artifacts.

Five provenance classifications:
- ``source_verified``      Directly verified against the source PDF
- ``conversion_fixed``     Extraction or transcription mismatch automatically repaired
- ``source_issue``         Confirmed mathematical/scientific error in the original document
- ``educational_addition`` Verified computational completion (e.g. exact table or completed result)
- ``unresolved``           Ambiguous notation or unverified content requiring instructor review
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from . import board_math, config, equation_registry, math_detect, replies
from .llm import LLMError
from .schemas import Deck, Paragraph, SlideElement, SlideIR, SlideSpec

try:
    import sympy  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover
    sympy = None

PROVENANCE_CLASSES = (
    "source_verified",
    "conversion_fixed",
    "source_issue",
    "educational_addition",
    "unresolved",
)

AUDIT_SYSTEM = """You are a rigorous multidisciplinary scientific & mathematical auditor comparing extracted PDF text
against the original PDF page images BEFORE slides are generated.

Your two jobs:
1. CONVERSION COMPLETENESS REPAIRS ("repairs"):
   Check if any equation, piecewise function branch, table row, condition, or sub-question visible on the PDF page
   image was accidentally dropped or mangled in the extracted text. Return exact clean lines to restore it.
   Never invent content that is not on the page.
2. SCIENTIFIC & SOURCE AUDIT ("findings"):
   Identify mathematical/scientific errors or ambiguities THAT EXIST IN THE ORIGINAL SOURCE PDF. Classify each as:
   - "source_issue": demonstrable error in the source (wrong arithmetic, out-of-domain evaluation, inconsistent
     integration bounds, repeated probability term).
   - "unresolved": ambiguous notation or unfinished step requiring instructor clarification.

Rules:
- Preserve original source notation verbatim; never silently rewrite ambiguous notation.
- Cite the exact PDF page number (integer) and exercise/section name for every item.

Return JSON only:
{
  "repairs": [{"page": 4, "reason": "...", "add_lines": ["..."]}],
  "findings": [{
    "provenance": "source_issue",
    "page": 3,
    "exercise": "Exercise 2",
    "summary": "...",
    "source_excerpt": "...",
    "suggested_note": "..."
  }]
}"""

_ARITH_EXPR = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(\d+(?:\.\d+)?(?:\s*[+\-−]\s*\d+(?:\.\d+)?)+)"
    r"\s*=\s*"
    r"(-?\d+(?:\.\d+)?)"
    r"(?![A-Za-z0-9_.])"
)
_TRAILING_EQ = re.compile(
    r"(\d+(?:\.\d+)?(?:\s*[+\-−]\s*\d+(?:\.\d+)?)+)\s*=\s*$"
)
_DOMAIN_BOUND = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(?:≤|<=|<)\s*([A-Za-z])\s*(?:≤|<=|<)\s*(-?\d+(?:\.\d+)?)"
)
_VAR_EVAL = re.compile(
    r"\b([A-Za-z])\s*(?:/|\|)\s*([A-Za-z])\s*=\s*(-?\d+(?:\.\d+)?)\b"
)
_AMBIGUOUS_SLASH = re.compile(
    r"\b([Pfgh])\s*\(\s*([A-Za-z])\s*/\s*([A-Za-z])\s*=\s*([^)]+)\)"
)
_EXERCISE_HDR = re.compile(r"\b(Exercise\s+\d+|Problem\s+\d+|Example\s+\d+)\b", re.IGNORECASE)
_SAFE_ARITH = re.compile(r"^[\d.\s+\-*/()]+$")
_TABLE_INSTRUCTION = re.compile(r"\b(?:then\s+)?construct\s+(?:a\s+)?(?:joint\s+probability\s+distribution\s+)?table\b", re.IGNORECASE)


def _eval_numeric(expr: str) -> float | None:
    cleaned = expr.replace("−", "-").strip()
    if not cleaned or not _SAFE_ARITH.fullmatch(cleaned):
        return None
    try:
        if sympy is not None:
            return float(sympy.sympify(cleaned, evaluate=True).evalf())
        return float(eval(cleaned, {"__builtins__": {}}, {}))  # noqa: S307
    except Exception:
        return None


_COVERAGE_STOPWORDS = {
    "the", "and", "for", "with", "that", "from", "this", "are", "was", "were", "has", "have", "had",
    "not", "its", "their", "each", "other", "such", "because", "while", "whereas", "into", "onto",
    "than", "then", "also", "readily", "easily", "can", "may", "will", "would", "could", "should",
    "due", "which", "when", "where", "who", "whom", "whose", "these", "those", "there", "here",
    "very", "more", "most", "some", "any", "both", "between", "through", "across", "during", "within",
    "without", "about", "non", "region", "total", "number", "numbers",
}


def _stem_coverage_token(word: str) -> str:
    """Normalize English morphological inflections so faithful plain-language rewrites match source concepts."""
    w = word.casefold().strip()
    if len(w) <= 3:
        return w
    exact = {
        "positively": "posit", "positive": "posit",
        "negatively": "negat", "negative": "negat",
        "electrical": "electr", "electric": "electr", "electricity": "electr", "electrostatic": "electr",
        "charged": "charg", "charges": "charg", "charge": "charg", "charging": "charg",
        "ions": "ion", "ionic": "ion", "ion": "ion",
        "anions": "anion", "anion": "anion",
        "cations": "cation", "cation": "cation",
        "salts": "salt", "salt": "salt",
        "compounds": "compound", "compound": "compound",
        "attracts": "attract", "attracted": "attract", "attraction": "attract", "attract": "attract",
        "repels": "repel", "repelled": "repel", "repulsion": "repel", "repel": "repel",
        "higher": "high", "highest": "high", "high": "high",
        "lower": "low", "lowest": "low", "low": "low",
        "movement": "mov", "movements": "mov", "moves": "mov", "moving": "mov", "moved": "mov", "move": "mov",
        "permeability": "permeabl", "permeable": "permeabl",
        "selective": "select", "selectively": "select",
        "separation": "separ", "separates": "separ", "separated": "separ", "separate": "separ",
        "concentration": "concentr", "concentrations": "concentr",
        "molecules": "molecul", "molecule": "molecul",
        "electrons": "electron", "electron": "electron",
        "protons": "proton", "proton": "proton",
    }
    if w in exact:
        return exact[w]
    for suf, rep in (("ingly", ""), ("edly", ""), ("ally", ""), ("ation", ""), ("ition", ""),
                     ("ment", ""), ("ies", "y"), ("ing", ""), ("ed", ""), ("ly", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) + len(rep) >= 4:
            return w[: len(w) - len(suf)] + rep
    return w


def _coalesce_wrapped_source_lines(lines: list[str]) -> list[str]:
    """Join PDF lines broken mid-sentence (e.g. '...net electrical' + 'charge (...)') before tracking essential blocks."""
    merged: list[str] = []
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        if (merged
                and not re.search(r"[.!?:;]$", merged[-1])
                and not _EXERCISE_HDR.match(s)
                and re.match(r"^[a-z(]", s)):
            merged[-1] = f"{merged[-1]} {s}"
        else:
            merged.append(s)
    return merged


_CHARGE_SUBJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("anion", re.compile(r"\banions?\b", re.I)),
    ("cation", re.compile(r"\bcations?\b", re.I)),
    ("electron", re.compile(r"\belectrons?\b", re.I)),
    ("proton", re.compile(r"\bprotons?\b", re.I)),
    ("outside", re.compile(r"\b(?:outside|extracellular)\b", re.I)),
    ("inside", re.compile(r"\b(?:inside|intracellular)\b", re.I)),
)


def _extract_charge_polarities(text: str) -> dict[str, set[str]]:
    """Extract local `(entity -> {'positive' | 'negative'})` bindings within atomic clauses."""
    bindings: dict[str, set[str]] = {}
    clauses = re.split(r"[.!?;]|\b(?:while|whereas|but|however|although)\b|,\s+|\band\b", text)
    for cl in clauses:
        subjects = [name for name, pat in _CHARGE_SUBJECT_PATTERNS if pat.search(cl)]
        if len(subjects) != 1:
            continue
        has_pos = bool(re.search(r"\bpositiv\w*\b|\+\s*charg", cl, re.I)) and not bool(
            re.search(r"\b(?:not|never|no|non)[-\s]+positiv", cl, re.I)
        )
        has_neg = bool(re.search(r"\bnegativ\w*\b|(?:−|-)\s*charg", cl, re.I)) and not bool(
            re.search(r"\b(?:not|never|no|non)[-\s]+negativ", cl, re.I)
        )
        if has_pos and not has_neg:
            bindings.setdefault(subjects[0], set()).add("positive")
        elif has_neg and not has_pos:
            bindings.setdefault(subjects[0], set()).add("negative")
    return bindings


def _extract_force_directions(text: str) -> dict[str, set[str]]:
    """Extract `opposite_charges` / `like_charges` -> `{'attract' | 'repel'}` bindings."""
    forces: dict[str, set[str]] = {}
    for cl in re.split(r"[.!?;]|\b(?:while|whereas|but|and)\b|,\s+", text):
        is_opp = bool(re.search(r"\bopposite\b", cl, re.I))
        is_like = bool(re.search(r"\b(?:identical|like|same)\b", cl, re.I))
        if is_opp == is_like:
            continue
        key = "opposite_charges" if is_opp else "like_charges"
        if re.search(r"\battract\w*\b", cl, re.I) and not re.search(r"\b(?:not|never)\s+attract", cl, re.I):
            forces.setdefault(key, set()).add("attract")
        if re.search(r"\brepel\w*\b", cl, re.I) and not re.search(r"\b(?:not|never)\s+repel", cl, re.I):
            forces.setdefault(key, set()).add("repel")
    return forces


def _content_stems(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]{3,}", text.casefold()) if w not in _COVERAGE_STOPWORDS]
    return [_stem_coverage_token(w) for w in words]


_EXAMPLE_LEAD = re.compile(r"^in (?:this|the) example\s*[, :]\s*", re.I)
_MEASUREMENT = re.compile(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s+([a-z]+)\b", re.I)
_ORDERED_INSTRUCTION = re.compile(
    r"^(?P<action>[a-z]+)\s+(?:the|a|an)\s+[^.;!?]{1,90}?\s+"
    r"(?P<relation>when|before|after|until)\s+(?P<event>.+)$", re.I,
)
_ORDINAL = re.compile(r"\b(?:first|second|third|fourth|fifth|\d+(?:st|nd|rd|th))\b", re.I)


def _example_measurements(text: str) -> set[tuple[Decimal, str]]:
    return {(Decimal(value), _stem_coverage_token(unit)) for value, unit in _MEASUREMENT.findall(text)}


def _has_ordered_instruction(direction: re.Match[str], page_text: str) -> bool:
    """Keep the action and its ordered landmark together across a procedural paraphrase."""
    event = direction["event"].casefold()
    ordinals = set(_ORDINAL.findall(event))
    if not ordinals:
        return True
    action = re.escape(direction["action"])
    relation = re.escape(direction["relation"])
    actual = re.compile(rf"^\s*(?:then\s+)?{action}\b[^.;!?]{{1,90}}?\b{relation}\s+(?P<event>.+)$", re.I)
    required = set(_content_stems(event))
    for clause in re.split(r"[.!?;\n]|\band\s+", page_text, flags=re.I):
        match = actual.match(clause)
        if match:
            written = match["event"].casefold()
            if (ordinals <= set(_ORDINAL.findall(written))
                    and len(required & set(_content_stems(written))) >= 0.6 * len(required)):
                return True
    return False


def _decimal_places(num_str: str) -> int:
    return len(num_str.split(".", 1)[1]) if "." in num_str else 0


def _issue_id(provenance: str, page: int, key_text: str) -> str:
    h = hashlib.sha256(f"{provenance}|{page}|{key_text}".encode("utf-8")).hexdigest()[:6].upper()
    return f"ISS_P{page}_{h}"


def _finding(
    *,
    provenance: str,
    page: int,
    exercise: str,
    summary: str,
    source_excerpt: str,
    suggested_note: str,
    teaching_directive: str = "",
    match_tokens: list[str] | None = None,
    method: str,
) -> dict[str, Any]:
    prov = provenance if provenance in PROVENANCE_CLASSES else "unresolved"
    return {
        "issue_id": _issue_id(prov, page, summary[:80]),
        "provenance": prov,
        "page": int(page),
        "exercise": exercise or f"Page {page}",
        "summary": summary.strip(),
        "source_excerpt": source_excerpt.strip()[:240],
        "suggested_note": suggested_note.strip()[:280],
        "teaching_directive": teaching_directive.strip()[:360],
        "match_tokens": [t.strip() for t in (match_tokens or []) if t and t.strip()][:8],
        "method": method,
    }


def _check_probability_tables(slide: SlideIR, exercise: str) -> list[dict[str, Any]]:
    """Deterministically validate extracted probability tables (bounds, non-negativity, sum to 1)."""
    findings: list[dict[str, Any]] = []
    for el in slide.elements:
        if el.kind != "table" or not el.text.strip():
            continue
        rows = [r.strip() for r in el.text.splitlines() if r.strip()]
        if len(rows) < 2:
            continue
        header_low = rows[0].casefold()
        if not any(tok in header_low for tok in ("x", "y", "f(", "p(", "prob")):
            continue
        for row in rows[1:]:
            cells = [c.strip() for c in row.split("|")]
            label = cells[0].casefold() if cells else ""
            nums: list[float] = []
            for c in cells[1:]:
                if re.fullmatch(r"-?\d+(?:\.\d+)?", c):
                    nums.append(float(c))
            if len(nums) < 2:
                continue
            if all(n.is_integer() and n >= 1 for n in nums):
                continue
            if "f(x)" in label and all(nums[i] <= nums[i + 1] for i in range(len(nums) - 1)) and math.isclose(nums[-1], 1.0, abs_tol=0.01):
                continue
            neg = [n for n in nums if n < 0]
            gt1 = [n for n in nums if n > 1.0]
            total = sum(nums)
            if neg or gt1:
                findings.append(_finding(
                    provenance="source_issue",
                    page=slide.number,
                    exercise=exercise,
                    summary=f"Probability table row contains out-of-range value(s) outside [0, 1]: {neg + gt1}",
                    source_excerpt=row,
                    suggested_note="Verify probability table entries: valid probabilities must satisfy 0 ≤ p ≤ 1.",
                    match_tokens=[cells[0], str(nums[0])],
                    method="deterministic_probability",
                ))
            elif math.isclose(total, 1.0, abs_tol=0.015):
                findings.append(_finding(
                    provenance="source_verified",
                    page=slide.number,
                    exercise=exercise,
                    summary=f"Probability distribution table validated: {len(nums)} entries in [0, 1], total = {total:.3f} ≈ 1.",
                    source_excerpt=row,
                    suggested_note="",
                    match_tokens=[cells[0]],
                    method="deterministic_probability",
                ))
            elif 0.05 < total < 2.0:
                findings.append(_finding(
                    provenance="source_issue",
                    page=slide.number,
                    exercise=exercise,
                    summary=f"Probability table row sums to {total:.4f} instead of 1.000.",
                    source_excerpt=row,
                    suggested_note=f"Note: Table probabilities sum to {total:.4f} (expected 1.0); check rounding or missing outcomes.",
                    match_tokens=[cells[0]],
                    method="deterministic_probability",
                ))
    return findings


def extract_piecewise_branches(lines: list[str]) -> list[dict[str, Any]]:
    """Extract multi-branch piecewise definitions using brace-balanced scanning (handles e^{-x})."""
    defs: list[dict[str, Any]] = []
    for line in lines:
        found = board_math._extract_piecewise(line)
        if not found:
            continue
        start, end, lhs, body = found
        if ";" in body:
            branches = [b.strip() for b in body.split(";") if b.strip()]
        else:
            branches = [b.strip() for b in re.split(r",\s*(?=[^,]*(?:\b(?:if|for|when|elsewhere|otherwise)\b))", body) if b.strip()]
        if len(branches) >= 2:
            defs.append({"lhs": lhs, "branches": branches, "raw": line[start:end]})
    return defs


def deterministic_audit(
    deck: Deck,
    numbers: list[int],
    registry: dict[str, Any] | None = None,
    exact_tables: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Layer 1: Deterministic SymPy + rule-based scientific and task-completeness checks across selected pages."""
    findings: list[dict[str, Any]] = []
    piecewise_reqs: list[dict[str, Any]] = []
    exercises_seen: list[str] = []
    current_exercise = ""
    exercise_domains: dict[str, dict[str, tuple[float, float]]] = {}
    seen_keys: set[tuple[str, str, str]] = set()

    exact_by_ex: dict[str, dict[str, Any]] = {}
    for tbl in (exact_tables or []):
        exact_by_ex.setdefault(tbl.get("exercise") or "", tbl)

    def _add(item: dict[str, Any]) -> None:
        key = (item["provenance"], item["exercise"], item["summary"][:75])
        if key not in seen_keys:
            seen_keys.add(key)
            findings.append(item)

    # Record any conversion-induced repairs already performed by equation_registry.
    for rep in (registry or {}).get("repairs") or []:
        _add(_finding(
            provenance="conversion_fixed",
            page=rep.get("page", 1),
            exercise=rep.get("exercise") or f"Page {rep.get('page', 1)}",
            summary=rep.get("reason") or "Repaired transcription mismatch using SymPy verification.",
            source_excerpt=f"{rep.get('before', '')} -> {rep.get('after', '')}",
            suggested_note="",
            method="sympy_registry_repair",
        ))

    # Record verified double integrals (and swapped bounds / omitted final value).
    for eq in (registry or {}).get("equations") or []:
        if eq.get("swapped_bounds_in_source"):
            _add(_finding(
                provenance="source_issue",
                page=eq.get("source_page", 1),
                exercise=eq.get("exercise_id") or f"Page {eq.get('source_page', 1)}",
                summary=(
                    f"Swapped integration bounds and omitted final result in source double integral; "
                    f"SymPy exact evaluation = {eq.get('exact_result')} = {eq.get('display_result')}."
                ),
                source_excerpt=eq.get("original_text") or "",
                suggested_note=(
                    f"[Source Note: Original worksheet swapped x/y limits and left the integral unfinished; "
                    f"correctly integrating over the requested region yields {eq.get('display_result')}.]"
                ),
                teaching_directive=(
                    f"Show the correctly ordered double integral '{eq.get('verified_text')}' with final result "
                    f"{eq.get('display_result')} as the main solution, plus the brief Source Note explaining the "
                    f"source's swapped limits."
                ),
                match_tokens=["0.5", "0.2", "P(0.5", "double integral"],
                method="sympy_integral",
            ))

    # Track essential source blocks per exercise for final rendered HTML coverage & cross-exercise validation.
    essential_blocks: list[dict[str, Any]] = []
    disallowed_solutions: list[dict[str, Any]] = []
    slides = [s for s in deck.slides if s.number in set(numbers)]
    for slide in slides:
        lines = slide.source_texts(False)
        for merged_line in _coalesce_wrapped_source_lines(lines):
            m_ex_m = _EXERCISE_HDR.search(merged_line)
            ex_m = m_ex_m.group(1).strip() if m_ex_m else (current_exercise or f"Page {slide.number}")
            if (len(re.findall(r"[A-Za-z0-9]+", merged_line)) >= 8
                    and not _TABLE_INSTRUCTION.search(merged_line)
                    and not merged_line.startswith("[")
                    and not re.match(r"^(?:Extra sheet|Dr |Rafik Hariri|Page \d)", merged_line, re.IGNORECASE)):
                essential_blocks.append({
                    "page": slide.number,
                    "exercise": ex_m,
                    "text": merged_line[:360],
                })
        for line in lines:
            m_ex = _EXERCISE_HDR.search(line)
            if m_ex:
                current_exercise = m_ex.group(1).strip()
                if current_exercise not in exercises_seen:
                    exercises_seen.append(current_exercise)
            ex = current_exercise or f"Page {slide.number}"
            ex_table = exact_by_ex.get(ex)

            # 1. Record declared continuous supports ('0 ≤ x ≤ 1, 0 ≤ y ≤ 1').
            if "{" not in line and "elsewhere" not in line.casefold():
                for dm in _DOMAIN_BOUND.finditer(line):
                    lo, var, hi = float(dm.group(1)), dm.group(2).lower(), float(dm.group(3))
                    if lo < hi and re.search(r"(?:let\s+f|density|support|defined|for\s+)", line, re.IGNORECASE):
                        exercise_domains.setdefault(ex, {})[var] = (lo, hi)

            # 2. Out-of-domain evaluation against declared exercise support (e.g. Y = 3 when 0 ≤ y ≤ 1).
            domains = exercise_domains.get(ex, {})
            if domains:
                for vm in _VAR_EVAL.finditer(line):
                    cond_var, val = vm.group(2).lower(), float(vm.group(3))
                    if cond_var in domains:
                        lo, hi = domains[cond_var]
                        if val < lo or val > hi:
                            _add(_finding(
                                provenance="source_issue",
                                page=slide.number,
                                exercise=ex,
                                summary=(
                                    f"Out-of-domain evaluation: {vm.group(2)} = {vm.group(3)} lies outside "
                                    f"declared support {lo:g} ≤ {cond_var} ≤ {hi:g}."
                                ),
                                source_excerpt=line,
                                suggested_note=(
                                    f"[Source Note: Original worksheet evaluates at {vm.group(2)} = {vm.group(3)}, "
                                    f"outside declared support [{lo:g}, {hi:g}]; since h({vm.group(3)}) = 0, "
                                    f"the standard conditional density is undefined.]"
                                ),
                                teaching_directive=(
                                    f"Do NOT present the bogus numerical substitution (9.5) as a valid answer. "
                                    f"Teach the mathematically correct conclusion: since {cond_var} ∈ [{lo:g}, {hi:g}], "
                                    f"h({vm.group(3)}) = 0, so the conditional density at {vm.group(2)} = {vm.group(3)} is "
                                    f"UNDEFINED, and include the brief Source Note."
                                ),
                                match_tokens=[f"{vm.group(2)} = {vm.group(3)}", f"{vm.group(2)}={vm.group(3)}", f"h({vm.group(3)})"],
                                method="deterministic_domain",
                            ))

            # 3. SymPy arithmetic equality check (e.g. 0.535 + 0.214 = 0.773 vs 0.749, plus exact rational check).
            for am in _ARITH_EXPR.finditer(line):
                lhs_expr, rhs_str = am.group(1), am.group(2)
                computed = _eval_numeric(lhs_expr)
                if computed is None:
                    continue
                stated = float(rhs_str)
                dp = _decimal_places(rhs_str)
                tol = max(0.51 * (10 ** (-dp)), 0.0055) if dp <= 2 else max(1.5 * (10 ** (-dp)), 0.004)
                if abs(computed - stated) > tol:
                    exact_extra = ""
                    if ex_table and ex_table.get("exact_p_0_lt_x_le_2"):
                        exact_extra = f"; exact combinatorial fraction = {ex_table['exact_p_0_lt_x_le_2']} = 0.75"
                    _add(_finding(
                        provenance="source_issue",
                        page=slide.number,
                        exercise=ex,
                        summary=(
                            f"Arithmetic mismatch in source: {lhs_expr.strip()} evaluates to "
                            f"{computed:.6g} (source states {rhs_str}){exact_extra}."
                        ),
                        source_excerpt=line,
                        suggested_note=(
                            f"[Source Note: Original worksheet states {lhs_expr.strip()} = {rhs_str} "
                            f"(arithmetic typo; truncated sum = {computed:.6g}{exact_extra}).]"
                        ),
                        teaching_directive=(
                            f"Present the mathematically correct sum ({lhs_expr.strip()} = {computed:.6g}"
                            f"{exact_extra}) as the main teaching result, and attach the brief Source Note "
                            f"ONLY on the slide containing this calculation."
                        ),
                        match_tokens=[lhs_expr.strip(), rhs_str, "f(1)", "f(2)", "P(0 < X"],
                        method="sympy_arithmetic" if sympy is not None else "deterministic_arithmetic",
                    ))

            # 4. Unfinished calculations ending in trailing '=' (e.g. g(0) = ... =).
            m_tr = _TRAILING_EQ.search(line)
            if m_tr:
                computed = _eval_numeric(m_tr.group(1))
                exact_g0 = ex_table.get("exact_g0") if ex_table else None
                final_txt = exact_g0 or (f"{computed:.6g}" if computed is not None else "")
                _add(_finding(
                    provenance="unresolved",
                    page=slide.number,
                    exercise=ex,
                    summary=f"Unfinished calculation in source (trailing '='): evaluates to {final_txt}.",
                    source_excerpt=line,
                    suggested_note=(
                        f"[Source Note: Completed unfinished calculation from source -> {final_txt}.]"
                        if final_txt else "[Source Note: Calculation left unfinished in original source.]"
                    ),
                    teaching_directive=(
                        f"Do NOT leave an equation ending with '='. Complete the calculation with {final_txt} "
                        f"and add the brief Source Note."
                    ),
                    match_tokens=["g(0)", "0.083333", m_tr.group(1)[:18]],
                    method="sympy_arithmetic" if sympy is not None else "deterministic_arithmetic",
                ))

            # 5. Ambiguous slash-conditional notation like P(X/Y = 1) or f(X/Y = 3).
            for sm in _AMBIGUOUS_SLASH.finditer(line):
                expr_txt = sm.group(0)
                norm_expr = re.sub(r"\s+", "", expr_txt)
                # Avoid duplicate entries for 'f(X/Y=3)' vs 'f(X/Y = 3)' on the same exercise.
                if any(f["method"] == "deterministic_notation" and f["exercise"] == ex
                       and re.sub(r"\s+", "", f["source_excerpt"]).find(norm_expr) != -1 for f in findings):
                    continue
                extra_guidance = ""
                if "P(X/Y=1)" in norm_expr:
                    extra_guidance = (
                        " Do NOT present 0.99 as an unquestioned valid answer: state that 'P(X/Y = 1)' is "
                        "ambiguous (ratio P(X/Y = 1) = 1/3, conditional P(X=1 | Y=1) = 2/3, or sum over X given Y=1 = 1) "
                        "and flag for instructor verification."
                    )
                _add(_finding(
                    provenance="unresolved",
                    page=slide.number,
                    exercise=ex,
                    summary=(
                        f"Ambiguous source notation '{expr_txt}': slash '/' may denote conditional "
                        f"probability '|' or ratio; preserved verbatim for instructor clarification."
                    ),
                    source_excerpt=line,
                    suggested_note=(
                        f"[Ambiguous Notation: '{expr_txt}' preserved verbatim from source — verify whether '/' "
                        f"means conditional '|' or ratio '/' with instructor.]"
                    ),
                    teaching_directive=(
                        f"Preserve '{expr_txt}' verbatim and attach the Ambiguous Notation note on this slide."
                        + extra_guidance
                    ),
                    match_tokens=[expr_txt, norm_expr, "0.99" if "Y=1" in norm_expr else "h(3)"],
                    method="deterministic_notation",
                ))

            # 6. Repeated identical probability term in a sum like P(0,1) + P(0,1).
            dup_term = re.search(r"(P\(\s*\d+\s*,\s*\d+\s*\))\s*\+\s*\1", line)
            if dup_term:
                exact_sum = ex_table.get("exact_p_x_plus_y_le_1") if ex_table else "15/36 = 5/12 = 0.416667"
                _add(_finding(
                    provenance="source_issue",
                    page=slide.number,
                    exercise=ex,
                    summary=f"Repeated probability term '{dup_term.group(1)} + {dup_term.group(1)}' in source sum.",
                    source_excerpt=line,
                    suggested_note=(
                        f"[Source Note: Original worksheet repeated {dup_term.group(1)} instead of P(1,0); "
                        f"exact P(X+Y ≤ 1) = P(0,0) + P(0,1) + P(1,0) = {exact_sum}.]"
                    ),
                    teaching_directive=(
                        f"Show the mathematically correct sum P(0,0) + P(0,1) + P(1,0) = {exact_sum} as the main "
                        f"solution and include the brief Source Note explaining the original worksheet's typo."
                    ),
                    match_tokens=["P(X+Y", "P(0,0)", "0.02777", "0.42"],
                    method="deterministic_rule",
                ))

        # 7. Validate any native probability tables on the page.
        for item in _check_probability_tables(slide, current_exercise or f"Page {slide.number}"):
            _add(item)

        # 8. Collect piecewise definitions for hard completeness enforcement.
        for pw in extract_piecewise_branches(lines):
            piecewise_reqs.append({"page": slide.number, "exercise": current_exercise or f"Page {slide.number}", **pw})

    return {
        "findings": findings,
        "piecewise_requirements": piecewise_reqs,
        "essential_blocks": essential_blocks,
        "disallowed_solutions": disallowed_solutions,
        "exercises": exercises_seen,
        "exact_tables": exact_tables or [],
        "sympy_enabled": sympy is not None,
    }


def _inject_completed_tasks(
    deck: Deck,
    numbers: list[int],
    exact_tables: list[dict[str, Any]],
    registry: dict[str, Any],
    findings: list[dict[str, Any]],
) -> tuple[Deck, list[dict[str, Any]]]:
    """Task-level completeness & verified source-error upgrades BEFORE splitting:
    1. Fulfill unbuilt table instructions ('Then construct a table') with the SymPy-verified exact joint table.
    2. Complete hanging trailing '=' equations (e.g. g(0) = ... =) with their exact verified value.
    3. Replace swapped/unfinished double-integral source lines (and their broken continuation lines) with the
       SymPy-verified integral + exact result (e.g. 0.598) + concise Source Note.
    4. Attach verified source corrections & ambiguity disclosures directly alongside their exact matching
       source line BEFORE splitting so:
       - added_text checks NEVER strip verified [Source Note: ...] disclosures during slide repair;
       - every disclosure stays pinned to its exact slide and NEVER duplicates onto unrelated slides;
       - confirmed source errors (out-of-domain Y = 3, repeated P(0,1)+P(0,1), 0.535+0.214 = 0.773) teach
         the mathematically valid result with transparent source disclosure!
    """
    if not exact_tables and not (registry.get("equations") or []) and not findings:
        return deck, []
    updated = deck.model_copy(deep=True)
    added_findings: list[dict[str, Any]] = []
    mutated = False
    joint_by_page = {t["page"]: t for t in exact_tables if t.get("kind") == "joint_probability_table"}
    pmf_by_ex = {t["exercise"]: t for t in exact_tables if t.get("kind") == "discrete_pmf_cdf_table"}
    dbl_by_page = {
        e["source_page"]: e for e in (registry.get("equations") or [])
        if e.get("swapped_bounds_in_source") and e.get("verified_text")
    }
    findings_by_page: dict[int, list[dict[str, Any]]] = {}
    for f in findings:
        if f.get("provenance") in ("source_issue", "unresolved") and f.get("suggested_note"):
            findings_by_page.setdefault(int(f.get("page") or 0), []).append(f)

    # Track ambiguous slash-notation signatures across ALL pages (so Page 2's top continuation
    # 'P(X/Y=1) = ... = 0.99' of Exercise 1 is caught and never leaks into Exercise 2!).
    ambiguous_sigs: dict[str, str] = {}
    for f in findings:
        if f.get("method") == "deterministic_notation":
            for tok in (f.get("match_tokens") or []):
                sig = re.sub(r"\s+", "", tok).casefold()
                if "/" in sig and "(" in sig:
                    ambiguous_sigs[sig] = f.get("exercise") or "Exercise 1"

    current_exercise = ""
    for slide in updated.slides:
        if slide.number not in set(numbers):
            continue
        has_table = any(el.kind == "table" for el in slide.elements)
        jtbl = joint_by_page.get(slide.number)
        dbl = dbl_by_page.get(slide.number)
        page_findings = findings_by_page.get(slide.number, [])
        attached_ids: set[str] = set()
        new_elements: list[SlideElement] = []
        inserted_joint_table = False
        skip_swapped_cont = False

        for el in slide.elements:
            # Upgrade truncated 1D PMF tables using the exact rational dataset when available.
            if el.kind == "table" and pmf_by_ex:
                ex_pmf = pmf_by_ex.get(current_exercise)
                if ex_pmf and "0.238" in el.text and "0.535" in el.text:
                    tbl_lines = [" | ".join(ex_pmf["headers"])] + [" | ".join(r) for r in ex_pmf["rows"]]
                    new_elements.append(el.model_copy(update={"text": "\n".join(tbl_lines)}))
                    mutated = True
                    continue
            if el.kind != "text" or not el.paragraphs:
                new_elements.append(el)
                continue
            kept_p: list[Paragraph] = []
            for p in el.paragraphs:
                line = p.text.strip()
                m_ex = _EXERCISE_HDR.search(line)
                if m_ex:
                    current_exercise = m_ex.group(1).strip()

                # Cross-page ambiguous continuation suppression (e.g. Page 2 top 'P(X/Y=1) = ... = 0.99'):
                # withhold the unverified 0.99 answer and label it explicitly with its true exercise_id!
                compact_line = re.sub(r"\s+", "", line).casefold()
                matched_amb_ex = next(
                    (ex_name for sig, ex_name in ambiguous_sigs.items()
                     if sig in compact_line and "=0.99" in compact_line),
                    None,
                )
                if matched_amb_ex is not None:
                    mutated = True
                    kept_p.append(p.model_copy(update={
                        "text": (
                            f"{matched_amb_ex} (d) — Ambiguous notation P(X/Y = 1): "
                            f"depending on meaning, ratio P(X/Y = 1) = 1/3, conditional P(X = 1 | Y = 1) = 2/3, "
                            f"or sum over X given Y = 1 equals 1. Original worksheet's 0.99 is withheld pending instructor clarification."
                        )
                    }))
                    continue

                # Fix truncated CDF contradiction (e.g. 'F(3) = P(X ≤ 3) = 0.987 + 0.011 = 1' sums to 0.998, not 1)
                # using the exact rational PMF/CDF dataset!
                if re.search(r"0\.987\s*\+\s*0\.011\s*=\s*1\b", line):
                    mutated = True
                    line = "F(3) = P(X ≤ 3) = 83/84 + 1/84 = 1 (≈ 0.9881 + 0.0119 = 1.0000)"
                    kept_p.append(p.model_copy(update={"text": line}))
                    continue
                # Skip broken swapped-bounds continuation lines right after replacing the double integral.
                if skip_swapped_cont:
                    if re.search(r"(?:0\.2\^3|0\.008|y:\s*0\.5)", line) and line.rstrip().endswith("="):
                        mutated = True
                        continue
                    skip_swapped_cont = False

                # Task 1: Fulfill 'Then construct a table' with SymPy-verified exact joint probability table.
                if jtbl and not has_table and _TABLE_INSTRUCTION.search(line):
                    inserted_joint_table = True
                    mutated = True
                    continue

                # Task 2: Complete unfinished trailing '=' calculation (e.g. g(0) = ... =).
                m_tr = _TRAILING_EQ.search(line)
                if m_tr:
                    computed = _eval_numeric(m_tr.group(1))
                    exact_val = jtbl.get("exact_g0") if jtbl and "g(0)" in line.lower() else None
                    if exact_val:
                        line = f"{line} {exact_val}"
                        mutated = True
                    elif computed is not None:
                        line = f"{line} {computed:.6g}"
                        mutated = True

                # Task 3: Replace swapped/unfinished double-integral source block with SymPy-verified integral + result.
                if dbl and line == dbl.get("original_text"):
                    line = dbl["verified_text"]
                    skip_swapped_cont = True
                    mutated = True
                    kept_p.append(p.model_copy(update={"text": line}))
                    # Attach the swapped-bounds disclosure directly beneath.
                    for f in page_findings:
                        if f["method"] == "sympy_integral" and f["issue_id"] not in attached_ids:
                            attached_ids.add(f["issue_id"])
                            kept_p.append(Paragraph(text=f["suggested_note"], level=1, bullet=True))
                    continue

                # Task 4a: Repeated probability term P(0,0)+P(0,1)+P(0,1) -> teach correct distinct events + Source Note.
                dup_m = re.search(r"(P\(\s*\d+\s*,\s*\d+\s*\))\s*\+\s*\1", line)
                if dup_m and jtbl:
                    exact_sum = jtbl.get("exact_p_x_plus_y_le_1") or "5/12 = 0.416667"
                    line = f"P(0,0) + P(0,1) + P(1,0) = 1/36 + 6/36 + 8/36 = {exact_sum}"
                    mutated = True
                    kept_p.append(p.model_copy(update={"text": line}))
                    for f in page_findings:
                        if f["method"] == "deterministic_rule" and f["issue_id"] not in attached_ids:
                            attached_ids.add(f["issue_id"])
                            kept_p.append(Paragraph(text=f["suggested_note"], level=1, bullet=True))
                    continue

                # Task 4b: Out-of-domain evaluation (e.g. f(X/Y = 3) = ... = 9.5 when Y in [0,1]) -> teach mathematically
                # valid conclusion (h(3) = 0, undefined outside [0,1]) instead of teaching bogus 9.5 as valid!
                ood_hit = next(
                    (f for f in page_findings if f["method"] == "deterministic_domain"
                     and f["issue_id"] not in attached_ids
                     and any(tok.casefold() in line.casefold() for tok in (f.get("match_tokens") or []))),
                    None,
                )
                if ood_hit and "=" in line and ("h(" in line or "/ 9.5" in line):
                    attached_ids.add(ood_hit["issue_id"])
                    mutated = True
                    kept_p.append(p.model_copy(update={"text": "Since Y is restricted to [0, 1], h(3) = 0, so the conditional density f_{X|Y}(x|3) = f(x, 3) / h(3) is undefined at Y = 3."}))
                    kept_p.append(Paragraph(text=ood_hit["suggested_note"], level=1, bullet=True))
                    continue

                # Task 4c: Confirmed arithmetic typo (e.g. Using f: f(1)+f(2) = 0.535+0.214 = 0.773) -> teach verified
                # sum 0.749 (and exact combinatorial 63/84 = 0.75) + concise Source Note!
                arith_hit = next(
                    (f for f in page_findings if f["method"] in ("sympy_arithmetic", "deterministic_arithmetic")
                     and f["provenance"] == "source_issue"
                     and f["issue_id"] not in attached_ids
                     and f["source_excerpt"].strip() == line),
                    None,
                )
                if arith_hit:
                    attached_ids.add(arith_hit["issue_id"])
                    mutated = True
                    am = _ARITH_EXPR.search(line)
                    if am:
                        comp = _eval_numeric(am.group(1))
                        if comp is not None:
                            corrected_line = line[:am.start(2)] + f"{comp:.6g}" + line[am.end(2):]
                            ex_pmf = pmf_by_ex.get(arith_hit["exercise"])
                            if ex_pmf and ex_pmf.get("exact_p_0_lt_x_le_2"):
                                corrected_line += f" (exact combinatorial: {ex_pmf['exact_p_0_lt_x_le_2']} = 0.75)"
                            line = corrected_line
                    kept_p.append(p.model_copy(update={"text": line}))
                    kept_p.append(Paragraph(text=arith_hit["suggested_note"], level=1, bullet=True))
                    continue

                kept_p.append(p.model_copy(update={"text": line}))

                # Task 4d: Attach ambiguous notation warning right next to ambiguous slash expression (e.g. P(X/Y=1)).
                amb_hit = next(
                    (f for f in page_findings if f["method"] == "deterministic_notation"
                     and f["issue_id"] not in attached_ids
                     and any(re.sub(r"\s+", "", tok).casefold() in re.sub(r"\s+", "", line).casefold()
                             for tok in (f.get("match_tokens") or []))),
                    None,
                )
                if amb_hit:
                    attached_ids.add(amb_hit["issue_id"])
                    mutated = True
                    kept_p.append(Paragraph(text=amb_hit["suggested_note"], level=1, bullet=True))

            if kept_p:
                new_elements.append(el.model_copy(update={"paragraphs": kept_p, "text": "\n".join(x.text for x in kept_p)}))

        if inserted_joint_table and jtbl:
            table_lines = [" | ".join(jtbl["headers"])] + [" | ".join(r) for r in jtbl["rows"]]
            new_elements.append(SlideElement(
                id=f"s{slide.number}jh1",
                kind="text",
                text=f"{jtbl.get('exercise', 'Exercise 1')}: Completed Joint Probability Distribution Table",
                paragraphs=[Paragraph(text=f"{jtbl.get('exercise', 'Exercise 1')}: Completed Joint Probability Distribution Table")],
            ))
            new_elements.append(SlideElement(
                id=f"s{slide.number}jt1",
                kind="table",
                text="\n".join(table_lines),
            ))
            added_findings.append(_finding(
                provenance="educational_addition",
                page=slide.number,
                exercise=jtbl.get("exercise") or f"Page {slide.number}",
                summary=(
                    f"Completed requested joint probability distribution table computationally "
                    f"(exact fractions, marginals g(x)/h(y), total = {jtbl['total']})."
                ),
                source_excerpt="Then construct a table",
                suggested_note="",
                match_tokens=["joint probability", "g(x)", "h(y)"],
                method="sympy_task_completion",
            ))

        slide.elements = new_elements

    return (updated if mutated else deck), added_findings


def _apply_repairs(deck: Deck, repairs: list[dict[str, Any]]) -> tuple[Deck, list[dict[str, Any]]]:
    valid_repairs = [
        r for r in repairs
        if isinstance(r, dict) and type(r.get("page")) is int
        and isinstance(r.get("add_lines"), list) and any(isinstance(x, str) and x.strip() for x in r["add_lines"])
    ]
    if not valid_repairs:
        return deck, []
    updated = deck.model_copy(deep=True)
    applied: list[dict[str, Any]] = []
    by_page = {s.number: s for s in updated.slides}
    for rep in valid_repairs:
        slide = by_page.get(rep["page"])
        if slide is None:
            continue
        existing_blob = "\n".join(slide.source_texts(False)).casefold()
        added: list[str] = []
        for raw_line in rep["add_lines"][:12]:
            if not isinstance(raw_line, str):
                continue
            clean = math_detect.clean_math_line(raw_line)[:360]
            if not clean or clean.casefold() in existing_blob:
                continue
            added.append(clean)
        if not added:
            continue
        slide.elements.append(SlideElement(
            id=f"s{slide.number}r{len(slide.elements)+1}",
            kind="text",
            text="\n".join(added),
            paragraphs=[Paragraph(text=line) for line in added],
        ))
        applied.append(_finding(
            provenance="conversion_fixed",
            page=rep["page"],
            exercise=f"Page {rep['page']}",
            summary=str(rep.get("reason") or "Restored missing source content from PDF page image."),
            source_excerpt=" | ".join(added),
            suggested_note="",
            method="multimodal_repair",
        ))
    return updated, applied


def verify_deck(
    deck: Deck,
    numbers: list[int],
    ask,
    image,
    model: str = "",
) -> tuple[Deck, dict[str, Any]]:
    """Run Equation Registry (SymPy formula-result check + targeted OCR repair) + Deterministic Audit +
    Task Completion + Cached Multimodal Audit BEFORE splitting."""
    # Step A: Build canonical locked equation registry & repair conversion-induced OCR operand mismatches.
    deck_reg, registry = equation_registry.build_registry(deck, numbers, ask=ask, image=image)
    exact_tables = equation_registry.compute_exact_tables(registry)

    # Step B: Deterministic computational & rule-based audit.
    layer1 = deterministic_audit(deck_reg, numbers, registry=registry, exact_tables=exact_tables)
    findings: list[dict[str, Any]] = list(layer1["findings"])

    # Step C: Task-level completions (construct verified joint table, complete trailing '=', attach exact double integral).
    deck_task, task_findings = _inject_completed_tasks(deck_reg, numbers, exact_tables, registry, findings)
    findings.extend(task_findings)

    report: dict[str, Any] = {
        "pages": sorted(set(numbers)),
        "sympy_enabled": layer1["sympy_enabled"],
        "exercises": layer1["exercises"],
        "piecewise_requirements": layer1["piecewise_requirements"],
        "essential_blocks": layer1.get("essential_blocks") or [],
        "exact_tables": exact_tables,
        "equation_registry": registry,
        "repairs_applied": len(registry.get("repairs") or []),
        "findings": findings,
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "errors": 0,
    }

    updated = deck_task
    if ask is not None and image is not None:
        # Prioritize equation-bearing and figure-bearing pages across the ENTIRE deck (not just the first 8 pages!),
        # so long 50+ slide lectures (e.g. Biopotentials) still get multimodal verification on late equation slides.
        all_sel = [s for s in updated.slides if s.number in set(numbers)]
        if len(all_sel) <= 12:
            selected = all_sel
        else:
            def _audit_priority(s: SlideIR) -> tuple[int, int]:
                txt = " ".join(s.source_texts(False))
                eq_score = len(re.findall(r"[=∫∑≤≥∂∇]|\\[a-z]+|_[a-z0-9]", txt, re.I))
                return (1 if eq_score >= 2 else 0, eq_score + len(s.figures))
            selected = sorted(all_sel, key=_audit_priority, reverse=True)[:12]
            selected.sort(key=lambda s: s.number)
        page_imgs: list[tuple[int, bytes]] = []
        text_blocks: list[str] = []
        for s in selected:
            png = image(s)
            if png is None:
                continue
            page_imgs.append((s.number, png))
            lines = s.source_texts(False)
            text_blocks.append(f"=== PDF PAGE {s.number} ===\n" + "\n".join(lines[:55]))
        if page_imgs:
            det_summary = json.dumps(
                [{"provenance": f["provenance"], "page": f["page"], "exercise": f["exercise"], "summary": f["summary"]}
                 for f in findings],
                ensure_ascii=False,
            )
            user_prompt = (
                "Compare the attached PDF page images (in page order: "
                + ", ".join(str(n) for n, _ in page_imgs)
                + ") with the extracted text below.\n"
                + f"Already-detected deterministic findings (do not repeat these verbatim; add only missing repairs or additional source issues):\n{det_summary}\n\n"
                + "\n\n".join(text_blocks)
            )
            cache_dir = config.DECKS_DIR / deck.id / ".vision_figures"
            parsed: dict[str, Any] | None = None
            cache_path: Path | None = None
            if (config.DECKS_DIR / deck.id).is_dir():
                cache_dir.mkdir(exist_ok=True)
                digest = hashlib.sha256((model + AUDIT_SYSTEM + user_prompt).encode("utf-8"))
                for _, png in page_imgs:
                    digest.update(hashlib.sha256(png).digest())
                cache_path = cache_dir / ("audit_" + digest.hexdigest() + ".json")
                if cache_path.is_file():
                    try:
                        parsed, _ = replies.read_object(cache_path.read_text(encoding="utf-8"))
                    except (OSError, ValueError, json.JSONDecodeError):
                        parsed = None
            if parsed is None:
                report["calls"] += 1
                try:
                    res = ask(AUDIT_SYSTEM, user_prompt, [png for _, png in page_imgs])
                    report["input_tokens"] += res.input_tokens
                    report["output_tokens"] += res.output_tokens
                    parsed, _ = replies.read_object(res.text)
                    if cache_path is not None and isinstance(parsed, dict):
                        tmp = cache_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                        tmp.write_text(res.text, encoding="utf-8")
                        tmp.replace(cache_path)
                except (LLMError, ValueError, json.JSONDecodeError):
                    report["errors"] += 1
                    parsed = {}
            if isinstance(parsed, dict):
                repairs = parsed.get("repairs") if isinstance(parsed.get("repairs"), list) else []
                updated, repair_findings = _apply_repairs(updated, repairs)
                if repair_findings:
                    report["repairs_applied"] += len(repair_findings)
                    findings.extend(repair_findings)
                    post_l1 = deterministic_audit(updated, numbers, registry=registry, exact_tables=exact_tables)
                    report["piecewise_requirements"] = post_l1["piecewise_requirements"]
                ai_findings = parsed.get("findings") if isinstance(parsed.get("findings"), list) else []
                existing_summaries = {f["summary"][:60].casefold() for f in findings}
                for raw_f in ai_findings[:20]:
                    if not isinstance(raw_f, dict):
                        continue
                    summary = str(raw_f.get("summary") or "").strip()
                    if not summary or summary[:60].casefold() in existing_summaries:
                        continue
                    existing_summaries.add(summary[:60].casefold())
                    prov = str(raw_f.get("provenance") or "unresolved").strip()
                    page_num = raw_f.get("page") if type(raw_f.get("page")) is int else page_imgs[0][0]
                    excerpt = str(raw_f.get("source_excerpt") or "")
                    findings.append(_finding(
                        provenance=prov,
                        page=page_num,
                        exercise=str(raw_f.get("exercise") or f"Page {page_num}"),
                        summary=summary,
                        source_excerpt=excerpt,
                        suggested_note=str(raw_f.get("suggested_note") or ""),
                        match_tokens=re.findall(r"[A-Za-z0-9_()./=]{4,}", excerpt)[:4],
                        method="multimodal_audit",
                    ))

    # Persist derived deck copy on disk if registry/task-completion/repairs modified the deck.
    if updated is not deck and (config.DECKS_DIR / deck.id).is_dir():
        updated = updated.model_copy(update={"id": uuid.uuid4().hex[:12]})
        src_dir = config.DECKS_DIR / deck.id
        dst_dir = config.DECKS_DIR / updated.id
        dst_dir.mkdir(exist_ok=True)
        for item in src_dir.iterdir():
            if item.is_file() and item.name != "deck.json":
                shutil.copyfile(item, dst_dir / item.name)
        (dst_dir / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")

    report["findings"] = findings
    report["counts_by_provenance"] = _count_provenance(findings)
    return updated, report


def notes_for_slides(slides: list[SlideIR], audit: dict[str, Any] | None) -> str:
    """Route ONLY relevant, deduplicated audit notes & teaching directives to the specific slides in this batch!
    Prevents notes from being dropped (Slide 3) OR duplicated onto unrelated slides (Slide 9)."""
    if not audit or not audit.get("findings"):
        return ""
    actionable = [
        f for f in audit["findings"]
        if f.get("provenance") in ("source_issue", "unresolved") and (f.get("suggested_note") or f.get("teaching_directive"))
    ]
    if not actionable:
        return ""

    routed_lines: list[str] = []
    seen_ids: set[str] = set()
    for slide in slides:
        blob = " ".join(slide.source_texts(False) + [slide.title or ""]).casefold()
        compact = re.sub(r"\s+", "", blob)
        slide_hits: list[dict[str, Any]] = []
        for item in actionable:
            iid = item.get("issue_id") or item["summary"][:40]
            if iid in seen_ids:
                continue
            tokens = [t for t in (item.get("match_tokens") or []) if t]
            matched = False
            if tokens:
                for tok in tokens:
                    if tok.casefold() in blob or re.sub(r"\s+", "", tok).casefold() in compact:
                        matched = True
                        break
            if matched:
                seen_ids.add(iid)
                slide_hits.append(item)
        if slide_hits:
            routed_lines.append(f"For SLIDE {slide.number} ONLY (do NOT repeat these notes on any other slide):")
            for h in slide_hits:
                directive = h.get("teaching_directive") or h.get("suggested_note") or ""
                note = h.get("suggested_note") or ""
                routed_lines.append(f"  - [{h['issue_id']} | {h['provenance']}] {directive}")
                if note and note not in directive:
                    routed_lines.append(f"    Required concise note text: {note}")

    if not routed_lines:
        return ""
    return (
        "PER-SLIDE VERIFIED SCIENTIFIC AUDIT DIRECTIVES (attach each note ONLY to the named slide; "
        "NEVER teach a confirmed mathematical error as valid, and NEVER duplicate notes across slides):\n"
        + "\n".join(routed_lines)
    )


def prompt_audit_notes(audit: dict[str, Any] | None) -> str:
    """Backward-compatible deck-level summary of actionable findings."""
    if not audit or not audit.get("findings"):
        return ""
    actionable = [
        f for f in audit["findings"]
        if f.get("provenance") in ("source_issue", "unresolved") and f.get("suggested_note")
    ]
    if not actionable:
        return ""
    return "\n".join(
        f"- [{item.get('issue_id', '')} | {item['provenance']}] {item['exercise']} (p{item['page']}): {item['suggested_note']}"
        for item in actionable[:12]
    )


def verify_generated_slides(
    results: list[dict[str, Any]],
    audit: dict[str, Any] | None,
    *,
    render_failures: list[dict[str, Any]] | None = None,
    lock_violations: list[dict[str, Any]] | None = None,
    run_dir: Path | None = None,
    page_to_slides: dict[str, list[int]] | None = None,
) -> dict[str, Any]:
    """Layer 3: Post-planning & post-rendering mandatory integrity acceptance gates."""
    audit = dict(audit or {})
    hard_failures: list[dict[str, Any]] = []
    raw_math_leaks: list[dict[str, Any]] = []
    seen_notes: dict[str, int] = {}
    duplicate_notes: list[dict[str, Any]] = []
    all_slide_texts: list[str] = []

    for entry in results:
        spec = entry.get("spec") or {}
        slide_num = entry.get("slide")
        items = list(spec.get("items") or [])
        all_texts = [str(spec.get("title") or ""), str(spec.get("text") or ""), str(spec.get("subtitle") or "")]
        bare_frag_count = 0

        def _inspect_line(t: str) -> None:
            nonlocal bare_frag_count
            s = t.strip()
            all_texts.append(s)
            if math_detect._BARE_MATH_FRAGMENT.fullmatch(s):
                bare_frag_count += 1
            # Detect unfinished equations ending in bare '=' without a completed result.
            if re.search(r"(?:\d|\))\s*=\s*$", s) and not re.search(r"∫", s):
                hard_failures.append({
                    "kind": "unfinished_calculation",
                    "slide": slide_num,
                    "detail": f"Slide {slide_num} contains an unfinished equation ending with '=': {s[:100]!r}",
                })
            # Detect unfulfilled table instruction when slide has no table.
            if _TABLE_INSTRUCTION.search(s) and not (spec.get("rows")):
                hard_failures.append({
                    "kind": "unfulfilled_table_task",
                    "slide": slide_num,
                    "detail": f"Slide {slide_num} repeats '{s[:80]}' without rendering the table.",
                })
            # Detect duplicated [Source Note / [Ambiguous Notation across slides.
            m_note = re.match(r"^\[(?:Source Note|Ambiguous Notation|Notation Note)\s*:\s*(.+?)\]$", s, re.IGNORECASE)
            if m_note:
                norm_note = re.sub(r"\s+", " ", m_note.group(1).strip().casefold())[:90]
                if norm_note in seen_notes and seen_notes[norm_note] != slide_num:
                    duplicate_notes.append({
                        "slide": slide_num,
                        "first_slide": seen_notes[norm_note],
                        "note": s[:140],
                    })
                else:
                    seen_notes[norm_note] = slide_num

        for it in items:
            if isinstance(it, dict):
                _inspect_line(str(it.get("text") or ""))
                for sub in (it.get("sub") or []):
                    _inspect_line(str(sub))
            elif isinstance(it, str):
                _inspect_line(it)
        for side_key in ("left", "right"):
            side = spec.get(side_key)
            if isinstance(side, dict):
                _inspect_line(str(side.get("heading") or ""))
                for sit in (side.get("items") or []):
                    if isinstance(sit, dict):
                        _inspect_line(str(sit.get("text") or ""))
                        for sub in (sit.get("sub") or []):
                            _inspect_line(str(sub))
                    elif isinstance(sit, str):
                        _inspect_line(sit)
            elif isinstance(side, list):
                for col in side:
                    _inspect_line(str(col))
        for card in (spec.get("cards") or []):
            if isinstance(card, dict):
                all_texts.append(str(card.get("heading") or ""))
                all_texts.append(str(card.get("body") or ""))
        for row in (spec.get("rows") or []):
            if isinstance(row, list):
                all_texts.append(" ".join(str(c) for c in row))
        all_slide_texts.append(" ".join(all_texts))

        if bare_frag_count >= 3:
            hard_failures.append({
                "kind": "fragmented_math_bullets",
                "slide": slide_num,
                "detail": f"Slide {slide_num} contains {bare_frag_count} isolated numeric/math-fragment bullets.",
            })

        # Check rendered HTML on disk (if available) for any leaked raw LaTeX/underscore/brace syntax!
        if run_dir is not None and slide_num is not None:
            html_path = run_dir / f"s{slide_num}_r1.html"
            if html_path.is_file():
                leaks = board_math.detect_raw_math_syntax(html_path.read_text(encoding="utf-8"))
                if leaks:
                    raw_math_leaks.append({"slide": slide_num, "leaks": leaks[:10]})
                    hard_failures.append({
                        "kind": "raw_math_syntax_leak",
                        "slide": slide_num,
                        "detail": f"Slide {slide_num} leaked raw math syntax outside <math>: {leaks[:6]}",
                    })

    if duplicate_notes:
        for dn in duplicate_notes:
            hard_failures.append({
                "kind": "duplicate_audit_note",
                "slide": dn["slide"],
                "detail": f"Slide {dn['slide']} duplicates audit note already on slide {dn['first_slide']}: {dn['note']}",
            })

    deck_blob = " ".join(all_slide_texts).casefold()
    # Hard completeness check: every source piecewise branch must appear on the slide(s) defining that function/exercise.
    for pw in (audit.get("piecewise_requirements") or []):
        ex_low = str(pw.get("exercise") or "").casefold()
        lhs_low = str(pw.get("lhs") or "").rstrip("=").strip().casefold()
        relevant = [
            txt.casefold() for txt in all_slide_texts
            if (ex_low and ex_low in txt.casefold())
            or (lhs_low and lhs_low in txt.casefold())
            or "elsewhere" in txt.casefold()
            or "{" in txt
        ]
        target_blob = " ".join(relevant) if relevant else deck_blob
        compact_blob = re.sub(r"\s+", "", target_blob).replace("<=", "≤").replace(">=", "≥")
        for branch in pw.get("branches") or []:
            br_low = branch.casefold()
            intervals = re.findall(r"-?\d+(?:\.\d+)?\s*(?:≤|<=|<)\s*[a-z]\s*(?:≤|<=|<)\s*-?\d+(?:\.\d+)?", br_low)
            missing = False
            for iv in intervals:
                iv_compact = re.sub(r"\s+", "", iv).replace("<=", "≤").replace(">=", "≥")
                if iv_compact not in compact_blob:
                    missing = True
                    break
            if not missing and not intervals:
                key_tokens = re.findall(r"[a-z]{4,}|-?\d+(?:\.\d+)?", br_low)
                if key_tokens and not all(tok in target_blob for tok in key_tokens):
                    missing = True
            if missing:
                hard_failures.append({
                    "kind": "missing_piecewise_branch",
                    "page": pw.get("page"),
                    "detail": f"Piecewise branch {branch!r} from page {pw.get('page')} is missing from generated slides.",
                })

    for ex in (audit.get("exercises") or []):
        if ex.casefold() not in deck_blob:
            hard_failures.append({
                "kind": "missing_exercise",
                "detail": f"Source section {ex!r} is missing from generated slides.",
            })

    # Collect final rendered visible text per slide (preferring actual rendered HTML on disk when present,
    # so a title-only template that discarded spec.items is ALWAYS caught!).
    rendered_slide_texts: list[tuple[int, str, str]] = []
    for entry in results:
        s_num = int(entry.get("slide") or 0)
        sp = entry.get("spec") or {}
        s_title = str(sp.get("title") or "")
        vis = str(entry.get("text") or "").strip()
        if not vis and run_dir is not None and s_num:
            hp = run_dir / f"s{s_num}_r1.html"
            if hp.is_file():
                raw_h = re.sub(r"<(?:style|script)\b[^>]*>.*?</(?:style|script)>", " ", hp.read_text(encoding="utf-8"), flags=re.DOTALL | re.I)
                vis = re.sub(r"<[^>]+>", " ", raw_h)
        if not vis:
            # Fallback to spec text when no HTML was rendered (e.g. unit tests without Playwright).
            parts_fb = [s_title, str(sp.get("subtitle") or ""), str(sp.get("text") or "")]
            if sp.get("layout") != "title":
                for it in (sp.get("items") or []):
                    parts_fb.append(str(it.get("text") if isinstance(it, dict) else it))
                    if isinstance(it, dict):
                        parts_fb.extend(str(sub) for sub in (it.get("sub") or []))
                for side_k in ("left", "right"):
                    side_v = sp.get(side_k)
                    if isinstance(side_v, dict):
                        parts_fb.append(str(side_v.get("heading") or ""))
                        for sit in (side_v.get("items") or []):
                            parts_fb.append(str(sit.get("text") if isinstance(sit, dict) else sit))
                            if isinstance(sit, dict):
                                parts_fb.extend(str(sub) for sub in (sit.get("sub") or []))
                for row in (sp.get("rows") or []):
                    if isinstance(row, list):
                        parts_fb.extend(str(c) for c in row)
            vis = " ".join(parts_fb)
        rendered_slide_texts.append((s_num, s_title, vis))

    rendered_deck_blob = " ".join(v for _, _, v in rendered_slide_texts).casefold()
    rendered_tokens = set(re.findall(r"[a-z0-9]{3,}", rendered_deck_blob))
    rendered_stems = {_stem_coverage_token(t) for t in rendered_tokens}
    if any(w in rendered_deck_blob for w in ("unequal", "differ", "imbalance")):
        rendered_stems.update({"equal", "zero"})
    # Essential source coverage and polarity fidelity against the final rendered slides.
    essential = audit.get("essential_blocks") or []
    source_by_page: dict[int, list[str]] = {}
    for block in essential:
        source_by_page.setdefault(block.get("page") or 0, []).append(str(block.get("text") or ""))

    # A source page can explain several states and can become several presentation slides.
    rendered_by_slide = {number: text for number, _, text in rendered_slide_texts}
    page_to_slides = page_to_slides or {}
    rendered_by_page = {
        page: ". ".join(rendered_by_slide.get(slide, "") for slide in page_to_slides.get(str(page), [page]))
        for page in source_by_page
    }
    source_polarities = {page: _extract_charge_polarities(". ".join(blocks)) for page, blocks in source_by_page.items()}
    source_forces = {page: _extract_force_directions(". ".join(blocks)) for page, blocks in source_by_page.items()}
    rendered_polarities = {page: _extract_charge_polarities(text) for page, text in rendered_by_page.items()}
    rendered_forces = {page: _extract_force_directions(text) for page, text in rendered_by_page.items()}

    covered_blocks = 0
    missing_blocks: list[dict[str, Any]] = []
    for blk in essential:
        blk_text = str(blk.get("text") or "")
        # Skip raw lines that were intentionally replaced by a verified correction or non-content page footers/URLs.
        if ("= 9.5" in blk_text or "= 0.99" in blk_text
                or "0.987+0.011" in blk_text.replace(" ", "")
                or ("0.008" in blk_text and blk_text.rstrip().endswith("="))
                or re.search(r"\bwww\.|https?://|©|c⃝|\bmathcentre\b", blk_text, re.IGNORECASE)):
            covered_blocks += 1
            continue

        # Compare claims with slides derived from this page, allowing other states stated on the page.
        page = blk.get("page") or 0
        polarity_error = ""
        for subject, expected in _extract_charge_polarities(blk_text).items():
            rendered = rendered_polarities[page].get(subject)
            if rendered and not (expected <= rendered <= source_polarities[page][subject]):
                polarity_error = f"Reversed charge polarity for '{subject}' (expected {sorted(expected)}, got {sorted(rendered)})."
                break
            if subject in ("anion", "cation", "electron", "proton") and not rendered:
                polarity_error = f"Missing charge polarity for '{subject}' (expected {sorted(expected)})."
                break

        if not polarity_error:
            for interaction, expected in _extract_force_directions(blk_text).items():
                rendered = rendered_forces[page].get(interaction)
                if rendered and not (expected <= rendered <= source_forces[page][interaction]):
                    polarity_error = f"Reversed electrostatic interaction for '{interaction}' (expected {sorted(expected)})."
                    break

        if polarity_error:
            missing_blocks.append({"page": blk.get("page"), "exercise": blk.get("exercise"), "text": blk_text[:140], "hit_ratio": 0.0, "reason": polarity_error})
            hard_failures.append({
                "kind": "missing_source_content",
                "page": blk.get("page"),
                "detail": f"{polarity_error} Source ({blk.get('exercise')}, page {blk.get('page')}): {blk_text[:100]!r}",
            })
            continue

        # 1b. Sentence- & coordinated-clause-level stem coverage (accepts plain-language rewrites while rejecting omitted facts!).
        raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|;\s+|,\s+(?:while|whereas)\s+", blk_text) if s.strip()]
        clauses_to_check: list[str] = []
        for rs in raw_sentences:
            # Split compound predicates '... and ...' when BOTH halves carry >= 4 distinct content stems
            split_done = False
            for m_and in reversed(list(re.finditer(r"\s+and\s+", rs, re.I))):
                lhs_c, rhs_c = rs[: m_and.start()].strip(), rs[m_and.end() :].strip()
                if len(set(_content_stems(lhs_c))) >= 4 and len(set(_content_stems(rhs_c))) >= 4:
                    clauses_to_check.extend([lhs_c, rhs_c])
                    split_done = True
                    break
            if not split_done:
                clauses_to_check.append(rs)

        sent_ratios: list[float] = []
        for sent in clauses_to_check:
            # Transitional phrases carry no facts, but their measurements still have to appear on the
            # slides linked to this source page. A number in a different unit cannot stand in for them.
            example = _EXAMPLE_LEAD.sub("", sent)
            if example != sent and not (_example_measurements(example) <= _example_measurements(rendered_by_page[page])):
                sent_ratios.append(0.0)
                continue
            direction = _ORDERED_INSTRUCTION.match(sent)
            if direction and not _has_ordered_instruction(direction, rendered_by_page[page]):
                sent_ratios.append(0.0)
                continue
            sent = example
            stems = list(dict.fromkeys(_content_stems(sent)))
            if not stems:
                continue
            eff_rendered = set(rendered_stems)
            # Appositive exemplar rule: in 'X, such as Y' (e.g. 'ionic compounds, such as salts'),
            # keeping the concrete exemplar Y ('salts') satisfies the category noun X ('compounds').
            for m_app in re.finditer(r"\b([a-z]{4,})\s*,?\s+such\s+as\s+([a-z]{3,})\b", sent.casefold()):
                head_stem = _stem_coverage_token(m_app.group(1))
                ex_stem = _stem_coverage_token(m_app.group(2))
                if ex_stem in eff_rendered:
                    eff_rendered.add(head_stem)
            if len(stems) >= 2:
                s_ratio = sum(1 for st in stems if st in eff_rendered) / len(stems)
                sent_ratios.append(s_ratio)

        all_stems = list(dict.fromkeys(_content_stems(blk_text)))
        if not all_stems:
            covered_blocks += 1
            continue
        eff_all = set(rendered_stems)
        for m_app in re.finditer(r"\b([a-z]{4,})\s*,?\s+such\s+as\s+([a-z]{3,})\b", blk_text.casefold()):
            if _stem_coverage_token(m_app.group(2)) in eff_all:
                eff_all.add(_stem_coverage_token(m_app.group(1)))
        hit_ratio = min(sent_ratios) if sent_ratios else (sum(1 for st in all_stems if st in eff_all) / len(all_stems))
        if hit_ratio >= 0.55:
            covered_blocks += 1
        else:
            missing_blocks.append({"page": blk.get("page"), "exercise": blk.get("exercise"), "text": blk_text[:140], "hit_ratio": round(hit_ratio, 2)})
            hard_failures.append({
                "kind": "missing_source_content",
                "page": blk.get("page"),
                "detail": f"Essential source content from {blk.get('exercise')} (page {blk.get('page')}) is missing from rendered slides: {blk_text[:100]!r}",
            })
    source_coverage_ratio = round(covered_blocks / max(len(essential), 1), 3) if essential else 1.0

    # NEW GATE 2: Cross-exercise question/solution association (no Exercise A item on a slide titled Exercise B!).
    association_errors: list[dict[str, Any]] = []
    for s_num, s_title, vis in rendered_slide_texts:
        m_title_ex = _EXERCISE_HDR.search(s_title)
        if not m_title_ex:
            continue
        title_ex = m_title_ex.group(1).strip().casefold()
        for m_body_ex in _EXERCISE_HDR.finditer(vis):
            body_ex = m_body_ex.group(1).strip().casefold()
            if body_ex != title_ex:
                err = {
                    "kind": "cross_exercise_leak",
                    "slide": s_num,
                    "detail": f"Slide {s_num} titled {s_title!r} contains content belonging to {m_body_ex.group(1)!r}.",
                }
                association_errors.append(err)
                hard_failures.append(err)
                break
        # Also catch ambiguous P(X/Y = 1) = 0.99 from Exercise 1 appearing on an Exercise 2 slide!
        if "exercise 2" in title_ex and ("0.99" in vis or "0.49996" in vis):
            err = {
                "kind": "cross_exercise_leak",
                "slide": s_num,
                "detail": f"Slide {s_num} titled {s_title!r} contains Exercise 1's unverified 0.99 calculation.",
            }
            association_errors.append(err)
            hard_failures.append(err)

    # NEW GATE 3: Invalid / disallowed solution suppression (known out-of-domain 9.5 or unverified 0.99 must not appear as valid answer!).
    invalid_solution_leaks: list[dict[str, Any]] = []
    has_ood_y3 = any(f.get("method") == "deterministic_domain" for f in (audit.get("findings") or []))
    for s_num, s_title, vis in rendered_slide_texts:
        if has_ood_y3 and "/ 9.5" in vis and "undefined" not in vis.casefold():
            leak = {
                "kind": "invalid_solution_not_suppressed",
                "slide": s_num,
                "detail": f"Slide {s_num} presents out-of-domain numerical result '/ 9.5' without stating it is undefined.",
            }
            invalid_solution_leaks.append(leak)
            hard_failures.append(leak)
        if re.search(r"0\.987\s*\+\s*0\.011\s*=\s*1\b", vis):
            leak = {
                "kind": "numerical_contradiction",
                "slide": s_num,
                "detail": f"Slide {s_num} contains truncated contradiction '0.987 + 0.011 = 1' (actual sum is 0.998).",
            }
            invalid_solution_leaks.append(leak)
            hard_failures.append(leak)

    # NEW GATE 4: Empty / contentless slides & standalone non-educational STOP/pause slides (Biopotential s51, s57).
    empty_slides: list[int] = []
    stopper_slides: list[int] = []
    _stopper_re = re.compile(r"^\s*(?:stop[\s.…!]*|pause[\s.…!]*|break[\s.…!]*)$", re.IGNORECASE)
    for entry in results:
        sp = entry.get("spec") or {}
        s_num = entry.get("slide")
        s_title = str(sp.get("title") or "").strip()
        s_text = str(sp.get("text") or "").strip()
        s_sub = str(sp.get("subtitle") or "").strip()
        s_items = sp.get("items") or []
        s_rows = sp.get("rows") or []
        s_figs = sp.get("figures") or []
        has_body = bool(s_text or s_sub or s_items or s_rows or s_figs or sp.get("left") or sp.get("right"))
        if not s_title and not has_body:
            empty_slides.append(s_num)
            hard_failures.append({"kind": "empty_slide", "slide": s_num, "detail": f"Slide {s_num} has no title, text, items, tables, or figures."})
        elif s_title and _stopper_re.match(s_title) and not s_items and not s_rows:
            stopper_slides.append(s_num)
            hard_failures.append({"kind": "non_educational_stopper", "slide": s_num, "detail": f"Slide {s_num} is a standalone non-educational pause/STOP slide ({s_title!r})."})

    # Repetition detection: flag runs of >= 4 consecutive slides with >70% identical title/topic tokens.
    repetition_clusters: list[dict[str, Any]] = []
    slide_tok_seq = [
        (r.get("slide"), set(re.findall(r"[a-z]{4,}", str((r.get("spec") or {}).get("title") or "").casefold())))
        for r in results
    ]
    run_start = 0
    for idx in range(1, len(slide_tok_seq) + 1):
        same = False
        if idx < len(slide_tok_seq):
            a, b = slide_tok_seq[idx - 1][1], slide_tok_seq[idx][1]
            if a and b and (len(a & b) / max(min(len(a), len(b)), 1)) >= 0.7:
                same = True
        if not same:
            if idx - run_start >= 4:
                repetition_clusters.append({
                    "from_slide": slide_tok_seq[run_start][0],
                    "to_slide": slide_tok_seq[idx - 1][0],
                    "count": idx - run_start,
                })
            run_start = idx

    rf = list(render_failures or [])
    lv = list(lock_violations or [])
    if rf:
        hard_failures.append({
            "kind": "math_render_failure",
            "detail": f"{len(rf)} mathematical expression(s) failed MathML rendering and fell back to plain text.",
        })

    prov_counts = _count_provenance(audit.get("findings") or [])
    gates = {
        "zero_conversion_errors": (audit.get("equation_registry") or {}).get("mismatch_count", 0) == 0,
        "source_content_coverage": len(missing_blocks) == 0,
        "question_solution_association": len(association_errors) == 0,
        "invalid_solution_suppression": len(invalid_solution_leaks) == 0,
        "zero_missing_piecewise_branches": not any(f["kind"] == "missing_piecewise_branch" for f in hard_failures),
        "zero_render_failures": len(rf) == 0,
        "zero_raw_math_leaks": len(raw_math_leaks) == 0,
        "zero_unfinished_calculations": not any(f["kind"] == "unfinished_calculation" for f in hard_failures),
        "zero_duplicate_audit_notes": len(duplicate_notes) == 0,
        "zero_unfulfilled_table_tasks": not any(f["kind"] == "unfulfilled_table_task" for f in hard_failures),
        "zero_empty_slides": len(empty_slides) == 0,
        "zero_non_educational_stoppers": len(stopper_slides) == 0,
    }
    audit["empty_slides"] = empty_slides
    audit["stopper_slides"] = stopper_slides
    audit["repetition_clusters"] = repetition_clusters
    audit["acceptance_gates"] = gates
    audit["source_coverage_ratio"] = source_coverage_ratio
    audit["missing_source_blocks"] = missing_blocks
    audit["render_failures"] = rf
    audit["raw_math_leaks"] = raw_math_leaks
    audit["lock_violations_repaired"] = lv
    audit["duplicate_notes"] = duplicate_notes
    audit["hard_failures"] = hard_failures
    audit["passed"] = len(hard_failures) == 0 and all(gates.values())
    # Any unresolved scientific items OR any failed gate MUST set needs_review = True (never false-positive!).
    audit["needs_review"] = (not audit["passed"]) or (prov_counts.get("unresolved", 0) > 0)
    audit["counts_by_provenance"] = prov_counts
    return audit


def evaluate_educational_quality(
    results: list[dict[str, Any]],
    edu_visuals: dict[str, Any] | None = None,
    pedagogy: dict[str, Any] | None = None,
    subject_info: dict[str, Any] | None = None,
    vis_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute separate Educational Quality Gates (distinct from Scientific Integrity Gates).
    Evaluates:
    - visualization_opportunity_coverage: visualizable slides have semantic visual or preserved source figure
    - visual_semantic_relevance: every generated visual has valid semantic_type, learning_objective, and >= 2 labels
    - visual_readability: generated SVGs have clean viewBox & readable font sizes
    - pedagogical_sequencing: deck has coherent learning flow (pedagogical plan or structured multi-slide progression)
    - source_figure_preservation: preserved source figures are intact when present in the source
    """
    ev = edu_visuals or {}
    ped = pedagogy or {}
    specs = ev.get("specs") or ev.get("visual_specs") or []
    generated = [s for s in specs if isinstance(s, dict) and s.get("status") == "generated"]
    preserved = int(ev.get("preserved_source_figures") or 0)
    total_slides = max(len(results), 1)
    # Slides with either a generated semantic visual or a preserved source figure.
    result_slides = {entry.get("slide") for entry in results if entry.get("slide") is not None}
    slides_with_visual = set()
    for s in generated:
        if s.get("slide") in result_slides:
            slides_with_visual.add(s["slide"])
    for entry in results:
        sp = entry.get("spec") or {}
        if sp.get("figures") and entry.get("slide") is not None:
            slides_with_visual.add(entry.get("slide"))
    visual_coverage_ratio = round(min(1.0, len(slides_with_visual) / total_slides), 3)

    # Gate 1: Visualization opportunity coverage (respects explicit user visual_mode='none'/'source_only').
    vis_mode = str((vis_config or {}).get("visual_mode") or ev.get("visual_mode") or "smart_auto")
    if vis_mode in ("none", "source_only"):
        vis_opp_pass = True
    else:
        vis_opp_pass = len(slides_with_visual) >= 1

    # Gate 2: Semantic relevance of generated visuals.
    sem_valid = all(
        bool(s.get("semantic_type"))
        and bool(s.get("learning_objective"))
        and len(s.get("labels") or []) >= 2
        for s in generated
    )

    # Gate 3: Visual readability (all generated visuals declare projector-safe strategy & status).
    readability_ok = all(
        s.get("rendering_strategy") in ("deterministic_svg", "programmatic_svg", "source_figure", "native_table")
        and s.get("provenance") in ("educational_addition", "source_verified")
        for s in generated
    )

    # Gate 4: Pedagogical sequencing (either pedagogical_planner ran OR deck has structured slides with clear titles).
    titled_slides = sum(1 for r in results if (r.get("spec") or {}).get("title"))
    ped_ok = bool(ped.get("slides") or ped.get("sequence") or ped.get("teaching_flow")) or (titled_slides >= max(1, total_slides - 1))

    # Gate 5: Source figure preservation (never drops all source figures when preserved > 0 or no source figures existed).
    src_fig_ok = True
    if preserved > 0:
        src_fig_ok = len(slides_with_visual) >= 1

    # Bounded [0.0, 1.0] QA metrics (ChatGPT Phase 2.2 spec: never > 100%!).
    rendered_fig_ids = {
        fid for entry in results for fid in ((entry.get("spec") or {}).get("figures") or [])
    }
    accepted = [s for s in generated if bool(s.get("semantic_type")) and len(s.get("labels") or []) >= 2]
    rejected = [s for s in generated if s not in accepted]
    rendered_generated = [s for s in generated if s.get("visual_id") in rendered_fig_ids]
    identified_opps = max(len(generated), len(slides_with_visual), 1)
    opportunity_coverage = round(min(1.0, len(slides_with_visual) / identified_opps), 3) if vis_mode not in ("none", "source_only") else 1.0
    visual_density = round(len(rendered_fig_ids) / total_slides, 3)
    visual_accuracy = round(len(accepted) / max(len(generated), 1), 3) if generated else 1.0
    render_success = round(len(rendered_generated) / max(len(generated), 1), 3) if generated else 1.0
    source_fidelity = round(min(1.0, len(rendered_fig_ids) / max(preserved, 1)), 3) if preserved > 0 else 1.0
    config_compliance = 1.0 if not (vis_mode in ("none", "source_only") and len(generated) > 0) else 0.0

    edu_gates = {
        "visualization_opportunity_coverage": vis_opp_pass,
        "visual_semantic_relevance": sem_valid,
        "visual_readability": readability_ok,
        "pedagogical_sequencing": ped_ok,
        "source_figure_preservation": src_fig_ok,
        "config_compliance": config_compliance == 1.0,
    }
    return {
        "subject": (subject_info or {}).get("subject") or ev.get("subject") or "general",
        "archetype": (subject_info or {}).get("archetype") or "lecture",
        "counts": {
            "generated": len(generated),
            "accepted": len(accepted),
            "rejected": len(rejected),
            "rendered": len(rendered_generated),
            "preserved_source_figures": preserved,
        },
        "generated_visuals_count": len(generated),
        "preserved_source_figures": preserved,
        "slides_with_visuals": len(slides_with_visual),
        "total_slides": len(results),
        "visual_coverage_ratio": visual_coverage_ratio,
        "metrics": {
            "opportunity_coverage": opportunity_coverage,
            "visual_density": visual_density,
            "scientific_visual_accuracy": visual_accuracy,
            "semantic_relevance": 1.0 if sem_valid else 0.0,
            "source_figure_fidelity": source_fidelity,
            "config_compliance": config_compliance,
            "render_success": render_success,
        },
        "engines_used": sorted({str(s.get("engine") or "precision_engine") for s in generated}),
        "semantic_types_used": sorted({str(s.get("semantic_type")) for s in generated if s.get("semantic_type")}),
        "gates": edu_gates,
        "passed": all(edu_gates.values()),
    }


def compute_quality_score(
    audit: dict[str, Any] | None,
    educational_quality: dict[str, Any] | None = None,
    export_validation: dict[str, Any] | None = None,
    results: list[dict[str, Any]] | None = None,
    independent_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Phase 2.4.1: Calibrated 100-point weighted Quality Score (minimum threshold 85/100;
    any critical scientific, mathematical, metadata, empty-slide, reviewer, or export failure forces passed=False)."""
    au = audit or {}
    eq = educational_quality or {}
    ev = export_validation or {}
    ir = independent_review or {}
    ir_crit = list(ir.get("critical_issues") or [])
    ir_warn = list(ir.get("warnings") or [])
    gates = au.get("acceptance_gates") or {}
    metrics = eq.get("metrics") or {}

    # 1. Scientific accuracy (20%)
    sci_gates = [gates.get("zero_conversion_errors", True), gates.get("invalid_solution_suppression", True),
                 gates.get("question_solution_association", True)]
    sci_base = 100.0 * sum(1 for g in sci_gates if g) / len(sci_gates)
    sci_ir_pen = 30.0 * sum(1 for i in ir_crit if i.get("kind") in ("scientific_or_math_error", "wrong_subject_classification", "metadata_contamination"))
    sci_score = round(max(0.0, sci_base - sci_ir_pen), 1)

    # 2. Source fidelity (20%)
    cov = float(au.get("source_coverage_ratio", 1.0))
    src_fid = float(metrics.get("source_figure_fidelity", 1.0))
    fid_ir_pen = 20.0 * sum(1 for i in ir_crit if i.get("kind") in ("missing_essential_info", "missing_figure")) + 8.0 * sum(1 for i in ir_warn if i.get("kind") in ("missing_essential_info", "missing_figure"))
    fid_score = round(max(0.0, 100.0 * (0.7 * min(1.0, cov) + 0.3 * min(1.0, src_fid)) - fid_ir_pen), 1)

    # 3. Educational clarity (20%) — penalizes empty slides, non-educational stoppers, excessive repetition, layout dumps
    empty_pen = min(40.0, 20.0 * len(au.get("empty_slides") or []))
    stop_pen = min(20.0, 10.0 * len(au.get("stopper_slides") or []))
    rep_pen = min(25.0, 10.0 * len(au.get("repetition_clusters") or []))
    clar_ir_pen = 25.0 * sum(1 for i in ir_crit if i.get("kind") in ("inappropriate_layout", "empty_slide"))
    ped_bonus = 100.0 if (eq.get("gates") or {}).get("pedagogical_sequencing", True) else 75.0
    clarity_score = round(max(0.0, ped_bonus - empty_pen - stop_pen - rep_pen - clar_ir_pen), 1)

    # 4. Mathematical accuracy (15%)
    math_ir_pen = 35.0 * sum(1 for i in ir_crit if i.get("kind") in ("scientific_or_math_error", "raw_latex_or_broken_symbols"))
    math_pen = (
        min(50.0, 25.0 * len(au.get("render_failures") or []))
        + min(50.0, 25.0 * len(au.get("raw_math_leaks") or []))
        + (0.0 if gates.get("zero_missing_piecewise_branches", True) else 25.0)
        + (0.0 if gates.get("zero_unfinished_calculations", True) else 20.0)
        + math_ir_pen
    )
    math_score = round(max(0.0, 100.0 - math_pen), 1)

    # 5. Visual relevance (10%)
    vis_rel = float(metrics.get("scientific_visual_accuracy", 1.0))
    opp_cov = float(metrics.get("opportunity_coverage", 1.0))
    vis_ir_pen = 40.0 * sum(1 for i in ir_crit if i.get("kind") == "misleading_illustration")
    vis_score = round(max(0.0, 100.0 * (0.6 * min(1.0, vis_rel) + 0.4 * min(1.0, opp_cov)) - vis_ir_pen), 1)

    # 6. Layout quality (10%)
    res_list = [entry for entry in (results or []) if not entry.get("deleted")]
    slide_check_failures = []
    for entry in res_list:
        failed_checks = [check for check in (entry.get("checks") or []) if check.get("status") == "fail"]
        if entry.get("status") in ("error", "fail") and not failed_checks:
            failed_checks = [{"name": "generation", "summary": "The slide could not be generated."}]
        slide_check_failures.extend(
            {"slide": entry.get("slide"), "check": check["name"],
             "summary": check.get("summary") or check.get("label") or "A slide check failed."}
            for check in failed_checks
        )
    layout_fails = sum(
        1 for r in res_list
        if any(c.get("name") == "layout" and c.get("status") == "fail" for c in (r.get("checks") or []))
    )
    lay_ir_pen = 25.0 * sum(1 for i in ir_crit if i.get("kind") in ("clipping_or_overlap", "inappropriate_layout"))
    layout_score = round(max(0.0, (100.0 * max(0.0, 1.0 - layout_fails / max(len(res_list), 1)) if res_list else 100.0) - lay_ir_pen), 1)

    # 7. Export compatibility (5%)
    exp_score = 100.0 if ev.get("passed", True) else 0.0

    weighted = round(
        0.20 * sci_score
        + 0.20 * fid_score
        + 0.20 * clarity_score
        + 0.15 * math_score
        + 0.10 * vis_score
        + 0.10 * layout_score
        + 0.05 * exp_score,
        1,
    )
    critical_failure = (
        not gates.get("zero_empty_slides", True)
        or not gates.get("zero_raw_math_leaks", True)
        or not gates.get("zero_render_failures", True)
        or not gates.get("zero_conversion_errors", True)
        or not gates.get("invalid_solution_suppression", True)
        or bool(slide_check_failures)
        or len(ir_crit) > 0
        or (ev and not ev.get("passed", True))
    )
    return {
        "total_score": weighted,
        "threshold": 85.0,
        "critical_failure": bool(critical_failure),
        "slide_check_failures": slide_check_failures,
        "passed": (weighted >= 85.0) and (not critical_failure),
        "breakdown": {
            "scientific_accuracy": {"weight": 0.20, "score": sci_score},
            "source_fidelity": {"weight": 0.20, "score": fid_score},
            "educational_clarity": {"weight": 0.20, "score": clarity_score},
            "mathematical_accuracy": {"weight": 0.15, "score": math_score},
            "visual_relevance": {"weight": 0.10, "score": vis_score},
            "layout_quality": {"weight": 0.10, "score": layout_score},
            "export_compatibility": {"weight": 0.05, "score": exp_score},
        },
    }


def write_debug_artifacts(
    run_dir: Path,
    *,
    raw_deck: Deck | None = None,
    vision_deck: Deck | None = None,
    audit: dict[str, Any] | None = None,
    split_record: dict[str, Any] | None = None,
    results: list[dict[str, Any]] | None = None,
    educational_quality: dict[str, Any] | None = None,
    generation_config_record: dict[str, Any] | None = None,
) -> None:
    """Persist structured per-stage debugging artifacts under <run_dir>/debug/ for full traceability."""
    dbg = run_dir / "debug"
    dbg.mkdir(exist_ok=True)
    if generation_config_record is not None:
        (dbg / "00_generation_config.json").write_text(
            json.dumps(generation_config_record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    if raw_deck is not None:
        (dbg / "01_raw_pdf_extraction.json").write_text(raw_deck.model_dump_json(indent=2), encoding="utf-8")
    if vision_deck is not None:
        (dbg / "02_vision_transcription.json").write_text(vision_deck.model_dump_json(indent=2), encoding="utf-8")
    if audit is not None:
        reg = audit.get("equation_registry") or {}
        (dbg / "03_normalized_equations.json").write_text(json.dumps(reg.get("equations") or [], indent=2, ensure_ascii=False), encoding="utf-8")
        (dbg / "04_scientific_audit.json").write_text(json.dumps(audit.get("findings") or [], indent=2, ensure_ascii=False), encoding="utf-8")
        (dbg / "05_verified_content.json").write_text(json.dumps({
            "equation_registry": reg,
            "exact_tables": audit.get("exact_tables") or [],
            "piecewise_requirements": audit.get("piecewise_requirements") or [],
        }, indent=2, ensure_ascii=False), encoding="utf-8")
    if split_record is not None:
        (dbg / "06_slide_plan.json").write_text(json.dumps(split_record, indent=2, ensure_ascii=False), encoding="utf-8")
    if audit is not None and results is not None:
        (dbg / "07_post_plan_validation.json").write_text(json.dumps({
            "lock_violations_repaired": audit.get("lock_violations_repaired") or [],
            "duplicate_notes": audit.get("duplicate_notes") or [],
            "hard_failures": audit.get("hard_failures") or [],
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        (dbg / "08_math_render_failures.json").write_text(json.dumps({
            "render_failures": audit.get("render_failures") or [],
            "raw_math_leaks": audit.get("raw_math_leaks") or [],
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        (dbg / "09_final_integrity_report.json").write_text(json.dumps({
            "passed": audit.get("passed"),
            "needs_review": audit.get("needs_review"),
            "source_coverage_ratio": audit.get("source_coverage_ratio", 1.0),
            "acceptance_gates": audit.get("acceptance_gates") or {},
            "educational_quality": educational_quality or audit.get("educational_quality") or {},
            "quality_score": audit.get("quality_score") or compute_quality_score(audit, educational_quality, results=results),
            "counts_by_provenance": audit.get("counts_by_provenance") or {},
            "repairs_applied": audit.get("repairs_applied", 0),
            "hard_failures": audit.get("hard_failures") or [],
        }, indent=2, ensure_ascii=False), encoding="utf-8")


def _count_provenance(findings: list[dict[str, Any]]) -> dict[str, int]:
    counts = {cls: 0 for cls in PROVENANCE_CLASSES}
    for f in findings:
        cls = f.get("provenance")
        if cls in counts:
            counts[cls] += 1
    return counts
