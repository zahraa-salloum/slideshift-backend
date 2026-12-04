"""The equations of a worked example written as maths on the video's board: fractions, subscripts, Greek
letters and units, from the plain lines of the book ("Vth = (R2 / (R1 + R2)) * Vcc = 1.36V").

plain -> LaTeX here (by rules, no model), LaTeX -> MathML by diagram_render.latex_to_mathml, which keeps only
plain MathML tags. A line the rules can not turn into maths is written as it is (None).
"""
from __future__ import annotations

import re
import threading
from html import escape
from typing import Any

from .diagram_render import DiagramError, latex_to_mathml

_TL = threading.local()


def start_render_log() -> None:
    """Begin collecting math rendering failures on the current thread."""
    _TL.failures = []


def pop_render_log() -> list[dict[str, Any]]:
    """Return and clear collected math rendering failures on the current thread."""
    items = list(getattr(_TL, "failures", []) or [])
    _TL.failures = []
    return items


def _record_render_failure(expr: str, latex: str, error: str) -> None:
    buf = getattr(_TL, "failures", None)
    if buf is not None:
        buf.append({
            "input_expr": expr[:300],
            "latex": latex[:300],
            "error": error[:200],
            "status": "failed_fallback_text",
        })


_RAW_MATH_LEAK = re.compile(
    r"(?:∫\s*_|\b∑\s*_|\\\(|\\\)|\\\[|\\\]|\\(?:frac|int|sum|begin|end|vec|hat|bar|sqrt|text|delta|Delta|mu|sigma|alpha|beta|gamma|theta|lambda|omega)\b"
    r"|\}\s*(?:[xyzt]\s+)?from\s+\d|\^\{\s*[^}]+\s*\}|_\{\s*[^}]+\s*\}"
    r"|\$[A-Za-z\\][A-Za-z0-9_^{}()+\-*/=,\s\\]{0,60}\$"
    r"|\b[A-Z][a-z]?\^[+-](?![A-Za-z0-9]))"
)


