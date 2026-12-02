# PDF to Slides illustration regression

## Objective and baseline

Restore meaningful visuals on worked examples while preserving academic content, source equations, and both export profiles. The previous accepted illustration engine is recorded in benchmark_outputs/phase2_final/baseline_v2_4_1. Its edu_visuals.py matched the implementation before the eligibility fix. The saved e1d9c2fdeaae preview used the mock model and Source only, which intentionally suppressed new visual generation.

## Root cause and affected stages

A worked_stage exclusion in pipeline/pipeline.py and pipeline/visual_progress.py prevented eligible worked slides from reaching the existing visual attachment and progressive planning. This happened before an asset could be generated, persisted or exported, and applies even with Smart Auto. After restoring eligibility, the legacy "difference between" heuristic was observed attaching generic Concept A and Concept B content ahead of the evidence bound proposal. That fallback is now skipped for worked calculations while the existing specialist visuals are retained.

Gemini's version 1 comparison proposal contains two labels, values, and exact source excerpts. The integration validates source wording and numeric boundaries, rejects unsupported versions and excluded categories, writes a themed SVG to the deck assets, places it in the existing slide render path, and records the disposition. Source equations are not used as schematics. Original figures are retained.

## Paired offline result

Runs ed4a1eb7b1f5 and 9a7754d66f20 used the same Electric Potential page, Classic template, theme, font, Smart Auto, and captured version 1 proposal. The before run reproduced the old exclusion. Zero worked slides were eligible before. The after run considered slides 1 and 4 and attached one comparison to slide 1 with the source speeds. The original equation files matched by SHA-256. The four slide sequence and the final answer were preserved. Both updated PowerPoint profiles reopened in PowerPoint.

Evidence is in D:/SlideShift-Video-QA/pdf-to-slides/illustration-final. The before and after image shows the same setup slide at the same scale. This is a deterministic test, and the visual specification was injected locally.

## Live browser evaluation

The approved live browser harness and results are separate from the paired offline replay. The initial flow fixture failed input preflight retrospectively. Its PDF contained only the title because the fixture's text box did not fit, so its generated exports cannot serve as a mathematics result. The harness now round trips fixture text before upload. The recorded live flow output added unsupported introductory content and the app still reported success. This is an unresolved quality gate defect distinct from fixture validity.

| Holdout | Frontend and reopen evidence | Quality decision |
| --- | --- | --- |
| Flow calculation | 04bcd070a5ad reached both export downloads and PowerPoint. The original fixture contained only a title. | Exclude this input from equation acceptance. The unsupported prose and success label expose a source fidelity gap. |
| Resistor schematic | 7c55585a31ea passed the figure check with s1f1 selected. The editor wait of 210 seconds elapsed and the backend finished afterward. | Both profiles downloaded from the actual editor on retry and reopened with the source loop, 6 V and 3 ohms. The initial editor wait still failed. |
| Spring graph | c6196c3fc94b reached both downloads. Both reopened decks omitted the graph and duplicated the slide. | Independent review reported a critical omission. The after fix replay restored the graph in both profiles. The bottom axis title is outside the source crop. |
| Temperature scan | d30e0b8e9d75 reached both downloads. Its native output contains 20, 35 and 15 degrees Celsius, plus an added introduction. | The Windows QA launcher restarted its server in an OCR child process and failed to bind the occupied port. The live output used the page image, and the local OCR evidence is separate. |

### Corrected flow fixture

Run 3351ba76f4e8 used the original flow example with its full text layer. The real wizard and both reopened export profiles preserved the inlet and outlet facts, reasoning and final change of minus 4 m/s. The visual still duplicated the text in a generic hub. The title inside the hub was clipped, and two unit labels wrapped across lines. The cause was an unsplit marked exercise having no `worked_stage`, which meant it still qualified for the generic hub. Both visual planners now recognize a standalone solution marker followed by an equation. Existing specialist visuals can still supply meaningful content. The generic hub and ambiguous comparison are skipped, and the versioned comparison is validated when the planner chooses it.

The same corrected PDF was submitted again through the editor after the fix. Run 7baf0fcca15e recorded one successful version 1 comparison, two exact source excerpts and zero rejections. Both actual downloads reopened with readable inlet 12 m/s and outlet 8 m/s labels, the calculation and minus 4 m/s. Both had one slide. The source check still warned that the literal section heading SOLUTION was missing. The local before and after image compares the actual native downloads and shows the generic hub replaced by the grounded comparison. Backend time on the corrected fixture was 22.11 seconds before and 20.47 seconds after. These are one sample each.

The complete approved test used 38 Gemini requests and recorded 37 usage responses. The cumulative estimated usage was USD 0.0341943 across four synthetic holdouts and the flow retries. One request failed without recorded usage. This is a QA ledger estimate and excludes costs with no provider usage response.

### Spring graph root cause and replay

PyMuPDF extracted and persisted s1f1. Academic and visual planning preserved the asset and Gemini included it in the proposed slide. The PDF enhancement template's duplicate filter then removed unclassified drawings whose labels overlapped the text beside an equation. Those same removals were exempt from the figure check. Agreement on the force and extension values did not preserve the graph. Keep unclassified scientific drawings in PDF enhancement even when the slide has an equation or native table. Existing narrow decorative rule removal and classified calculation and table paths are retained.

