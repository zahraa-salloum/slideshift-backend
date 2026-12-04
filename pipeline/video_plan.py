"""Gemini's source understanding and independent review before the video script."""
from __future__ import annotations

import json
import ast
import math
import re
import unicodedata
from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import illustrated_video, replies
from .checks import equations, math_narration
from .checks.closeness import number_set

MAX_SOURCE_CHARS = 65_000


class PlanObject(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(PlanObject):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
    statement: str = Field(min_length=1, max_length=600)
    kind: Literal["fact", "relationship", "calculation", "distribution"]
    sources: list[str] = Field(min_length=1, max_length=12)


class Topic(PlanObject):
    section: int = Field(gt=0)
    objective: str = Field(min_length=1, max_length=250)
    claims: list[Claim] = Field(min_length=1, max_length=15)


class Understanding(PlanObject):
    subject: str = Field(min_length=1, max_length=100)
    level: str = Field(min_length=1, max_length=100)
    topics: list[Topic] = Field(min_length=1)


class Calculation(PlanObject):
    expression: str = Field(min_length=1, max_length=220)
    result: str = Field(min_length=1, max_length=60)


class Table(PlanObject):
    rows: list[str] = Field(min_length=1, max_length=6)
    columns: list[str] = Field(min_length=1, max_length=6)
    cells: list[list[str]] = Field(min_length=1, max_length=6)


class Verdict(PlanObject):
    id: str
    verdict: Literal["verified", "source_conflict", "unclear"]
    reason: str = Field(min_length=1, max_length=450)
    calculation: Calculation | None = None
    # For a source_conflict on a calculation: the value the worksheet prints (the correct one is in calculation).
    printed: str = Field(default="", max_length=60)
    table: Table | None = None

    @field_validator("printed", mode="before")
    @classmethod
    def _a_value_only(cls, value):
        # A formula in place of the printed value stopped the whole backprop part 3 (run ea36e814d2e9): a printed
        # value is short, anything longer is not one and is left out, not a reason to drop every claim.
        return value if not isinstance(value, str) or len(value) <= 60 else ""


class Verification(PlanObject):
    claims: list[Verdict] = Field(min_length=1)


class Scene(PlanObject):
    title: str = Field(min_length=1, max_length=80)
    objective: str = Field(min_length=1, max_length=200)
    claim_ids: list[str] = Field(max_length=8)
    visual_purpose: str = Field(min_length=1, max_length=230)
    transition: Literal["cut", "continue", "compare"]
    # For a worked exercise on a drawn system (the backprop network): the known values this step starts from and the
    # quantity it finds. The model reasons about them; code keeps only approved numbers and existing nodes or weights
    # (network_scene.givens_of, goal_of), then shows them as "Given" and a green "Find".
    givens: list[str] = Field(default_factory=list, max_length=6)
    goal: str = Field(default="", max_length=40)


class ScriptBeat(PlanObject):
    section: int
    say: str
    scene: Scene | None
    marks: dict = Field(default_factory=dict)
    explain: str = ""
    visual: dict = Field(default_factory=dict)
    picture: str = ""


class Script(PlanObject):
    beats: list[ScriptBeat]


UNDERSTAND = """You are an educational video director preparing an accurate lesson for a renderer. First understand
the original chapter. Identify its subject and learner level. Use the numbered sections as navigation and source
entries as evidence. Record one learning objective and its teachable claims for each numbered section, including
the problem and method of each exercise. Give each claim a unique short ID and cite the exact entry IDs supporting
it. Prefer evidence on the section pages. When the source text continues across a page boundary, a directly
supporting entry on the adjacent page is allowed. Set kind relationship for a symbolic formula and include the
formula in the statement. Set kind calculation for a numeric worked result, one
result per claim, with the expression that produces it in the statement (never several results in one claim).
Write a formula or calculation as an equation that starts with the quantity it finds, as the source writes it, never
as a sentence: "Z_1^(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48", "∂J/∂a_1^(3) = 0.865 - 0.03 = 0.835",
"Error = (1/2) * (0.865 - 0.03)^2 = 0.4175", not "The computed partial derivative calculation is 0.865 - 0.03 = 0.835";
set kind distribution for a joint probability table. Use a fact claim for the method or question when the
source result is unclear. Recover meaning from tables, equations and diagrams. Preserve terms, assumptions and the printed
values here; the next stage independently checks them. Do not invent missing evidence or write narration or code."""

VERIFY = """You are reviewing an educational video before its narration is written. Check every claim against the
cited source and its context. Independently recalculate each worked example. Check units, signs, rounding, domains,
denominators and whether referenced cases are present. For joint probabilities verify the complete row and column
values, whether groups are mutually exclusive, and that the distribution sums to one. Flag repeated cases when an
event is supposed to count each case once. Do not silently correct the source. Return every claim ID once, with
verified, source_conflict, or unclear, and a concise reason that the lecturer can read. If the worksheet result
conflicts, return source_conflict with calculation.expression and calculation.result for the correct recomputed
calculation, printed for the value the worksheet prints, and the reason. Code checks the recomputation; the video then
tells the student what the worksheet prints and what the correct value is.
A symbolic relationship printed in the cited source requires no numerical inputs. Review its variables,
operators and order. When evidence is on an adjacent page, check that it directly supports the claim in this
section. For a verified numeric calculation include calculation.expression and calculation.result as separate strings using
numbers, arithmetic, parentheses or choose(n,k). Use the original operands, without code, and provide enough
precision to reproduce the calculation. For a verified distribution supply the complete table with row and column
values and decimal or fraction cell values. Leave missing or unreadable information for review."""

SCENES = """
For each beat include "scene": {"title":"short grounded title","objective":"what the learner will understand",
"claim_ids":["id of an approved claim for this section"],"visual_purpose":"what changes on screen and why",
"transition":"cut"}. Transition may be cut, continue, or compare. Introduce the objective, demonstrate the relevant
case or method, then reveal the result. Give the visual a specific action with a narration mark. Refer to approved
claims only. A section with no approved claim can explain the question or uncertainty without giving a result.
The renderer accepts its documented visual templates and timing marks. Do not supply arbitrary code, positions,
colors or new equation text. Use a source diagram, labelled chart, table, equation build or demonstration where
possible. A continue beat may share the lesson objective only when it advances to another approved claim and
shows a different visual action on the same subject. Avoid redundant narrations, generic icons and conclusions
copied from the worksheet.
An approved claim with a "correction" corrects the worksheet: say what the worksheet prints, then give the correct
value and how it is calculated, in its own beat. Never repeat the printed value as if it were right."""


# A line that only credits a figure or a publisher is not lesson content (CNN chapter 3 narrated one, row R99).
CREDIT_LINE = re.compile(r"\b(?:copyright|all rights reserved|courtesy of|reproduced (?:with|by) permission|"
                         r"licensed under|image (?:source|credit)|figure (?:source|credit)|adapted from)\b|©", re.I)


def without_credits(text: str) -> str:
    """`text` without its credit sentences; a line keeps its other sentences."""
    kept = []
    for line in text.splitlines():
        if CREDIT_LINE.search(line):
            # Sentence ends follow a lowercase word or a number, so initials ("A. Krizhevsky") stay inside.
            parts = re.split(r"(?<=[a-z0-9]{2}[.!?])\s+(?=[A-Z])", line)
            line = " ".join(part for part in parts if not CREDIT_LINE.search(part))
        if line.strip():
            kept.append(line)
    return "\n".join(kept).strip()


def source_entries(slides, include_notes: bool) -> tuple[dict[str, dict], bool]:
    entries = {}
    size = 0
    for slide in slides:
        items = {}
        for index, element in enumerate(slide.elements, 1):
            if element.kind == "notes" and not include_notes:
                continue
            kind = element.kind
            text = without_credits(element.text.strip())
            if text:
                items[f"p{slide.number}e{index}"] = {"kind": kind, "text": text, "ocr": element.from_picture}
                if kind == "table":
                    items[f"p{slide.number}e{index}"]["rows"] = [
                        [cell.strip() for cell in line.split("|")] for line in text.splitlines() if line.strip()]
                if kind == "text" and "=" in text:
                    found = [part["equation"] for part in illustrated_video.book_equations(text.splitlines())]
                    symbolic = [relation for line in text.splitlines()
                                if (relation := _relationship(line, source=True))]
                    if found or symbolic:
                        items[f"p{slide.number}e{index}"]["equations"] = list(dict.fromkeys(found + symbolic))
        if slide.title:
            items[f"p{slide.number}title"] = {"kind": "title", "text": slide.title}
        if include_notes and slide.notes:
            items[f"p{slide.number}notes"] = {"kind": "notes", "text": slide.notes}
        for figure in slide.figures:
            if not (figure.logo or figure.cover or figure.slot):
                items[figure.id] = {"kind": "figure", "text": figure.vision_caption or figure.vision_name,
                                    "labels": figure.labels, "figure_kind": figure.vision_kind}
        for key, item in items.items():
            record = {"page": slide.number, **item}
            size += len(json.dumps(record, ensure_ascii=False))
            if size > MAX_SOURCE_CHARS:
                return entries, True
            entries[key] = record
    return entries, False


def response_schema(model: type[BaseModel]) -> dict:
    # Gemini's wire schema describes the shape. Pydantic checks restrictions locally.
    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()
                    if not (k == "title" and isinstance(v, str)) and k not in
                    {"default", "pattern", "maxLength", "minLength", "minItems", "maxItems", "exclusiveMinimum"}}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    return clean(model.model_json_schema())