def detect_raw_math_syntax(html: str) -> list[str]:
    """Detect leaked raw LaTeX/underscore/evaluation math syntax outside <math>...</math> tags."""
    stripped = re.sub(r"<math\b[^>]*>.*?</math>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    stripped = re.sub(r"<style\b[^>]*>.*?</style>", " ", stripped, flags=re.DOTALL | re.IGNORECASE)
    stripped = re.sub(r"<script\b[^>]*>.*?</script>", " ", stripped, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", stripped)
    return [m.group(0) for m in _RAW_MATH_LEAK.finditer(text)]

GREEK = {"β": r"\beta", "α": r"\alpha", "ω": r"\omega", "π": r"\pi", "θ": r"\theta", "λ": r"\lambda",
         "μ": r"\mu", "µ": r"\mu", "Δ": r"\Delta", "∞": r"\infty", "Ω": r"\Omega"}
SYMBOLS = [("||", r" \parallel "), ("≈", r" \approx "), ("≡", r" \equiv "), ("⇒", r" \Rightarrow "),
           ("->", r" \to "), ("→", r" \to "), (">>", r" \gg "), ("<<", r" \ll "),
           (">=", r" \geq "), ("<=", r" \leq "), ("!=", r" \neq "), ("≥", r" \geq "),
           ("≤", r" \leq "), ("≠", r" \neq "), ("·", r" \cdot "), ("*", r" \cdot "), ("×", r" \times "),
           ("−", "-"), ("∴", r"\therefore "), ("≫", r" \gg "), ("≪", r" \ll "), ("⟺", r" \iff "),
           ("⇔", r" \iff "), ("⟹", r" \implies "), ("∫", r"\int "), ("∑", r"\sum "), ("±", r"\pm ")]
# Superscript characters as a power: 2³ -> 2^{3}, 5⁻² -> 5^{-2} (logarithms sheet, 29 November 2026).
_SUPER_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺ⁿˣʸᵏⁱ"
_SUPER_PLAIN = str.maketrans(_SUPER_CHARS, "0123456789-+nxyki")
_FUNCTION = r"(?:log|ln|sin|cos|tan|exp)"
UNIT = re.compile(r"^(\d+(?:\.\d+)?)(k|M|m|µ|μ|u|n|p)?((?:Ω|Ohm|Vpk|V|A|Hz|F|s)(?:/V)?)?$")
WORD = {"YES", "NO", "Volts", "where", "Notice", "that", "is", "If", "so", "for", "DC", "AC", "ac",
        "approx", "infinity", "Therefore", "within"}
_SUB_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₐₑₒₓₕₖₗₘₙₚₛₜ", "0123456789aeoxhklmnpst")


FUNCTIONS = {"sin", "cos", "tan", "log", "ln", "exp"}
NAMED_OPERATORS = {"attention", "concat", "multihead", "score", "softmax"}
_NAMED_FUNCTION = re.compile(r"(?<![\\\w])(" + "|".join(sorted(NAMED_OPERATORS)) + r")(?=\s*\()", re.I)
DIFFERENTIALS = {"dx", "dy", "dz", "dt", "du", "dv", "dw", "dr", "ds"}
MULTI_SYMBOL_PRODUCTS = {"RT", "KT", "kT", "PV", "nRT", "zF", "qV"}
GREEK_NAMES = {
    "alpha": r"\alpha", "beta": r"\beta", "gamma": r"\gamma", "delta": r"\delta", "Delta": r"\Delta",
    "epsilon": r"\epsilon", "zeta": r"\zeta", "eta": r"\eta", "theta": r"\theta", "Theta": r"\Theta",
    "iota": r"\iota", "kappa": r"\kappa", "lambda": r"\lambda", "Lambda": r"\Lambda", "mu": r"\mu",
    "nu": r"\nu", "xi": r"\xi", "pi": r"\pi", "Pi": r"\Pi", "rho": r"\rho", "sigma": r"\sigma",
    "Sigma": r"\Sigma", "tau": r"\tau", "phi": r"\phi", "Phi": r"\Phi", "chi": r"\chi",
    "psi": r"\psi", "Psi": r"\Psi", "omega": r"\omega", "Omega": r"\Omega",
}
UNITS_PLAIN = {
    "mV", "mL", "bpm", "mmHg", "mol", "mmol", "mM", "kg", "cm", "mm", "nm", "um", "ms",
    "rad", "Hz", "kHz", "MHz", "GHz", "Pa", "kPa", "MPa", "cal", "kcal", "rpm", "atm", "bar",
    "mA", "uA", "nA", "kOhm", "MOhm", "min", "sec", "hr",
}
ACRONYMS_PLAIN = {
    "CO", "HR", "SV", "MAP", "TPR", "EDV", "ESV", "EF", "ATP", "ADP", "DNA", "RNA", "RBC",
    "WBC", "ECG", "EEG", "EMG", "EMF", "RMS", "SNR", "PDF", "CDF", "PMF", "LLM", "CPU", "GPU",
    "Na", "Cl", "Ca", "Mg", "Fe", "Zn", "Cu", "Ag", "Au", "He", "Ne", "Ar", "Si", "Al", "Li", "Br",
}
_CIRCUIT_SUB_SUFFIXES = {
    "th", "TH", "cc", "CC", "dd", "DD", "be", "BE", "ce", "CE", "bc", "BC", "gs", "GS",
    "ds", "DS", "in", "IN", "out", "OUT", "eq", "EQ", "RC", "RE", "RB", "RL", "RS", "EE", "BB",
    "SAT", "sat", "REF", "ref", "MAX", "max", "MIN", "min",
    "L", "B", "C", "E", "S", "D", "G", "T", "e", "b", "c", "o", "i",
}


def _name(token: str) -> str:
    """A quantity as written in maths: Vth -> V_{th}, r_e -> r_{e}, eta -> \\eta, mV -> \\mathrm{mV}."""
    if token in FUNCTIONS:
        return "\\" + token + " "
    if token == "mod":
        # An operator, upright and spaced: as three letters m, o, d the page read "397mod353" and the text check
        # failed a right slide (evaluation D1 slides 30 to 36, every repeat, 2 December 2026).
        return r"\bmod "
    if token in DIFFERENTIALS:
        return r"\,d" + token[1]
    if token in MULTI_SYMBOL_PRODUCTS:
        return " ".join(token)
    if token == "deg":
        return r"^\circ"
    if token in GREEK_NAMES:
        return GREEK_NAMES[token]
    if token in UNITS_PLAIN:
        return r"\,\mathrm{" + token + "}"
    if token in ACRONYMS_PLAIN:
        return r"\mathrm{" + token + "}"
    # Normalize explicit subscript underscore: r_e -> r_{e}, v_be -> v_{be}, r_π -> r_{\pi}, V_T -> V_{T}.
    if "_" in token:
        base, sub = token.split("_", 1)
        if base and sub:
            base_tex = GREEK.get(base, GREEK_NAMES.get(base, base))
            sub_tex = "".join(GREEK.get(c, c) for c in sub)
            return f"{base_tex}_{{{sub_tex}}}"
    # Single letter followed by Greek subscript: rπ -> r_{\pi}.
    if len(token) == 2 and token[0].isalpha() and token[1] in GREEK:
        return f"{token[0]}_{{{GREEK[token[1]]}}}"
    if token.upper() == "NET":
        return r"\text{" + token + "}"
    if token in WORD:
        return r"\text{" + token + "}"
    head = re.match(r"([A-Za-z])([A-Za-z0-9]+)(\([A-Za-z]+\))?$", token)
    if not head:
        return token
    first, rest, paren = head.groups()
    # Only auto-subscript when rest is numeric (R1, V2, x0) OR explicit circuit-node label (VBE, Vth, IC, re).
    if rest.isdigit() or (first in "VIRCLvircl" and rest in _CIRCUIT_SUB_SUFFIXES):
        return f"{first}_{{{rest}{paren or ''}}}"
    # Preserve multi-letter acronyms / abbreviations upright instead of mangling into subscripts!
    if token.isupper() and len(token) >= 2:
        return r"\mathrm{" + token + "}"
    return token


def _value(token: str) -> str | None:
    found = UNIT.match(token)
    if not found:
        return None
    number, prefix, unit = found.groups()
    if not prefix and not unit:
        return number
    unit = (prefix or "") + (unit or "")
    unit = unit.replace("Ω", r"\Omega").replace("µ", r"\mu ").replace("μ", r"\mu ")
    return "{" + number + r"\,\mathrm{" + unit + "}}"        # one term, so a fraction takes it whole


def _operand_left(text: str, end: int) -> int:
    """Where the term just before `end` starts: a bracket group, chained _{...}^{...} groups, or name chars."""
    i = end
    while i > 0 and text[i - 1] == " ":
        i -= 1
    if i and text[i - 1] == ")":
        depth, i = 0, i - 1
        while i >= 0:
            depth += text[i] == ")"
            depth -= text[i] == "("
            if depth == 0:
                break
            i -= 1
        while i > 0 and re.match(r"[\w\\_^]", text[i - 1]):
            i -= 1
        # Include a leading multiplicative coefficient right after '=' (e.g. 'ΔV = m (v_i^2 - v_f^2) / (2 q)')
        j = i
        while j > 0 and text[j - 1] == " ":
            j -= 1
        if j < i and j > 0:
            k = j
            while k > 0 and re.match(r"[\w\\_{}^]", text[k - 1]):
                k -= 1
            prefix = text[:k].rstrip()
            tok = text[k:j].strip()
            if tok and tok not in (r"\ln", r"\log", r"\sin", r"\cos", r"\tan", r"\exp") and prefix.endswith("="):
                i = k
        return max(i, 0)
    # Walk backwards across chained subscript/superscript groups like C_{6}^{3}, [Na^{+}]_{o}, or \frac{a}{b}.
    while i > 0:
        if text[i - 1] in "}]":
            close_c = text[i - 1]
            open_c = "{" if close_c == "}" else "["
            depth, i = 0, i - 1
            while i >= 0:
                depth += text[i] == close_c
                depth -= text[i] == open_c
                if depth == 0:
                    break
                i -= 1
            while i > 0 and re.match(r"[\w\\_^]", text[i - 1]):
                i -= 1
            continue
        if re.match(r"[\w.\\_^∂]", text[i - 1]):
            i -= 1
            continue
        break
    # Include an adjacent bracketed concentration factor right after '=' (e.g. 'K_a = [H+] [HCO_3^-] / [H_2CO_3]')
    j = i
    while j > 0 and text[j - 1] == " ":
        j -= 1
    if j < i and j > 0 and text[j - 1] in "}]":
        k = _operand_left(text, j)
        if text[:k].rstrip().endswith("=") and text[k:j].lstrip().startswith("["):
            i = k
    return max(i, 0)


def _operand_right(text: str, start: int) -> int:
    """Where the term just after `start` ends."""
    i = start
    while i < len(text) and text[i] == " ":
        i += 1
    if i < len(text) and text[i] in "-+":
        i += 1
        while i < len(text) and text[i] == " ":
            i += 1
    if i < len(text) and text[i] == "(":
        depth = 0
        while i < len(text):
            depth += text[i] == "("
            depth -= text[i] == ")"
            i += 1
            if depth == 0:
                return i
        return i
    while i < len(text) and (re.match(r"[\w.\\^_∂]", text[i]) or text[i] in "{}[]"):
        if text[i] in "{[":
            open_c = text[i]
            close_c = "}" if open_c == "{" else "]"
            depth = 0
            while i < len(text):
                depth += text[i] == open_c
                depth -= text[i] == close_c
                i += 1
                if depth == 0:
                    break
            continue
        i += 1
    # Keep function call arguments attached to the denominator: f(x, 1) / h(1) -> \frac{f(x, 1)}{h(1)}.
    if i < len(text) and text[i] == "(":
        depth = 0
        while i < len(text):
            depth += text[i] == "("
            depth -= text[i] == ")"
            i += 1
            if depth == 0:
                break
    return i


def _bare(term: str) -> str:
    term = term.strip()
    if term.startswith("(") and term.endswith(")"):
        depth = 0
        for k, c in enumerate(term):
            depth += c == "("
            depth -= c == ")"
            if depth == 0 and k < len(term) - 1:
                return term
        return term[1:-1].strip()
    return term


def _fractions(text: str) -> str:
    """a / b -> \\frac{a}{b}, each side a bracket group or a term, innermost slash first, and a fraction that
    was the whole of a bracket group loses the brackets: (R2 / (R1 + R2)) -> \\frac{R_{2}}{R_{1} + R_{2}}.
    Preserves ambiguous slash-conditional notation like P(X/Y = 1) or f(X/Y = 3) verbatim."""
    # Temporarily protect slash inside ambiguous conditional notation like P(X/Y=1), f(X/Y=3).
    protected = re.sub(
        r"([Pfgh]\(\s*[A-Za-z])\s*/\s*([A-Za-z]\s*=)",
        "\\1\uE001\\2",
        text,
    )
    for _ in range(12):
        slashes = [m.start() for m in re.finditer(r"(?<![\\{])/(?!V\b)", protected)]
        if not slashes:
            break
        # Pick the slash at the DEEPEST parenthesis depth first (innermost fraction first, rightmost on tie),
        # so compound fractions like (a / b) / (c / d) resolve cleanly to \frac{\frac{a}{b}}{\frac{c}{d}}.
        def _paren_depth(pos: int) -> tuple[int, int]:
            d = 0
            for ch in protected[:pos]:
                if ch == "(":
                    d += 1
                elif ch == ")":
                    d = max(0, d - 1)
            return (d, pos)
        at = max(slashes, key=_paren_depth)
        left, right = _operand_left(protected, at), _operand_right(protected, at + 1)
        frac = r"\frac{" + _bare(protected[left:at]) + "}{" + _bare(protected[at + 1:right]) + "}"
        if left and right < len(protected) and protected[left - 1] == "(" and protected[right] == ")":
            left, right = left - 1, right + 1
        protected = protected[:left] + frac + protected[right:]
    return protected.replace("\uE001", "/")


_KEEP_COMMA = "‚"       # a comma inside a subscript (I_C,DC), kept through the split below
_PIECEWISE_HEAD = re.compile(r"([A-Za-z][A-Za-z0-9_]*\([^)]*\)\s*=\s*)\{")


def _extract_piecewise(text: str) -> tuple[int, int, str, str] | None:
    """Brace-balanced extractor for piecewise definitions like
    'f(x) = { k e^{-x} if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }'.
    Handles nested braces inside exponents/subscripts like e^{-x} without stopping early."""
    m = _PIECEWISE_HEAD.search(text)
    if not m:
        return None
    lhs = m.group(1).strip()
    start_body = m.end()
    depth = 1
    i = start_body
    end_pos = len(text)
    while i < len(text):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end_pos = i + 1
                body = text[start_body:i].strip()
                return m.start(), end_pos, lhs, body
        i += 1
    # Allow missing closing '}' at end of line.
    body = text[start_body:].strip()
    return m.start(), end_pos, lhs, body


def _piecewise_to_latex(text: str) -> str | None:
    """Convert 'f(x) = { k e^{-x} if 0 ≤ x ≤ 2; x if 2 ≤ x ≤ 3; 0 elsewhere }' into LaTeX \\begin{cases}."""
    s = text.strip()
    found = _extract_piecewise(s)
    if not found:
        return None
    start, end, lhs, body = found
    if start != 0 or end != len(s):
        return None
    if ";" in body:
        branches = [b.strip() for b in body.split(";") if b.strip()]
    else:
        # Also handle comma-separated branches when each carries 'if'/'for'/'elsewhere'/'otherwise'.
        branches = [b.strip() for b in re.split(r",\s*(?=[^,]*(?:\b(?:if|for|when|elsewhere|otherwise)\b))", body) if b.strip()]
    if len(branches) < 2:
        return None
    rows: list[str] = []
    for br in branches:
        m_cond = re.match(r"^(.+?)\s+(?:(if|for|when)\s+(.+)|(elsewhere|otherwise))$", br, re.IGNORECASE)
        if m_cond:
            val = to_latex(m_cond.group(1).strip())
            if m_cond.group(4):
                rows.append(rf"{val} & \text{{{m_cond.group(4).lower()}}}")
            else:
                kw = m_cond.group(2).lower()
                cond = to_latex(m_cond.group(3).strip())
                rows.append(rf"{val} & \text{{{kw} }}{cond}")
        else:
            rows.append(to_latex(br))
    lhs_tex = to_latex(lhs.rstrip("=").strip())
    return rf"{lhs_tex} = \begin{{cases}} " + r" \\ ".join(rows) + r" \end{cases}"


def _strip_unmatched_close_brace_before_bracket(text: str) -> str:
    """Remove only stray unmatched '}' immediately before ']' (e.g. '[ -k e^{-x} }]_0^2' -> '[ -k e^{-x} ]_0^2'),
    while preserving balanced '}' such as '[ -k e^{-x} ]_0^2'."""
    out: list[str] = []
    depth = 0
    n = len(text)
    for i, ch in enumerate(text):
        if ch == "{":
            depth += 1
            out.append(ch)
        elif ch == "}":
            if depth > 0:
                depth -= 1
                out.append(ch)
            else:
                # Look ahead past spaces: if next non-space char is ']', drop this stray '}'.
                j = i + 1
                while j < n and text[j].isspace():
                    j += 1
                if j < n and text[j] == "]":
                    continue
                out.append(ch)
        else:
            out.append(ch)
    return "".join(out)


def _normalize_eval_bars(text: str) -> str:
    """Normalize PDF calculus evaluation notations ('} x from 0 to 1', '} from 0 to 2',
    '} {0 → 1}', 'x: 0.2 → 1', '| 0 → 1') into balanced LaTeX evaluation bars '|_{a}^{b}'."""
    # Strip ONLY stray unmatched PDF extraction '}' right before ']' (e.g. '[ -k e^{-x} }]_0^2')
    # without touching balanced braces like '[ -k e^{-x} ]_0^2'!
    text = _strip_unmatched_close_brace_before_bracket(text)
    lim = r"[-−+]?(?:[0-9.]+|∞|[A-Za-z])"
    # "} x from 0 to 1" or "| x from 0 to 1" -> "|_{x=0}^{1}"
    text = re.sub(
        rf"[}}|]\s*([xyzt])\s+from\s+({lim})\s+to\s+({lim})\b",
        r"|_{\1=\2}^{\3}",
        text,
        flags=re.IGNORECASE,
    )
    # "} from 0 to 2" or "| from 0 to 2" -> "|_{0}^{2}"
    text = re.sub(
        rf"[}}|]\s*from\s+({lim})\s+to\s+({lim})\b",
        r"|_{\1}^{\2}",
        text,
        flags=re.IGNORECASE,
    )
    # "} {0 → 1}" or "| {0 → 1}" or "| 0 → 1" -> "|_{0}^{1}"
    text = re.sub(
        rf"[}}|]\s*\{{?\s*({lim})\s*(?:→|->)\s*({lim})\s*\}}?",
        r"|_{\1}^{\2}",
        text,
    )
    # "} y: 0.5 → 1" or "x: 0.2 → 1" -> "|_{y=0.5}^{1}" / "|_{x=0.2}^{1}"
    text = re.sub(
        rf"[}}|]?\s*\b([xyzt])\s*:\s*({lim})\s*(?:→|->)\s*({lim})\b",
        r"|_{\1=\2}^{\3}",
        text,
    )
    return text


_SUB_RUN = re.compile(r"(?<=[A-Za-zα-ωΑ-Ωϑ])([₀-₉ₐₑₒₓₕₖₗₘₙₚₛₜ]+)")
_SUPER_DIGITS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
# A layer index written as a bracketed power: a_1^(3), Θ_12^(2), θ₂₂⁽¹⁾. It keeps its brackets, or a1^(3) reads as
# a cube. Before, "a_1^(3)" became "a_{1}^{}(3)" and the backprop video printed a1(3) (run 3b88bf833fbd).
_LAYER = re.compile(r"([A-Za-zα-ωΑ-Ωϑ]_\{[^{}]*\})\s*\^\s*\(\s*(\d{1,2})\s*\)")


def _layer_notation(text: str) -> str:
    """Unicode indices and layer superscripts in one written form: θ₂₂⁽¹⁾ -> θ_{22}^{(1)}, a_1^(3) -> a_{1}^{(3)}."""
    text = _SUB_RUN.sub(lambda m: "_{" + m.group(1).translate(_SUB_DIGITS) + "}", text)
    text = re.sub(r"⁽([⁰¹²³⁴⁵⁶⁷⁸⁹]+)⁾", lambda m: "^(" + m.group(1).translate(_SUPER_DIGITS) + ")", text)
    text = re.sub(r"([A-Za-zα-ωΑ-Ωϑ])_([A-Za-z0-9]+)(?=\s*\^\s*\(\s*\d{1,2}\s*\))", r"\1_{\2}", text)
    return _LAYER.sub(lambda m: m.group(1) + "^{(" + m.group(2) + ")}", text)


def to_latex(plain: str) -> str:
    text = _layer_notation(" ".join(str(plain).split())).translate(_SUB_DIGITS)
    # Strip surrounding $...$ if a model emitted inline LaTeX delimiters.
    if text.startswith("$") and text.endswith("$") and len(text) >= 3:
        text = text.strip("$").strip()
    # Multi-branch piecewise definition -> clean LaTeX cases environment.
    if "{" in text and "=" in text:
        pw = _piecewise_to_latex(text)
        if pw:
            return pw
    # Normalize calculus evaluation bars before LaTeX/brace handling.
    text = _normalize_eval_bars(text)
    # Preserve clean spacing between adjacent equations or outcome pairs (e.g. 'Y=1; X=1' or '0.2222, f(2,0)').
    text = text.replace("; ", r";\quad ")
    # If already clean LaTeX containing \frac, \int, \sum, or \begin, keep its structure and only map Unicode symbols.
    if re.search(r"\\(?:frac|int|sum|sqrt|begin|left|right)\b", text):
        # Normalize inner-product angle brackets <u, v> or <u - t v, u - t v> -> \langle ... \rangle before SYMBOLS.
        text = re.sub(r"<([^<>=\n]+,[^<>=\n]+)>", r"\\langle \1 \\rangle ", text)
        for sign, latex in SYMBOLS:
            text = text.replace(sign, latex)
        for ch, gtex in GREEK.items():
            text = text.replace(ch, gtex + " ")
        return text
    # Normalize PDF-extracted 'vecPQ' / 'vecA' / 'veca' / '^hA' -> '\vec{PQ}' / '\vec{A}' / '\vec{a}' before identifier subscripting.
    text = re.sub(r"[\^ˆ]h\s*([A-Za-z]{1,2})\b", r"\\vec{\1}", text)
    text = re.sub(r"(?<!\\)\bvec([A-Za-z][A-Za-z0-9]?)\b", r"\\vec{\1}", text)
    # Turn explicit annotation braces like "{DC}" / "{AC}" into tidy subscripts.
    text = re.sub(r"\)\s*\{(DC|AC|ac)\}", r")_{\1}", text)
    text = re.sub(f"[{_SUPER_CHARS}]+", lambda m: "^{" + m.group(0).translate(_SUPER_PLAIN) + "}", text)
    # Normalize space-separated integral/evaluation limits emitted by PDF extractors: "∫ 0^1" -> "∫_0^1", "| 0^1" -> "|_{0}^{1}".
    text = re.sub(r"([∫∑])\s*([-−+]?(?:[0-9.]+|∞))\s*\^\s*(\{[^}]*\}|[-−+]?[A-Za-z0-9.∞]+)", r"\1_\2^\3", text)
    text = re.sub(
        r"\|\s*([-−+]?(?:[0-9.]+|∞))\s*\^\s*(\{[^}]*\}|[-−+]?[A-Za-z0-9.∞]+)",
        lambda m: f"|_{{{m.group(1)}}}^{{{m.group(2).strip('{}')}}}",
        text,
    )
    # Normalize integral/summation bounds before symbol replacement: ∫_0^1 -> \int_{0}^{1}, ∫_{-∞}^{+∞} -> \int_{-\infty}^{+\infty}.
    text = re.sub(
        r"([∫∑])\s*(?:_\s*(\{[^}]*\}|[-−+]?[A-Za-z0-9.∞]+))?\s*(?:\^\s*(\{[^}]*\}|[-−+]?[A-Za-z0-9.∞]+))?",
        lambda m: (r"\int" if m.group(1) == "∫" else r"\sum")
        + (f"_{{{m.group(2).strip('{}')}}}" if m.group(2) else "")
        + (f"^{{{m.group(3).strip('{}')}}}" if m.group(3) else "") + " ",
        text,
    )
    # Normalize un-caret chemical ions inside brackets: [H+] -> [H^+], [Na+] -> [Na^+], [Cl-] -> [Cl^-], [Ca2+] -> [Ca^{2+}].
    text = re.sub(r"\[\s*([A-Z][a-z]?(?:_[0-9]+)?)\s*(\d*[+-])\s*\]", lambda m: f"[{m.group(1)}^{{{m.group(2)}}}]", text)
    # Fix dimensionally invalid LLM-emitted concentration log splits like ln([Na^+]_o) / [Na^+]_i -> ln([Na^+]_o / [Na^+]_i).
    text = re.sub(
        r"\b(ln|log(?:_\d+|_\{[^}]+\})?)\s*\(\s*(\[[^\]]+\](?:_\{?[A-Za-z0-9]+\}?)?)\s*\)\s*/\s*(\[[^\]]+\](?:_\{?[A-Za-z0-9]+\}?)?)",
        r"\1(\2 / \3)",
        text,
    )
    # log_b(x), log_10(x), sin^2(theta), ln(x): a function with its base or power, never a quantity named "sin"
    # with subscript "2" or "log_{1}0"!
    text = re.sub(rf"\b({_FUNCTION})\s*\^\s*(\{{[^}}]*\}}|[0-9]+)",
                  lambda m: "\\" + m.group(1) + "^{" + m.group(2).strip("{}") + "}", text)
    text = re.sub(rf"\b({_FUNCTION})\s*_\s*(\{{[^}}]*\}}|[A-Za-z0-9]+)",
                  lambda m: "\\" + m.group(1) + "_{" + m.group(2).strip("{}") + "}", text)
    text = re.sub(rf"(?<!\\)\b({_FUNCTION})(?=\s*[(^]|\s+[A-Za-z0-9])", lambda m: "\\" + m.group(1) + " ", text)
    # Normalize simultaneous subscript + superscript (e.g. v_0^2, v_f^2, HCO_3^-, Ca_i^{2+}) before generic splitting.
    text = re.sub(
        r"([A-Za-z]+)_([A-Za-z0-9]+)\^(\{[^}]+\}|[-−+]?[0-9]*[+-]?|[0-9]+)",
        lambda m: f"{m.group(1)}_{{{m.group(2)}}}^{{{m.group(3).strip('{}')}}}",
        text,
    )
    # Names written with "_" in the book (i_B, V_T, I_C,DC, v_be,AC, [Na^+]_out, (V_o)_max) and Greek subscripts (rπ):
    text = re.sub(r"(?<![A-Za-z])([A-Za-z])([πα-ω])(?![A-Za-zα-ω])", r"\1_\2", text)
    # Numeric subscripts (e.g. H_2CO_3 -> H_{2}CO_{3}) consume digits only so subsequent element letters stay on baseline!
    text = re.sub(
        r"([\])A-Za-zα-ω])_(\d+|[A-Za-zπα-ω][A-Za-z0-9πα-ω]*(?:,[A-Za-z0-9]+)?)",
        lambda m: m.group(1) + "_{" + m.group(2).replace(",", _KEEP_COMMA) + "}",
        text,
    )
    # Spreadsheet and PDF notation often use parentheses for compound indices and powers.
    text = re.sub(r"([_^])\(((?:[^()]|\([^()]*\))+)\)", r"\1{\2}", text)
    text = re.sub(r"√\s*([A-Za-z0-9]+(?:_\{[^}]+\})?)", r"\\sqrt{\1}", text)
    text = _NAMED_FUNCTION.sub(r"\\operatorname{\1}", text)
    text = re.sub(r"\^([-−+]?[A-Za-z0-9.]+)", lambda m: (m[0] if len(m[1]) == 1 and m[1].isalpha()
                               else "^{" + m[1] + "}"), text)
    # Normalize inner-product angle brackets <u, v> or <u - t v, u - t v> -> \langle ... \rangle before SYMBOLS.
    text = re.sub(r"<([^<>=\n]+,[^<>=\n]+)>", r"\\langle \1 \\rangle ", text)
    for sign, latex in SYMBOLS:
        text = text.replace(sign, latex)
    out = []
    # Split on operators and "/" (while keeping "mA/V", "A/V" units intact as single tokens).
    for piece in re.split(r"(\d+(?:\.\d+)?(?:[kMmµμunp]?A)/V|\s+|[()=+\-<>,?!/\[\]|]|\\[a-zA-Z]+)", text):
        if not piece or piece.isspace() or piece.startswith("\\") or piece in "()=+-<>,?!/[]|":
            out.append(piece)
            continue
        value = _value(piece)
        if value is not None:
            out.append(value)
        elif piece in GREEK:
            out.append(GREEK[piece])
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", piece):
            out.append(_name(piece))
        else:
            out.append("".join(GREEK[c] + " " if c in GREEK else c for c in piece))
    latex = "".join(out).replace(_KEEP_COMMA, ",")
    # Electrical labels can include their DC, AC or NET condition in the subscript. Function arguments stay outside.
    latex = re.sub(
        r"(?<![\\a-z][a-z])([A-Za-z])_\{(\w+)\}\s*\(\s*(?:\\(?:text|mathrm)\{)?((?i:DC|AC|NET))\}?\s*\)",
        r"\1_{\2(\3)}",
        latex,
    )
    # Resolve fractions INSIDE function arguments first so ln([Na+]_o / [Na+]_i) -> \ln(\frac{[Na^+]_o}{[Na^+]_i}),
    # NEVER \frac{\ln([Na^+]_o)}{[Na^+]_i}! Supports one level of nested parens like log_10([HCO_3^-] / (0.03 * P_CO2)).
    latex = re.sub(
        rf"(\\{_FUNCTION}(?:_\{{[^}}]*\}})?|\\operatorname\{{[^}}]+\}})\s*"
        r"\(((?:[^()]|\([^()]*\))*/(?:[^()]|\([^()]*\))*)\)",
        lambda m: f"{{{m.group(1)}\\left({_fractions(m.group(2))}\\right)}}",
        latex,
    )
    # A function and its simple argument are one term for an outer fraction: ln(20) / ln(3) -> \frac{\ln(20)}{\ln(3)}.
    latex = re.sub(rf"(\\{_FUNCTION}(?:_\{{[^}}]*\}})?)\s*\(([^()/]*)\)", r"{\1(\2)}", latex)
    return _fractions(latex)


def mathml(plain: str) -> str | None:
    """The line as MathML, or None when it can not be written as maths (recording the failure)."""
    tex = ""
    try:
        tex = to_latex(plain)
        mml = latex_to_mathml(tex)
        if mml:
            # Fix latex2mathml bug where \log_{10} emits invalid 3-child <msub><mi>log</mi><mspace.../><mrow>10</mrow></msub>
            mml = re.sub(r"(<msub><mi>[^<]+</mi>)<mspace[^>]*/?>(?:</mspace>)?", r"\1", mml)
        return mml
    except DiagramError as err:
        _record_render_failure(plain, tex, str(err))
        return None


_URL_LIKE = re.compile(r"https?://|www\.|@", re.IGNORECASE)
_MATH_REL = r"(?:<=|>=|!=|=|≈|≡|⇒|→|≠|≤|≥|≪|≫|>>|<<|<|>)"
_POWER = r"(?:[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺ⁿˣʸᵏ]+|\^(?:\{[^}]*\}|[-−]?[A-Za-z0-9]+))?"
_INDEX = r"(?:_(?:\{[^}]*\}|[A-Za-z0-9]+))?"
_MATH_ATOM = (
    r"(?:[-−+]?\s*"
    r"(?:(?:\d+(?:\.\d+)?(?:[kMmµμunp]?(?:Ω|Ohm|Vpk|V|A|Hz|F|s)(?:/V)?|%)?" + _POWER + ")"
    r"|(?:(?:sin|cos|tan|log|ln|exp)" + _INDEX + r"(?:\((?:[^()]|\([^()]*\))+\)" + _POWER + r"|\s+[A-Za-z0-9]\b))"
    r"|(?:[A-Za-zα-ωΑ-Ω][A-Za-z0-9α-ωΑ-Ω₀-₉ₐ-ₜ]*" + _INDEX + _POWER + r"(?:\([A-Za-z0-9]+\))?)"
    r"|∞)"
    r"(?:\{(?:DC|AC|ac)\})?)"
)
_JUXTA_ATOM = (
    r"(?:(?:(?:\d+(?:\.\d+)?)"
    r"|[α-ωΑ-Ω]"
    r"|[A-Za-z](?:_[A-Za-z0-9α-ωΑ-Ω]+|[A-Z0-9][A-Za-z0-9]*))"
    + _POWER + r")"
)
_MATH_TERM = rf"(?:(?:\(\s*)*(?:{_JUXTA_ATOM}(?:\s+{_JUXTA_ATOM})*|{_MATH_ATOM})(?:\s*\))*(?:\{{(?:DC|AC|ac)\}})?)"
_MATH_EXPR = re.compile(
    rf"(?P<expr>{_MATH_TERM}(?:\s*(?:[+\-−*/·×]|(?:\|\|)|{_MATH_REL})\s*{_MATH_TERM})+)"
)
_TRAILING_EQ_REF = re.compile(
    r"(\s+(?:\[\s*[A-Za-zΩµμ/]+\s*\]|\(\d+(?:\.\d+)?\))(?:[\s,]*(?:\[\s*[A-Za-zΩµμ/]+\s*\]|\(\d+(?:\.\d+)?\)))*)$"
)
_PROSE_LOWER = re.compile(r"\b[a-z]{4,}\b")
_MATH_WORDS_OK = {"sin", "cos", "tan", "log", "exp", "sqrt", "max", "min", "lim", "arg", "det",
                  "beta", "alpha", "omega", "approx", "vout", "vin", "vbe", "vce", "vth", "rth", "vsat",
                  *NAMED_OPERATORS}


def _looks_like_math(candidate: str) -> bool:
    s = _normalize_eval_bars(candidate.strip())
    if len(s) < 3 or _URL_LIKE.search(s):
        return False
    # Allow standalone $...$ LaTeX expressions directly.
    if s.startswith("$") and s.endswith("$") and s.count("$") == 2:
        return True
    if "$" in s:
        return False
    has_calc = bool(re.search(r"[∫∑]|\\(?:int|sum|frac|sqrt)\b", s))
    # Allow continuation derivation lines starting with '= ' when followed by pure math (e.g. '= (3/2) x^2 + 1/2'),
    # while still rejecting prose fragments like '= as required by KCL.'.
    if re.match(r"^=\s+", s):
        s_after = s.lstrip("= ").strip()
        if not s_after or re.match(r"^[a-z]{3,}\b", s_after, re.I):
            return False
    elif re.match(rf"^{_MATH_REL}", s):
        return False
    if re.search(rf"{_MATH_REL}$", s) and not has_calc:
        return False
    if not has_calc and not re.search(rf"{_MATH_REL}|\|\|", s):
        return False
    # Reject any 4+ letter lowercase English prose word inside a math candidate.
    for w in _PROSE_LOWER.findall(s):
        if w not in _MATH_WORDS_OK and not re.search(rf"\\{w}\b", s):
            return False
    if any(w.lower() not in _MATH_WORDS_OK for w in re.findall(r"\b[A-Z][a-z]{3,}\b", s)):
        return False
    # Reject plain English words ("as", "by", "of", "the", "and", "then", "gives").
    if re.search(r"\b(?:the|and|for|with|that|this|from|into|since|when|where|as|by|of|to|in|is|are|then|gives)\b", s, re.I):
        return False
    # Must contain at least one number, Greek/math symbol, underscore, subscript, or fraction/operator.
    if not re.search(r"[\dα-ωΑ-ΩΩβπ∞≈≡⇒≪≫∫∑_^₀-₉ₐ-ₜ⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]|/[A-Za-z0-9(\-\s]|[A-Za-z][A-Z0-9]", s):
        return False
    # Balanced parentheses only.
    depth = 0
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _split_trailing_refs(expr: str) -> tuple[str, str]:
    """Separate trailing equation numbers/unit brackets like '[Ω] (5.93), (4)' from the equation."""
    m = _TRAILING_EQ_REF.search(expr)
    if m and m.start() > 0:
        return expr[:m.start()].strip(), m.group(1)
    return expr, ""


def _render_eq_span(expr: str, block: bool = False) -> str:
    core, trailing = _split_trailing_refs(expr)
    if not _looks_like_math(core):
        return escape(expr)
    rendered = mathml(core)
    if not rendered:
        return escape(expr)
    display_limits = "<munder>" in rendered or "<munderover>" in rendered
    cls = "math-eq block" if block or display_limits else "math-eq"
    tail_html = f'<span class="eq-ref">{escape(trailing)}</span>' if trailing else ""
    return f'<span class="{cls}">{rendered}</span>{tail_html}'


def _split_top_level_pipes(raw: str) -> list[str]:
    """Split on ' | ' ONLY outside parentheses so conditional probability P(X | Y = 1) stays intact."""
    parts, cur, depth = [], [], 0
    i, n = 0, len(raw)
    while i < n:
        ch = raw[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if depth == 0 and raw[i:i + 3] == " | ":
            # Keep calculus evaluation bars like "... | 0^1 = ..." or "... | 0 → 1 = ..." inside one equation.
            if not re.match(r"^(?:[-−+]?(?:[0-9.]+|∞)\s*(?:\^|→|->)|[_^{])", raw[i + 3:]):
                parts.append("".join(cur).strip())
                cur = []
                i += 3
                continue
        cur.append(ch)
        i += 1
    parts.append("".join(cur).strip())
    return parts


def _inline_line(raw: str) -> str:
    if " | " in raw:
        cells = _split_top_level_pipes(raw)
        if len(cells) > 1:
            return " | ".join(_inline_line(cell) for cell in cells)
    if not raw or _URL_LIKE.search(raw):
        return escape(raw)
    # Render inline $...$, \(...\), and \[...\] LaTeX segments cleanly if present.
    if ("\\(" in raw and "\\)" in raw) or ("\\[" in raw and "\\]" in raw):
        out_l, pos = [], 0
        for m in re.finditer(r"\\\((.+?)\\\)|\\\[(.+?)\\\]", raw):
            out_l.append(_inline_line(raw[pos:m.start()]) if m.start() > pos else "")
            expr = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
            rendered = mathml(expr)
            cls = "math-eq block" if m.group(2) is not None else "math-eq"
            out_l.append(f'<span class="{cls}">{rendered}</span>' if rendered else escape(m.group(0)))
            pos = m.end()
        if pos > 0:
            out_l.append(_inline_line(raw[pos:]) if pos < len(raw) else "")
            return "".join(out_l)
    if "$" in raw and raw.count("$") >= 2:
        out_s, pos = [], 0
        for m in re.finditer(r"\$([^$]+)\$", raw):
            out_s.append(_inline_line(raw[pos:m.start()]) if m.start() > pos else "")
            rendered = mathml(m.group(1))
            out_s.append(f'<span class="math-eq">{rendered}</span>' if rendered else escape(m.group(0)))
            pos = m.end()
        if pos > 0:
            out_s.append(_inline_line(raw[pos:]) if pos < len(raw) else "")
            return "".join(out_s)
    if not re.search(r"[=≈≡⇒→≠≤≥≪≫<>∫∑]|\|\||\\(?:int|sum|frac|sqrt)\b", raw):
        return _notation(raw)
    for boundary in re.finditer(r"\.\s+(?=[A-Z][a-z])", raw):
        leading = raw[:boundary.start()].strip()
        if re.search(r"[=∑∫]", leading) and _looks_like_math(leading):
            return _render_eq_span(leading, block=True) + " " + _inline_line(raw[boundary.end():])
    # Long explanatory sentences often introduce an equation with a second colon
    # or place a named function after the prose. Keep the whole equation together.
    starts = {match.end() for match in re.finditer(r":\s+", raw)}
    starts.update(match.start() for match in _NAMED_FUNCTION.finditer(raw))
    for start in sorted(starts, reverse=True):
        if start <= 0:
            continue
        tail = raw[start:]
        sentence = re.search(r"(?:\.\s+(?=[A-Z])|,\s+(?=(?:where|which|letting|so|and|forming|yielding|giving)\b))", tail)
        end = start + sentence.start() if sentence else len(raw)
        candidate = raw[start:end].rstrip()
        if candidate.endswith("."):
            candidate = candidate[:-1].rstrip()
        if not re.search(r"[=∑∫]", candidate) or not _looks_like_math(candidate):
            continue
        if ":" not in raw[:start] and not _NAMED_FUNCTION.match(tail):
            continue
        return _inline_line(raw[:start]) + _render_eq_span(candidate, block=len(candidate) >= 35) + _inline_line(raw[start + len(candidate):])
    # 1. Step/label prefix + full equation after ": " (e.g. "(6) Determine IE: IE = VE / RE = 0.66V / 1kΩ = 0.66mA").
    # Do NOT split on calculus evaluation bounds like "x: 0.2 → 1" or when head already holds an equation/integral!
    if ": " in raw:
        head, tail = raw.split(": ", 1)
        is_eval_colon = bool(re.search(r"(?:[=∫∑]|(?:\b[xyzt]$))", head.strip()))
        if not is_eval_colon:
            note = ""
            eq_part = tail.strip()
            m_note = re.search(r"(\s+(?:\(\*.*|\(within\b.*|Volts\b.*|,\s*where\b.*))$", eq_part, re.IGNORECASE)
            if m_note:
                note = m_note.group(1)
                eq_part = eq_part[:m_note.start()].strip()
            core, _ = _split_trailing_refs(eq_part)
            if _looks_like_math(core):
                is_block = len(core) >= 20 or "/" in core
                rendered_note = _inline_line(note) if note else ""
                return f"{escape(head)}: {_render_eq_span(eq_part, block=is_block)}{rendered_note}"

    # 1b. Prose containing a multi-branch piecewise function definition ('Let X ... f(x) = { ... }').
    if "{" in raw and "=" in raw:
        found_pw = _extract_piecewise(raw)
        if found_pw:
            p_start, p_end, _, _ = found_pw
            pw_chunk = raw[p_start:p_end]
            if _piecewise_to_latex(pw_chunk):
                before = raw[:p_start].rstrip()
                after = raw[p_end:].lstrip()
                rendered = mathml(pw_chunk)
                if rendered:
                    head_html = f"{_notation(before)} " if before else ""
                    tail_html = f" {_inline_line(after)}" if after else ""
                    return f'{head_html}<span class="math-eq block">{rendered}</span>{tail_html}'

    # 2. Whole line (with optional leading "(1) ", "c) ", or "1) ") is a single equation.
    m_num = re.match(r"^((?:\(\d{1,2}\)|[a-zA-Z]\)|\d{1,2}\))\s+)(.+)$", raw.strip())
    lead, body = (m_num.group(1), m_num.group(2)) if m_num else ("", raw.strip())
    note = ""
    m_note = re.search(r"(\s+(?:Volts\b.*|,\s*where\b.*|\(\*.*))$", body, re.IGNORECASE)
    if m_note:
        note = m_note.group(1)
        body = body[:m_note.start()].strip()
    core, _ = _split_trailing_refs(body)
    if _looks_like_math(core):
        is_block = len(core) >= 20 or "/" in core
        return f"{escape(lead)}{_render_eq_span(body, block=is_block)}{_inline_line(note) if note else ''}"

    # 3. Inline equation fragments embedded inside a sentence.
    out: list[str] = []
    pos = 0
    for match in _MATH_EXPR.finditer(raw):
        start = match.start("expr")
        expr = match.group("expr").strip()
        while expr.startswith("(") and expr.count("(") > expr.count(")"):
            expr = expr[1:].lstrip()
        while expr.endswith(")") and expr.count(")") > expr.count("("):
            expr = expr[:-1].rstrip()
        # Where the trimmed equation really starts and ends: the match can begin with a space, and the stray
        # "1" of "(b > 0, b ≠ 1)" was written again after the maths (logarithms sheet).
        start = raw.find(expr, start)
        end = start + len(expr)
        core, _ = _split_trailing_refs(expr)
        while not _looks_like_math(core) and " " in expr.strip():
            words = expr.split(None, 1)
            if not re.search(rf"{_MATH_REL}|\|\|", words[1]):
                break
            expr = words[1].lstrip()
            start = raw.find(expr, start)
            end = start + len(expr)
            core, _ = _split_trailing_refs(expr)
        if start < pos or not _looks_like_math(core):
            continue
        out.append(_notation(raw[pos:start]))
        out.append(_render_eq_span(expr, block=False))
        pos = end
    out.append(_notation(raw[pos:]))
    return "".join(out)


# A term written with its subscript or power and no equals sign ("log_2 x", "b^y", "x_{in}") is maths too, so a
# line never shows a raw "_" or "^" (logarithms sheet: "Binary Logarithm ( log_2 x )").
_NOTATION = re.compile(r"(?<![\w])(?:(?:sin|cos|tan|log|ln|exp)" + _INDEX + r"(?:\((?:[^()]|\([^()]*\))*\)|\s+[A-Za-z0-9]\b)"
                       r"|[A-Za-z0-9]+(?:_(?:\{[^}]*\}|[A-Za-z0-9]+)|\^(?:\{[^}]*\}|[+-]|[-−]?[A-Za-z0-9]+[+-]?))+)")


def _notation(text: str) -> str:
    out, pos = [], 0
    for match in _NOTATION.finditer(text):
        if not re.search(r"[_^]", match.group(0)):
            continue
        rendered = mathml(match.group(0))
        if not rendered:
            continue
        out += [escape(text[pos:match.start()]), f'<span class="math-eq">{rendered}</span>']
        pos = match.end()
    return "".join(out) + escape(text[pos:])


_SUP_TEXT = dict(zip("0123456789-−+nxyki", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁻⁺ⁿˣʸᵏⁱ"))
_SUB_TEXT = dict(zip("0123456789aeoxhklmnpst-+", "₀₁₂₃₄₅₆₇₈₉ₐₑₒₓₕₖₗₘₙₚₛₜ₋₊"))


def plain_text(text: str) -> str:
    """Text that can only be plain (a quiz question, a caption): "log_2" and "3^x" as log₂ and 3ˣ when every
    character has a small form; the rest as written (logarithms quiz: "What is the first step to solve 3^x = 20?")."""
    def small(body: str, table: dict) -> str | None:
        return "".join(table[c] for c in body) if body and all(c in table for c in body) else None

    text = re.sub(r"(?<=[A-Za-z0-9)])_(?:\{([^}]*)\}|([A-Za-z0-9])(?![A-Za-z_]))",
                  lambda m: small(m.group(1) or m.group(2), _SUB_TEXT) or m.group(0), str(text))
    return re.sub(r"(?<=[A-Za-z0-9)])\^(?:\{([^}]*)\}|([-−]?[A-Za-z0-9]+))",
                  lambda m: small(m.group(1) or m.group(2), _SUP_TEXT) or m.group(0), text)


_GREEK_WORDS = {"theta": "θ", "Theta": "Θ", "alpha": "α", "sigma": "σ", "partial": "∂", "eta": "η", "delta": "δ",
                "Delta": "Δ", "lambda": "λ", "times": "×", "cdot": "·"}


def readable(text: str) -> str:
    """A heading or line of plain text with its notation as printed: "\\Theta_21^(2)" -> Θ₂₁⁽²⁾, "a_1^(3)" -> a₁⁽³⁾,
    "0.01 * 0.00219" -> 0.01 × 0.00219. The backprop video's headings and text pages read "a₁^(3)" and
    "\\Theta₂1^(2)" (run 86f40f558427)."""
    text = re.sub(r"\\([A-Za-z]+)\s?", lambda m: _GREEK_WORDS.get(m.group(1), m.group(0)), str(text))
    text = re.sub(r"(?<=[A-Za-zα-ωΑ-Ω₀-₉])_\{?(\d{1,3})\}?", lambda m: "".join(_SUB_TEXT[c] for c in m.group(1)), text)
    text = re.sub(r"(?<=[₀-₉])(\d+)", lambda m: "".join(_SUB_TEXT[c] for c in m.group(1)), text)   # θ₂1 -> θ₂₁
    text = re.sub(r"\^\{?\((\d{1,2})\)\}?", lambda m: "⁽" + "".join(_SUP_TEXT[c] for c in m.group(1)) + "⁾", text)
    text = re.sub(r"(?<=[\d)])\s*\*\s*(?=[\d(])", " × ", text)
    return plain_text(text)


def incomplete_equation(text: str) -> bool:
    """Recognise a detached exponent or comparison with a missing side in extracted text."""
    value = text.strip().strip("$").strip()
    if not re.search(r"[=\u2248\u2261\u2264\u2265]", value):
        return False
    return bool(re.search(
        r"^[)\]}_^\u00b9\u00b2\u00b3\u2070-\u207f=\u2248\u2261]|[=\u2248\u2261\u2264\u2265]$",
        value,
    ))


def inline_html(text: str) -> str:
    """Escape `text` for HTML slides while rendering embedded or standalone mathematical equations as native MathML."""
    raw = str(text or "")
    if not raw:
        return ""
    if "\n" in raw:
        return "<br>".join(_inline_line(line) for line in raw.splitlines())
    return _inline_line(raw)
