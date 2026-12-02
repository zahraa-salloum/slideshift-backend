# Architecture

The Angular wizard and FastAPI worker select a product and record effective settings. Shared source ingestion provides source pages, text, original figures and equation regions. PDF to Slides resolves academic settings, recovers figures, verifies academic material, plans page splits, attaches visual assets, renders code owned templates, and exports through native and universal PowerPoint profiles. Educational Video and Interactive Lecture have their own assembly, UI and export paths.

## PDF to Slides visual handoff, version 1

The existing deck visual planner accepts a root object with schema_version set to 1 and a visuals array. The grounded comparison mode uses records with slide, mode set to comparison, and exactly two sides. Each side has label, value and evidence. Evidence is a verbatim excerpt of the cited slide, and both the label and value must occur together in that excerpt. Spelling, signs, superscripts and units are significant. Gemini owns the proposal. Code validates the schema, source anchoring, visual mode and allowed categories, renders the approved comparison with the selected theme, places it on its slide, and records disposition. There are no model supplied colours, coordinates or markup. An existing original figure is retained. Legacy annotate and image proposals retain their current interface. Snapshot actual model responses on synthetic fixtures to monitor compatibility.
## PDF to Slides scientific diagrams and teaching plan

The teaching planner and scientific audit run for academic PDF slides regardless of whether a page is split. Smart Auto and Custom visuals use the same source grounded scientific planner under Source Only, Smart Academic and Deep Scientific verification. Custom limits the diagram families to the selected categories. Source figures are preserved. Source Only Visuals and No New Visuals retain source assets and skip the scientific generation step.

Gemini can refine the concept and teaching purpose. The typed plan holds the source passages, entities, values and directions. SlideShift draws the SVG from that plan, checks the result, and saves audited assets in a derived deck. Unstated arrows, reference values, and equations are omitted. A prose repair receives the original source again and asks Gemini for a fresh teaching explanation while retaining the scientific facts.
