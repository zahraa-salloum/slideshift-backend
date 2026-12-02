# Evaluation Plan

How we show that SlideShift does its main task reliably, on decks it was never tuned on, against a
simpler design. It replaces the lab's `EVALUATION_PLAN.md` (slideshift-lab), written for the lab.

## The task and the user

A lecturer uploads an old lecture deck and gets new slides (Slides) or an interactive lecture
(Interactive lecture) in the course's look, with the deck's own content: nothing lost, nothing made
up, readable, ready to present after a review in the editor.

## Cases

* **3 held-out decks**, chosen before any run and never used to tune prompts, checks or settings.
  None of them is a deck from `FAILURE_TESTS.md`, the failure decks, or any run before this
  evaluation (`ch03S.pdf` is excluded: its run led to row 437).
* **2 modes**: Slides and Interactive lecture.
* **3 repeats** of each deck in each mode, to measure how much a result varies: **18 runs**.
* For each deck we record where it comes from, its subject, its format (PDF or PPTX) and its number
  of slides, in the table below, before the first run.

| Deck | Source | Subject | Format | Slides | Why chosen |
|---|---|---|---|---|---|
| D1 | `ch10.pdf`, EECE455/632 (cryptography) Chapter 10, the lecturer's own deck | Key management, Diffie-Hellman, elliptic curves | PDF | 49 | Never run before this evaluation; equations with powers and modular arithmetic. Same course as `ch03S.pdf` (row 437), a different chapter: a possible dependence, noted in the analysis |
| D2 | `EENG447 Lecture 4.pptx`, EENG447 Analog Communication Systems, the lecturer's own deck | Single sideband modulation | PPTX | 13 | Never run before this evaluation; a different course and subject from D1; 20 figures and diagrams |
| D3 | `CENG420_Lecture_1.pptx`, CENG420 Web Programming & Technologies, Lecture 1, the lecturer's own deck | Course introduction, history of the Internet and the Web | PPTX | 24 | Never run before this evaluation; a third course and subject; mostly text with 13 pictures |

The three should differ: for example one text heavy, one with figures or tables, one with
equations or code.

## Fixed conditions

* **Code frozen** at one commit, recorded below before the first run. No change to prompts, checks
  or settings during the evaluation. A failure found is recorded, not fixed, until the evaluation
  is over.
* **Model**: `models/gemini-3.5-flash-lite`, the product default, same for every run and the
  baseline.
* **Settings**: each deck's own course defaults, as a lecturer would use them, never changed
  between the runs of a deck. Notes are off (product rule). The template and font differ by
  course: D1 (EECE455/632) Horizon with Inter, D2 (EENG447) Marquee Retro with Atkinson
  Hyperlegible. The checks are the same for every template; a template changes only the look.
  D2's second Slides run was made in another course (CENG400, Mediterranean Arch): the same deck
  and model in another look, kept as a run in a different theme. Lectures use the course's
  lecture template: D1 Studio, D2 Zine Riot. D2's second lecture run had the Show original button
  off and code not among the diagrams the AI may rebuild (the deck has no code); kept as a repeat.
* **All slides** of each deck are selected.

Commit: `3ff05e8` (with the course logo fix, row 438)  Date: 2 December 2026

## What is measured

Per run, from the run's own record (`run.json`, the same numbers as the admin Costs and Errors pages):

| Measure | Definition |
|---|---|
| Slide pass rate | Slides (or, for a lecture, source slides) whose checks all pass, over all slides |
| First attempt pass rate | The same, counting only the first model reply, before any repair |
| Checks failed | How many slides each check failed |
| Cost per run, and per passed slide | Dollars, with every call counted, failed and repaired ones too |
| Time | Wall time of the run |
| Variation | The spread of the pass rate and cost across the 3 repeats of each deck |

Per run, by the lecturer, after opening it in the editor:

| Rating | Meaning |
|---|---|
| **Usable** | Could be presented as is |
| **Small edits** | Usable after a few minutes of edits in the editor |
| **Unusable** | Faster to remake by hand |

The rating is given before looking at the numbers of that run.

## Acceptance

A run is **accepted** when the lecturer rates it **Usable** or **Small edits**. The slide pass rate
is reported beside it: a slide that fails a check is marked Needs review in the editor, so the
lecturer always knows which slides to look at, and the pass rate shows how many that is.

## Baseline and simpler design

