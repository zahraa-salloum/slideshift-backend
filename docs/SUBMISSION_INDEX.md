# SlideShift submission index

One page for reviewers: what to run, what to look at, and where the evidence stops. EECE 503P/798S, application
path. Updated 2 December 2026.

## Pinned commits

| Repository | Branch | Commit | Role |
| --- | --- | --- | --- |
| [slideshift-backend](https://github.com/zahraa-salloum/slideshift-backend) | main | `fa139f9` | FastAPI service, worker, the generation pipeline, evaluation plan, results and costs |
| [slideshift-frontend](https://github.com/zahraa-salloum/slideshift-frontend) | main | `abd30c2` | Angular interface |
| [slideshift-lab](https://github.com/zahraa-salloum/slideshift-lab) | main | `184e739` | Test bench and the lab's first failure matrix and threat model |

A reviewer checks out these three commits and nothing later. Update this table if the submission changes.

The held-out evaluation ([evaluation plan](../EVALUATION_PLAN.md)) ran on backend commit `3ff05e8`, an
ancestor of the pinned commit, with the code frozen for all 27 runs. The pinned commit adds the cost report and
PDF to Slides changes made after the evaluation.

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

Expected: 156 passed (about 1 minute, checked 2 December 2026 on commit `fa139f9`). The full suite (`pytest`) also runs in CI on every push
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
every check and finding). `data/` is not committed: the run records stay on the development machine and are
shown in the demo. The run ids of the evaluation are in [runs.csv](../evaluation/runs.csv). The course PDFs are private teaching material and are not in the repositories; the
[benchmark registry](PDF_TO_SLIDES_BENCHMARK.md) lists each input by name and SHA-256 hash.

## Evidence by rubric criterion

| # | Criterion | Evidence |
| --- | --- | --- |
| 1 | User and workflow | [Product vision](PRODUCT_VISION.md), [evaluation plan: the task and the user](../EVALUATION_PLAN.md#the-task-and-the-user) |
| 2 | Success and user value | [Evaluation plan: acceptance](../EVALUATION_PLAN.md#acceptance), [acceptance checks](PDF_TO_SLIDES_BENCHMARK.md), [visual pilot](PDF_TO_SLIDES_VISUAL_BENCHMARK.md) |
| 3 | Agentic design | [Architecture](ARCHITECTURE.md): the model plans, code renders and checks. [Simpler designs](../EVALUATION_PLAN.md#baseline-and-simpler-design) tested on the same decks |
| 4 | Baseline and test design | [Evaluation plan](../EVALUATION_PLAN.md): 3 held-out decks, frozen code, the raw HTML baseline. [Release report](PDF_TO_SLIDES_RELEASE_REPORT.md) |
| 5 | Task completion | [Evaluation results](../evaluation/RESULTS.md): 27 runs, from [runs.csv](../evaluation/runs.csv) by `scripts/evaluation_results.py` |
| 6 | Tools, state, interface | [Architecture](ARCHITECTURE.md), `tests/test_failure_cases.py` |
| 7 | Traces and diagnosis | `data/runs/<run id>/run.json` (local, see Demonstration runs), [error analysis](../EVALUATION_PLAN.md#error-analysis) |
| 8 | Operating constraint and cost | [Costs of every real run](../evaluation/COSTS.md) by `scripts/cost_report.py`, cost per passed slide in [results](../evaluation/RESULTS.md) |
| 9 | Failure handling | [Failure matrix](../FAILURE_MATRIX.md), [failure tests](../FAILURE_TESTS.md) |
| 10 | Security and human control | [Threat model](../THREAT_MODEL.md), [security audit](SECURITY_AUDIT.md) |
| 11 | Error analysis and regression | [Error analysis of the evaluation](../EVALUATION_PLAN.md#error-analysis), [visual regression](PDF_TO_SLIDES_VISUAL_REGRESSION.md) |
| 12 | Engineering quality | [CI workflow](../.github/workflows/ci.yml) |
| 13 | Reproducibility | This page |

## Where the evidence stops

- The held-out comparison is done for Slides and Interactive lecture (27 runs, 3 decks). Its error analysis found
  two check faults and one deck reader fault; the fixes and the recheck of the same saved pages are not done yet,
  so those failures have no failure matrix row yet.
- The evaluation runs were rated by a developer of SlideShift, by deck and mode, not slide by slide.
- The run records and the course PDFs are not in the repositories, so the held-out runs can not be rerun from the
  repositories alone.
- Teaching quality is scored by one reviewer and an automatic scene critic; no second human reviewer yet.
- The video's scene scores move by about half a point between runs of the same deck.
