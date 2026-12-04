"""Multidisciplinary subject classification and educational mode registry.

Classifies any uploaded PDF or lecture deck into a subject domain and document archetype
so SlideShift's verification, pedagogical planning, and visual generation adapt cleanly
across Mathematics/Statistics, Engineering, Medicine/Biology, Chemistry, Computer Science,
Business/Economics, and Humanities/Research (never hard-coded for a single course).
"""
from __future__ import annotations

import re
from typing import Any

from .schemas import Deck

SUBJECTS: dict[str, dict[str, Any]] = {
    "mathematics_statistics": {
        "label": "Mathematics & Statistics",
        "keywords": (
            r"\b(?:probability|distribution|random variable|marginal|conditional|density|cdf|pmf|"
            r"integral|derivative|theorem|proof|matrix|eigenvalue|variance|expectation|combinatorics|"
            r"piecewise|normalization|independent|dependent|binomial|poisson|gaussian|normal|"
            r"vector|vectors|scalar|dot product|cross product|unit vector|unit vectors|position vector|"
            r"cartesian|cylindrical|spherical|magnitude|amplitude|differential|gradient|divergence|curl|"
            r"coordinate|coordinates|algebra|origin to point|vector field|exponent|indices|"
            r"square root|cube root|radical|a_x|a_y|a_z|vec[A-Z])\b",
            r"[∫∑∏≤≥≠≈∞∂∇]",
            r"\b(?:P\(|f\(x|g\(x|h\(y|F\(x|C_\d)",
        ),
        "visual_priorities": [
            "urn/sample-space setup diagrams for combinatorics",
            "highlighted joint & marginal probability tables",
            "2D shaded integration regions and coordinate plots",
            "discrete PMF bar charts, CDF step plots, and piecewise interval diagrams",
        ],
        "pedagogical_focus": "problem setup -> given variables & domain -> formula/method -> grouped derivation -> verified result & takeaway",
    },
    "engineering_circuits": {
        "label": "Engineering & Circuits",
        "keywords": (
            r"\b(?:circuit|transistor|bjt|mosfet|amplifier|resistor|capacitor|inductor|impedance|"
            r"voltage|current|ohm|gain|frequency|bode|kirchhoff|thevenin|norton|small-signal|"
            r"diode|op-amp|signal|fourier|laplace|control system|transfer function|torque|stress)\b",
            r"[Ωµμωβ]",
            r"\b(?:V_?(?:cc|be|ce|th|out|in)|I_?[bce]|R_?[cebl]|g_?m)\b",
        ),
        "visual_priorities": [
            "circuit schematics with DC/AC operating-point callouts",
            "equivalent model transformations (DC bias -> small-signal AC)",
            "block diagrams, signal-flow graphs, and Bode/response plots",
        ],
        "pedagogical_focus": "system/circuit model -> assumptions & bias check -> equivalent circuit -> step-by-step calculation -> region/sanity verification",
    },
    "medicine_biology": {
        "label": "Medicine, Neuroscience & Biology",
        "keywords": (
            r"\b(?:neuron|synapse|cortex|seizure|ictal|eeg|ecg|epilepsy|anatomy|physiology|"
            r"pathology|diagnosis|clinical|patient|protein|enzyme|dna|rna|cell|membrane|receptor|"
            r"pathway|immune|organ|blood|nervous|brain|cardiac|pharmacology|dose|therapy|"
            r"respiratory|respiration|lung|lungs|alveoli|gas exchange|oxygen|carbon dioxide|"
            r"trachea|bronchi|diaphragm|tissue|organism|biology|anatomical)\b",
        ),
        "visual_priorities": [
            "labeled anatomical/physiological diagrams and clinical timelines",
            "biological pathways, signaling cascades, and mechanism flowcharts",
            "differential comparison tables and clinical case summaries",
        ],
        "pedagogical_focus": "clinical/biological context -> mechanism/pathway -> key diagnostic features -> comparison & clinical takeaway",
    },
    "chemistry": {
        "label": "Chemistry",
        "keywords": (
            r"\b(?:molecule|reaction|stoichiometry|molar|enthalpy|entropy|gibbs|equilibrium|"
            r"acid|base|ph|titration|orbital|covalent|ionic|catalyst|isomer|polymer|organic|"
            r"oxidation|reduction|redox|kinetics|thermodynamics|compound|bond)\b",
        ),
        "visual_priorities": [
            "reaction mechanisms and energy-profile diagrams",
            "stoichiometry & equilibrium tables",
            "molecular structure and functional-group comparisons",
        ],
        "pedagogical_focus": "reactants & conditions -> governing principle -> balanced mechanism/stoichiometry -> product interpretation",
    },
    "computer_science": {
        "label": "Computer Science",
        "keywords": (
            r"\b(?:algorithm|complexity|big-o|tree|graph|hash|recursion|dynamic programming|"
            r"database|sql|protocol|tcp|http|kernel|thread|mutex|compiler|neural network|"
            r"gradient|backpropagation|classification|regression|api|architecture|cache|agentic|pipeline|"
            r"workflow|backend|frontend|repository|deployment|software|codebase|llm|language model|prompt)\b",
        ),
        "visual_priorities": [
            "architecture/system block diagrams and data-structure state visuals",
            "step-by-step algorithm traces and complexity comparison tables",
            "pipeline/request-lifecycle flowcharts",
        ],
        "pedagogical_focus": "problem definition -> data structure / invariant -> algorithm trace -> time/space complexity & trade-offs",
    },
    "business_economics": {
        "label": "Business & Economics",
        "keywords": (
            r"\b(?:market|supply|demand|elasticity|gdp|inflation|revenue|profit|margin|roi|"
            r"valuation|npv|irr|balance sheet|cash flow|portfolio|pricing|strategy|competitive|"
            r"microeconomics|macroeconomics|equilibrium price|utility|cost curve)\b",
        ),
        "visual_priorities": [
            "comparison matrices, financial KPI tables, and strategic frameworks",
            "supply/demand curves, trend charts, and decision trees",
        ],
        "pedagogical_focus": "business question -> core economic model -> quantitative calculation/evidence -> strategic takeaway",
    },
    "physics_mechanics": {
        "label": "Physics & Thermodynamics",
        "keywords": (
            r"\b(?:kinematics|projectile|velocity|acceleration|momentum|kinetic energy|potential energy|"
            r"mechanical energy|conservation of|gravity|force|newton|friction|thermodynamics|thermodynamique|"
            r"carnot|entropy|isothermal|adiabatic|heat|work done|internal energy|optics|wavelength|"
            r"quantum|relativity|electromagnetism|magnetic field|electric field|mechanics|flux|diffusion)\b",
        ),
        "visual_priorities": [
            "free-body, trajectory, and physical mechanism diagrams",
            "energy/thermodynamic cycle plots and variable definitions",
        ],
        "pedagogical_focus": "physical setup -> governing law -> mathematical derivation -> units & limiting cases",
    },
    "humanities_research": {
        "label": "Humanities & Research",
        "keywords": (
            r"\b(?:methodology|hypothesis|literature review|qualitative|quantitative|survey|"
            r"historical|century|treaty|philosophy|ethics|policy|argument|primary source|"
            r"sociology|discourse|framework|case study|findings|discussion|enlightenment|gutenberg|printing)\b",
        ),
        "visual_priorities": [
            "chronological timelines and historical/conceptual maps",
            "research-design flowcharts and comparative argument matrices",
        ],
        "pedagogical_focus": "central thesis/question -> context & evidence -> structured synthesis -> critical takeaway",
    },
    "general_academic": {
        "label": "General Academic",
        "keywords": (),
        "visual_priorities": [
            "structured concept summaries and comparison tables when supported by source",
        ],
        "pedagogical_focus": "core concept -> supporting evidence -> structured synthesis -> key takeaway",
    },
}