* **Baseline: the model writes the page itself.** The same deck, slides, model and theme, in the
  lab's raw HTML mode: one call per slide, the model writes the whole HTML page, and there are **no
  repairs**. The same checks score it. This is how a lecturer would do it with a chatbot, and it
  shows what the design rule (the model plans, code builds and checks) adds. Run with
  `scripts/run_baseline.py` on the Slides runs: one for each: **9 baseline runs**.
* **Without the check and repair loop.** The first attempt pass rate of the 18 runs: the same
  system with its repairs taken away, from the same runs, at no extra cost.

The baseline has the same inputs, model and budget per call as Slides, and is scored by the same
checks. It has no repair calls, so it costs less; cost per *passed* slide is compared, not cost per
run.

## Running it

1. Fill the deck table and the commit above.
2. In the app, create each project with the course defaults, all slides, and wait until it ends.
   Record its run id in `evaluation/runs.csv` (the `run_id` column; the admin Runs page shows it).
3. Open it in the editor and record the rating in the same row.
4. For each Slides run, run the baseline and record its run id in a `baseline` row:
   `uv run python scripts/run_baseline.py <slides run id>`
5. Write the results table:
   `uv run python scripts/evaluation_results.py`
   It reads `evaluation/runs.csv` and writes `evaluation/RESULTS.md`.
6. Write the redacted traces:
   `uv run python scripts/export_traces.py`
   The run records (`data/runs/<run id>/run.json`) hold the lecturers' slides and are not
   committed. This writes `evaluation/traces/<run id>.json` for every run in the sheet: the
   settings, every call's tokens, cost and latency, each slide's layout, every check's result and
   each slide's state, with all slide text, model replies and findings replaced by a fingerprint
   (SHA-256 prefix and word count). It stops if any run of 6 words from a deck is left in a trace.
   A reviewer rebuilds the results from the repository alone with
   `uv run python scripts/evaluation_results.py --traces`; on 2 December 2026 the rebuilt
   `RESULTS.md` was identical to the one written from the full records.

## Results

The numbers are in `evaluation/RESULTS.md`, written by `scripts/evaluation_results.py` from the 27
runs listed in `evaluation/runs.csv`. 258 slides per mode (D1 49, D2 13, D3 24, 3 repeats each).

| Mode | Passed | Needs review | Failed | First attempt passed | Cost per passed slide | Time per run | Accepted |
|---|---|---|---|---|---|---|---|
| Slides | 183 (70.9%) | 42 (16.3%) | 33 (12.8%) | 58% of slides | $0.0020 | 46 to 111 s | 9 of 9 |
| Interactive lecture | 122 (47.3%) | 106 (41.1%) | 30 (11.6%) | 0 of 9 pages | $0.0027 | 37 to 87 s | 9 of 9 |
| Baseline (model writes the page, no repairs) | 0 (0%) | 3 (1.2%) | 255 (98.8%) | 1% of slides | none passed ($0.59 spent) | 45 to 184 s | not rated |

| Deck | Slides: passed / review / failed | Lecture: passed / review / failed | Baseline: passed |
|---|---|---|---|
| D1 cryptography, equations (PDF, 49) | 71% / 10% / 19% | 52% / 37% / 12% | 0% |
| D2 communications, figures (PPTX, 13) | 54% / 44% / 3% | 38% / 62% / 0% | 0% |
| D3 web programming, text (PPTX, 24) | 81% / 14% / 6% | 43% / 39% / 18% | 0% |

The cost of every real run made during development (97 runs, $8.11, by mode, deck size and where
the money goes) is in `evaluation/COSTS.md`, written by `scripts/cost_report.py`: operating
evidence, not held-out results. It shows the cost per slide falling as decks grow (Slides: $0.0030
per slide up to 15 slides, $0.0014 from 36), repairs taking 40% of the spending in Slides and 43% in
lectures, and 27% of the Slides spending going to slides that still failed.

### What the results show

1. **The design is what makes the output usable.** On the same decks, slides and model, the model
   writing each page itself failed 255 of 258 slides in all 9 baseline runs, mostly on colours
   outside the theme and on structure, at 1.6 times the cost of Slides. SlideShift passed 71% (Slides)
   and 47% (lectures) and flagged most of the rest for review; 13% and 12% failed.
2. **The check and repair loop adds about 13 points in Slides.** 58% of slides passed on the model's
   first reply and 71% after repairs. No lecture page passed every check on its first reply; the
   repairs and the per slide trace leave 12% of slides failed.
