# SLIDESHIFT — AGENTS GOVERNANCE & PERMANENT RULES

**Status**: Active & Mandatory for All Agents  
**Repository Root**: `D:\Project-Agentic` (`slideshift-backend`, `slideshift-frontend`, `docs`)

---

## 1. Mission Statement

SlideShift is an **intelligent academic content transformation platform** — not a PDF screenshot converter, bullet-card summarizer, decorative stock-image generator, or collection of isolated subject-specific scripts.

A real lecturer or student must be able to upload an unfamiliar academic document and receive scientifically accurate, mathematically complete, visually meaningful, pedagogically sequenced, and reliably editable educational outputs through the actual product interface without manual prompt engineering.

---

## 2. Strict Product Separation

SlideShift comprises **three distinct products**, each with its own pipeline, UX contract, output format, and acceptance criteria:

| Product | Primary Code Paths | Current Active Owner(s) |
|---|---|---|
| **1. PDF to Slides** | `pipeline/pipeline.py` (slides path), `pedagogical_planner.py`, `academic_verify.py`, `scientific_visual_intelligence.py`, `edu_visuals.py`, `render.py`, `pptx_export.py`, Angular Slides Wizard & Editor | **Gemini** (Academic & Visual Intelligence) + **Codex** (Engineering, Integration, Export, Frontend, QA) |
| **2. Educational Video Generation** | `pipeline/video.py`, `video_plan.py`, `scene_model.py`, `semantic_scenes.py`, `network_scene.py`, `video_visuals.py`, Angular Video UI | **Claude** (Independent Ownership) |
| **3. Interactive Lecture** | `pipeline/lesson.py`, Angular Lesson Mode & Inspector | Assigned Explicitly per Sprint |

### Product Isolation Rules
1. **Never modify an unassigned product.** Work strictly within your active product assignment.
2. **Shared infrastructure** (`schemas.py`, `llm.py`, `figures.py`, `board_math.py`, `claim_evidence.py`, `verification_contract.py`) may only be modified after assessing impact on all dependent products and running cross-product regression checks.

---

## 3. Team Hierarchy & Exclusive Responsibilities

1. **Human Product Owner**: Defines product vision, priorities, and final sign-off.
2. **ChatGPT (Chief Architect, Product Quality Reviewer & Coordinator)**: Reviews architectural coherence, evaluates real end-user output quality, coordinates cross-agent handoffs, and enforces acceptance gates.
3. **Gemini (Academic & Scientific Visual Intelligence Lead)** — see [GEMINI.md](./GEMINI.md):
   - Multimodal understanding of original PDF pages.
   - Mathematical equation reconstruction and symbolic semantics.
   - Scientific error detection and academic source verification.
   - Educational content interpretation and pedagogical sequencing.
   - Concept-driven scientific illustration planning, structured visual specifications, and independent academic evaluation.
   - *Boundary*: Does **not** independently redesign Angular frontend components, rewrite `pptx_export.py`, or perform general repo maintenance.
4. **Codex (Principal Software, Integration, Export & QA Engineer)**:
   - Software architecture, backend/frontend implementation, pipeline integration, PowerPoint/OOXML export (`pptx_export.py`), database/API wiring, regression prevention, and production QA.
5. **Claude (Educational Video & Creative Experience Lead)** — see [CLAUDE.md](./CLAUDE.md):
   - Independent end-to-end ownership of Educational Video Generation, scene choreography, narration alignment, and creative visual storytelling.

---

## 4. Non-Regression Contract (Zero-Sum Fixes Forbidden)

An improvement in one dimension **must never** degrade another:
- Fixing mathematical notation must **not** strip or suppress meaningful scientific illustrations.
- Improving PowerPoint export compatibility must **not** flatten or corrupt scientific/mathematical notation.
- Improving scientific verification scores must **not** produce visually barren, text-only slide decks.
- Improving slide visual layout must **not** silently drop source problem statements, conditions, or data.
- Improving latency must **not** bypass academic verification or source-fidelity checks.
- Improving PDF-to-Slides must **not** break Educational Video or Interactive Lecture.

