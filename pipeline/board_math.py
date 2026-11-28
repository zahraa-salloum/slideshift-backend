"""The equations of a worked example written as maths on the video's board: fractions, subscripts, Greek
letters and units, from the plain lines of the book ("Vth = (R2 / (R1 + R2)) * Vcc = 1.36V").

plain -> LaTeX here (by rules, no model), LaTeX -> MathML by diagram_render.latex_to_mathml, which keeps only
plain MathML tags. A line the rules can not turn into maths is written as it is (None).
"""
from __future__ import annotations

import re
from html import escape

from .diagram_render import DiagramError, latex_to_mathml

GREEK = {"β": r"\beta", "α": r"\alpha", "ω": r"\omega", "π": r"\pi", "θ": r"\theta", "λ": r"\lambda",
         "μ": r"\mu", "µ": r"\mu", "Δ": r"\Delta", "∞": r"\infty", "Ω": r"\Omega"}
SYMBOLS = [("||", r" \parallel "), ("≈", r" \approx "), ("≡", r" \equiv "), ("⇒", r" \Rightarrow "),
           ("→", r" \to "), (">>", r" \gg "), ("<<", r" \ll "), ("≥", r" \geq "),
           ("≤", r" \leq "), ("≠", r" \neq "), ("·", r" \cdot "), ("*", r" \cdot "), ("×", r" \times "),
           ("−", "-"), ("∴", r"\therefore "), ("≫", r" \gg "), ("≪", r" \ll ")]
UNIT = re.compile(r"^(\d+(?:\.\d+)?)(k|M|m|µ|μ|u|n|p)?((?:Ω|Ohm|Vpk|V|A|Hz|F|s)(?:/V)?)?$")
WORD = {"YES", "NO", "Volts", "where", "Notice", "that", "is", "If", "so", "for", "DC", "AC", "ac",
        "approx", "infinity", "Therefore", "within"}
_SUB_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₐₑₒₓₕₖₗₘₙₚₛₜ", "0123456789aeoxhklmnpst")


FUNCTIONS = {"sin", "cos", "tan", "log", "ln", "exp"}