EDUCATIONAL_MODES: dict[str, dict[str, str]] = {
    "smart_auto": {
        "label": "Smart Auto",
        "description": "Automatically selects the best educational mode from document and subject analysis.",
        "instruction": "",
    },
    "faithful_conversion": {
        "label": "Faithful Conversion",
        "description": "Preserves the original document's structure, sequence, and wording closely.",
        "instruction": "Follow the original document's exact sequence and emphasis with minimal pedagogical restructuring.",
    },
    "teach_from_scratch": {
        "label": "Teach From Scratch",
        "description": "Introduces prerequisites, intuitive definitions, and clear conceptual scaffolding before derivations.",
        "instruction": "Open each topic with clear intuition and prerequisites before introducing formal equations; explain why each step is taken.",
    },
    "visual_learning": {
        "label": "Visual Learning",
        "description": "Prioritizes data-grounded diagrams, graphs, highlighted tables, and spatial visual explanations.",
        "instruction": "Lead with visual setups, plots, charts, and highlighted tables; pair every visual with concise, scannable annotations.",
    },
    "problem_solving_workshop": {
        "label": "Problem-Solving Workshop",
        "description": "Guides students step by step through worked exercises from problem setup to verified solution.",
        "instruction": (
            "Structure every exercise as a guided classroom workshop: (1) Problem & Given Setup (with visual if applicable), "
            "(2) Method & Formula Selection, (3) Grouped Step-by-Step Derivation, (4) Completed Table / Highlighted Final Result & Takeaway."
        ),
    },
    "exam_revision": {
        "label": "Exam Revision",
        "description": "Highlights high-yield formulas, rapid comparison tables, common traps, and quick practice checks.",
        "instruction": "Emphasize key formulas, decision rules, common exam pitfalls, and compact high-yield summaries.",
    },
    "academic_lecture": {
        "label": "Academic Lecture",
        "description": "Comprehensive university-level teaching sequence with formal rigor and instructor talking points.",
        "instruction": "Present a rigorous university lecture flow: learning objectives, formal definitions, theorems/models, worked illustrations, and synthesis.",
    },
    "interactive_learning": {
        "label": "Interactive Learning",
        "description": "Builds active checkpoints, guiding questions, and progressive concept reveals.",
        "instruction": "Frame derivations around guiding questions and checkpoints that invite students to predict the next step before showing the result.",
    },
}

