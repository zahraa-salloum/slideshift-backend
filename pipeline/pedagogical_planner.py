"""Pedagogical Planning Engine: decides HOW to teach verified content before slides are split and authored.

Runs directly between scientific_verify.py and split.py:
  Extraction -> Scientific Verification -> Pedagogical Planner -> Slide Splitting -> Visuals & Authoring

Determines:
- Learning objectives, prerequisite knowledge, concept dependencies, and common misconceptions
- Resolved educational presentation mode (Smart Auto -> Problem-Solving Workshop / Academic Lecture / etc.)
- Pedagogical teaching sequence across sections (ignoring arbitrary PDF page breaks)
- Diverse slide layout roles and grounded visual opportunities for edu_visuals.py
"""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

from . import config, replies, subject_classifier
from .llm import LLMError
from .schemas import Deck

PEDAGOGY_ROLES = (
    "concept_intro",
    "problem_setup",
    "derivation",
    "data_visualization",
    "comparison",
    "visual_explanation",
    "key_takeaway",
    "knowledge_check",
)

PLANNER_SYSTEM = """You are a senior instructional designer and university educator planning HOW to teach a verified
educational document before slides are split and written.

Do NOT summarize away source content or invent exercises/numbers. Your job is to analyze the document's subject,
concept dependencies, and pedagogical structure so the presentation teaches effectively rather than merely dumping PDF text.

Return JSON only with this exact schema:
{
  "learning_objectives": ["3 to 5 concise, measurable student learning objectives grounded in the document"],
  "prerequisites": ["2 to 4 prerequisite concepts students need before tackling this material"],
  "concept_dependencies": ["ordered progression of concepts from first to last"],
  "common_misconceptions": ["2 to 4 concrete misconceptions or pitfalls directly relevant to this material"],
  "teaching_sequence": [
    {
      "section": "Exercise 1 (or Section name from the document)",
      "pedagogical_role": "problem_setup | concept_intro | derivation | data_visualization | comparison | visual_explanation | key_takeaway | knowledge_check",
      "recommended_layout": "two_column | steps | table | callout | cards | bullets | process",
      "teaching_goal": "one clear sentence stating what the student understands after this section",
      "visual_opportunity": "urn_setup | joint_table_highlight | integral_region | pmf_cdf_chart | piecewise_intervals | concept_flow | none"
    }
  ]
}

Rules:
- Vary recommended_layout across consecutive teaching blocks so the deck feels thoughtfully designed, NEVER repeating
  identical bullet-card slides back to back:
  * Use 'two_column' for Problem Setup (Given vs Goal) or side-by-side comparisons (e.g. g(x) vs h(y), Method A vs Method B).
  * Use 'table' for probability distributions, comparison matrices, and structured datasets.
  * Use 'steps' for ordered mathematical derivations, mechanisms, or procedures.
  * Use 'callout' for key validity conclusions, theorems, or highlighted final answers.
  * Use 'cards' or 'process' only for 3-5 genuinely parallel concepts or sequential stages.
- Choose visual_opportunity ONLY when grounded data exists in the document (never invent fake data).
- Keep questions paired with their solutions across PDF page boundaries."""

BEGINNER_TEACHING = """
- In each teaching_sequence entry also include source_excerpt (an exact contiguous quotation of 7–22 words),
  learner_question (one question this slide answers), and explanation_move (how to answer it from that excerpt).
- Assume that the learner has never studied the chapter topic, while respecting the requested course level.
  Explain unfamiliar terms before using them in a mechanism or equation. Progress from a concrete source case
  to what changes, why it changes, and how the formula describes it. Give a worked transition room of its own
  when the learner would have to infer multiple steps at once. Keep the same case and labels across those slides.
- For visual_opportunity, describe the relationship, transformation, or comparison to make visible, or use none.
  State the visible relationships or steps. Leave the image style and layout to SlideShift.
"""