def _name(token: str) -> str:
    """A quantity as written in maths: Vth -> V_{th}, r_e -> r_{e}, rπ -> r_{\\pi}, VOUT(DC) -> V_{OUT(DC)}."""
    if token in FUNCTIONS:
        return "\\" + token + " "
    # Normalize explicit subscript underscore: r_e -> r_{e}, v_be -> v_{be}, r_π -> r_{\pi}, V_T -> V_{T}.
    if "_" in token:
        base, sub = token.split("_", 1)
        if base and sub:
            base_tex = GREEK.get(base, base)
            sub_tex = "".join(GREEK.get(c, c) for c in sub)
            return f"{base_tex}_{{{sub_tex}}}"
    # Single letter followed by Greek subscript: rπ -> r_{\pi}.
    if len(token) == 2 and token[0].isalpha() and token[1] in GREEK:
        return f"{token[0]}_{{{GREEK[token[1]]}}}"
    head = re.match(r"([A-Za-z])([A-Za-z0-9]+)(\([A-Za-z]+\))?$", token)
    if not head or token in WORD:
        return r"\text{" + token + "}" if token in WORD else token
    first, rest, paren = head.groups()
    return f"{first}_{{{rest}{paren or ''}}}"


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
    """Where the term just before `end` starts: a bracket group, a {...} group or a run of name characters."""
    i = end
    while i > 0 and text[i - 1] == " ":
        i -= 1
    if i and text[i - 1] in ")}":
        close, open_ = text[i - 1], "(" if text[i - 1] == ")" else "{"
        depth, i = 0, i - 1
        while i >= 0:
            depth += text[i] == close
            depth -= text[i] == open_
            if depth == 0:
                break
            i -= 1
        while i > 0 and re.match(r"[\w\\_^]", text[i - 1]):      # \frac{..}{..} or V_{..}: keep its head
            i -= 1
        return max(i, 0)
    while i > 0 and re.match(r"[\w.\\]", text[i - 1]):
        i -= 1
    return i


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
    while i < len(text) and (re.match(r"[\w.\\]", text[i]) or text[i] in "{}"):
        if text[i] == "{":
            depth = 0
            while i < len(text):
                depth += text[i] == "{"
                depth -= text[i] == "}"
                i += 1
                if depth == 0:
                    break
            continue
        i += 1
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
    was the whole of a bracket group loses the brackets: (R2 / (R1 + R2)) -> \\frac{R_{2}}{R_{1} + R_{2}}."""
    for _ in range(12):
        slashes = [m.start() for m in re.finditer(r"(?<![\\{])/(?!V\b)", text)]
        if not slashes:
            break
        at = slashes[-1]
        left, right = _operand_left(text, at), _operand_right(text, at + 1)
        frac = r"\frac{" + _bare(text[left:at]) + "}{" + _bare(text[at + 1:right]) + "}"
        if left and right < len(text) and text[left - 1] == "(" and text[right] == ")":
            left, right = left - 1, right + 1
        text = text[:left] + frac + text[right:]
    return text


_KEEP_COMMA = "‚"       # a comma inside a subscript (I_C,DC), kept through the split below


def to_latex(plain: str) -> str:
    text = " ".join(str(plain).split()).translate(_SUB_DIGITS)
    # Turn explicit annotation braces like "{DC}" / "{AC}" into tidy subscripts.
    text = re.sub(r"\)\s*\{(DC|AC|ac)\}", r")_{\1}", text)
    # Names written with "_" in the book (i_B, V_T, I_C,DC, v_be,AC) and a letter with a Greek subscript (rπ):
    # written as one subscripted name (a BJT derivation, run bjtvideo01).
    text = re.sub(r"(?<![A-Za-z])([A-Za-z])([πα-ω])(?![A-Za-zα-ω])", r"\1_\2", text)
    text = re.sub(r"([A-Za-zα-ω])_([A-Za-z0-9πα-ω]+(?:,[A-Za-z0-9]+)?)",
                  lambda m: m.group(1) + "_{" + m.group(2).replace(",", _KEEP_COMMA) + "}", text)
    for sign, latex in SYMBOLS:
        text = text.replace(sign, latex)
    out = []
    # Split on operators and "/" (while keeping "mA/V", "A/V" units intact as single tokens).
    for piece in re.split(r"(\d+(?:\.\d+)?(?:[kMmµμunp]?A)/V|\s+|[()=+\-<>,?!/\[\]]|\\[a-zA-Z]+)", text):
        if not piece or piece.isspace() or piece.startswith("\\") or piece in "()=+-<>,?!/[]":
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
    # A name with its condition in brackets is one name: V_{OUT}(\text{DC}) -> V_{OUT(DC)}.
    latex = re.sub(r"([A-Za-z])_\{(\w+)\}\(\s*(?:\\text\{)?(\w{1,4})\}?\s*\)", r"\1_{\2(\3)}", latex)
    return _fractions(latex)


def mathml(plain: str) -> str | None:
    """The line as MathML, or None when it can not be written as maths (it is then shown as text)."""
    try:
        return latex_to_mathml(to_latex(plain))
    except DiagramError:
        return None


_URL_LIKE = re.compile(r"https?://|www\.|@", re.IGNORECASE)
_MATH_REL = r"(?:=|≈|≡|⇒|→|≠|≤|≥|≪|≫|>>|<<|<|>)"
_MATH_ATOM = (
    r"(?:[-−+]?\s*"
    r"(?:(?:\d+(?:\.\d+)?(?:[kMmµμunp]?(?:Ω|Ohm|Vpk|V|A|Hz|F|s)(?:/V)?|%)?)"
    r"|(?:(?:sin|cos|tan|log|ln|exp)\([^)]+\))"
    r"|(?:[A-Za-zα-ωΑ-Ω][A-Za-z0-9α-ωΑ-Ω_₀-₉ₐ-ₜ]*(?:\([A-Za-z0-9]+\))?)"
    r"|∞)"
    r"(?:\{(?:DC|AC|ac)\})?)"
)
_JUXTA_ATOM = (
    r"(?:(?:\d+(?:\.\d+)?)"
    r"|[α-ωΑ-Ω]"
    r"|[A-Za-z](?:_[A-Za-z0-9α-ωΑ-Ω]+|[A-Z0-9][A-Za-z0-9]*))"
)
_MATH_TERM = rf"(?:(?:\(\s*)*(?:{_JUXTA_ATOM}(?:\s+{_JUXTA_ATOM})*|{_MATH_ATOM})(?:\s*\))*(?:\{{(?:DC|AC|ac)\}})?)"
_MATH_EXPR = re.compile(
    rf"(?P<expr>{_MATH_TERM}(?:\s*(?:[+\-−*/·×]|(?:\|\|)|{_MATH_REL})\s*{_MATH_TERM})+)"
)
_TRAILING_EQ_REF = re.compile(
    r"(\s*(?:\[\s*[A-Za-zΩµμ/]+\s*\]|\(\d+(?:\.\d+)?\))(?:[\s,]*(?:\[\s*[A-Za-zΩµμ/]+\s*\]|\(\d+(?:\.\d+)?\)))*)$"
)
_PROSE_LOWER = re.compile(r"\b[a-z]{4,}\b")
_MATH_WORDS_OK = {"sin", "cos", "tan", "log", "exp", "sqrt", "max", "min", "lim", "arg", "det",
                  "beta", "alpha", "omega", "approx", "vout", "vin", "vbe", "vce", "vth", "rth", "vsat"}


def _looks_like_math(candidate: str) -> bool:
    s = candidate.strip()
    if len(s) < 3 or "$" in s or _URL_LIKE.search(s):
        return False
    # Reject fragments starting or ending with a bare relation ("= as required by KCL.").
    if re.match(rf"^{_MATH_REL}", s) or re.search(rf"{_MATH_REL}$", s):
        return False
    if not re.search(rf"{_MATH_REL}|\|\|", s):
        return False
    # Reject any 4+ letter lowercase English prose word inside a math candidate.
    for w in _PROSE_LOWER.findall(s):
        if w not in _MATH_WORDS_OK:
            return False
    # Reject plain English words ("as", "by", "of", "the", "and", "then", "gives").
    if re.search(r"\b(?:the|and|for|with|that|this|from|into|since|when|where|as|by|of|to|in|is|are|then|gives)\b", s, re.I):
        return False
    # Must contain at least one number, Greek/math symbol, underscore, subscript, or fraction/operator.
    if not re.search(r"[\dα-ωΑ-ΩΩβπ∞≈≡⇒≪≫_₀-₉ₐ-ₜ]|/[A-Za-z0-9(\-\s]|[A-Za-z][A-Z0-9]", s):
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
    cls = "math-eq block" if block else "math-eq"
    tail_html = f'<span class="eq-ref">{escape(trailing)}</span>' if trailing else ""
    return f'<span class="{cls}">{rendered}</span>{tail_html}'


def _inline_line(raw: str) -> str:
    if not raw or _URL_LIKE.search(raw) or not re.search(r"[=≈≡⇒→≠≤≥≪≫<>]|\|\|", raw):
        return escape(raw)
    # 1. Step/label prefix + full equation after ": " (e.g. "(6) Determine IE: IE = VE / RE = 0.66V / 1kΩ = 0.66mA").
    if ": " in raw:
        head, tail = raw.split(": ", 1)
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

    # 2. Whole line (with optional leading "(1) ") is a single equation.
    m_num = re.match(r"^(\(\d{1,2}\)\s+)(.+)$", raw.strip())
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
        start, end = match.span("expr")
        expr = match.group("expr").strip()
        while expr.startswith("(") and expr.count("(") > expr.count(")"):
            expr = expr[1:].lstrip()
            start = raw.find(expr, start)
        while expr.endswith(")") and expr.count(")") > expr.count("("):
            expr = expr[:-1].rstrip()
            end = start + len(expr)
        core, _ = _split_trailing_refs(expr)
        if not _looks_like_math(core):
            continue
        out.append(escape(raw[pos:start]))
        out.append(_render_eq_span(expr, block=False))
        pos = end
    if pos == 0:
        return escape(raw)
    out.append(escape(raw[pos:]))
    return "".join(out)


def inline_html(text: str) -> str:
    """Escape `text` for HTML slides while rendering embedded or standalone mathematical equations as native MathML."""
    raw = str(text or "")
    if not raw:
        return ""
    if "\n" in raw:
        return "<br>".join(_inline_line(line) for line in raw.splitlines())
    return _inline_line(raw)
