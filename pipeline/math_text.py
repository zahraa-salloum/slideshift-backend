"""Equations written as LaTeX in a slide reply, turned into the plain notation of the source (row 260).

Run 04f345277f23 (EENG447 Lecture 2): the model wrote equations as LaTeX ("$x_c(t) = A_c m(t)\\cos(2\\pi
f_c t)$"), and the slide showed the code itself. The PPTX reader writes equations as one line of plain
text (ingest.omml_text: "x_c(t)=A_cm(t)cos(2πf_ct)", "3×10⁸"), the prompt asks for that, and this turns
any LaTeX that still comes back into the same notation, so the slide reads well and the text checks
compare like with like. Text with no LaTeX is returned unchanged.
"""
from __future__ import annotations

import re
from typing import Any

SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ",
    "eta": "η", "theta": "θ", "vartheta": "θ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
    "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Pi": "Π", "Sigma": "Σ", "Phi": "Φ",
    "Omega": "Ω", "ohm": "Ω", "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "leq": "≤", "le": "≤", "geq": "≥",
    "ge": "≥", "neq": "≠", "ne": "≠", "approx": "≈", "equiv": "≡", "propto": "∝", "therefore": "∴",
    "gg": "≫", "ll": "≪", "infty": "∞", "to": "→", "rightarrow": "→",
    "leftarrow": "←", "Rightarrow": "⇒", "partial": "∂", "nabla": "∇", "int": "∫", "sum": "∑", "prod": "∏",
    "degree": "°", "circ": "°", "ldots": "...", "cdots": "...", "dots": "...",
}
# A command that is a word of the equation itself: \cos is "cos".
NAMES = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "lim", "max", "min", "arg", "det"}
SPACES = re.compile(r"\\[,;:! ]|\\q?quad")
COMMAND = re.compile(r"\\([A-Za-z]+)")
# A $...$ part is math only with a math mark in it, so "$5 and $6" stays money.
DOLLARS = re.compile(r"\$\$?([^$]*[\\^_={}][^$]*)\$\$?")
LATEX = re.compile(
    r"\$[^$]*[\\^_={}][^$]*\$|"
    r"\\(?:frac|sqrt|cos|sin|pi|theta|varphi|phi|lambda|omega|Omega|alpha|beta|mu|Delta|"
    r"approx|equiv|therefore|infty|propto|gg|ll|cdot|times|left|right|ohm)\b"
)


def _group(text: str) -> str:
    return text if len(text) <= 1 or re.fullmatch(r"[\w.]+", text) else f"({text})"


def _braced(text: str, start: int) -> tuple[str, int]:
    """The {...} group that opens at `start` (nested braces kept), and the index after it."""
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
    return text[start + 1:], len(text)


def _argument(text: str, start: int) -> tuple[str, int]:
    """A LaTeX argument: a {...} group or one character."""
    while start < len(text) and text[start] == " ":
        start += 1
    if start < len(text) and text[start] == "{":
        return _braced(text, start)
    return text[start:start + 1], start + 1


def latex_plain(latex: str) -> str:
    """One LaTeX expression as plain text: \\frac{1}{2} is 1/2, 10^{8} is 10⁸, \\pi is π."""
    from .ingest import raised

    out: list[str] = []
    index = 0
    text = SPACES.sub(" ", latex)
    while index < len(text):
        char = text[index]
        if char == "\\":
            match = COMMAND.match(text, index)
            if not match:
                out.append(text[index + 1:index + 2])
                index += 2
                continue
            name, index = match.group(1), match.end()
            if name in ("frac", "dfrac", "tfrac"):
                top, index = _argument(text, index)
                bottom, index = _argument(text, index)
                out.append(f"{_group(latex_plain(top))}/{_group(latex_plain(bottom))}")
            elif name == "sqrt":
                inside, index = _argument(text, index)
                out.append(f"√{_group(latex_plain(inside))}")
            elif name in ("left", "right", "big", "Big", "bigl", "bigr", "Bigl", "Bigr", "displaystyle"):
                continue
            elif name in ("text", "mathrm", "mathit", "mathbf", "operatorname", "textrm"):
                inside, index = _argument(text, index)
                out.append(latex_plain(inside))
            else:
                out.append(SYMBOLS.get(name, name if name in NAMES else name))
        elif char in "^_":
            inside, index = _argument(text, index + 1)
            plain = latex_plain(inside)
            if char == "^":
                written = raised(plain, True)
                out.append(written if written != plain else "^" + _group(plain))
            else:
                # φ_0 as φ₀, as the PPTX reader writes it; a letter with no subscript form stays _c.
                written = raised(plain, False)
                out.append(written if written != plain else "_" + plain)
        elif char in "{}$":
            index += 1
        else:
            out.append(char)
            index += 1
    return re.sub(r" {2,}", " ", "".join(out))


def plain(text: str) -> str:
    """`text` with every LaTeX part as plain text; unchanged when it has none."""
    if not isinstance(text, str) or not LATEX.search(text):
        return text
    text = DOLLARS.sub(lambda m: latex_plain(m.group(1).strip()), text)
    return latex_plain(text) if "\\" in text else text


def plain_strings(value: Any) -> Any:
    """Every string in a parsed reply, with its LaTeX as plain text."""
    if isinstance(value, str):
        return plain(value)
    if isinstance(value, list):
        return [plain_strings(item) for item in value]
    if isinstance(value, dict):
        return {key: plain_strings(item) for key, item in value.items()}
    return value
