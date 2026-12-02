# SlideShift PDF to Slides release report

## Release decision

**Hold the release.** The live application produces and exports decks. The C1 to C4 benchmark still shows gaps in source coverage and in how often the diagrams explain the lesson at presentation size. The reported C3 visuals and the C1 PowerPoint overlap have targeted fixes and a reopened comparison deck.

## Assigned objective

Produce beginner-friendly, editable presentations from course PDFs. Keep essential source facts, figures, and mathematical meaning. Use the C1 lecture deck as the visual standard across subjects, including large explanatory figures, a clear sequence, a course header and title, readable calculations, and references. Use C1 to C4 as standing benchmarks and Atoms as a separate science example.

## Root causes and changes

| Finding | Root cause | Correction |
| --- | --- | --- |
| C3 showed a powers diagram beside agent use cases. | The legacy notation branch in `pipeline/edu_visuals.py` could match individual words such as “base,” “power,” or “index,” then attach a fixed exponent example regardless of subject. | The academic PDF path skips the generic notation fallback. The existing formula renderer and audited scientific diagrams remain available. |
| A tiny panel repeated the RL and LLM comparison. | The legacy comparison branch in `pipeline/edu_visuals.py` divided source lines in half and rasterized them as an extra graphic. The slide already had readable, editable columns. | The academic path skips legacy text comparison images. The layout check measures optional educational illustrations in the actual page and removes them when they fall below 340 pixels wide or 120 pixels high on the 1280 by 720 stage. Original figures retain the standard checks. |
| The C1 attention equation overlapped its explanation after export. | `pipeline/pptx_export.py` reflowed text before and after a displayed equation as one paragraph while drawing its native equation in a separate PowerPoint object. | Display fractions in list items use their own line. The exporter preserves the measured positions of the surrounding editable text and the native fraction. |
| PowerPoint repeated repaired slides and shifted numbering. | The independent repair loop appended new records for the same slide. Export read every record although all of them pointed to the same HTML. | Store a single visible revision per PDF slide. Preview, export and notes select the current rendered revision for older runs. |
| C4 ReAct clipped the final stage. | The generated process and the original loop illustrated the same four labels in competing containers. The browser preview passed before PowerPoint reflowed them. | When the presentation items match the labels of the original drawing, keep that figure and place the editable explanations beside it. The exact ReAct slide reopened with one complete diagram. |
| Lecture introductions and support for rewritten claims varied. | The chapter intro depended on extracted teaching excerpts. The review also needed to distinguish verbatim text from paraphrases backed by an exact source quote. | The evaluation candidate added source-backed orientation, a source-quote review path, and a bounded coverage repair. The additional live experiments did not establish a stable source coverage improvement across all chapters. |

## Files and regression protection

- PDF illustration and rendering work spans `pipeline/edu_visuals.py`, `pipeline/visual_progress.py`, `pipeline/checks/layout.py`, `pipeline/checks/__init__.py`, `pipeline/pipeline.py`, `pipeline/render.py`, and `pipeline/pptx_export.py`.
- The prior opening and academic reference work spans `pipeline/academic_diagrams.py`, `pipeline/academic_verify.py`, `pipeline/export.py`, `pipeline/knobs.py`, `pipeline/split.py`, `app/services/editor_service.py` and `app/services/run_settings.py`. The candidate also evaluated `pipeline/pedagogical_planner.py`, `pipeline/board_math.py`, and `pipeline/checks/text_source.py`.
- The PDF wizard describes the PDF presentation workflow in `ai-step.html`. The editor identifies the generated cover in `editor-page.html`.
- The regression cases cover irrelevant generated graphics, optional illustrations reduced to thumbnails, source figure preservation, works with scans and equations, editable lists and conclusions, and native and universal export. Separate shared-math, Video API, and Interactive Lecture tests ran offline. No video implementation was edited.
- The C1 to C4 file pair registry and acceptance criteria are in `PDF_TO_SLIDES_BENCHMARK.md`. The failure history is in `../FAILURE_MATRIX.md`.

## Live benchmark against the previous application state

All decks below were generated in an isolated copy of the product with Gemini. The test used Concept Explainer, General audience, Smart Auto visuals, Visual Rich density, Smart Academic, and native PowerPoint with speaker notes. Public reference leads from the local catalog were available. External evidence search and paid raster illustration were disabled for these runs. The local reference decks were used for visual comparison.