AUDIENCE_LEVELS = ("school", "university", "postgraduate", "professional")
DETAIL_LEVELS = ("concise", "balanced", "comprehensive")


# A deck that presents a project, a thesis, a report or a defense: its claims are the authors' own results, it
# is already a presentation, and it is not a lecture to be taught. The SlideShift defense PDF was read as a
# mathematics lab protocol ("pdf" counted as maths 21 times, one "procedure" made it a lab), split into 36 slides
# from 14 pages, and its results were given unrelated outside references (3 December 2026).
_PRESENTATION_CUES = (
    r"\bdefen[cs]e\b", r"\bdemo(?:nstration)?\b", r"\bevaluation\b", r"\bbaseline\b", r"\blimitations?\b",
    r"\bthreats?\b", r"\brubric\b", r"\brepository\b", r"\bour (?:system|project|approach|method|results?)\b",
    r"\bwe (?:built|propose|present|implemented|designed|evaluated|measured)\b", r"\bfuture work\b",
    r"\bholdout\b", r"\bfailure (?:analysis|matrix|cases?)\b", r"\bproject\b", r"\bteam(?:mate)?s?\b",
    r"\bfindings\b", r"\babstract\b", r"\backnowledg", r"\bthesis\b", r"\bcapstone\b",
    r"\bmy (?:part|project|work|system|contribution|results?)\b",
    r"\bI (?:found|built|fixed|made|designed|implemented|proposed?|evaluated|measured)\b",
)
# The authors speaking of their own work. A short report in the first person ("My part of SlideShift", "Failures
# I found and fixed") hit 2 cues of 5 and was split from 6 pages into 14 slides, 7 of them titled "Academic Review
# Statistics (cont.)" (run cf9b9e48c3f7, 4 December 2026).
_FIRST_PERSON = re.compile(r"\b(?:our|my)\s+\w+|\bwe\s+(?:built|propose|present|implemented|designed|evaluated|"
                           r"measured|found|fixed|made)\b|\bI\s+(?:found|built|fixed|made|designed|implemented)\b")
PRESENTATION_MIN_CUES = 5
SHORT_DOCUMENT_WORDS = 1500        # a short document needs fewer cues: it has fewer words to show them in
SHORT_DOCUMENT_MIN_CUES = 3


