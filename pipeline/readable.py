"""What a voice can read: slide text cleaned of broken symbols, label soup left out, formulas said in words.

Electronics and physics PDFs draw a circuit with lines and put its labels ("R1 27k", "VB", "+") as loose text,
and build equations from symbol-font pieces that come out as control characters (β, Ω and bracket parts read
as \\x01 to \\x06). A video read them aloud: "V. 1. Circuit: Vcc Vcc. Vcc. V1 15. Vout. R1 27k..." (run
c87547d00f88). Here:
* clean() drops the control and private-use characters;
* speakable() says whether a line is a sentence a person would read out, not labels or pieces of a formula;
* for_voice() turns the symbols of a formula into words for the voice only ("=" equals, "π" pi, "||" in
  parallel with), so subtitles and the book check keep the book's own text.
"""
from __future__ import annotations

import re

_BROKEN = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-�]")
_WORD = re.compile(r"\b[A-Za-z][a-z]{3,}\b")          # "capacitor", "Determine"; not "Vcc", "mA", "VB"
_LINKING = set("the a an of to for in on is are was were be as by with and or if from that this these into its at "
               "so then when which what how why than".split())
_FORMULA = re.compile(r"[A-Za-z][\w()]*\s*=\s*[\w(.]")    # a name, "=", then a value: "IE = VE/RE"


def clean(text: str) -> str:
    return " ".join(_BROKEN.sub(" ", str(text or "")).split())


def speakable(text: str) -> bool:
    """A sentence a person would read out: 3 or more real words that are at least half its pieces ("Treat the
    capacitor as an open-circuit"), or a short formula with a name on each side of "=" ("IE = VE/RE = 0.66mA").
    Not labels or pieces of a formula: "R1 27k", "V. 1. Circuit: Vcc Vcc", "V. mA. mV. (1)", "= 100"."""
    line = clean(text)
    pieces = line.split()
    words = _WORD.findall(line)
    linking = _LINKING & {piece.strip(".,:;!?()").lower() for piece in pieces}
    # A sentence has a real word and a small linking word ("Solve for ic", "Notice that IC IE"), or 3 real
    # words; labels and pieces of a formula have neither ("V. 1. Circuit: Vcc Vcc. Vcc. V1 15. Vout.").
    if words and (linking or len(words) >= 3):
        return True
    return bool(_FORMULA.search(line)) and len(pieces) <= 24 and (len(words) >= 1 or len(pieces) <= 12)


_SAY = [
    # A bracketed index after a subscripted name is a layer, not a power: "Z_1^(2)" was said "Z 1 to the power (2)".
    (r"([A-Za-zΘθ]_\{?\d+\}?)\^\{?\((\d+)\)\}?", r"\1 superscript \2 "),
    (r"(?<=[\w)])\s*\*\s*(?=[\w(-])", " times "),
    (r"≈", " approximately "), (r">>|≫", " much greater than "), (r"<<|≪", " much less than "),
    (r"≥|>=", " greater than or equal to "), (r"≤|<=", " less than or equal to "), (r"\|\|", " in parallel with "),
    (r"(?i)underscore", " "), (r"≠|!=", " is different from "), (r"→|->", " gives "),
    (r"(?<=[A-Za-zΑ-Ωα-ω])_\{?([A-Za-z0-9]+)\}?", r" \1 "), (r"(?<=\s)<(?=\s)", " less than "), (r"(?<=\s)>(?=\s)", " greater than "), (r"(?<![=<>!])=(?!=)", " equals "), (r"×", " times "), (r"÷", " divided by "),
    (r"√", " square root of "), (r"π", " pi "), (r"ω", " omega "), (r"β", " beta "), (r"α", " alpha "),
    (r"θ", " theta "), (r"Θ", " Theta "), (r"σ", " sigma "), (r"Σ", " sum of "), (r"∂", " partial "), (r"λ", " lambda "), (r"Δ", " delta "), (r"μ", " micro "), (r"Ω", " ohms "),
    (r"°", " degrees "), (r"²", " squared "), (r"³", " cubed "), (r"\^", " to the power "),
    (r"(?<=\d)\s*kHz\b", " kilohertz"), (r"(?<=\d)\s*MHz\b", " megahertz"), (r"(?<=\d)\s*Hz\b", " hertz"),
    (r"(?<=\d)k\b", " k"), (r"(?<=\d)\s*mA\b", " milliamps"), (r"(?<=\d)\s*mV\b", " millivolts"), (r"(?<=\d)\s*V\b", " volts"),
    (r"\bsin\b", "sine"), (r"\bcos\b", "cosine"), (r"\btan\b", "tangent"),
    (r"(?<=[\w)])\s*/\s*(?=[\w(])", " over "), (r"(?<=\d)\s*[−-]\s*(?=\d)", " minus "),
    (r"(?<=[\w)])\s+[−-]\s+(?=[\w(])", " minus "), (r"(?<=[\w)])\s*\+\s*(?=[\w(])", " plus "),
]


_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ", "0123456789+-ni")


def _superscripts(text: str) -> str:
    """A bracketed superscript is an index, not a power: "Θ⁽²⁾" is "Theta superscript 2", never "squared" (row R107,
    a subtitle read "Θ21⁽ squared ⁾"). Other superscript runs are powers: "x³" is "x cubed", "10⁻³" "10 to the power -3"."""
    text = re.sub(r"⁽([⁰¹²³⁴⁵⁶⁷⁸⁹ⁿⁱ⁺⁻]+)⁾", lambda m: f" superscript {m.group(1).translate(_SUPER)} ", text)
    text = re.sub(r"(?<=[^\s⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ])²(?![⁰¹²³⁴⁵⁶⁷⁸⁹])", " squared ", text)
    text = re.sub(r"(?<=[^\s⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ])³(?![⁰¹²³⁴⁵⁶⁷⁸⁹])", " cubed ", text)
    return re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ]+", lambda m: f" to the power {m.group(0).translate(_SUPER)} ", text)


def for_voice(text: str) -> str:
    """The narration as the voice says it: broken symbols gone, formula symbols in words. Marks ([[a]]) stay."""
    said = _superscripts(clean(text))
    said = re.sub(r"\(\s*\)", " ", said)                                  # a symbol that was lost: "reactance ( )"
    said = re.sub(r"(^|[.:!?]\s+)(\(\d{1,2}\)|\d{1,2}\.(?=\s))\s*", r"\1", said)   # list numbers "(4)", "4." unsaid
    for pattern, words in _SAY:
        said = re.sub(pattern, words, said)
    return " ".join(said.split())