The focused test reproduced zero selected figures before the change. Offline replay used the actual stored Gemini response and crop. It rendered one slide, with one graph image and the same stiffness result of 200 N/m in each reopened PowerPoint profile. The before and after render confirms that the trend, two data labels and vertical axis title are legible. The horizontal label Extension (cm) is present in the PDF text layer outside the graph crop and was omitted by the saved slide plan. Cropping and text fidelity need separate acceptance coverage.

The initial spring run's repair status said reverted_regression. `_repair_one` called `_process_slide` before comparing candidate checks. `_store_result` appended the candidate and advanced progress. A rejected result therefore remained in the exported deck and the count was two slides from one selected slide. This issue remains open.

The QA launcher now guards Windows child startup, and a separate local OCR replay reached the picture page reader and recovered all temperatures. For this scan, local OCR joined adjacent words in some lines. Full live OCR and export quality remain open.

## Regression checks and release gate

All 108 tests in the targeted backend suite passed. It includes the versioned handoff, source graph suppression, worked examples, equation integrity, both export paths, wizard integration, and adjacent lecture and video read paths. Renders use SlideShift's own exporter and the installed PowerPoint. Universal export compatibility was exercised in PowerPoint. Other viewers remain unverified.

The release gate remains open. This controlled comparison verifies the illustration fixes and preserved equations on their test cases. The final live flow case verifies the version 1 handoff for one unsplit exercise. Broader examples remain open. Further gates are axis labels in source crops, rollback of rejected independent repairs, source fidelity flags, scan quality, and timeliness of the editor. Do not advance another phase until the holdouts cover all target cases through the live frontend.

## Files and evidence

Code changes for this investigation are in `pipeline/pipeline.py`, `pipeline/visual_progress.py`, `pipeline/edu_visuals.py`, `pipeline/split.py`, and `tests/pipeline/test_visual_handoff.py`. `FAILURE_MATRIX.md` records the observed failures. `AGENTS.md`, `GEMINI.md`, `CLAUDE.md` and the governance pages in `docs` define ownership and the required acceptance process. The live response traces, matching before and after image, and PowerPoint files are under `D:/SlideShift-Video-QA/academic-verification/pdf-visual-live-f0948755`. The paired offline Electric Potential results are under `D:/SlideShift-Video-QA/pdf-to-slides/illustration-final`.


## Biopotential teaching repair

The previous 57-page project supplied the baseline and the core concepts from its membrane and ion movement pages. Live Gemini authored a two-slide demonstration from generic scientific briefs. The code used the real PDF enhancement prompt and check pipeline, with the already generated membrane image stored locally. The first model layout clipped its hub. A later figure-only response fell back to original prose and the new teaching check requested a rewrite. Gemini repaired the slide into four teaching points. Both final slides passed layout and source checks, and both PowerPoint profiles reopened. Evidence is under D:/SlideShift-Video-QA/pdf-to-slides/biopotential-mini-lecture-verified. The full deck has not been rerun through the frontend. Tests passed across the targeted 109-case suite. Two supplemental circuit notation assertions already fail on HEAD and still fail on the working tree. The only shared math change here corrected an indentation error that prevented imports.

## Source-only visual integration on Biopotential

The PDF to Slides wizard now uses the audited scientific visual module for source-backed membrane polarity under Smart Auto Visuals and Source-Only Verification. It retains source figures and does not add a competing legacy diagram when a membrane source already has an instructional figure. An optional model refinement cannot change a governing formula. The validator reads SVG text and geometry, accepts required labels that wrap, and rejects missing diagrams and vectors with absent or conflicting geometry. Generated assets are isolated in the run deck.

Live browser QA used two actual Biopotential pages. Initial run a79125db1b1f exported both profiles, but an excerpt-specific ingestion behavior treated the repeated backgrounds as pictures. The two-page fixture did not meet the existing three-page minimum for detecting repeated backgrounds. Run dbfc6b3c0e70 selected the same two pages in a three-page local file with a duplicate page for background recognition. The real Angular wizard persisted smart_auto, source_only and external_evidence_retrieval false. Slide 1 received an audited membrane illustration containing the relative polarity on both sides. Both native and universal files reopened in PowerPoint with two slides. The backend reported 25.48 seconds for the accepted retry path. Across both attempts the independent localhost ledger recorded 11 Gemini text requests, 10 usage responses and an estimated $0.0181467 in usage.

Delivery classification remains degraded. The source comparison reported a missing passage even though the rewritten slide included the negative anion and salt-forming attraction facts. The next slide also repeated the osmosis statement. The visual test passed and the full lecture has not been rerun. The duplicate source page is a test workaround for short excerpt ingestion and does not resolve that separate issue.

The initial suite ran 56 PDF teaching, visual, wizard and export tests. The neighbouring lesson, video and math suite passed 53 tests. The final visual rerun passed 14 tests. Artifacts are in D:/SlideShift-Video-QA/academic-verification/biopotential-source-visuals-d30a9fe1, including the matched result JSON and both export files.

