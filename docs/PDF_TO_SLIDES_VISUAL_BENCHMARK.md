# PDF to Slides visual benchmark

Compare the visual teaching role against the owner’s reference decks. Match each checkpoint by concept and learner question. Use the original PDF for factual decisions. Where the reference uses an additional analogy, an equivalent source-supported example can earn full credit.

## Scoring rubric

Each checkpoint earns up to eight points. Inspect the reopened PowerPoint at presentation size. Score the illustration and its placement. The release report tracks completeness of the slide’s prose separately.

| Dimension | 0 | 1 | 2 |
| --- | --- | --- | --- |
| Concept | The explanatory image is absent or off topic. | The image covers an adjacent concept or one part of the teaching goal. | The image addresses the same teaching goal as the reference. |
| Explanation | A student sees decoration or repeated text only. | A student can trace one part of the concept. | A student can follow the mechanism, example, or comparison through to the intended result. |
| Source accuracy | The image is absent or contains a material error. | The main idea agrees with the source, with ambiguity, missing relationships, or a conflicting companion graphic. | The labelled entities, relationships, and values in the image match the source. |
| Presentation readability | The image is absent, clipped, or illegible at normal size. | The main relationship is visible, with small labels or competing content. | The image and its labels are clearly readable without zoom or overlap. |

Missing explanatory artwork receives zero on all four dimensions. Icon bullets can support the reading order. Use perceptual similarity only as a separate fidelity check when preserving the same original figure or crop. Any factual reversal, misleading relationship, or material overlap stays open even when the score elsewhere improves.

## First scored review

December 2, 2026. The table uses eight fixed checkpoints, two per chapter. Page numbers refer to the matching reference PDF and the PDF rendered from the downloaded PowerPoint. The exported C1 and C2 snapshots predate the repair deduplication change. The four numbers are concept, explanation, accuracy, and readability. This is a manual pilot by one reviewer. Repeat the same checkpoints after changes and record any disagreement from a second reviewer.

| Chapter and teaching moment | Reference page | Export page | Score | Observation and lesson change |
| --- | ---: | ---: | --- | --- |
| C1, generator and discriminator | 29 | 8 | 0, 0, 0, 0 = **0/8** | Page 8 explains roles in text. Page 10 later shows a training sequence; the earlier role explanation still needs a visual that traces noise into a generated sample and shows where real and fake samples enter the discriminator. Use that visual before the training sequence. |
| C1, Transformer input and output | 67 | 18 | 1, 1, 2, 1 = **5/8** | The source encoder and decoder figure is useful for the next level. Introduce one concrete input and output first, then expand into the existing architecture figure. Give the source figure more room when showing its internals. |
| C2, routing tokens to experts | 74 | 19 | 0, 0, 0, 0 = **0/8** | The router, selected experts, and weighted merge appear in prose. Show a token reaching a router, taking selected paths, and combining outputs. Keep the dense-versus-sparse comparison next to it only if both fit. |
| C2, context window | 109 | 23 | 0, 0, 0, 0 = **0/8** | Pages 23–27 describe the capacity, position methods, and windowing. A token strip with a highlighted window can make visible what the model can attend to and what changes when the window moves. Teach the capacity first and distinguish it from position encoding on subsequent slides. |
| C3, interaction and feedback in RL | 32 | 10 | 1, 1, 2, 1 = **5/8** | The original schematic correctly shows action going out and state and reward returning. It is small under a table and leaves out the reference’s concrete walkthrough. Keep the source diagram and use one source-supported state, action, and reward instance in an adjacent lesson beat. |
| C3, fixed workflow and self-directed agent | 42 | 14 | 1, 1, 2, 2 = **6/8** | The source-backed classify, retrieve, generate strip makes the fixed order visible. It covers one side of the comparison. Follow with the agent’s observation and decision loop using the same goal. |
| C4, choosing among branches | 47 | 21 | 0, 0, 0, 0 = **0/8** | Pages 20–21 describe search in words. Show the same starting problem splitting into candidate steps, then highlight a chosen branch and where a branch can be revisited. |
| C4, reason, act, observe and adjust | 56 | 23 | 2, 1, 1, 1 = **5/8** | The original labelled loop survives. A second three-step graphic competes for space and obscures part of the explanation in PowerPoint. Give the original loop the visual space. Show the source’s shopping example beside it if it fits, or immediately afterward as a walkthrough. |

**Pilot result: 21/64.** Four checkpoints have no explanatory image. The strongest generated example was C3’s fixed workflow. A usable benchmark measures the visual explanation at the planned teaching moment and catches cases where an otherwise correct source figure is too small or crowded.

## Use the benchmark during planning

Store each checkpoint’s learner question, supporting source passage, intended figure, and expected placement before generation. Use the reference as lab evidence. Send the authorized source to the model and keep the reference pairs local. Evaluate both the intended visual and its surrounding lesson, including whether a companion slide belongs before an explanation, after a definition, or ahead of a calculation. Reopen the export and compare the same checkpoints with the same rubric. Score new subjects using the same criteria and add unseen academic examples before release.