def is_presentation(blob: str) -> bool:
    """The document presents the authors' own project or study: enough different cues, not one repeated. A short
    document (under SHORT_DOCUMENT_WORDS) needs only SHORT_DOCUMENT_MIN_CUES when its authors speak of their own
    work in the first person."""
    cues = sum(1 for cue in _PRESENTATION_CUES if re.search(cue, blob, re.IGNORECASE))
    if cues >= PRESENTATION_MIN_CUES:
        return True
    return (cues >= SHORT_DOCUMENT_MIN_CUES and len(blob.split()) < SHORT_DOCUMENT_WORDS
            and bool(_FIRST_PERSON.search(blob)))


def _detect_archetype(blob: str) -> str:
    """Identify the document's pedagogical archetype from structural signals."""
    if is_presentation(blob):
        return "project_presentation"
    exercise_hits = len(re.findall(r"\b(?:exercise|problem|question)\s+\d+", blob, re.IGNORECASE))
    subpart_hits = len(re.findall(r"(?:^|\n)\s*(?:[a-e]\)|\d+\))\s+", blob))
    solution_hits = len(re.findall(r"\b(?:solution|determine|calculate|find\s+the|compute|prove)\b", blob, re.IGNORECASE))
    if exercise_hits >= 2 or (exercise_hits >= 1 and subpart_hits >= 3 and solution_hits >= 3):
        return "worked_exercises"
    # Two different lab words: one "procedure" in a project defense made it a lab protocol.
    lab = {m.lower() for m in re.findall(r"\b(?:procedure|apparatus|materials|lab\s+\d+|experiment)\b", blob,
                                         re.IGNORECASE)}
    if len(lab) >= 2:
        return "lab_protocol"
    if exercise_hits >= 1 and solution_hits >= 2:
        return "mixed_lecture_and_examples"
    return "conceptual_lecture"


def recommend_mode(subject: str, archetype: str) -> str:
    """Recommend the best educational mode when the user picks 'smart_auto'."""
    if archetype == "project_presentation":
        return "faithful_conversion"          # already a presentation: keep its story and its order
    if archetype == "worked_exercises":
        return "problem_solving_workshop"
    if archetype == "lab_protocol":
        return "visual_learning"
    if archetype == "mixed_lecture_and_examples":
        return "academic_lecture"
    if subject in ("medicine_biology", "engineering_circuits", "chemistry"):
        return "visual_learning"
    return "academic_lecture"


def classify(deck: Deck, numbers: list[int], requested_mode: str = "smart_auto") -> dict[str, Any]:
    """Deterministically classify subject discipline, document archetype, and recommended educational mode."""
    selected = [s for s in deck.slides if s.number in set(numbers)]
    # Include deck filename and slide titles so short equation-heavy pages (e.g. Vector Algebra) never misclassify.
    parts = [deck.name or ""] + [s.title or "" for s in selected] + [
        line for s in selected for line in s.source_texts(False)
    ]
    blob = "\n".join(parts)
    scores: dict[str, int] = {}
    for key, spec in SUBJECTS.items():
        score = 0
        for pat in spec["keywords"]:
            score += len(re.findall(pat, blob, re.IGNORECASE))
        scores[key] = score

    best_subject = max(scores, key=lambda k: scores[k]) if scores else "general_academic"
    best_score = scores.get(best_subject, 0)
    if best_score < 2:
        best_subject = "general_academic"
    total_hits = sum(scores.values()) or 1
    confidence = round(min(0.99, best_score / total_hits + (0.25 if best_score >= 8 else 0.0)), 2) if best_subject != "general_academic" else 0.0

    archetype = _detect_archetype(blob)
    recommended = recommend_mode(best_subject, archetype)
    mode_key = requested_mode if requested_mode in EDUCATIONAL_MODES else "smart_auto"
    resolved_mode = recommended if mode_key == "smart_auto" else mode_key
    meta = SUBJECTS[best_subject]

    return {
        "subject": best_subject,
        "subject_label": meta["label"],
        "confidence": confidence,
        "scores": {k: v for k, v in scores.items() if v > 0},
        "archetype": archetype,
        "requested_mode": mode_key,
        "recommended_mode": recommended,
        "resolved_mode": resolved_mode,
        "resolved_mode_label": EDUCATIONAL_MODES[resolved_mode]["label"],
        "visual_priorities": meta["visual_priorities"],
        "pedagogical_focus": meta["pedagogical_focus"],
    }