def _call(ask, system, data, mode, model, attempts, tries: int = 2):
    # 24000 tokens: at high effort the thinking used most of 8192 and the reply was cut mid string, so the whole
    # chapter stopped ("Unterminated string", backprop part 1, 4 December 2026). A reply that still can not be
    # read is asked for once more.
    result = ask(system, json.dumps(data, ensure_ascii=False),
                 {"mode": mode, "effort": "high", "response_schema": response_schema(model), "max_tokens": 24000})
    from .llm import lifecycle
    attempts.append({"kind": mode, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                     "latency": result.latency, "raw": result.text[:20_000], **lifecycle(result), "checks": {}})
    try:
        root, _ = replies.read_object(result.text)
    except ValueError:
        if tries > 1:
            return _call(ask, system, data, mode, model, attempts, tries - 1)
        raise
    root = replies.unescape_literal(root)        # row R118: Greek letters written as escape codes
    structure = model.model_validate(root)
    attempts[-1]["checks"]["schema"] = "pass"
    return structure


def _value(expression: str) -> float | None:
    def choose(match):
        operands = [equations.value(term.replace("^", "**")) for term in match.groups()]
        if any(number is None or not math.isfinite(number) or not number.is_integer() for number in operands):
            return "invalid"
        n, k = map(int, operands)
        return str(math.comb(n, k)) if 0 <= k <= n <= 100 else "invalid"

    plain = re.sub(r"\bchoose\(([^(),]+),([^(),]+)\)", choose, expression)
    if not re.fullmatch(r"[0-9. +−*/×÷^()\-]+", plain):
        return _math_value(plain)
    result = equations.value(plain.replace("^", "**"))
    return result if result is not None and math.isfinite(result) else None


