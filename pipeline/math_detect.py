"""Row-level math & corrupted PDF equation fragment detector.

Technical PDFs (electronics, physics, calculus) often export Word/MathType equations as vertical
stacks of single characters ('65\\n.0\\n)\\n( ='), reversed decimals ('62 .9', '81 .4'), isolated
symbol soup ('E e e', 'C in C C out R r'), or private-use control bytes ('\\x01'..'\\x06').

This module inspects extracted PDF rows to:
1. Detect pages that need Vision math transcription (even when vector loose_shapes < 6);
2. Identify and remove corrupted math-soup rows once Vision transcribes clean equations;
3. Clean transcribed LaTeX/math strings into crisp readable Unicode notation.
"""
from __future__ import annotations

import json
import re
import unicodedata

from . import math_text, readable, replies
from .schemas import SlideIR

_SPLIT_DECIMAL = re.compile(r"(?:^|[\s(])\.\d+")
_REAL_WORD = re.compile(r"\b[A-Za-z]{4,}\b")
_SHORT_NUM_LABEL = re.compile(r"^[A-Za-z]{1,4}\s+\d{1,3}$")
_BROKEN_SIN_PI = re.compile(r"\b(sin|cos)\(\s*2(?:\s|[\x01-\x06])+ft\s*\)", re.IGNORECASE)
_PIECEWISE_ROW = re.compile(r"\b(?:if|for|when|elsewhere|otherwise)\b", re.IGNORECASE)
_LEADING_SCRIPT_SOUP = re.compile(r"^(?:[_^]\s*[\dA-Za-z{]|=\s*[-−+]?\d)")
_UNBALANCED_BRACES = re.compile(r"[_^]\{[^}]*$|\}[_^]\{")
_BARE_MATH_FRAGMENT = re.compile(r"^(?:[-−+]?\d+(?:\.\d+)?[⁰¹²³⁴⁵⁶⁷⁸⁹]*(?:\s*[+\-−]\s*\d+(?:\.\d+)?[⁰¹²³⁴⁵⁶⁷⁸⁹]*)?|[A-Za-z]\s*\+\s*\d+(?:\.\d+)?|\d+\s*d[xyzt]=?|[A-Za-z]\([^)]*\)\s*=)$")
_MATH_UNICODE = re.compile(r"[∫∑≤≥≠≈∞𝑥𝑦𝑧𝑓𝑔ℎ𝑃𝐶]")

MATH_TRANSCRIBE_SYSTEM = """You transcribe every section heading, problem statement, sub-question, piecewise definition, table,
numbered step, and mathematical equation from one educational PDF page image. The PDF's raw text layer often has
fragmented equations (broken fractions, split integral limits, missing piecewise branches, or mangled tables).

Read the page image carefully from top to bottom and output every content line in exact reading order.

Rules:
- Keep EVERY exact number, variable, symbol, unit, condition, and sentence from the page. Never invent values,
  never skip a sub-question or piecewise branch, and never silently fix an arithmetic or domain error in the source
  (transcribe what the page actually says verbatim so our verification engine can audit it honestly).
- Preserve ambiguous source notation verbatim (for example, if the page writes "P(X/Y = 1)" or "f(X/Y = 3)", keep
  "P(X/Y = 1)" / "f(X/Y = 3)" exactly as written rather than guessing a different symbol).
- Keep every mathematical equation as ONE complete, indivisible line — never break an integral, fraction, or sum
  across multiple bullet lines.
- Write multi-branch piecewise functions on ONE complete line with semicolons separating ALL branches, e.g.:
  "f(x) = { k e^(-x) if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }"
- Write integrals and summations with explicit limits and differentials, e.g.:
  "∫_{0}^{1} ∫_{0}^{1} k(x^2 + y^2) dx dy = 1"
  "P(0.5 ≤ x ≤ 1, 0.2 ≤ y ≤ 1) = ∫_{0.5}^{1} ∫_{0.2}^{1} (3/2)(x^2 + y^2) dx dy"
- Write combinatorics and fractions cleanly with parentheses, e.g.:
  "f(0,0) = C_2^2 / C_9^2 = 0.02777"
  "Vth = (R2 / (R1 + R2)) * Vcc = (2.7kΩ / (27kΩ + 2.7kΩ)) * 15V = 1.36V"
- Write any data/probability table as clean pipe-separated rows (one row per line), e.g.:
  "| X | 0 | 1 | 2 | 3 |"
  "| f(x) | 0.238 | 0.535 | 0.214 | 0.011 |"
- Use clean Unicode math symbols (Ω, β, α, ω, π, μ, ≈, ≠, ≤, ≥, ≪, ≫, ∞, ∴, −, ×, ·, ||, ∫, ∑) — never spell out
  "kOhm", "beta", "approx", or "infinity" as English words inside an equation.
- Do NOT transcribe component labels or axis ticks that appear only inside circuit schematics, photos, or plots.

Return JSON only: {"lines": ["line 1", "line 2", ...]}"""


