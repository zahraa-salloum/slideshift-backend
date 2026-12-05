# Decision log

## 2026-12-01, product ownership and acceptance

The product owner assigned PDF to Slides to Codex and Gemini and Educational Video to Claude. The existing successful behavior is the regression floor. Shared changes require impact assessment across product consumers. Real browser and live model evidence is required for release acceptance.

## 2026-12-01, source grounded visual handoff

PDF to Slides uses the existing visual planner endpoint for version 1 source grounded comparison proposals. The renderer applies the locked theme and preserves equation crops and original figures. Free form illustration prompts are outside this mode. Do not extend semantic formats without showing before and after output and testing existing consumers.

## 2026-12-01, first time learner teaching plan for PDF to Slides

Enhanced PDF slides share one teaching plan across splitting, illustrations, and authoring. Each usable teaching beat includes a verbatim source excerpt, a learner question, and the explanatory move. Split planning can give a difficult transition its own slide while the existing line and figure coverage checks still apply. A version 1 mechanism proposal adds three or four nodes in a chain, branch, or merge. Each arrow needs ordered source evidence on its slide. SlideShift owns the geometry, labels, and theme. The progressive planner reviews selected slides in batches and publishes assets in a derived deck. It honors visual density, custom categories, and the existing image provider limits. Neither Educational Video nor Interactive Lecture uses this path.

Live C1 exposed a case where the visual model proposed no supported diagrams and a fit split detached a formula from its introduction. A stated weighted sum and an explicitly numbered split, parallel operation, and merge can now use programmatic diagrams. The splitter keeps an equation with the line introducing it. A native timeline or process takes the place of its companion generated diagram when both depict the same family. Original figures remain eligible for display. The shared math renderer keeps named operators, indexed terms, radicals, and nested exponents in MathML.

## 2026-12-01, lecture cover and principal illustrations

PDF to Slides reserves the opening slide for a course or subject header and the project title. Source slides remain in the lesson, and source page mapping follows their new slide numbers. Generated companion graphics yield to original figures. A figureless slide can receive a topic-specific explanatory diagram when its source states the relationship being drawn. Reviewed topic references are linked in Academic Review and in the exported notes. A reference lead does not change a claim's verification status.

## 2026-12-02, evidence and legibility for generated PDF diagrams

A keyword or title can suggest what to inspect. Each generated illustration selected by the academic PDF path needs source-backed subject matter. That path excludes the legacy comparison and notation posters. Browser measurements let the slide omit a squeezed optional illustration while preserving the source figures and accompanying explanation. In PowerPoint, text fragments on either side of a display equation keep their own positions. Test both export profiles and reopen the presentation for visual inspection.

SlideShift can also draw an explicitly written source sequence directly. The allowed directions come from the source arrows. A focused visual-planning pass can revisit an empty model plan, and a deterministic check rejects inverse dependency labels in a forward flow diagram before independent review.

## 2026-12-02, illustration recovery from text-only PDFs

The PDF diagram planner numbers the same bounded source passages it verifies. A focused retry runs when the initial plan yields no usable mechanism. The schema supports parallel paths that rejoin and two distinct inputs to a process, with evidence for every arrow. A direct transformation stated in prose can produce an input, system, and output figure without an image provider. A declared procedure can also be drawn when all three or four numbered steps appear in source order. Linear diagrams use a compact aspect ratio so each stage stays legible beside an explanation. Keep the existing size check and draw addition as a merge with a named result.

## 2026-12-02, preserving source figures and reporting evidence

PDF export retains teaching figures on their owning slide even when the draft omits an unclassified image. The same eligibility rules apply throughout the PDF slide verification levels. Compare any larger layout candidate by measuring the original figure in the browser and checking the slide content and layout. Persist the selected placement so editor and export use it. Preserve the user’s own placement and sizing choices.

Use the mapped original PDF page for positive source evidence. A semantic source match requires a quoted excerpt found on that page and compatible numbers. Scholarly lookup for unresolved claims runs within the existing query allowance if the project enables it. The lookup sends short search terms to the configured scholarly indexes and may send the resulting abstracts to the run’s reviewer. A reference title alone remains a lead. Approval is only pending when the report proposes a correction.

## 2026-12-02, accurate PDF delivery status

A failed final slide check blocks the PDF delivery gate regardless of its weighted score. The report preserves the score and names the slide that needs work. When individual slides pass and a deck-level audit still requires review, the PDF worker sets the project to Needs review. The run and available exports remain accessible for inspection.

## 2026-12-02, biology videos and diagram tours (Educational Video)

A chapter whose subject profile is medicine or biology turns off the costly visual calls (director, storyboard, critic, AI and online pictures) and keeps at most two explanations, except in a diagram tour. A slide whose diagram cannot be cut out becomes its own figure. When the page is simple (lines, boxes and labels; no photos or many curves), code redraws it and builds it up part by part. Otherwise the slide picture is shown. In both cases the part the voice names is boxed (pipeline/video_subject.py). Each tour beat's scene objective names the part it introduces, so the scene check no longer joins or drops beats that cite the slide's single claim. A lesson plan left with no section to narrate is rewritten by code from the slides rather than stopping the video. lesson.py rewrites a figure section that names a figure absent from the slide into the slide's own words; the user assigned this change. Shared checks: check_script gained an optional max_explanations, whose default is unchanged. Cost on the seizure deck fell from $0.015 to $0.003 per chapter.

## 2026-12-03, opening for interactive videos

The API adds the opening when it serves a saved interactive player or an HTML download. It reuses an embedded picture actually placed in the first scene. An atom recognized by the existing illustration selector gets a decorative moving atom if the scene has no suitable picture. Keep playback, keyboard access, and reduced motion. No generation job is needed.

## 2026-12-03, sharp and relevant opening artwork

Check the decoded image dimensions before using an opening scene image as cover art. When the chapter has no usable image, use a related vector selected from the existing illustration vocabulary or keep the title alone. The desktop Video page gives the interactive player its actual viewport so the player applies just one scaling transform.

## 2026-12-04, a targeted test caught a broken contract

Video chapters were made one after another (14.7 minutes for the three backprop parts), so chapters were made at once, each thread opening its own browser because a Playwright browser serves only the thread that opened it. That broke a contract of the chapter maker: the browser the caller passes in is the one used. The full suite caught it before the push. Five tests failed: four in `tests/pipeline/test_video.py` (a wrong stage colour and a blank frame no longer failed the chapter, because a real browser replaced the test's fake one, and a run with no browser still produced an MP4) and one in `tests/pipeline/test_video_subject.py` (chapter order assumed). Decision: chapters run at once only when the run has its own working browser. A browser given by the caller, or none, is kept and chapters run one at a time. After the fix the same five pass, the 29 tests of the maths video, video plan and evaluation fixes pass, and real runs keep the speed up because the worker owns its browser. Failure matrix row 467.

## 2026-12-04 PDF to Slides source review

PDF to Slides offers the uploaded file alone by default and teaching aids as
an opt in. Illustration density is independent of the verification level.
The editor shows recorded claim evidence beside the slide and opens the
academic review queue on pending decisions. Outside scholarly lookup runs
only when requested and results remain related leads until supported.

## 2026-12-04 PDF title pages

Identify the document cover and section dividers on the original PDF pages after
text recovery. Protect compact title pages from splitting and exclude their
output slide numbers from content visual generation. The title layout can add a
theme colored icon or a decorative waveform when illustrations are enabled.
The waveform has no axes, values or clinical meaning.
