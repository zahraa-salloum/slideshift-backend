"""Universal Educational Director: the teaching plan, its deterministic checks, and its compilation.

The director decides what the student must learn and in which order, before any scene is drawn:

    source claims -> concepts + relations + misconceptions -> objectives -> ordered teaching moves
                  -> representation family per move -> beats in the current SlideShift scene format

The model proposes the plan (prompts/04_storyboard.md). Code checks it here, so an ordering mistake, a redundant
introduction or an uncovered objective is caught before narration and drawing, where it is expensive to fix.
Nothing in this module is specific to a subject: rules talk about concepts, relations and moves only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ConceptKind = Literal["entity", "process", "quantity", "relation", "procedure", "principle", "structure", "event"]
RelationType = Literal["causes", "part_of", "is_a", "depends_on", "transforms_into", "flows_to", "proportional_to",
                       "inversely_proportional_to", "equals", "contrasts_with", "precedes", "measured_by", "acts_on"]
Move = Literal["hook", "introduce", "demonstrate", "worked_example", "derive", "compare", "address_misconception",
               "check", "summarize"]
Level = Literal["beginner", "intermediate", "university", "advanced", "professional"]
Family = Literal["objects", "boundaries", "connections", "movement", "quantitative", "mathematics", "space",
                 "structure", "comparison", "annotations"]


class Concept(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=80)
    kind: ConceptKind
    definition: str = Field(min_length=1, max_length=300)
    claims: list[str] = Field(min_length=1)
    prerequisites: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)       # notation this concept introduces (e.g. "τ", "v_C")


class Relation(BaseModel):
    source: str
    type: RelationType
    target: str
    claims: list[str] = Field(min_length=1)


class Misconception(BaseModel):
    id: str
    concept: str
    statement: str
    correction: str
    claims: list[str] = Field(default_factory=list)
    from_source: bool = False                               # the document itself contains the error


class Objective(BaseModel):
    id: str
    statement: str = Field(min_length=1, max_length=200)
    verb: Literal["recall", "explain", "apply", "analyze", "evaluate", "derive", "predict", "compare"]
    concepts: list[str] = Field(min_length=1)


class Step(BaseModel):
    id: str
    move: Move
    concepts: list[str] = Field(default_factory=list)
    relations: list[int] = Field(default_factory=list)       # indexes into plan.relations
    objective: str
    claims: list[str] = Field(default_factory=list)
    equation: str = ""
    representation: Family | None = None                     # filled by choose_representation when empty
    why: str = Field(default="", max_length=300)             # what the student gains from this step

    @field_validator("why")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class Plan(BaseModel):
    title: str
    subject: str
    level: Level
    claims: dict[str, str]                                   # claim id -> statement, from source review
    concepts: list[Concept]
    relations: list[Relation] = Field(default_factory=list)
    misconceptions: list[Misconception] = Field(default_factory=list)
    objectives: list[Objective] = Field(min_length=1)
    steps: list[Step] = Field(min_length=1)


@dataclass
class Finding:
    severity: str        # "error" or "warn"
    code: str
    where: str
    reason: str
    fix: str


# ---------------------------------------------------------------------------------------------- choosing pictures
# Representation by what has to be understood, never by topic. Order matters: first match wins.
def choose_representation(step: Step, plan: Plan) -> Family:
    if step.representation:
        return step.representation
    concepts = {c.id: c for c in plan.concepts}
    kinds = {concepts[c].kind for c in step.concepts if c in concepts}
    rels = {plan.relations[i].type for i in step.relations if 0 <= i < len(plan.relations)}
    if step.move == "derive" or (step.equation and step.move in {"worked_example"} and not rels & {"proportional_to"}):
        return "mathematics"
    if step.move == "compare" or "contrasts_with" in rels:
        return "comparison"
    if rels & {"proportional_to", "inversely_proportional_to", "measured_by"} or kinds == {"quantity"}:
        return "quantitative"
    if rels & {"flows_to", "transforms_into"}:
        return "movement"
    if rels & {"part_of", "is_a"} or "structure" in kinds:
        return "structure" if "is_a" in rels else "boundaries"
    if "procedure" in kinds or rels & {"precedes"} or "process" in kinds:
        return "structure"
    if rels & {"acts_on", "causes"}:
        return "connections"
    if "entity" in kinds:
        return "objects"
    return "annotations"


# Which registered primitives belong to each family (see scene_spec/registry.py).
FAMILY_PRIMITIVES = {
    "objects": ["entity", "label"], "boundaries": ["container", "particles"], "connections": ["connector", "label"],
    "movement": ["flow", "particles", "trajectory"], "quantitative": ["plot", "quantity", "table"],
    "mathematics": ["expression"], "space": ["frame", "vector", "point", "segment", "polygon"],
    "structure": ["sequence", "hierarchy", "network", "state_machine", "array"], "comparison": ["comparison", "table"],
    "annotations": ["annotation", "label"],
}


# ---------------------------------------------------------------------------------------------- id resolution
def _key(text: str) -> str:
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text.casefold()).split())


def resolve_references(concepts: list[dict], objectives: list[dict], steps: list[dict], relations: list[dict]) -> int:
    """Map references given by name or sentence to ids, in place. Returns how many were repaired.

    Small models often write "Ohm's law" where the schema asks for the concept id "c3", or an objective's
    sentence instead of "o1". Matching by normalised name is deterministic and leaves unknown names unknown,
    so the checks still report them."""
    by_name = {}
    for c in concepts:
        by_name[_key(c["id"])] = c["id"]
        by_name[_key(c["name"])] = c["id"]
    obj_by = {}
    for o in objectives:
        obj_by[_key(o["id"])] = o["id"]
        obj_by[_key(o["statement"])] = o["id"]
    fixed = 0

    def fix_list(values):
        nonlocal fixed
        out = []
        for v in values:
            r = by_name.get(_key(v), v)
            fixed += r != v
            out.append(r)
        return out
    for c in concepts:
        c["prerequisites"] = fix_list(c.get("prerequisites", []))
    for o in objectives:
        o["concepts"] = fix_list(o.get("concepts", []))
    for r in relations:
        r["source"], r["target"] = fix_list([r["source"], r["target"]])
    for s in steps:
        s["concepts"] = fix_list(s.get("concepts", []))
        r = obj_by.get(_key(s.get("objective", "")), s.get("objective", ""))
        fixed += r != s.get("objective")
        s["objective"] = r
    return fixed


# ---------------------------------------------------------------------------------------------- checks
MAX_NEW_CONCEPTS_BEFORE_CHECK = 3


def check(plan: Plan) -> list[Finding]:
    out: list[Finding] = []
    add = lambda sev, code, where, reason, fix: out.append(Finding(sev, code, where, reason, fix))  # noqa: E731
    concept_ids = {c.id for c in plan.concepts}
    objective_ids = {o.id for o in plan.objectives}
    claims = set(plan.claims)

    for c in plan.concepts:
        for p in c.prerequisites:
            if p not in concept_ids:
                add("warn", "external_prerequisite", c.id, f"'{c.name}' needs '{p}', which this lesson never teaches.",
                    "Either add a short recap step for it or state it as assumed prior knowledge.")
        for cl in c.claims:
            if cl not in claims:
                add("error", "unknown_claim", c.id, f"Concept '{c.name}' cites claim '{cl}', which the source review did not approve.",
                    "Cite approved claims only, or drop the concept.")
    for i, r in enumerate(plan.relations):
        for end in (r.source, r.target):
            if end not in concept_ids:
                add("error", "unknown_concept", f"relations[{i}]", f"Relation names unknown concept '{end}'.", "Declare the concept first.")
    for o in plan.objectives:
        for c in o.concepts:
            if c not in concept_ids:
                add("error", "unknown_concept", o.id, f"Objective '{o.id}' needs unknown concept '{c}'.", "Declare the concept.")

    introduced: dict[str, int] = {}
    symbols_known: set[str] = set()
    since_check = 0
    covered: set[str] = set()
    checked: set[str] = set()
    for idx, s in enumerate(plan.steps):
        where = f"steps[{idx}] ({s.id})"
        if s.objective not in objective_ids:
            add("error", "unknown_objective", where, f"Step serves objective '{s.objective}', which is not declared.", "Point it to a declared objective.")
        for cl in s.claims:
            if cl not in claims:
                add("error", "unknown_claim", where, f"Step cites claim '{cl}', which the source review did not approve.", "Cite approved claims only.")
        if s.move not in {"hook", "summarize", "check"} and not s.claims:
            add("error", "ungrounded_step", where, f"A '{s.move}' step cites no claim.", "Ground every teaching step in an approved claim.")
        for c in s.concepts:
            if c not in concept_ids:
                add("error", "unknown_concept", where, f"Unknown concept '{c}'.", "Declare it.")
                continue
            concept = next(x for x in plan.concepts if x.id == c)
            if s.move == "introduce":
                if c in introduced:
                    add("warn", "redundant_introduction", where, f"'{concept.name}' was already introduced in step {introduced[c]}.",
                        "Use 'demonstrate' or 'worked_example' to build on it instead of introducing it again.")
                else:
                    missing = [p for p in concept.prerequisites if p in concept_ids and p not in introduced]
                    if missing:
                        add("error", "prerequisite_order", where, f"'{concept.name}' is introduced before its prerequisites {missing}.",
                            "Move the prerequisite steps earlier, or introduce them here first.")
                    introduced[c] = idx
                    symbols_known |= set(concept.symbols)
                    since_check += 1
            elif s.move in {"demonstrate", "worked_example", "derive", "compare", "address_misconception"} and c not in introduced:
                add("error", "used_before_introduced", where, f"'{concept.name}' is used in a '{s.move}' step before it is introduced.",
                    "Add an 'introduce' step for it earlier.")
        if s.move == "derive" or s.equation:
            import re as _re
            tokens = set(_re.findall(r"[A-Za-zα-ωΑ-Ω]+(?:_[A-Za-z0-9{}]+)?|\S", s.equation))
            needed = {sym for c in plan.concepts for sym in c.symbols if sym and sym in tokens}
            unknown = needed - symbols_known
            if unknown:
                add("error", "symbol_before_meaning", where, f"The equation uses {sorted(unknown)} before the concepts that give them meaning are introduced.",
                    "Introduce what each symbol stands for before writing the equation.")
        if s.move == "worked_example":
            principles = [c for c in s.concepts if c in introduced]
            if not principles:
                add("error", "example_without_principle", where, "A worked example comes before the principle it applies.", "Introduce the principle first.")
        if s.move == "address_misconception":
            for m in plan.misconceptions:
                if m.concept in s.concepts and m.concept not in introduced:
                    add("error", "misconception_too_early", where, "A misconception is addressed before the concept itself is taught.", "Teach the concept first.")
        if s.move == "check":
            since_check = 0
            checked.add(s.objective)
        elif since_check > MAX_NEW_CONCEPTS_BEFORE_CHECK:
            add("warn", "no_knowledge_check", where, f"{since_check} new concepts have been introduced without a knowledge check.",
                "Insert a short 'check' step so the student can confirm understanding before more is added.")
            since_check = 0
        if s.move not in {"hook", "summarize"}:
            covered.add(s.objective)
        if s.move in {"introduce", "demonstrate", "derive"} and not s.why:
            add("warn", "no_purpose", where, "The step does not say what the student gains from it.", "Fill 'why' with the insight this step gives.")

    for o in plan.objectives:
        if o.id not in covered:
            add("error", "objective_not_taught", o.id, f"Objective '{o.statement}' has no teaching step.", "Add steps that teach it, or drop the objective.")
        elif o.id not in checked and o.verb in {"apply", "derive", "analyze", "predict", "evaluate"}:
            add("warn", "objective_not_checked", o.id, f"Objective '{o.statement}' is taught but never checked.", "Add a 'check' step for it.")
    for m in plan.misconceptions:
        if not any(s.move == "address_misconception" and m.concept in s.concepts for s in plan.steps):
            add("warn", "misconception_ignored", m.id, f"The misconception '{m.statement}' is listed but never addressed.",
                "Add an 'address_misconception' step after its concept is taught.")
    taught = {cl for s in plan.steps for cl in s.claims}
    for cl in sorted(claims - taught):
        add("warn", "claim_unused", cl, "An approved claim is not used by any step.", "Use it, or say why it is left out (out of scope, repeated).")
    return out


# ---------------------------------------------------------------------------------------------- compile to beats
TRANSITION = {"compare": "compare", "worked_example": "continue", "derive": "continue", "demonstrate": "continue"}


def to_beats(plan: Plan, section_of_claim: dict[str, int] | None = None) -> list[dict]:
    """Beats in the scene format SlideShift renders today (app/schemas/video.py VideoScene): title, objective,
    visual_purpose, transition, claim_ids. Narration ('say') is written later by the professor prompt."""
    objectives = {o.id: o for o in plan.objectives}
    concepts = {c.id: c for c in plan.concepts}
    beats = []
    previous_objective = None
    for s in plan.steps:
        family = choose_representation(s, plan)
        names = ", ".join(concepts[c].name for c in s.concepts if c in concepts) or plan.title
        title = {"hook": "Why this matters", "check": "Check your understanding", "summarize": "What to remember"}.get(s.move, names)
        transition = TRANSITION.get(s.move, "cut")
        if transition == "continue" and objectives.get(s.objective) and s.objective != previous_objective:
            transition = "cut"
        section = min((section_of_claim or {}).get(c, 1) for c in s.claims) if s.claims and section_of_claim else 1
        beats.append({
            "section": section,
            "say": "",
            "explain": "",
            "scene": {
                "title": title[:80],
                "objective": (objectives[s.objective].statement if s.objective in objectives else s.why)[:200],
                "visual_purpose": f"{family}: {s.why or s.move}"[:230],
                "transition": transition,
                "claim_ids": list(s.claims),
            },
            "director": {"move": s.move, "representation": family, "primitives": FAMILY_PRIMITIVES[family],
                         "concepts": s.concepts, "equation": s.equation},
        })
        previous_objective = s.objective
    return beats
