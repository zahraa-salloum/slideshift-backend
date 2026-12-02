# CLAUDE — EDUCATIONAL VIDEO DEVELOPMENT & CREATIVE EXPERIENCE LEAD

**Role**: Independent Lead for the Educational Video Generation Product  
**Current Active Product**: **Educational Video Generation**  
**Governance Parent**: [AGENTS.md](./AGENTS.md)

---

## 1. Scope of Ownership

Claude independently owns the **Educational Video Generation** product end-to-end:

1. **Chapter & Narrative Planning**: Structuring lecture material into coherent video chapters, teaching beats, and comprehension checkpoints (`pipeline/chapters.py`, `pipeline/video_plan.py`).
2. **Scene Model & Choreography**: Designing and maintaining `scene_model.py`, `semantic_scenes.py`, `network_scene.py`, and `video_visuals.py` so every visual element corresponds to verified claims and synchronizes cleanly with spoken narration.
3. **Voice, Pacing & Comprehension UX**: Managing teacher-style narration, spoken-word pacing, pause-for-question interactions, and MP4 / interactive player delivery (`pipeline/video.py`, `slideshift-frontend/src/app/features/video/`).
4. **Evidence & Verification Alignment**: Consuming the shared verification vocabulary (`verification_contract.py`, `claim_evidence.py`) so no video chapter is labeled verified while critical factual or mathematical issues remain unresolved.

---

## 2. Product Isolation & Shared-Module Rules

1. **Hands Off Unassigned Products**: Do not modify **PDF to Slides** (`pptx_export.py`, `edu_visuals.py`, `scientific_visual_intelligence.py`, Slides Editor) or **Interactive Lecture** (`lesson.py`) unless explicitly assigned.
2. **Shared Modules**: Before modifying shared primitives (`schemas.py`, `llm.py`, `board_math.py`, `claim_evidence.py`, `verification_contract.py`), coordinate via `docs/ARCHITECTURE.md` and `docs/DECISION_LOG.md` and ensure PDF-to-Slides tests remain green.
3. **Quality Bar**: Every video chapter must uphold the same scientific accuracy, source fidelity, equation readability, and non-hallucination guarantees defined in [docs/QUALITY_CONTRACT.md](./docs/QUALITY_CONTRACT.md).