3. **Slides are more reliable than lectures.** A lecture regroups the deck, so the model writes
   headings and joins slides; 41% of lecture slides wait for the lecturer to look at model written
   text, against 16% in Slides.
4. **Repeats are stable in Slides and vary in lectures.** Slides: D1 69 to 73%, D2 54% every time,
   D3 75 to 83%. Lectures: D1 45 to 61%, D2 31 to 46%, D3 42 to 46%.
5. **The deck decides the kind of review.** Text (D3): most slides pass. Figures (D2): almost
   nothing fails (1 slide in 78 slide runs) but much is flagged, as figures and rebuilt diagrams
   wait for review. Equations (D1): the same slides fail in every repeat.
6. **Every run was accepted** by the lecturer as Small edits: usable after a review in the editor,
   which marks every failed or flagged slide.

## Error analysis

Every failed slide of the 18 product runs (33 slide runs in Slides, 30 in lectures) was read from
its run record: the source text, the page, and the check's finding.

### By consequence

| Consequence | Slides | Lectures | Example |
|---|---|---|---|
| Content lost or changed | 41 findings | 33 findings | D3 slide 14: the HTTP request lines left out (run 79c0a7b3a9a6); D1 lecture: source lines reworded |
| Content made up | 29 findings | 19 findings | D1 slide 20: headings the model wrote ("Parameter Agreement", run 52e548be6a58); D3 lecture: "Project counts for 20% of the overall grade." |
| Structure (lists, sub points, layout choice) | 37 findings | none | D1 slide 18: sub points shown as main points; D3 slide 14: the title layout used for a content slide |
| Layout | 1 finding | none | D3 slide 15: a picture given almost no room |

Findings are counted up to 6 per check on a slide, so they are lower bounds. No run failed on
colours, the footer or a broken page.

### By cause

| Cause | Slides (33 failed slide runs) | Lectures (30) |
|---|---|---|
| **The check was wrong** (a tool fault): the page was right | 15 (45%), all D1 | none found |
| **The deck** (a data fault): its text layer splits a power from its base | 8 (24%), all D1 | 6 (20%), all D1 |
| **The model** | 10 (30%) | 24 (80%) |

* **Check faults, D1 slides 30, 31, 32, 35, 36, every repeat.** The page is right. A coordinate pair
  "(20,20)" is read as the number 2020 (the thousands comma rule), while the page spaces it as
  "( 20 , 20 )"; and "mod 5" written as maths is read as one word "mod5". Fixing the check would
  pass up to 15 more slide runs: Slides about 77% instead of 71%.
* **Deck faults, D1 slides 19, 20, 47, 48.** The PDF puts the power on its own line ("y_A=3" then
  "⁹⁷mod 353 = 40"). The model writes 3 to the 97 correctly, and the check compares it with the two
  broken lines and fails it. A reader that joins a line of superscript characters to the line above
  would fix this.
* **Model mistakes.** Lines left out or reworded (D1 slide 28, D3 slides 10, 14, 15 in lectures, D1
  lecture slides 2, 8, 9, 11, 12, 14), headings and sentences it wrote (D1 slide 20 in one repeat,
  D3 lecture), sub points flattened (D1 slide 18), a content slide given the title layout (D3
  slide 14), a notation written wrongly ("nAn _BG", D1 slide 40, every repeat), one stray character
  (D2 slide 10, run 37a02222c478). The checks caught every one: each is a failed slide the lecturer
  sees, never a passed one.

### What follows

* The two check faults and the reader fault are fixed after the evaluation, each with a row in
  `FAILURE_MATRIX.md` and a test made from these slides, then the same saved pages are checked
  again to measure the change.
* Model mistakes stay failures the lecturer reviews: the checks find them; they do not fix the
  model.

## Limitations

* **Three decks, all from engineering and computing courses** at one university. D1 is from the
  same course as `ch03S.pdf`, which was used before the evaluation (row 437).
* **One model**, Gemini 3.5 Flash Lite, the product default. Another model may differ.
* **The lecturer who rated the runs is a developer of SlideShift**, and rated by deck and mode,
  not slide by slide.
* **Conditions that differed**, all recorded in Fixed conditions: footers named after the project
  ("v2", "v3"), one D2 Slides run in another course's theme, one D2 lecture run with two lecture
  options changed. The checks are the same in every case.
* **No baseline for lectures.** The simpler design for lectures is the first reply before repairs.
* **The checks compare words.** A rewording that keeps the words but changes the meaning can pass,
  and the analysis above found 15 slide runs where a correct page failed.