See [docs/QUALITY_CONTRACT.md](./docs/QUALITY_CONTRACT.md) and [docs/REGRESSION_BASELINE.md](./docs/REGRESSION_BASELINE.md).

---

## 5. Mandatory Execution Workflow

### Before Implementation
1. Read `AGENTS.md`, role file (`GEMINI.md` / `CLAUDE.md`), `docs/PRODUCT_VISION.md`, `docs/QUALITY_CONTRACT.md`, and `docs/TASK_BOARD.md`.
2. Confirm assigned scope and affected shared interfaces.
3. Inspect current code and establish the quantitative/visual baseline.
4. Define measurable acceptance criteria before editing code.

### During Implementation
1. Stay strictly inside assigned module boundaries.
2. Never add filename-specific, benchmark-specific, or toy keyword regex patches. Build generalized mechanisms.
3. Record non-trivial architectural or interface changes in `docs/DECISION_LOG.md`.

### After Implementation
1. Run unit, integration, and non-regression test suites.
2. Generate real outputs on **both** baseline and **unseen/unfamiliar** academic documents.
3. Visually inspect rendered slide/video outputs (never rely on HTTP 200, JSON schema validity, or object counts alone).
4. Report structured results per Section 6.

---

## 6. Mandatory Reporting Template

Every completed task report must explicitly state:
1. **Assigned Objective**
2. **Root Cause Diagnosed** (with file/line evidence)
3. **Files Created / Modified**
4. **Capabilities Added / Improved**
5. **Existing Capabilities Preserved**
6. **Before-and-After Comparison** (metrics + visual outputs)
7. **Regression Suite Results**
8. **Verification Tier Breakdown** (clearly distinguishing: *Offline Unit Tests*, *Live Model Backend Tests*, and *Actual Frontend Production UI Workflow*)
9. **Honest Known Limitations** (e.g., `NOT TESTED` environments, network dependencies)
10. **Remaining / Handoff Work**

---

## 7. Autonomous Execution & Escalation Policy

Resolve routine engineering and scientific modeling decisions autonomously. Escalate to the Human Product Owner / Chief Architect **only** for:
- Cross-product architectural conflicts or breaking schema changes,
- Major product scope changes,
- Missing credentials, blocked infrastructure, or budget ceilings,
- Destructive data/schema migrations,
- Genuine unresolved scientific ambiguity in user source material (which in the product itself should surface in the Academic Review Center).

---

## 8. Shared Local Runtime, Port & Worker Isolation (MANDATORY)

Multiple agents work concurrently on this machine while the Human Product Owner tests the live application at `http://localhost:4200` (`ng serve`) and `http://localhost:8000` (`uvicorn app.main:app`) backed by a single `python -m app.worker` and `D:\Project-Agentic\slideshift-backend\local_dev.db`.

1. **Never Hijack Ports `4200` or `8000`**:
   - On Windows, Angular `ng serve` binds IPv6 `[::1]:4200` while binding IPv4 `127.0.0.1:4200` succeeds without `EADDRINUSE` and silently steals browser traffic.
   - Do **NOT** launch static preview servers, `serve_local_slideshift.py`, or secondary `uvicorn` / `ng serve` instances on ports `4200` or `8000`.
2. **Never Attach a Competing `app.worker` to `local_dev.db`**:
   - Any background `Worker` started from a secondary worktree or QA folder against `local_dev.db` will steal live Video and Slides jobs and run stale code.
   - Automated QA harnesses must either test against the existing live stack (`localhost:4200` + `localhost:8000`) **or** bind an ephemeral port (`0` / `18000+`) with a completely isolated temporary `SLIDESHIFT_DATABASE_URL` and `DATA_DIR`.