def _deterministic_fallback_plan(
    deck: Deck,
    numbers: list[int],
    classification: dict[str, Any],
    audience_level: str,
    detail_level: str,
) -> dict[str, Any]:
    """Build a reliable, zero-API pedagogical plan when running offline/mock or if the LLM call fails."""
    selected = [s for s in deck.slides if s.number in set(numbers)]
    lines = [line for s in selected for line in s.source_texts(False)]
    blob = "\n".join(lines)

    sections: list[str] = []
    for line in lines:
        low = line.strip()
        if any(low.lower().startswith(p) for p in ("exercise ", "problem ", "example ", "section ", "part ")):
            label = low.split(":", 1)[0][:48]
            if label not in sections:
                sections.append(label)
    if not sections:
        sections = [s.title or f"Section {s.number}" for s in selected[:6]]

    role_cycle = ["problem_setup", "derivation", "data_visualization", "key_takeaway"]
    layout_cycle = ["two_column", "steps", "table", "callout"]
    sequence = []
    for idx, sec in enumerate(sections):
        role = role_cycle[idx % len(role_cycle)]
        layout = layout_cycle[idx % len(layout_cycle)]
        sequence.append({
            "section": sec,
            "pedagogical_role": role,
            "recommended_layout": layout,
            "teaching_goal": f"Guide students cleanly through {sec} following {classification['pedagogical_focus']}.",
            "visual_opportunity": "none",
        })

    prereqs = {
        "mathematics_statistics": ["Basic set notation and counting rules", "Single-variable integration and probability axioms"],
        "engineering_circuits": ["Ohm's law and Kirchhoff's circuit laws", "DC biasing vs small-signal AC superposition"],
        "medicine_biology": ["Core anatomical terminology", "Normal physiological baseline mechanisms"],
        "chemistry": ["Molar stoichiometry and conservation laws", "Chemical equilibrium principles"],
        "computer_science": ["Asymptotic notation and basic data structures", "Core control flow and recursion"],
        "business_economics": ["Fundamental financial/economic definitions", "Marginal analysis concepts"],
        "humanities_research": ["Core disciplinary concepts", "Evidence-based argumentation"],
    }.get(classification["subject"], ["Foundational course concepts"])

    objectives = [f"Understand and apply the core concepts presented in {sec}." for sec in sections[:4]]
    if "pdf" in blob.lower() or "density" in blob.lower():
        objectives.append("Verify normalization, domain restrictions, and validity conditions for mathematical models.")

    return {
        "subject": classification["subject"],
        "subject_label": classification["subject_label"],
        "subject_confidence": classification["confidence"],
        "archetype": classification["archetype"],
        "requested_mode": classification["requested_mode"],
        "recommended_mode": classification["recommended_mode"],
        "resolved_mode": classification["resolved_mode"],
        "resolved_mode_label": classification["resolved_mode_label"],
        "audience_level": audience_level,
        "detail_level": detail_level,
        "learning_objectives": objectives[:5],
        "prerequisites": prereqs,
        "concept_dependencies": sections[:8],
        "common_misconceptions": [],
        "teaching_sequence": sequence,
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }


def plan_pedagogy(
    deck: Deck,
    numbers: list[int],
    *,
    educational_mode: str = "smart_auto",
    audience_level: str = "university",
    detail_level: str = "balanced",
    audit: dict[str, Any] | None = None,
    ask=None,
    model: str = "",
    beginner_teaching: bool = False,
) -> dict[str, Any]:
    """Classify the document and build a structured pedagogical plan (cached per deck+settings)."""
    classification = subject_classifier.classify(deck, numbers, requested_mode=educational_mode)
    base = _deterministic_fallback_plan(deck, numbers, classification, audience_level, detail_level)
    if ask is None:
        return base

    selected = [s for s in deck.slides if s.number in set(numbers)]
    # Share the input budget across the chapter so the plan includes the conclusion and later mechanisms.
    if beginner_teaching:
        page_budget = min(3600, 24_000 // max(len(selected), 1))
        doc_text = "\n\n".join(
            f"--- Page {s.number} ({s.title or 'untitled'}) ---\n" + "\n".join(s.source_texts(False))[:page_budget]
            for s in selected
        )
        system = PLANNER_SYSTEM + BEGINNER_TEACHING
    else:
        doc_text = "\n\n".join(
            f"--- Page {s.number} ({s.title or 'untitled'}) ---\n" + "\n".join(s.source_texts(False)[:45])
            for s in selected[:10]
        )[:10000]
        system = PLANNER_SYSTEM
    mode_meta = subject_classifier.EDUCATIONAL_MODES[classification["resolved_mode"]]
    audit_note = ""
    if audit and audit.get("findings"):
        flagged = [f"{f['exercise']} (p{f['page']}): {f['summary']}" for f in audit["findings"] if f.get("provenance") in ("source_issue", "unresolved")]
        if flagged:
            audit_note = "\nKnown verified source issues/ambiguities:\n" + "\n".join(f"- {x}" for x in flagged[:8])

    user_prompt = (
        f"Subject: {classification['subject_label']} (archetype: {classification['archetype']})\n"
        f"Resolved educational mode: {mode_meta['label']} — {mode_meta['instruction']}\n"
        f"Target audience: {audience_level} | Level of detail: {detail_level}\n"
        f"Subject visual priorities: {', '.join(classification['visual_priorities'])}"
        f"{audit_note}\n\nDocument content:\n{doc_text}"
    )

    cache_path: Path | None = None
    parsed: dict[str, Any] | None = None
    deck_dir = config.DECKS_DIR / deck.id
    if deck_dir.is_dir():
        cache_dir = deck_dir / ".vision_figures"
        cache_dir.mkdir(exist_ok=True)
        digest = hashlib.sha256((model + system + user_prompt).encode("utf-8")).hexdigest()
        cache_path = cache_dir / f"pedagogy_{digest}.json"
        if cache_path.is_file():
            try:
                parsed, _ = replies.read_object(cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError, json.JSONDecodeError):
                parsed = None

    if parsed is None:
        base["calls"] = 1
        try:
            res = ask(system, user_prompt, {"stage": "pedagogical_planner"})
            base["input_tokens"] = res.input_tokens
            base["output_tokens"] = res.output_tokens
            parsed, _ = replies.read_object(res.text)
            if cache_path is not None and isinstance(parsed, dict):
                tmp = cache_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                tmp.write_text(res.text, encoding="utf-8")
                tmp.replace(cache_path)
        except (LLMError, ValueError, json.JSONDecodeError):
            parsed = None

    if isinstance(parsed, dict):
        for key in ("learning_objectives", "prerequisites", "concept_dependencies", "common_misconceptions"):
            vals = parsed.get(key)
            if isinstance(vals, list):
                clean = [str(v).strip()[:220] for v in vals[:6] if isinstance(v, str) and v.strip()]
                if clean:
                    base[key] = clean
        seq = parsed.get("teaching_sequence")
        if isinstance(seq, list):
            clean_seq = []
            source = _normalized(" ".join(line for slide in selected for line in slide.source_texts(False)))
            for row in seq[:16]:
                if not isinstance(row, dict) or not str(row.get("section") or "").strip():
                    continue
                role = str(row.get("pedagogical_role") or "derivation").strip()
                if role not in PEDAGOGY_ROLES:
                    role = "derivation"
                entry = {
                    "section": str(row["section"]).strip()[:80],
                    "pedagogical_role": role,
                    "recommended_layout": str(row.get("recommended_layout") or "steps").strip()[:30],
                    "teaching_goal": str(row.get("teaching_goal") or "").strip()[:220],
                    "visual_opportunity": str(row.get("visual_opportunity") or "none").strip()[:180 if beginner_teaching else 40],
                }
                excerpt = _normalized(str(row.get("source_excerpt") or ""))
                if beginner_teaching and 7 <= len(excerpt.split()) <= 22 and excerpt in source:
                    entry.update(source_excerpt=excerpt,
                                 learner_question=str(row.get("learner_question") or "").strip()[:160],
                                 explanation_move=str(row.get("explanation_move") or "").strip()[:250])
                clean_seq.append(entry)
            if clean_seq:
                base["teaching_sequence"] = clean_seq
    return base


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def lesson_focus(plan: dict[str, Any] | None, slides: list | None = None) -> str:
    """Bring the verified segment of the teaching plan to splitting, authoring, and illustration."""
    text = None if slides is None else [_normalized(" ".join(slide.source_texts(False))) for slide in slides]
    focuses = []
    for row in (plan or {}).get("teaching_sequence", []):
        excerpt = row.get("source_excerpt")
        if not excerpt or not row.get("explanation_move") or (text is not None and not any(excerpt in s for s in text)):
            continue
        focuses.append(f"- {row['section']} (source: {excerpt})\n"
                       f"  Learner question: {row['learner_question']}\n"
                       f"  Explanation: {row['explanation_move']}\n"
                       f"  What the visual should make visible: {row['visual_opportunity']}")
    return "\n".join(focuses)


def split_guidance(plan: dict[str, Any] | None) -> str:
    """Concise pedagogical grouping guidance injected into split.py's deck planner."""
    if not plan:
        return ""
    mode_key = plan.get("resolved_mode", "problem_solving_workshop")
    mode_meta = subject_classifier.EDUCATIONAL_MODES.get(mode_key, {})
    lines = [
        f"Pedagogical blueprint ({plan.get('subject_label', '')} · Mode: {mode_meta.get('label', mode_key)} · "
        f"Audience: {plan.get('audience_level', 'university')} · Detail: {plan.get('detail_level', 'balanced')}):",
        f"- Mode guidance: {mode_meta.get('instruction', '')}",
        "- Follow concept/exercise boundaries rather than raw PDF page breaks: keep every question paired with its "
        "setup/solution, and group related sub-calculations into coherent teaching slides.",
    ]
    if plan.get("concept_dependencies"):
        lines.append("- Concept progression: " + " -> ".join(plan["concept_dependencies"][:6]))
    focus = lesson_focus(plan)
    if focus:
        lines.append("Source-anchored teaching beats:\n" + focus)
    return "\n".join(lines)


def author_guidance(plan: dict[str, Any] | None) -> str:
    """Concise pedagogical & layout-diversity guidance injected into slide generation prompts."""
    if not plan:
        return ""
    mode_key = plan.get("resolved_mode", "problem_solving_workshop")
    mode_meta = subject_classifier.EDUCATIONAL_MODES.get(mode_key, {})
    lines = [
        f"Pedagogical plan ({plan.get('subject_label', '')} · Mode: {mode_meta.get('label', mode_key)} · "
        f"Audience: {plan.get('audience_level', 'university')} · Detail: {plan.get('detail_level', 'balanced')}):",
        f"- Teaching approach: {mode_meta.get('instruction', '')}",
        "- LAYOUT DIVERSITY (CRITICAL): Match layout to pedagogical role and AVOID repeating identical bullet/icon-card "
        "slides back to back:",
        "  * Compare two conditions, forces, or compartments, or show Given vs Goal -> use 'two_column'.",
        "  * Parallel concepts or an idea with its independent effects -> use 'cards'.",
        "  * A source-stated mechanism with an established sequence -> use 'process'.",
        "  * Use a relevant figure to explain how or why the concept works. Use concise prose for definitions.",
        "  * Step-by-step derivations & calculations -> use 'steps' (with clean MathML blocks and brief 'why' context).",
        "  * Probability distributions / comparisons -> use 'table' (and pass highlight_cells: [[row, col], ...] to "
        "highlight target event cells when answering a probability question like P(X+Y ≤ 1) or P(0 < X ≤ 2)).",
        "  * Key conclusions, domain validity checks, or core theorems -> use 'callout' (concise takeaway banner + proof).",
        "  * Avoid unnecessary decorative icons on pure math or formal academic slides.",
        "- Conceptual precision: Explain causal driving forces first, state any contrasted companion process (such as "
        "osmosis) once without repeating it in both lead-in text and bullets, and always name which substance's "
        "concentration a gradient refers to (e.g. ion concentration vs. water concentration).",
    ]
    if plan.get("common_misconceptions"):
        lines.append("- Watch for common student misconceptions when grounded in the slide: "
                     + "; ".join(plan["common_misconceptions"][:3]))
    return "\n".join(lines)