| Chapter | Slides before / candidate | Required source findings before / candidate | Candidate estimates | Release finding |
| --- | ---: | ---: | ---: | --- |
| C1, Introduction to GenAI | 27 / 34 | 1 / 3 | $0.078666, 128 s | Context, positional encoding, and encoder representations still need coverage. The exact equation overlap was corrected in the replay. |
| C2, Large Language Models | 41 / 49 | 6 / 5 | $0.092420, 140 s | A diagram shows the LLM pipeline. Scope, distinctions, or examples still need attention on pages 1, 4, 7 and 9. The objective slide was sparse. |
| C3, Introduction to Agents | 31 / 38 | 2 / 3 | $0.084166, 121 s | The original feedback loop and editable comparisons were useful. The two reported generated graphics failed the visual standard. |
| C4, Agent Personas and Thinking Mechanisms | 38 / 35 | 1 / 7 | $0.075908, 173 s | Several topics still need stronger coverage and clearer demonstrations of how a strategy changes the agent’s behavior. |

Visual samples were inspected after PowerPoint reopened them. The C1 reference dedicates slides to named stages, worked examples, and diagrams that let the learner follow the changing input. The candidate gave useful examples on some slides and left other topics in summaries, cards, or tables. Slide count and file validity are recorded separately from teaching quality.

## Integrated wizard pass

Each source was uploaded through the real wizard against the active checkout. Every native PowerPoint reopened. The actual C1 and C2 downloads were made before the fix for duplicate repair records. Embed counts reflect visible generated illustrations. Original diagrams are counted separately in the visual review.

| Chapter | Unique slides | Source findings | New illustrations shown | Export slides with reference links | Estimated cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| C1 | 29 | 4 | 4 | 20 | $0.086986 |
| C2 | 42 | 3 | 1 | 10 | $0.106232 |
| C3 | 31 | 2 | 2 | 0 | $0.066384 |
| C4 | 38 | 6 | 0 | 9 | $0.063479 |

The C3 wizard run above preceded the expanded C2 to C4 reference catalog. The current catalog and notes have separate regression coverage. The source coverage findings kept all four runs in review. C1 retained editable equations on five pages. C3 rendered the fixed workflow and an evaluator’s explicit sequence at legible size. The visual pilot scored eight concept checkpoints against the references and found four missing explanatory figures. See [the visual benchmark](PDF_TO_SLIDES_VISUAL_BENCHMARK.md) for the score and the lesson changes for each checkpoint.

## Verification tiers

| Tier | Evidence |
| --- | --- |
| Offline and backend tests | 102 passed for the second-pass candidate. 144 passed in the active checkout for the initial visual and equation changes. A later 134-test pass covered the integrated editor, single-revision export, source diagrams, academic references, and neighboring products. The suites overlap. |
| Live backend and editor | The four candidate decks finished, opened in the Angular editor, downloaded as PowerPoint and reopened locally. All four reported review findings. |
| Complete Angular workflow | The rebuilt frontend was used to upload C1 and C3, choose options, start generation, open the editor, download native PowerPoint and reopen it. Each run delivered 37 slides with three source findings. New project setup used an isolated QA account and course. |
| Exact defect replay | The C1 attention slide and three C3 slides were rebuilt from saved results without a model call. The native and universal PowerPoints both passed package checks and reopened. The native visual inspection confirmed the equation positions and removal of both legacy C3 graphics. The C1 caption and C4 ReAct slide also reopened after targeted fixes. The C1 and C2 baseline downloads validated and reopened using their correct native profile. An export replay produced 29 unique C1 pages and 42 unique C2 pages with exactly one note per page. |
| Public website | Release acceptance remains open. Verification used the product’s rebuilt Angular frontend on a local isolated server. |

The C3 wizard run (`C3-9bdbc414`) contained neither of the reported graphics. It kept two original figures and used editable layouts. Its planner produced zero new illustrations. A focused planner replay returned an arrow label that read backwards in a forward flow, and the revised guard rejected that case. The deterministic path drew three candidate sequences from explicit arrows in the source. One rendered at 1000 by 180 pixels, passed layout and reopened in PowerPoint. Two were omitted at the size gate. Model cost for that deterministic replay was zero.

The initial and integrated runs, including the focused illustration checks, consumed an estimated **$1.100241** of the authorized $2 benchmark budget. The Atoms run was separate. The visual scoring pass used the local files and incurred no model cost.

## Atoms deliverable