def is_corrupted_math_row(text: str) -> bool:
    """True when an extracted PDF row/paragraph is broken math-fragment soup rather than clean text."""
    raw = str(text or "")
    if not raw.strip():
        return False
    cleaned = " ".join(raw.split())
    norm_cleaned = unicodedata.normalize("NFKC", cleaned)
    # Never delete valid markdown/pipe tables or valid piecewise function branches ('𝑥 𝑖𝑓 2 ≤𝑥≤3', '0 elsewhere').
    if norm_cleaned.count("|") >= 2:
        return False
    if ":" not in norm_cleaned and not readable._BROKEN.search(raw):
        if re.search(r"\b(?:elsewhere|otherwise)\b", norm_cleaned, re.IGNORECASE):
            return False
        if re.search(r"\b(?:if|for|when)\b", norm_cleaned, re.IGNORECASE) and re.search(r"[≤≥<>]", norm_cleaned):
            return False
    # 1. Raw symbol-font control bytes or private-use characters (\x01..\x06, U+E000..U+F8FF).
    if readable._BROKEN.search(raw):
        return True
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    # 2. Vertical stack of single/tiny tokens ('V\nmA\nmV\n(1)\nI\ng\nT' or '65\n.0\n)\n(').
    if len(lines) >= 3 and sum(len(line) <= 3 for line in lines) / len(lines) >= 0.6:
        return True
    if len(cleaned) <= 3:
        return True
    # 2b. Broken PyMuPDF script-soup lines ('_3 ^{+ y}²', '_2^{(x}^2', '_3^{=0.011}', '= 0.99').
    if _LEADING_SCRIPT_SOUP.match(cleaned) or _UNBALANCED_BRACES.search(cleaned):
        return True
    # 2c. Bare isolated numeric/power/differential fragments ripped from stacked fractions ('0.008', '0.5³', '0.5 + 0.2').
    if _BARE_MATH_FRAGMENT.fullmatch(cleaned):
        return True
    # 3. Backwards / detached decimal fragments like '62 .9', '81 .4', '.0'.
    if _SPLIT_DECIMAL.search(cleaned):
        return True
    # 4. Fragmented token soup: mostly 1-2 char tokens with no prose words and no intact '=' equation
    #    ('E e e', 'C in C C out R r', 'e out v in', '62 .9 1 40 k 10 k R r R v v A E').
    parts = cleaned.split()
    real_words = _REAL_WORD.findall(cleaned)
    if len(parts) >= 3 and "=" not in cleaned and not real_words:
        tiny = sum(1 for tok in parts if len(tok.strip(".,:;()[]")) <= 2)
        if tiny / len(parts) >= 0.65:
            return True
    # 5. Prose heading followed by scrambled equation soup after ':'
    #    ('(7) Compare to Approximation: 10 1 R A E 10 k k R C v (within 5%)', '(8) Solve for vout: Vpk Vpk v A').
    if ":" in cleaned and "=" not in cleaned:
        tail = re.sub(r"\([^)]*\)", "", cleaned.rsplit(":", 1)[1]).strip()
        tail_parts = tail.split()
        if len(tail_parts) >= 4 and not _REAL_WORD.findall(tail):
            tiny_tail = sum(1 for tok in tail_parts if len(tok.strip(".,:;()[]")) <= 2)
            single_alpha = sum(1 for tok in tail_parts if re.fullmatch(r"[A-Za-z]", tok))
            if (tiny_tail / len(tail_parts) >= 0.65 and single_alpha >= 2) or re.search(r"\bVpk\s+Vpk\b", tail):
                return True
    # 6. Truncated label+fragment from broken fraction ('Vth 36', 'VB 36').
    if _SHORT_NUM_LABEL.fullmatch(cleaned) and "=" not in cleaned:
        return True
    return False