_SYMBOL = r"[^\W\d_](?:[\w']{0,5})"
_TERM = rf"(?:[1-9][0-9]{{0,4}}|{_SYMBOL})"
_EQUATION = re.compile(rf"({_SYMBOL})\s*=\s*({_TERM}(?:\s*[-+*/^]\s*{_TERM})+)")
_NAMED = re.compile(r"\b[^\W\d_]+(?:[ \t]+[^\W\d_]+)*[ \t]+\(([A-Za-z])\)")


def _notation(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(
        str.maketrans({"\u2212": "-", "\u00d7": "*", "\u00f7": "/"}))


def _relationship(text: str, *, source: bool = False) -> str:
    value = _notation(text).strip().rstrip(".")
    if source:
        value = _NAMED.sub(r"\1", value)
    direct = _EQUATION.fullmatch(value)
    if direct:
        lhs, rhs = direct.groups()
        if re.search(r"[^\W\d_]", rhs):
            return lhs + "=" + re.sub(r"\s+", "", rhs)
        return ""
    if source:
        return ""
    # Preserve operand order for source claims phrased as "subtracting B from A".
    verbal = re.fullmatch(
        r"[^.!?\d]+? \(([A-Za-z])\) is (?:calculated|found|obtained) by subtracting "
        r"[^.!?\d]+? \(([A-Za-z])\) from [^.!?\d]+? \(([A-Za-z])\)", value,
    )
    if verbal:
        lhs, right, left = verbal.groups()
        return f"{lhs}={left}-{right}"
    return ""


_SUBS = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹₍₎⁽⁾", "01234567890123456789()()")


def normal_relation(text: str) -> str:
    """A formula with spacing, Unicode signs, bold maths letters and sub or superscript digits made uniform, so
    "Θ₁₁⁽¹⁾" and "Θ_11^(1)" compare equal."""
    import unicodedata
    text = unicodedata.normalize("NFKC", text).translate(_SUBS)
    text = text.replace("−", "-").replace("×", "*").replace("·", "*").replace("{", "(").replace("}", ")")
    text = re.sub(r"[_^]", "", text)          # Z_1^(2) and Z1(2): the index marks are notation, not meaning
    return re.sub(r"\s+", "", text)


def source_relationship(statement: str, cited: list[str]) -> bool:
    # A formula the source prints as written (row R101): indexed notation such as Θ_11^(1) is not read by
    # _relationship, so every indexed formula of the backpropagation sheet was withheld although it was printed.
    claim = normal_relation(statement)
    if "=" in claim and len(claim) >= 5 and any(claim in normal_relation(text) for text in cited):
        return True
    # The sheet writes chains "X = (step) = Y" with its own brackets and case (Θ or θ): "X = Y" is printed when X
    # and Y are both parts of one chain, compared without brackets, multiplication signs or case (row R101).
    loose = lambda text: re.sub(r"[()*\[\]]", "", normal_relation(text)).casefold()
    parts = [loose(part) for part in statement.split("=")]
    if len(parts) == 2 and all(len(part) >= 2 for part in parts):
        for text in cited:
            # One chain is one step: "|" and line breaks only wrap it, so they join; "Step N:" starts the next.
            for line in re.split(r"Step [0-9]+:", re.sub(r"[|\n]", " ", text)):
                chain = [loose(segment) for segment in line.split("=")]
                # The step's heading ("Compute (∂J / ∂a)") runs into the first part, so a part may end with X.
                if any(seg == parts[0] or seg.endswith(parts[0]) for seg in chain) and parts[1] in chain:
                    return True
    if equivalent_relationship(statement, cited):
        return True
    wanted = _relationship(statement)
    if not wanted:
        return False
    return any(wanted == _relationship(line, source=True) or wanted == _relationship(line)
               for text in cited for line in text.splitlines())


_INDEXED = re.compile(r"[A-Za-zΑ-Ωα-ω]+(?:_\{?[A-Za-z0-9]+\}?)?(?:\^\{?\(?[A-Za-z0-9]+\)?\}?)?")


def equivalent_relationship(statement: str, cited: list[str]) -> bool:
    """A formula the source writes differently but equally (terms reordered, factored): the left sides must match
    as written, and the right sides must be equal by SymPy (math_semantics, shared with the slides' academic
    verification). Indexed names (a_1^(3), Θ_11^(1)) become plain symbols first, the same way on both sides."""
    try:
        return _equivalent_relationship(statement, cited)
    except Exception:          # a comparison helper never stops a chapter (Atoms deck, runs 81aa8d2729b0, 8b09af228f2a)
        return False


def _equivalent_relationship(statement: str, cited: list[str]) -> bool:
    from . import math_semantics
    if statement.count("=") != 1 or "∂" in statement:
        return False
    lhs, rhs = (part.strip() for part in statement.split("="))
    names: dict[str, str] = {}

    def plain(text: str) -> str:
        import unicodedata
        text = unicodedata.normalize("NFKC", text).translate(_SUBS).replace("−", "-").replace("×", "*")

        def symbol(match):
            key = re.sub(r"[_^{}()]", "", match.group(0)).casefold()
            if key in {"exp", "ln", "log", "sqrt", "sin", "cos", "tan", "e", "pi"}:
                return match.group(0)
            # SymPy splits long names (s0 becomes s*0), so each name becomes one safe letter.
            letters = "abcdfghjkmpqrtuvwxyz"
            if key not in names and len(names) >= len(letters):
                raise ValueError("too many symbols")
            return names.setdefault(key, letters[len(names)])
        return _INDEXED.sub(symbol, text)
    try:
        want_lhs, want_rhs = re.sub(r"[()\s*]", "", plain(lhs)), plain(rhs)
    except ValueError:
        return False
    for text in cited:
        for step in re.split(r"Step [0-9]+:", re.sub(r"[|\n]", " ", text)):
            parts = step.split("=")
            if len(parts) < 2:
                continue
            if not re.sub(r"[()\s*]", "", plain(parts[0])).endswith(want_lhs):
                continue
            for other in parts[1:]:
                if re.search(r"[0-9]", other) and not re.search(r"[A-Za-z]", plain(other)):
                    continue          # a numeric value is a calculation, not the formula
                result = math_semantics.verify_equation_equivalence(plain(other), want_rhs)
                if result.get("equivalent") is True:
                    return True
    return False



_FUNCTIONS = {"exp": math.exp, "ln": math.log, "log": math.log10, "sqrt": math.sqrt,
              "S": lambda x: 1 / (1 + math.exp(-x))}


def _math_value(expression: str) -> float | None:
    """Arithmetic with exp, ln, log, sqrt, e, pi and the sigmoid (σ or sigmoid), for worked examples that the plain
    checker can not read (backpropagation: σ(0.48) = 0.6177, row R96). None when it is anything else."""
    text = expression.replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*").replace("^", "**")
    text = re.sub(r"(?:σ|\bsigmoid|\bsig)\s*\(", "S(", text, flags=re.I)
    text = re.sub(r"\be\s*\*\*\s*\{([^{}]*)\}", r"exp(\1)", text)
    text = re.sub(r"\be\s*\*\*\s*\(", "exp(", text)
    text = re.sub(r"\be\s*\*\*\s*(-?[\d.]+)", r"exp(\1)", text)
    text = text.replace("{", "(").replace("}", ")").replace("π", "pi")
    if not re.fullmatch(r"[\d.\s+\-*/()a-zA-Z,]*", text) or not re.search(r"\d", text):
        return None
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in {"e", "pi"}:
            return math.e if node.id == "e" else math.pi
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return -ev(node.operand) if isinstance(node.op, ast.USub) else ev(node.operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div):
                return a / b
            if abs(b) > 12 or abs(a) > 1e6:
                raise ValueError("too large")
            return a ** b
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS
                and len(node.args) == 1 and not node.keywords):
            return _FUNCTIONS[node.func.id](ev(node.args[0]))
        raise ValueError("not arithmetic")
    try:
        result = ev(tree)
    except (ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None
    return result if isinstance(result, float) and math.isfinite(result) else None


def _arithmetic_problem(calculation: Calculation, source: list[str], chapter: list[str] | None = None) -> str:
    result = _value(calculation.result)
    expected = _value(calculation.expression)
    if expected is None or result is None:
        return "The proposed calculation could not be independently evaluated."
    # Operands are compared by value with everything the chapter prints: a worked example uses values from earlier
    # slides, and "(1/2)" is 0.5 (row R105). Small integers are structure, not data.
    printed = _source_values(chapter if chapter is not None else source)
    for operand in re.findall(r"[0-9]+(?:[.][0-9]+)?", calculation.expression.replace("−", "-")):
        value = float(operand)
        if value not in (0, 1, 2) and not any(math.isclose(value, p, rel_tol=1e-9, abs_tol=1e-12) for p in printed):
            return "The calculation uses operands absent from the chapter's source."
    scale = len(calculation.result.strip().partition(".")[2]) if re.fullmatch(r"-?\d+\.\d+", calculation.result.strip()) else 0
    tolerance = 1.000001 * 10 ** -scale if scale else 1e-9   # rounded or truncated in the last digit
    if not math.isclose(expected, result, rel_tol=1e-9, abs_tol=tolerance):
        return "Independent arithmetic disagrees with the proposed result."
    plain = re.sub(r"\s+", "", calculation.expression)
    if any(re.sub(r"\s+", "", conflict.terms) == plain for conflict in math_narration.source_conflicts(source)):
        return "The independently checked answer disagrees with the cited worksheet. Review the correction."
    return ""


def _table_problem(table: Table, source: list[str]) -> str:
    if (len(set(table.rows)) != len(table.rows) or len(set(table.columns)) != len(table.columns)
            or len(table.cells) != len(table.rows) or any(len(row) != len(table.columns) for row in table.cells)):
        return "The distribution has duplicated labels or dimensions that do not match."
    if not number_set(table.rows + table.columns) <= number_set(source):
        return "A table axis includes a value absent from the cited source."
    values = [_value(text) for row in table.cells for text in row]
    if any(value is None or not 0 <= value <= 1 for value in values):
        return "At least one table cell is missing or is not a valid probability."
    if not math.isclose(sum(values), 1, abs_tol=.003):
        return "The joint distribution does not sum to one."
    return ""


def _hold_claim(out: dict, claim: str, section: int, reason: str) -> None:
    out["blocked"].append({"id": claim, "section": section})
    out["findings"].append({"kind": "content_review", "claim": claim, "detail": f"{claim}: {reason}"})


def _citation_problem(refs: list[str], pages: list[int], source: dict) -> str:
    if any(key not in source for key in refs):
        return "The claim cites an unknown source ID."
    if pages:
        cited = {source[key]["page"] for key in refs}
        if any(min(abs(page - anchor) for anchor in pages) > 1 for page in cited):
            return "The claim cites a page outside its section and neighboring pages."
    return ""


def _source_values(texts: list[str]) -> list[float]:
    values = []
    for text in texts:
        flat = text.replace("−", "-")
        values += [float(n) for n in re.findall(r"\d+(?:\.\d+)?", flat)]
        values += [int(a) / int(b) for a, b in re.findall(r"\b(\d+)\s*/\s*(\d+)\b", flat) if int(b)]
    return values


def rounded_right(printed: str, expression: str) -> bool:
    """The printed value is the expression's value rounded to the decimals it shows (0.505 for 0.50549...)."""
    written = (printed or "").strip()
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", written):
        return False
    exact = _value(expression)
    if exact is None:
        return False
    decimals = len(written.partition(".")[2])
    return abs(exact - float(written)) <= 0.5 * 10 ** -decimals + 1e-12


def correction_problem(calculation: Calculation, source: list[str]) -> str:
    """A recomputed calculation that replaces a wrong printed result must itself be right, and every operand must be
    a value the chapter's source prints (compared by value: "(1/2)" gives 0.5, row R95)."""
    result, expected = _value(calculation.result), _value(calculation.expression)
    if expected is None or result is None:
        return "The recomputed calculation could not be independently evaluated."
    printed = _source_values(source)
    for operand in re.findall(r"\d+(?:\.\d+)?", calculation.expression.replace("−", "-")):
        value = float(operand)
        if value not in (0, 1, 2) and not any(math.isclose(value, p, rel_tol=1e-9, abs_tol=1e-12) for p in printed):
            return "The recomputed calculation uses operands absent from the chapter's source."
    written = calculation.result.strip()
    scale = len(written.partition(".")[2]) if re.fullmatch(r"-?\d+\.\d+", written) else 0
    if not math.isclose(expected, result, rel_tol=1e-9, abs_tol=1.000001 * 10 ** -scale if scale else 1e-9):
        return "The recomputed result does not follow from its own calculation."
    return ""


def check_claim(claim: Claim, section: int, source: dict, verdict: Verdict) -> tuple[dict | None, str]:
    cited = [" ".join([source[key]["text"], *source[key].get("labels", [])]) for key in claim.sources]
    kind = claim.kind
    # A worksheet error that the review recomputed, and code confirms, becomes a correction the video states
    # ("the sheet prints 0.30049; the correct value is 0.299508"), never a silently deleted step (row R95).
    if verdict.verdict == "source_conflict" and claim.kind == "calculation" and verdict.calculation:
        chapter = [" ".join([entry["text"], *entry.get("labels", [])]) for entry in source.values()]
        problem = correction_problem(verdict.calculation, chapter)
        if not problem:
            # Only an arithmetic slip is corrected without the lecturer: the recomputation must use the inputs the
            # claim itself shows. A different input is an interpretation (two runs substituted different values
            # for the backpropagation weight), so the lecturer decides.
            own = _source_values([claim.statement, *cited])
            for operand in re.findall(r"[0-9]+(?:[.][0-9]+)?", verdict.calculation.expression):
                value = float(operand)
                if value not in (0, 1, 2) and not any(math.isclose(value, v, rel_tol=1e-9, abs_tol=1e-12) for v in own):
                    problem = (f"The correction uses {operand}, which this claim does not show, so it changes an input, "
                               "not only the arithmetic. The lecturer must review it.")
                    break
        if problem:
            return None, f"{verdict.reason} {problem}"
        printed = verdict.printed or next(
            (n for n in re.findall(r"-?\d+\.\d+", claim.statement) if n not in verdict.calculation.expression), "")
        if rounded_right(printed, verdict.calculation.expression):
            # The lecture rounded, it did not slip: 1/(1 + e^-0.022) = 0.50549... is 0.505 to the three decimals it
            # prints. The review "corrected" 0.505, 0.25 and 0.199978 and the video called the lecture wrong (run
            # ea36e814d2e9). Code redoes the arithmetic; only a value wrong at its own precision is corrected.
            return {"section": section, **claim.model_dump(), "kind": "calculation",
                    "calculation": {**verdict.calculation.model_dump(), "result": printed}, "table": None,
                    "rounded": True}, ""
        return {"section": section, **claim.model_dump(), "kind": "calculation",
                "calculation": verdict.calculation.model_dump(), "table": None,
                "correction": {"printed": printed, "correct": verdict.calculation.result,
                               "expression": verdict.calculation.expression, "reason": verdict.reason}}, ""
    if kind == "calculation" and verdict.calculation is None and source_relationship(claim.statement, cited):
        kind = "relationship"
    if verdict.verdict != "verified":
        problem = verdict.reason
    elif kind == "relationship":
        problem = "" if source_relationship(claim.statement, cited) else (
            "The cited source does not contain this symbolic relationship in matching form.")
    elif kind == "calculation":
        chapter = [" ".join([entry["text"], *entry.get("labels", [])]) for entry in source.values()]
        if verdict.calculation:
            problem = _arithmetic_problem(verdict.calculation, cited, chapter)
        else:
            # A verified result the model gave no expression for (a printed value, a lookup such as
            # ∂Z/∂θ = a = 0.3) is kept when every number in it is printed in the chapter, marked as printed and
            # not recomputed (row R105). A number the chapter does not print still needs a calculation.
            numbers = [float(n) for n in re.findall(r"[0-9]+[.][0-9]+", claim.statement)]
            values = _source_values(chapter)
            if numbers and all(any(math.isclose(n, v, rel_tol=1e-9, abs_tol=1e-12) for v in values) for n in numbers):
                return {"section": section, **claim.model_dump(), "kind": "calculation", "calculation": None,
                        "table": None, "printed_only": True}, ""
            problem = "The verified numeric result lacks a reproducible calculation."
    elif claim.kind == "distribution":
        problem = (_table_problem(verdict.table, cited) if verdict.table else
                   "The verified distribution lacks a complete table.")
    else:
        problem = ""
    if not problem and verdict.calculation and kind != "calculation":
        problem = "A numeric proof must be reviewed as a calculation claim."
    if not problem and verdict.table and kind != "distribution":
        problem = "A joint probability table must be reviewed as a distribution claim."
    if not problem and kind == "calculation":
        issue = math_narration.check(claim.statement, math_narration.source_conflicts(cited), explain=False)
        if issue:
            problem = issue[1]
    if problem:
        return None, problem
    return {"section": section, **claim.model_dump(), "kind": kind,
            "calculation": verdict.calculation.model_dump() if verdict.calculation else None,
            "table": verdict.table.model_dump() if verdict.table else None}, ""


def recheck_claim(claim: Claim, section: int, section_info: dict, source: dict, ask) -> dict:
    problem = _citation_problem(claim.sources, section_info.get("pages") or [], source)
    if problem:
        raise ValueError(problem)
    bounded = {key: source[key] for key in claim.sources}
    attempts = []
    review = _call(ask, VERIFY, {"sections": {section: section_info}, "source": bounded,
                               "understanding": {"topics": [{"section": section, "claims": [claim.model_dump()]}]}},
                   "video_verify", Verification, attempts)
    if len(review.claims) != 1 or review.claims[0].id != claim.id:
        raise ValueError("The reviewer did not return the requested claim.")
    accepted, reason = check_claim(claim, section, source, review.claims[0])
    conclusion = "SOURCE_SUPPORTED" if accepted else (
        "CONTRADICTED" if review.claims[0].verdict == "source_conflict" else "UNVERIFIED")
    usage = attempts[0]
    return {"status": conclusion, "reason": reason or review.claims[0].reason,
            "approved": accepted, "usage": (usage["input_tokens"], usage["output_tokens"])}


def analyze(title, spec, slides, include_notes, ask) -> dict:
    from .llm import LLMError

    source, truncated = source_entries(slides, include_notes)
    sections = {n: {"heading": item.get("heading", ""), "pages": item.get("source_slides") or []}
                for n, item in enumerate(spec.get("sections") or [], 1) if item.get("component") != "quiz"}
    out = {"status": "fail", "findings": [], "approved": {}, "blocked": [], "attempts": [], "topics": []}
    try:
        if not sections:
            raise ValueError("The chapter's lesson plan has no section to narrate.")
        if not source:
            raise ValueError("The chapter's slides have no text or figure to review.")
        request = {"chapter": title, "sections": sections, "source": source}
        understanding = _call(ask, UNDERSTAND, request, "video_understanding", Understanding, out["attempts"])
        ids = {}
        # A repeated claim ID stopped a whole chapter (CNN run 7ed9f1c07984, row R103). Later copies are renamed.
        seen: Counter = Counter()
        for topic in understanding.topics:
            for claim in topic.claims:
                seen[claim.id] += 1
                if seen[claim.id] > 1:
                    claim.id = f"{claim.id}_{seen[claim.id]}"[:32]
        claim_counts = Counter(claim.id for topic in understanding.topics for claim in topic.claims)
        for topic in understanding.topics:
            if topic.section not in sections:
                raise ValueError(f"Unknown section {topic.section} in the content plan.")
            pages = sections[topic.section]["pages"]
            for claim in topic.claims:
                problem = ("The claim ID was used more than once." if claim_counts[claim.id] > 1
                           else _citation_problem(claim.sources, pages, source))
                if problem:
                    _hold_claim(out, claim.id, topic.section, problem)
                else:
                    ids[claim.id] = (topic.section, claim)
        # A section the plan skipped is reported and the others go on: "does not cover every section" stopped a
        # whole CNN chapter (run 0a05c681543a). The script's coverage repair asks for the missing sections later.
        missing = sorted(set(sections) - {topic.section for topic in understanding.topics})
        if missing and len(missing) == len(sections):
            raise ValueError("The content plan covers no section.")
        if missing:
            out["findings"].append({"kind": "plan_gap", "detail": "The content plan has no claims for section(s) "
                                                                  f"{', '.join(map(str, missing))}."})
        if not ids:
            return out
        grounded = understanding.model_dump()
        for topic in grounded["topics"]:
            topic["claims"] = [claim for claim in topic["claims"] if claim["id"] in ids]
        review = _call(ask, VERIFY, {**request, "understanding": grounded}, "video_verify",
                       Verification, out["attempts"])
        review_counts = Counter(item.id for item in review.claims)
        reviewed = {item.id: item for item in review.claims if item.id in ids and review_counts[item.id] == 1}
    except (LLMError, ValidationError, ValueError) as error:
        out["findings"].append({"kind": "plan", "detail": str(error).splitlines()[0][:350]})
        return out
    out.update(subject=understanding.subject, level=understanding.level, topics=[
        {"section": topic.section, "objective": topic.objective} for topic in understanding.topics])
    for claim_id, (section, claim) in ids.items():
        verdict = reviewed.get(claim_id)
        if verdict is None:
            _hold_claim(out, claim_id, section, "Gemini did not return one unambiguous verification for this claim.")
            continue
        try:
            accepted, problem = check_claim(claim, section, source, verdict)
        except Exception as error:        # one claim's check failing holds that claim; it never stops the chapter
            accepted, problem = None, f"The claim check could not run ({type(error).__name__}), so it is held."
        if problem:
            _hold_claim(out, claim_id, section, problem)
        else:
            out["approved"][claim_id] = accepted
            if accepted.get("correction"):
                out.setdefault("corrections", []).append({"claim": claim_id, "section": section, **accepted["correction"]})
    if truncated:
        out["findings"].append({"kind": "source_limit", "detail": "Only part of this chapter fit the review input."})
    out["status"] = "warn" if out["findings"] else "pass"
    return out


def parse_scene(value: object) -> dict:
    try:
        return Scene.model_validate(value).model_dump() if value is not None else {}
    except ValidationError:
        return {}


def tidy_scenes(beats: list[dict], content: dict) -> tuple[list[dict], list[str]]:
    """Fix what code can fix before the scene check (rows R98, R102):
    * claim IDs that are not approved for the beat's section are removed; a beat that cited only such claims would
      narrate unchecked content, so it is left out;
    * a beat that repeats the previous objective and adds no claim is merged into the previous beat;
    * consecutive beats with one objective that each add a claim are the steps of one idea and stay.
    Returns the beats and what was changed, for the chapter's findings."""
    approved = content["approved"]
    out: list[dict] = []
    notes: list[str] = []
    for n, beat in enumerate(beats, 1):
        scene = beat.get("scene")
        section = beat.get("section")
        if scene and section:
            ids = scene.get("claim_ids") or []
            good = [key for key in ids if key in approved and approved[key]["section"] == section]
            if ids and not good:
                notes.append(f"Beat {n} was left out: it cited only claims that are not approved for its section "
                             f"({', '.join(ids)}).")
                continue
            if len(good) < len(ids):
                notes.append(f"Beat {n}: removed claim IDs not approved for its section "
                             f"({', '.join(k for k in ids if k not in good)}).")
                beat = {**beat, "scene": {**scene, "claim_ids": good}}
                scene = beat["scene"]
            previous = out[-1] if out else None
            same = (previous and previous.get("section") == section and previous.get("scene")
                    and previous["scene"]["objective"].casefold().strip() == scene["objective"].casefold().strip())
            if same and not (set(scene["claim_ids"]) - set(previous["scene"]["claim_ids"])):
                marks = dict(previous.get("marks") or {})
                said = beat["say"]
                for key, value in (beat.get("marks") or {}).items():
                    # Both beats may use [[a]]: the joined beat's mark is renamed to a free letter in its own words.
                    new = key if key not in marks else next(
                        (c for c in "abcdefghijklmnopqrstuvwxyz" if c not in marks), None)
                    if new is None:
                        said = said.replace(f"[[{key}]]", "")
                        continue
                    said = said.replace(f"[[{key}]]", f"[[{new}]]")
                    marks[new] = value
                merged = {**previous, "say": f"{previous['say']} {said}".strip(), "marks": marks}
                if beat.get("explain") and not previous.get("explain"):
                    merged["explain"] = beat["explain"]
                out[-1] = merged
                notes.append(f"Beat {n} repeated the previous objective without a new claim, so it was joined to it.")
                continue
            if same:
                beat = {**beat, "scene": {**scene, "transition": "continue"}}
        out.append(beat)
    return out, notes


def check_scenes(beats: list[dict], content: dict) -> list[dict]:
    approved = content["approved"]
    sections = {claim["section"] for claim in approved.values()}
    findings = []
    last = None
    covered: set[str] = set()
    actions: set[str] = set()
    for n, beat in enumerate(beats, 1):
        section = beat["section"]
        if not section:
            continue
        scene = beat.get("scene")
        if not scene:
            detail = "Include the scene title, objective, approved claim IDs, visual purpose and transition."
        elif bad := [key for key in scene["claim_ids"] if key not in approved or approved[key]["section"] != section]:
            detail = f"Claim IDs {', '.join(bad)} are not approved for this section."
        elif section in sections and not scene["claim_ids"]:
            detail = "Refer to at least one approved claim for this section."
        else:
            objective = (section, scene["objective"].casefold().strip())
            claims = set(scene["claim_ids"])
            action = scene["visual_purpose"].casefold().strip()
            # A repeat is a beat on the same objective that teaches nothing new. Steps that each add a claim are a
            # sequence, even when their visual purpose is worded alike (backpropagation steps, row R98).
            if objective == last and not (claims - covered):
                detail = ("This scene repeats the last learning objective. Continue with a new approved claim "
                          "and visual action, or combine the scenes.")
            else:
                if objective != last:
                    last = objective
                    covered, actions = set(), set()
                covered.update(claims)
                actions.add(action)
                detail = _probability_problem(beat, content)
                if not detail:
                    continue
        findings.append({"kind": "scene_plan", "beat": n, "detail": f"Beat {n}: {detail}"})
    return findings


def verified_table(beat: dict, content: dict) -> dict | None:
    tables = [claim["table"] for key in (beat.get("scene") or {}).get("claim_ids", [])
              if (claim := content["approved"].get(key)) and claim.get("table")]
    return tables[0] if len(tables) == 1 else None


_PROBABILITY = re.compile(r"\b(?:P|f)\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)")


def _probability_problem(beat: dict, content: dict) -> str:
    text = beat.get("say", "")
    if not (table := verified_table(beat, content)):
        return ""
    cells = _PROBABILITY.findall(text)
    if any(row not in table["rows"] or col not in table["columns"] for row, col in cells):
        return "A probability refers to a row or column missing from the verified table."
    for addition in re.findall(r"((?:(?:[Pf]\([^)]*\))\s*\+\s*)+[Pf]\([^)]*\))", text):
        terms = _PROBABILITY.findall(addition)
        if len(set(terms)) != len(terms):
            return "A probability is added twice. Use distinct outcomes or state the multiplicity explicitly."
    return ""


def board_calculations(beat: dict, content: dict) -> list[dict]:
    line = []
    for claim_id in (beat.get("scene") or {}).get("claim_ids", []):
        claim = content["approved"].get(claim_id)
        if claim and claim["section"] == beat["section"] and (calculation := claim.get("calculation")):
            line.append({"equation": f"{calculation['expression']} = {calculation['result']}"})
    return line


def verified_source_equations(beat: dict, content: dict, assets: list[dict]) -> list[dict]:
    """Keep an extracted source formula when the current beat cites the matching approved fact."""
    approved = set()
    for claim_id in (beat.get("scene") or {}).get("claim_ids", []):
        claim = content["approved"].get(claim_id)
        if claim and claim["section"] == beat["section"] and claim.get("kind") == "fact":
            approved.update(asset["equation"] for asset in illustrated_video.book_equations([claim["statement"]]))
    return [asset for asset in assets if not asset.get("error") and asset.get("equation") in approved]