The source-reviewed Atoms reference is an 18-slide editable PowerPoint. It includes labelled atomic and isotope diagrams, Rutherford’s experiment, worked steps, and public references in notes. It was built with the SlideShift exporter and reopened in PowerPoint. The separate live SlideShift output had 13 slides, eight review flags in the editor, and unresolved coverage. Its estimated model cost was $0.032149. The reference is the expected visual and teaching standard for this science case.

## Open acceptance checks

- Teach the outstanding source points and verify the resulting slides against original pages. A public reference lead and source support are reported separately from independent verification of the entire claim.
- Match the benchmark’s illustration depth across abstractions, scientific mechanisms, and worked examples. Compare whole decks after the final code is selected.
- Run the full user-facing workflow and re-open both relevant PowerPoint profiles for every benchmark. Repeat the separate science and scanned-document cases before publishing a website link.

## Text-only illustration follow-up

**Objective.** Generate explanatory diagrams from PDF text and retain them in the resulting PowerPoint. The reference decks remain local benchmark materials.

**Root cause and code.** `pipeline/visual_progress.py` used whole source elements as numbered lines. The prompt and the verifier could truncate the same element differently, and a rejected visual plan could block the focused retry. Identical bounded excerpts now serve both steps. The planner can draw a stated input-to-output transformation without asking an image provider. It also accepts source-backed parallel paths or two inputs to a common process. Compact chain geometry works in a side column. A chain that implies one additive operand is the result of another is rejected. Original figure preservation and the PDF visual settings retain regression coverage.

**Proof.** A locally generated PDF contained no image objects. The normal ingestion, illustration, render and export code created one Transformer flow diagram. PowerPoint reopened it, and the figure rendered at presentation size. The offline input-only test used no model calls. In the first live C1 run `886dc169fae9`, three diagrams were removed at about 100 pixels high. The exact authored slides were replayed after the geometry fix. Two supported figures, Transformer input and output and decoder probabilities, fit at about 151 pixels high and reopened. One proposed arrow for positional encoding was rejected after visual review.

**Verification.** The active backend passed 86 tests across PDF teaching mechanisms, academic visuals, layouts, native PowerPoint, and the wizard, including the numbered procedure fallback. The first live C1 wizard run produced 31 slides, indicated four source gaps, reopened in PowerPoint, and cost an estimated $0.078595. Replaying the affected slides incurred no model cost. A later run from the active checkout, `6f8faa4b7b37`, produced 33 slides with five rendered supplementary diagrams, including weighted values, parallel attention paths, and decoder probabilities. It reopened locally and had three source coverage findings. Estimated cost was $0.080011.

C4 run `4009cf7a673f` produced 37 slides and no new illustrations through the full wizard. The source declared a four-step Tree of Thoughts procedure. The subsequent fallback drew those exact ordered stages from the saved source text. The targeted slide passed layout and reopened with its diagram at zero model cost. This targeted replay shows the sequence of stages. An example showing how candidate paths branch and get evaluated remains open. The C4 wizard run had eight source findings and cost an estimated $0.072224. Estimated C1 to C4 benchmark spend across recorded runs is $1.331071 of the authorized $2 cap.

**Open quality checks.** The text-only probe verifies the input-to-output teaching pattern. The C1 matrix diagram should show the value matrix joining after the query and key calculation. The C4 numbered procedure still needs a richer worked tree. A complete wizard test of the final numbered-procedure fallback, companion pages, and broader benchmark visual coverage remain open.

## Source image retention and evidence status follow-up

The archived C1 Transformer figure was 220 × 123 px after text and layout competed for vertical room. An unclassified source figure could also be omitted from the presentation when the authored spec did not list its ID. PDF slide rendering now restores eligible originals and measures a larger layout that keeps the explanation intact. On replay, C1 increased to 612 × 342 px and C3 kept its original 556 × 283 px figure. Both export profiles carried the original image pixels. Native exports reopened in PowerPoint. A separate full C0 export retained the original agentic loop on slide 14.

The C0 Academic Review reported 15 unverified items and zero pending correction decisions. Legacy review data displayed the informational items with a pending badge. The report now uses that badge for actual proposals, excludes verbal equations, and adds original PDF page evidence for supported claims. The offline C0 replay had six source-supported and twelve unresolved claims. In Smart Academic, unresolved factual claims can now be checked against published excerpts when retrieval is enabled. Simulated retrieval verified that a fabricated quote does not establish support. The existing C0 project was read only during replay.
