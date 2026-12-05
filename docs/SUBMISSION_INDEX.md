# SlideShift submission index

One page for reviewers: what to run, what to look at, and where the evidence stops. EECE 503P/798S, application
path. Updated 4 December 2026.

## Pinned commits

| Repository | Branch | Commit | Role |
| --- | --- | --- | --- |
| [slideshift-backend](https://github.com/zahraa-salloum/slideshift-backend) | main | `968ebcf` | FastAPI service, worker, the generation pipeline, evaluation plan, results and costs |
| [slideshift-frontend](https://github.com/zahraa-salloum/slideshift-frontend) | main | `0be8c40` | Angular interface |
| [slideshift-lab](https://github.com/zahraa-salloum/slideshift-lab) | main | `b6daca3` | Test bench and the lab's first failure matrix and threat model |

A reviewer checks out these three commits and nothing later. The commit after the pinned backend commit only
updates this page with its hash.

The held-out evaluation ([evaluation plan](../EVALUATION_PLAN.md)) ran on backend commit `3ff05e8`, an
ancestor of the pinned commit, with the code frozen for all 27 runs. The pinned commit adds the cost report, the
fixes from the evaluation's error analysis (rows 441 to 443 and 457), PDF to Slides and video changes made after
the evaluation, and `scripts/reproduce.py`.

## Rerun the main claims in one command

No model key and no course PDF is needed. From the backend root, after `uv sync`:

```powershell
.venv\Scripts\python.exe scripts/reproduce.py
```

It runs four checks and prints what the report says beside what your machine gets. Every check is
deterministic (offline fixtures and saved traces), so the tolerance is exact and any difference is printed:

| Check | Report says |
| --- | --- |
| The offline test selection below | 157 passed |
| Failure replay, every model reply cut off (case 9) | 2 passed |
| [RESULTS.md](../evaluation/RESULTS.md) rebuilt from the 27 committed traces in `evaluation/traces` | identical, line by line |
| Security audit of all 121 routes, then the owner's own work | strangers refused, owner's data unchanged, 2 passed |

Result on the development machine, 4 December 2026: all four match. The script ends with exit code 0 when they
all match, so CI or a reviewer can use it as a gate.

## Set up and run

Backend, from the repository root (Windows, Python 3.11, [uv](https://docs.astral.sh/uv/)):

```powershell
uv sync
copy .env.example .env          # add one model key: GEMINI_API_KEY
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
.venv\Scripts\python.exe -m app.worker          # a second window
```

Frontend, from its repository root (Node 24):

```powershell
npm ci
npx ng serve --host localhost --port 4200
```

Open http://localhost:4200, sign in with the seeded demo account (`scripts/seed.py`), upload a PDF and choose
PDF to Slides, Interactive Lecture or Video. More detail: [README](../README.md),
[architecture](ARCHITECTURE.md).

## Offline checks (no model key needed)

Every test uses temporary data and offline model fixtures. This selection covers malformed uploads, recovery after
truncated replies, authentication, lecturer decisions, source evidence, source figures, lecture screens, the video
API, and the generated teaching graphics:

```powershell
.venv\Scripts\python.exe -m pytest -o addopts= -q -p no:cacheprovider `
  tests/test_failure_cases.py tests/test_accept_check.py tests/test_auth.py `
  tests/test_pdf_slides_mode.py tests/test_lesson_screens.py tests/test_video_api.py `
  tests/pipeline/test_academic_verification_e2e.py tests/pipeline/test_pdf_illustrated_opening.py `
  tests/pipeline/test_verification_contract.py tests/pipeline/test_pdf_infographics.py `
  tests/pipeline/test_visual_scene.py
```

Expected: 157 passed (1 to 15 minutes depending on the machine, checked 4 December 2026). The full suite (`pytest`) also runs in CI on every push
([workflow](../.github/workflows/ci.yml)).

## One failure, replayed

| Failure | Replay | What it shows |
| --- | --- | --- |
| Every model reply is truncated | `pytest tests/test_failure_cases.py -k case_9` | A source based fallback, a visible warning, and the added and lost text checks still pass |
| A generated picture invents words | `pytest tests/pipeline/test_pdf_infographics.py` | OCR reads the picture and refuses any word outside the slide's section |
| A known figure is not found | same file, `test_a_source_picture_with_no_slide_words_is_refused` | A picture without the slide's terms is refused; a named model is never generated |
| A drawing overlaps in the video | `pytest tests/pipeline/test_visual_scene.py -k label_on_a_drawn_part` | Labels move off drawn parts instead of the beat becoming a page of text |

Every failure found in testing has a row and a test: [failure matrix](../FAILURE_MATRIX.md).

## Demonstration runs

| Product | Run | Input | What to show |
| --- | --- | --- | --- |
| PDF to Slides | `4ec38a902827` | C1 Introduction to GenAI | Native PowerPoint download, the original Transformer figure, generated illustrations, evidence linked to source pages, and the teaching prose warning |
| PDF to Slides, teaching graphics | `8676e15d9cc2` | C2 Large Language Models | 11 generated graphics checked by OCR, credited source figures, $0.65 of images |
| PDF to Slides, biology | `55171c01d9d5` | BMEN 610 Origin of Biopotential | Source figures kept on 20 of 23 slides, the Goldman equation typeset |
| Video | `311781417a7e` | BMEN 610 Origin of Biopotential | Chapter 1 scene score 3.1 of 5, real diagrams explained with labels, no text screens |

Run records are in `data/runs/<run id>/run.json` (effective settings, every model call with tokens and cost,
every check and finding). `data/` is not committed because the records quote the lecturers' slides. Instead, a
redacted trace of each of the 27 evaluation runs is committed in `evaluation/traces` (`scripts/export_traces.py`):
every setting, every model call with tokens, cost, latency, retries and truncation, every check with its result,
and each slide's state, with every free text replaced by a fingerprint. `RESULTS.md` is rebuilt from them alone. The run ids of the evaluation are in [runs.csv](../evaluation/runs.csv). The course PDFs are private teaching material and are not in the repositories; the
[benchmark registry](PDF_TO_SLIDES_BENCHMARK.md) lists each input by name and SHA-256 hash.

## Evidence by rubric criterion

Scores for each criterion, with what is still missing, from two AI reviews written separately: [Claude](RUBRIC_ASSESSMENT_CLAUDE.md) and Codex (`RUBRIC_ASSESSMENT_CODEX.md`).

| # | Criterion | Evidence |
| --- | --- | --- |
| 1 | User and workflow | [Product vision](PRODUCT_VISION.md), [the task and the user](../EVALUATION_PLAN.md#the-task-and-the-user), [who faces this and how often](../EVALUATION_PLAN.md#who-faces-this-and-how-often): preparation time surveys, the ADA Title II accessibility deadline for course materials, the instructor's own three failures |
| 2 | Success and user value | [Evaluation plan: acceptance](../EVALUATION_PLAN.md#acceptance), [review by people outside the team](../evaluation/REVIEW_FORM.md), [acceptance checks](PDF_TO_SLIDES_BENCHMARK.md), [visual pilot](PDF_TO_SLIDES_VISUAL_BENCHMARK.md) |
| 3 | Agentic design | [Architecture](ARCHITECTURE.md): the model plans, code renders and checks. [Simpler designs](../EVALUATION_PLAN.md#baseline-and-simpler-design) tested on the same decks |
| 4 | Baseline and test design | [Evaluation plan](../EVALUATION_PLAN.md): 3 held-out decks, frozen code, the raw HTML baseline, [a check that the held out decks were not easy ones](../EVALUATION_PLAN.md#were-the-held-out-decks-easy-ones). [Release report](PDF_TO_SLIDES_RELEASE_REPORT.md) |
| 5 | Task completion | [Evaluation results](../evaluation/RESULTS.md): 27 runs, from [runs.csv](../evaluation/runs.csv) by `scripts/evaluation_results.py`, with 95% intervals by deck ([how sure](../EVALUATION_PLAN.md#how-sure-these-numbers-are)) |
| 6 | Tools, state, interface | [Architecture](ARCHITECTURE.md), `tests/test_failure_cases.py`, live at the API: a missing key (case 6, row 470), a stale tab after logout (case 27, row 469) and a worker stopped mid run (case 33, row 471), each found a fault, fixed with a test and run live again ([failure tests](../FAILURE_TESTS.md)) |
| 7 | Traces and diagnosis | 27 traces in `evaluation/traces`, [error analysis](../EVALUATION_PLAN.md#error-analysis) located three faults from them, fixed in rows 441 to 443, [the same pages checked again](../EVALUATION_PLAN.md#the-same-pages-checked-again) |
| 8 | Operating constraint and cost | [Costs of every real run](../evaluation/COSTS.md) by `scripts/cost_report.py`, cost per passed slide in [results](../evaluation/RESULTS.md) |
| 9 | Failure handling | [Failure matrix](../FAILURE_MATRIX.md), [failure tests](../FAILURE_TESTS.md). Case 33 end to end: the stopped run fails with a message and keeps its cost, Start again makes exactly one new run (a second click is refused), the new run finishes and is charged once (`scripts/live_run_case.py`) |
| 10 | Security and human control | [Threat model](../THREAT_MODEL.md), [security audit](SECURITY_AUDIT.md) (121 routes, strangers and another lecturer refused, the owner's rows and files unchanged, the owner's own work still allowed), a logout ending the other tab's access (`scripts/live_logout_check.py`, row 469) |
| 11 | Error analysis and regression | [Error analysis of the evaluation](../EVALUATION_PLAN.md#error-analysis), the fixes rechecked on the same pages and on [18 other runs](../EVALUATION_PLAN.md#the-same-checks-on-decks-outside-the-evaluation), [visual regression](PDF_TO_SLIDES_VISUAL_REGRESSION.md) |
| 12 | Engineering quality | [CI workflow](../.github/workflows/ci.yml), [a test that caught a broken contract](DECISION_LOG.md#2026-12-04-a-targeted-test-caught-a-broken-contract) |
| 13 | Reproducibility | This page, `scripts/reproduce.py` |

## Where the evidence stops

- The held-out comparison is done for Slides and Interactive lecture (27 runs, 3 decks). With 3 decks the 95%
  interval of the Slides pass rate is wide (53.8% to 79.6%), though every interval is far above the baseline.
- The evaluation runs were rated by a developer of SlideShift, by deck and mode, not slide by slide.
- The course PDFs are not in the repositories (private teaching material), so new model runs on the held-out
  decks need the decks. Everything measured from the runs is rebuilt from the committed traces.
- Teaching quality is scored by one reviewer and an automatic scene critic; no second human reviewer yet.
- The video's scene scores move by about half a point between runs of the same deck.
