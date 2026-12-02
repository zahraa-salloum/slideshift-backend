# Educational intelligence for SlideShift (research branch)

Branch `razan-edu-intel`. Read [REPORT.md](REPORT.md) for the findings and results, and
[INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md) for what Codex can adopt. Nothing in `pipeline/`, `app/` or the
frontend was changed.

```
assessment/audit.py            Phase 1: measurable audit of saved video runs (read only)
director/plan.py               Phase 2: universal educational director (plan schema, checks, chooser, beats)
scene_spec/registry.py         Phase 3: 23 visual primitives, operations, validator (design rule enforced)
prototypes/                    Phase 4: compose.js runtime, 25 specs, gallery (index.html), shots/
prompts/library.py             Phase 5: ten modular prompts with response schemas
prompts/visual_schema.py       the strict schema for prompt 5 (added after the first held-out run)
quality/checks.py              Phase 8: deterministic quality checks with reasons and fixes
evaluation/before_after.py     Phase 9: same checks on old chapters and new specs
evaluation/compare_frames.py   before and after images (old player frame beside the prototype)
evaluation/heldout.py          Phase 9: the prompt chain on unseen decks
tests/test_edu_intel.py        48 tests, no model calls
```

Run (from the worktree root, with the backend's virtual environment):

```
set PYTHONPATH=%CD%
..\slideshift-backend\.venv\Scripts\python.exe -m pytest edu_intel/tests -o addopts=""
..\slideshift-backend\.venv\Scripts\python.exe -m edu_intel.assessment.audit ..\slideshift-backend\data\runs
..\slideshift-backend\.venv\Scripts\python.exe -m edu_intel.evaluation.before_after ..\slideshift-backend\data\runs
..\slideshift-backend\.venv\Scripts\python.exe -m edu_intel.evaluation.heldout          (calls Gemini)
python edu_intel\prototypes\bundle.py   then open edu_intel\prototypes\index.html
```

The saved replies can be replayed offline without running the model. Give the replay a new output folder. The gallery command draws and captures each eligible scene in Edge.

~~~powershell
..\slideshift-backend\.venv\Scripts\python.exe -m edu_intel.evaluation.replay --out 'D:/SlideShift-Video-QA/edu-intel-replay-copy'
..\slideshift-backend\.venv\Scripts\python.exe -m edu_intel.evaluation.gallery 'D:/SlideShift-Video-QA/edu-intel-replay-copy'
~~~
