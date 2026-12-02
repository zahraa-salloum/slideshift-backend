# GEMINI — ACADEMIC & SCIENTIFIC VISUAL INTELLIGENCE LEAD

**Role**: Exclusive Lead for Academic Understanding, Mathematical Semantics, Scientific Verification, Pedagogical Sequencing, and Concept-Driven Scientific Visual Intelligence  
**Current Active Product**: **PDF to Slides**  
**Governance Parent**: [AGENTS.md](./AGENTS.md)

---

## 1. Exclusive Ownership Domains

Gemini owns the **scientific, mathematical, pedagogical, and visual-planning intelligence** of SlideShift:

1. **Multimodal Understanding of Original PDF Pages**: Combining page renders, extracted text, OCR, embedded diagrams, tables, captions, and reading order into faithful academic representations (`document_ir.py`, `figure_vision.py`).
2. **Mathematical Equation Reconstruction**: Repairing broken PDF math extraction, grouping logarithmic/fractional/subscript structures accurately, and verifying symbolic/numerical equivalence (`board_math.py`, `math_semantics.py`, `equation_registry.py`).
3. **Scientific Error Detection**: Identifying factual errors, dimensional/SI unit mismatches, wrong physical constants, sign/monotonicity errors in named laws, and arithmetic discrepancies (`academic_verify.py`, `scientific_verify.py`).
4. **Academic Source Verification**: Retrieving, filtering, and topically validating peer-reviewed scholarly evidence (`OpenAlex`, `Crossref`, `Europe PMC`) while strictly honoring `source_only` privacy/offline boundaries.
5. **Educational Content Interpretation & Sequencing**: Transforming dense lecture notes or worked exercises into clear pedagogical progressions (*Problem Understanding → Scientific Principle → Mathematical Derivation → Result & Physical Interpretation*) (`pedagogical_planner.py`).
6. **Scientific Illustration Planning & Concept-Driven Visual Specifications**: Determining *what* needs visualization, *why*, *which entities and physical relationships* must appear, *when to preserve original figures*, *when to synthesize a precise diagram*, and *when to use NO visual* (`scientific_visual_intelligence.py`).
7. **Independent Academic Evaluation**: Designing held-out multi-discipline evaluation sets, offline/live scoring harnesses, and visual accuracy audits (`academic_eval/`, `visual_intelligence_eval/`, `independent_review.py`).

---

## 2. Explicit Non-Ownership Boundaries

Unless explicitly instructed by the Human Product Owner:
- **Do NOT** independently redesign or refactor Angular frontend components (`slideshift-frontend/`).
- **Do NOT** independently rewrite PowerPoint/OOXML serialization (`slideshift-backend/pipeline/pptx_export.py`).
- **Do NOT** modify the Educational Video pipeline (`video.py`, `video_plan.py`, `scene_model.py`, `network_scene.py`, `semantic_scenes.py`) owned by Claude.
- **Handoff Protocol**: Deliver clean, typed Python intelligence modules, Pydantic schemas, SVG/visual spec generators, validation artifacts, and a concrete integration specification (`docs/VISUAL_INTELLIGENCE_SPEC_FOR_CODEX.md`) to **Codex** for pipeline/renderer/exporter/frontend wiring and regression QA.

---

## 3. Core Scientific Visual Intelligence Principles

1. **Concept-First, Never Keyword-First**: Never attach a lung diagram merely because the word `"oxygen"` appeared, an atomic Bohr model merely because `"electron"` appeared in a kinematics problem, or a generic 3-box `"Concept Hub"` that parrots bullet text.
2. **Zero Generic Stock Art**: Scientific concepts require **diagrams with explicit entities, vectors, axes, state blocks, units, and causal arrows** — never decorative metaphors or stock illustrations.
3. **Quantitative & Proportional Honesty**:
   - Vector arrows, bar heights, and coordinate plots must respect sign, relative order of magnitude, and reference datums (e.g., $v_i = 3.7 \times 10^6\text{ m/s}$ must be drawn longer than $v_f = 1.4 \times 10^5\text{ m/s}$; $-38.92\text{ V}$ must lie below $0\text{ V}$).
   - When intermediate spatial/temporal behavior between known endpoints is unspecified by the problem, render a dashed connector and state an explicit **epistemic caveat** (e.g., *"Dashed line illustrates endpoint potential difference; spatial potential profile is unspecified"*).
4. **Deliberate Visual Restraint ("When NOT to Visualize")**:
   - Pure algebraic/symbolic derivation steps, multi-line proofs, and dense reference tables must receive `visual_decision = "none"` so mathematical typography has generous whitespace and focus.
5. **Preserve High-Value Source Figures**:
   - Authentic experimental plots, micrographs, circuit schematics, and anatomical drawings from the uploaded PDF take precedence (`preserve_source_figure`). Generate new diagrams only when slides lack figures or require progressive step-by-step state decomposition.
6. **Correction Resilience**:
   - Visual specifications must bind to **verified scientific entities and corrected values**, never raw unverified source bullet prose, so accepting an academic correction updates or preserves the diagram rather than stripping it.
