"""Gemini's source understanding and independent review before the video script."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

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
    table: Table | None = None


class Verification(PlanObject):
    claims: list[Verdict] = Field(min_length=1)


class Scene(PlanObject):
    title: str = Field(min_length=1, max_length=80)
    objective: str = Field(min_length=1, max_length=200)
    claim_ids: list[str] = Field(max_length=8)
    visual_purpose: str = Field(min_length=1, max_length=230)
    transition: Literal["cut", "continue", "compare"]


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
formula in the statement. Set kind calculation for a numeric worked result;
set kind distribution for a joint probability table. Use a fact claim for the method or question when the
source result is unclear. Recover meaning from tables, equations and diagrams. Preserve terms, assumptions and the printed
values here; the next stage independently checks them. Do not invent missing evidence or write narration or code."""

VERIFY = """You are reviewing an educational video before its narration is written. Check every claim against the
cited source and its context. Independently recalculate each worked example. Check units, signs, rounding, domains,
denominators and whether referenced cases are present. For joint probabilities verify the complete row and column
values, whether groups are mutually exclusive, and that the distribution sums to one. Flag repeated cases when an
event is supposed to count each case once. Do not silently correct the source. Return every claim ID once, with
verified, source_conflict, or unclear, and a concise reason that the lecturer can read. If the worksheet result
conflicts, report the recomputed expression and result in the reason and leave the claim out of the verified set.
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
copied from the worksheet."""


def source_entries(slides, include_notes: bool) -> tuple[dict[str, dict], bool]:
    entries = {}
    size = 0
    for slide in slides:
        items = {}
        for index, element in enumerate(slide.elements, 1):
            if element.kind == "notes" and not include_notes:
                continue
            kind = element.kind
            text = element.text.strip()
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


def _call(ask, system, data, mode, model, attempts):
    result = ask(system, json.dumps(data, ensure_ascii=False),
                 {"mode": mode, "effort": "high", "response_schema": response_schema(model)})
    from .llm import lifecycle
    attempts.append({"kind": mode, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                     "latency": result.latency, "raw": result.text[:20_000], **lifecycle(result), "checks": {}})
    root, _ = replies.read_object(result.text)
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
        return None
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


def source_relationship(statement: str, cited: list[str]) -> bool:
    wanted = _relationship(statement)
    if not wanted:
        return False
    return any(wanted == _relationship(line, source=True) or wanted == _relationship(line)
               for text in cited for line in text.splitlines())



def _arithmetic_problem(calculation: Calculation, source: list[str]) -> str:
    result = _value(calculation.result)
    expected = _value(calculation.expression)
    if expected is None or result is None:
        return "The proposed calculation could not be independently evaluated."
    operands = re.sub(r",\s*", ", ", calculation.expression)
    if not number_set([operands]) <= number_set(source):
        return "The calculation uses operands absent from the cited source."
    scale = len(calculation.result.strip().partition(".")[2]) if re.fullmatch(r"-?\d+\.\d+", calculation.result.strip()) else 0
    tolerance = 0.500001 * 10 ** -scale if scale else 1e-9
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


def check_claim(claim: Claim, section: int, source: dict, verdict: Verdict) -> tuple[dict | None, str]:
    cited = [" ".join([source[key]["text"], *source[key].get("labels", [])]) for key in claim.sources]
    kind = claim.kind
    if kind == "calculation" and verdict.calculation is None and source_relationship(claim.statement, cited):
        kind = "relationship"
    if verdict.verdict != "verified":
        problem = verdict.reason
    elif kind == "relationship":
        problem = "" if source_relationship(claim.statement, cited) else (
            "The cited source does not contain this symbolic relationship in matching form.")
    elif kind == "calculation":
        problem = (_arithmetic_problem(verdict.calculation, cited) if verdict.calculation else
                   "The verified numeric result lacks a reproducible calculation.")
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
        if not sections or not source:
            raise ValueError("There are no source entries or no narratable sections.")
        request = {"chapter": title, "sections": sections, "source": source}
        understanding = _call(ask, UNDERSTAND, request, "video_understanding", Understanding, out["attempts"])
        ids = {}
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
        if {topic.section for topic in understanding.topics} != set(sections):
            raise ValueError("The content plan does not cover every section.")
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
        accepted, problem = check_claim(claim, section, source, verdict)
        if problem:
            _hold_claim(out, claim_id, section, problem)
        else:
            out["approved"][claim_id] = accepted
    if truncated:
        out["findings"].append({"kind": "source_limit", "detail": "Only part of this chapter fit the review input."})
    out["status"] = "warn" if out["findings"] else "pass"
    return out


def parse_scene(value: object) -> dict:
    try:
        return Scene.model_validate(value).model_dump() if value is not None else {}
    except ValidationError:
        return {}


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
            if objective == last and (scene["transition"] != "continue" or not (claims - covered) or action in actions):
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
