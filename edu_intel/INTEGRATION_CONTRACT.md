# Integration contract: educational intelligence → production pipeline

Status: proposal. Nothing in production (`pipeline/`, `app/`, the frontend) has been changed. Everything lives in
`edu_intel/` on branch `razan-edu-intel` and can be reviewed and adopted piece by piece.

## 1. What is offered

| Piece | File | Ready to integrate? |
|---|---|---|
| Scene spec + primitive registry + validator | `scene_spec/registry.py` | Yes: pure Python, no model, 46 tests |
| Educational director (plan schema, checks, chooser, beats) | `director/plan.py` | Yes: emits today's `beat.scene` shape |
| Quality checks (deterministic) | `quality/checks.py` | Yes: scores saved chapters as well as specs |
| Ten modular prompts + schemas | `prompts/library.py`, `prompts/visual_schema.py` | Prompts 1 to 4 and 5, 7, 8 tested on Gemini Flash Lite; 6, 9, 10 written but only 10 exercised |
| Renderer for the spec | `prototypes/runtime/compose.js` | Prototype: standalone SVG, not wired to Papermorph |

## 2. Scene specification (VisualComposition 0.1)

Top level: `version`, `id`, `discipline`, `level`, `title`, `objective`, `source{kind, claims[{id,text}]}`,
`approximations[]`, `model{params, vars, clock}`, `elements[]`, `narration[]`, `timeline[]`, `stack`.

* **Never in a spec**: stage coordinates, pixel sizes, colours, CSS, HTML, SVG. The validator rejects them
  (`design_rule`). Data coordinates are allowed only where a primitive declares them as data (a vector's end in
  its frame, a plot's axis range).
* **Colour** is a semantic role (`a b c d positive negative highlight muted faint ink`); the renderer maps roles
  to the four locked theme colours.
* **Placement** is a region (`main side left right top bottom full`) plus containment (`in`) and container
  layouts (`row column grid ring loop orbit cluster split stack`). Code computes positions.

### Relation to the current `beat.scene`

`director.to_beats()` produces exactly `{title, objective, visual_purpose, transition, claim_ids}` per beat
(`app/schemas/video.py` `VideoScene`), plus an extra `director` block (`move`, `representation`, `primitives`,
`concepts`, `equation`) that the current code ignores. Proposed optional field, if adopted:

```python
class VideoScene(OutModel):
    ...
    composition: dict | None = None   # a VisualComposition 0.1, validated by scene_spec.registry.validate
```

`claim_ids` keep their meaning: approved claims from `video_plan.analyze`. A composition's `source.claims` must be a
subset of the chapter's approved claims; the studio's lock/reject logic (`video_studio.py`) needs no change if a
rejected claim also removes the cues that cite it.

## 3. Primitives (23)

objects: `entity` · boundaries: `container` · connections: `connector` · annotations: `label`, `annotation` ·
movement: `flow`, `particles`, `trajectory` · quantitative: `plot`, `quantity`, `table` · mathematics:
`expression` · space: `frame`, `vector`, `point`, `segment`, `polygon` · structure: `sequence`, `hierarchy`,
`network`, `state_machine`, `array` · comparison: `comparison`.

Required and optional fields per primitive: `registry.PRIMITIVES`. Sub-parts addressable as `element.part`:
sequence items, state ids, network nodes, tree nodes, table rows `r1…`, expression steps `1…`, plot marks,
comparison `left`/`right`.

## 4. Animation operations

`show hide draw highlight set_role step emit stop move run_clock focus unfocus`, each `{cue, op, target|targets,
at, dur, …}`. `at` is seconds after the cue starts. `run_clock {from?, to, over}` maps stage time to model time;
everything bound to the model (plots following the clock, quantities, flow speeds, motion, decay, trajectories)
follows it. Operations marked explanatory (`draw step highlight set_role emit move run_clock focus`) count for the
"meaningful animation" check.

## 5. Narration cues

`{id, text, claims[], levels{beginner, advanced…}, min_seconds?, pause?}`. Timing today: 2.4 words per second,
3 s minimum (`registry.narration_times`). With real TTS, replace the estimate by the clip durations; ops keep
working because they are relative to cue start. Word-level sync (highlight on a spoken word) can map `at` to the
word boundary times the Edge voice already returns.

## 6. Validation requirements (before rendering)

1. `registry.validate(spec)` has no `error`.
2. `quality.checks.score_spec(spec)`: `arithmetic` must pass; any other `fail` goes to prompt 10 (improve) once.
3. Every cue's claims ⊂ the chapter's approved claims (studio rule).
4. Director: `director.check(plan)` has no `error` before scenes are generated.

## 7. Dependencies

Python: `pydantic` (already used). The renderer prototype needs no library. Prompts use `pipeline.llm.call_llm`,
`pipeline.replies.read_object` and `pipeline.video_plan.response_schema` read only.

## 8. Editing capabilities this enables

Because a scene is data, the studio can offer: change a label (edit `text`), swap a representation family
(rerun prompt 5 for one step), retime (edit `at`), switch level (`levels`), lock a scene (unchanged), and show the
validator issues next to the scene before the lecturer accepts it.

## 9. Proposed changes to shared files (not made)

* `app/schemas/video.py`: optional `VideoScene.composition`.
* `pipeline/video_assets/papermorph/`: a `SS_COMPOSE(panel, spec, D)` port of `compose.js` drawing with the
  engine's helpers, beside the existing `SS_SEMANTIC`. The topic modules (`semantic_scenes.series_charge`,
  `bounded_fifo`, `vector_scenes`) can then become specs instead of code.
* `pipeline/video.py`: when a beat has a valid composition, render it instead of the storyboard template.