def needs_math_vision(slide: SlideIR) -> bool:
    """True when a PDF page holds corrupted/fragmented math rows, piecewise definitions, or
    PyMuPDF-cropped equation blocks that Vision should cleanly transcribe."""
    rows = slide.source_texts(False)
    tiny_count = sum(1 for line in rows if len(line.strip()) <= 3)
    corrupted_count = sum(1 for line in rows if is_corrupted_math_row(line))
    if tiny_count >= 9 or corrupted_count >= 3:
        return True
    blob = "\n".join(rows)
    # Catch pages where PyMuPDF turned Word equations into a drawn figure crop (like Page 1's f(0,0)=C_2^2/C_9^2).
    has_drawn_eq_crop = any(
        fig.drawn and not fig.vision_kind and fig.width > fig.height * 2.2
        and (any(_MATH_UNICODE.search(lbl) or "=" in lbl for lbl in fig.labels)
             or re.search(r"(?:P\(|f\(|g\(|h\(|∫|∑|≤|≥)", blob))
        for fig in slide.figures
    )
    if has_drawn_eq_crop:
        return True
    # Catch pages containing broken piecewise functions or integral/math-italic blocks with any corruption.
    if corrupted_count >= 1 and (_MATH_UNICODE.search(blob) or ("{" in blob and _PIECEWISE_ROW.search(blob))):
        return True
    return False


def clean_math_line(text: str) -> str:
    """Normalize a Vision-transcribed math line into clean, readable Unicode math notation."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""
    # Restore broken π inside sin(2 ft) / sin(2\x01ft) before stripping control bytes.
    cleaned = _BROKEN_SIN_PI.sub(r"\1(2πft)", cleaned)
    # Convert double-escaped or single-escaped LaTeX commands (\Omega, \approx, \therefore, \beta...).
    cleaned = re.sub(r"\\\\([A-Za-z]+)", r"\\\1", cleaned)
    cleaned = math_text.plain(cleaned)
    cleaned = readable.clean(cleaned)
    # Normalize ASCII math words into clean Unicode symbols.
    cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*([kMµum]?)[Oo]hms?\b", r"\1\2Ω", cleaned)
    cleaned = re.sub(r"\b([kMµum])[Oo]hms?\b", r"\1Ω", cleaned)
    cleaned = re.sub(r"\b[Oo]hms?\b", "Ω", cleaned)
    cleaned = re.sub(r"\bbeta\b", "β", cleaned)
    cleaned = re.sub(r"\balpha\b", "α", cleaned)
    cleaned = re.sub(r"\bomega\b", "ω", cleaned)
    cleaned = re.sub(r"\bapprox\.?\b", "≈", cleaned)
    cleaned = re.sub(r"\binfinity\b", "∞", cleaned)
    cleaned = re.sub(r"\bjw([A-Z])\b", r"jω\1", cleaned)
    cleaned = re.sub(r"\(w\s*=\s*0\)", "(ω = 0)", cleaned)
    # Strip leftover math braces around simple alphanumeric subscripts/superscripts (keep signed bounds like _{-∞}).
    cleaned = re.sub(r"_\{([A-Za-z0-9().]+)\}", r"_\1", cleaned)
    cleaned = re.sub(r"\^\{([A-Za-z0-9().]+)\}", r"^\1", cleaned)
    return " ".join(cleaned.split())


def parse_math_lines(text: str) -> list[str]:
    """Parse {"lines": [...]} returned by the dedicated per-page Vision math transcriber."""
    try:
        data, _ = replies.read_object(text)
    except (ValueError, json.JSONDecodeError):
        return []
    raw = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw[:60]:
        if isinstance(item, str):
            line = clean_math_line(item)[:360]
            if line:
                out.append(line)
    return out
