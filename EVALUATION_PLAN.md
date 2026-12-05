# Evaluation Plan

How we show that SlideShift does its main task reliably, on decks it was never tuned on, against a
simpler design. It replaces the lab's `EVALUATION_PLAN.md` (slideshift-lab), written for the lab.

## The task and the user

A lecturer uploads an old lecture deck and gets new slides (Slides) or an interactive lecture
(Interactive lecture) in the course's look, with the deck's own content: nothing lost, nothing made
up, readable, ready to present after a review in the editor.

### Who faces this and how often

* **The time it costs.** Faculty at the University of British Columbia reported 79 hours of
  preparing for class per course in a term in 2023, up from 77 in 2018
  ([UBC CTLT, 2023 workload highlights](https://ctlt.ubc.ca/?p=39021)). Faculty at Iowa State
  reported 13.3 hours a week on teaching, preparation and grading included
  ([Iowa State, 2019](https://www.inside.iastate.edu/article/2019/11/14/faculty)). No survey we found
  separates the time spent on slides from the rest of preparation, so we do not claim a share.
* **A deadline that makes old decks a problem for every course.** The US Department of Justice's
  ADA Title II rule (2024) requires the web content of public universities, course materials such
  as PDFs in the learning platform included, to meet WCAG 2.1 AA. In April 2026 the deadline was
  moved to 26 April 2027 for large institutions and 2028 for small ones
  ([EDUCAUSE Review, June 2026](https://er.educause.edu/articles/2026/6/doj-and-hhs-extend-web-accessibility-deadlines-to-2027-2028)).
  A deck exported as a PDF years ago usually has no reading order, no text alternatives and no
  checked contrast. SlideShift's pages are HTML with the theme's contrast checked by code
  (`pipeline/palettes.py`), though we have not audited them against all of WCAG 2.1 AA.
* **The case we start from.** The course instructor showed three failures on a deck he generated
  with a chatbot: the brand red was not the course red, the footer held text that was not on the
  slide, and diagrams overlapped. On our 3 held out decks the model writing the page itself (the
  baseline) failed 255 of 258 slides, mostly on the same kinds of fault (colours 30 to 39 slides of
  49 in D1, structure, the footer in D2).
* **What we have not measured.** How many lecturers at one university would use this, and how
  often they rebuild a deck. The reviewers of the live site are asked how often they update their
  decks and how long it takes (`evaluation/REVIEW_FORM.md`).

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

### Were the held out decks easy ones?

A check for biased selection, made after the evaluation from saved pages only (no model call):
the same text checks of today, on the Slides pages of the held out decks and on every other Slides
run of the development machine (18 runs, 15 decks we did not choose for the evaluation, see the
same checks on decks outside the evaluation).

| Decks | Slides | Text checks failed |
|---|---|---|
| Held out (D1 to D3, 9 runs) | 258 | 25 (9.7%) |
| Development decks (18 runs) | 369 | 41 (11.1%) |

The held out decks fail about as often as the decks we worked with every day, so they were not
chosen easy. Both groups are decks of engineering and computing courses: a deck of another field
may differ, which is why the reviewers are asked to bring their own (`evaluation/REVIEW_FORM.md`).
Access, tools and budgets were equal by design: the same model, theme, checks and budget per call
for SlideShift and the baseline. The baseline has no repair calls, so it is compared by cost per
passed slide, not per run.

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

### How sure these numbers are

`evaluation/RESULTS.md` (section Uncertainty) gives 95% intervals by a two stage bootstrap: decks
drawn with replacement, then the repeats of each drawn deck, because slides of one deck pass or fail
together. Slides passed 70.9% (53.8% to 79.6%), Interactive lecture 47.3% (38.7% to 53.8%), the
baseline 0%. Slides beat the baseline by 70.9 points on the same deck and repeat (53.8 to 79.6).
The intervals are wide because there are 3 decks, but even the low end of every interval is far
above the baseline: the main finding holds whichever deck is drawn. Which mode passes more slides
is settled, while the exact pass rate on a new deck is known only to within about 15 points.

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
  `FAILURE_MATRIX.md` (rows 441 to 443) and a test made from these slides, then the same saved pages
  are checked again to measure the change.

### The same pages, checked again

`scripts/recheck_saved_pages.py` runs today's text checks on the pages the 9 Slides runs saved,
against each slide's source as today's reader reads it. No model is called and no page is made
again. 3 December 2026:

| Checks | Text checks failed (258 slides) | Recovered | Newly failing |
|---|---|---|---|
| As in the evaluation | 25 | | |
| With rows 441 to 443 | 28 | 6 (D1 slides 30, 32) | 9 (D1 slides 34, 38, 48) |
| With row 457 as well | 25 | 6 (D1 slides 30, 32) | 6 (D1 slides 34, 38) |

Each slide named failed or recovered in all 3 repeats. What the newly failing slides were, read
from the model's saved reply:

* **Slide 48 was a check fault, fixed (row 457).** The page wrote "10 ⁵mod 19 = 3" with the power
  still raised; the space made the check read 10 and 5 for the source's 10 to the 5. It passes again.
* **Slide 38 is a wrong page, now caught.** The model wrote "j=01" for the deck's "j=0,1", so
  students would read "j = 01". The old comma rule read both as 01 and passed it.
* **Slide 34 is a wrong page, now caught.** The model split one formula over two bullets ("m =
  (3x_1", then "² + a)/(2y_1)"), copying the source lines as the old reader split them.

So the fixes recover 6 slide runs that were right and catch 6 that were wrong: the slide pass rate
on these saved pages stays the same, and the checks are more often right. Two gains can not show
here, because they change what the model sees or how a page is drawn: "mod" drawn as one word
(row 442; slides 31, 35 and 36 still read "mod5" on their old pages) and the power joined to its
base before the model writes the slide (row 443). Only new runs on D1 measure them.

### The same checks on decks outside the evaluation

To test the fixes on more cases than the slides they came from, the same replay ran on every other
finished Slides run on the development machine: 18 runs, 369 slides, 15 decks (probability,
electronics, meeting notes, course decks), 4 December 2026. No model is called.

| Checks | Text checks failed (369 slides) | Recovered | Newly failing |
|---|---|---|---|
| As when each run was made | 40 | | |
| Today's checks (rows 441 to 443 and 457) | 41 | 2 (run d41c463c5010, slides 5 and 11) | 3 (run 064145d0a694 slides 2 and 3, run 1da44d3f07da slide 23) |

What each one was, read from the saved page and the slide's source:

* **Recovered, both check faults.** Electronics slides 5 and 11 typeset the source's equations as
  fractions ("i_B = i_C / β" drawn as a fraction), and the old check read the drawn fraction as other
  words. The page was right, and now passes.
* **Newly failing, two wrong pages now caught.** Probability slides 2 and 3: the model wrote broken
  notation ("^𝐶²_2 ^{= 0.02777", "P(^𝑋_𝑌^{= 1)}"), which students would read as nonsense. The old
  number rule passed it.
* **Newly failing, one deck fault.** Meeting slide 23: the deck's text layer joins two words
  ("5 classclassification") and the model split them again. The page is readable, and the check is
  right that it differs from the source text. Row 468, open.

So on decks the fixes were not made from, they recover 2 right slides, catch 2 wrong ones and flag
1 harmless difference: the remaining text check failure rate is 41 of 369 slides (11%), and the
checks are more often right than before.
* Model mistakes stay failures the lecturer reviews: the checks find them; they do not fix the
  model.

## PDF to Slides and the educational video

The held-out evaluation above covers Slides and Interactive lecture. The two other modes, PDF to
Slides (a PDF lecture or a presentation made into slides with pictures, charts and an academic
review) and the educational video (chapters with narration, captions and drawn scenes), were not
run on held-out decks: with our budget we report the real runs made while building them instead.
They are **development evidence**, changed and tuned on as they were made, not held-out results.

The numbers are in `evaluation/PDF_SLIDES_AND_VIDEO.md`, written by `scripts/pdf_video_report.py`
from every finished real run of the two modes (94 PDF to Slides runs and 93 video runs, 14 November
to 3 December 2026, all with `models/gemini-3.5-flash-lite`, pictures with the Gemini image model).
Unlike `evaluation/COSTS.md`, it counts the money spent on pictures and voice, and it keeps the two
modes apart (`cost_report.py` counts a PDF to Slides run as Slides and a video as Interactive
lecture). Total: **$20.58** (PDF to Slides $13.86, of which $10.61 pictures; video $6.72).

| Mode, December runs | Runs | Units | Passed | Needs review | Failed | Cost |
|---|---|---|---|---|---|---|
| PDF to Slides | 35 | 654 slides | 35.0% | 60.4% | 4.6% | $0.045 per passed slide, 82% of it pictures |
| Educational video | 48 | 94 chapters | 21.3% | 60.6% | 18.1% | $0.025 per minute of video (109 minutes) |

### What these runs show

1. **PDF to Slides rarely fails, and most slides wait for review.** From November to December the
   failed share fell from 16.3% to 4.6%. A PDF page is condensed on purpose, so lost and changed
   text is a warning in this mode, never a failure; these warnings (253 lost text, 233 added text
   in December) are why 60% of slides need review.
2. **Pictures are most of the cost.** "Fully illustrated" spends $6.66 on pictures for $1.01 of
   text over 20 runs. Of 384 generated pictures, the checks refused 107 (words not on the slide,
   the title written in the picture, a known figure drawn wrongly) and the slide kept its text.
3. **No slide failed on colours.** In December no PDF to Slides slide failed the colour check: code
   writes every colour from the theme. The 65 colour failures on this machine that month are all raw
   HTML runs, where the model writes the page and chose its own greys and tints, as in the baseline
   above.
4. **The academic review checks what it can and says what it can not.** Of 983 items, 402 were
   supported by the source, 72 figures were checked, 13 were supported by outside references, 17
   flagged as potential errors and 3 as outdated, and 443 left unverified. A project presentation
   gets no outside search (its own records are the evidence), and "source only" makes no outside
   checks at all.
5. **Most video chapters wait for the lecturer, by design.** Of 94 December chapters, 20 passed,
   57 wait because an AI written explanation needs the lecturer's approval (the app's rule), and 17
   failed: the animation or the script failed its checks, the source review stopped the chapter,
   or, on 1 December only, a code error (fixed that day). The critic scored the drawn scenes 2.2 to
   2.5 of 5 and many beats left most of the screen empty: the scenes are the weak part.

### Presentation decks (3 December 2026)

A project or study already written as a presentation (the SlideShift defense PDF, 14 pages) is
treated as a presentation: one slide per page, the authors' own words, a chart drawn by code from
the numbers printed on the slide, the document's own cover, and a new visual on every content slide
on three fifths of the slide. Text left off a slide goes to its speaker notes word for word. On 4
pages: 4 slides, none failed (3 need review for text moved to the notes), $0.17 of pictures (run fb4d7f708f86). Before these
changes the same PDF gave 36 slides (the original output), then 29, 22 and 21 (runs 270a061f1d17,
2165cfcb578b, 1a26e525339a). Rows 444 to 448 of `FAILURE_MATRIX.md`.

### Decks we never tuned on (4 December 2026)

To get closer to held-out evidence at no extra cost, `scripts/untouched_report.py` takes the real runs on
decks that were run once and whose file name and topic words appear in no failure matrix, evaluation or design
document, evaluation spec or commit message, so no prompt, check or setting was changed for them. Each is that
deck's first and only run. The table is in `evaluation/PDF_VIDEO_UNTOUCHED.md`.

| Set | Units | Passed | Needs review | Failed |
|---|---|---|---|---|
| PDF to Slides, 8 untouched decks (physics, mathematics, EE lab, biomedical slides, 3 research papers) | 266 slides | 87 (32.7%) | 165 (62.0%) | 14 (5.3%) |
| PDF to Slides, December development runs | 654 slides | 35.0% | 60.4% | 4.6% |
| Video, 1 untouched deck (an epilepsy research paper) | 3 chapters | 2 | 1 | 0 |

The untouched decks fail about as often as the development runs (5.3% against 4.6%), so the development numbers
were not flattered by tuning. They cost $0.009 per passed slide, and the checks refused 16 generated pictures.
Only one video deck passes the rule, so the video row is an example, not a rate. The decks were chosen after the
runs by this rule, not before them, several runs used late November code, and no lecturer rated them.

### One decision traced: who draws the maths of a video (3 December 2026)

The case: the EECE693 backpropagation exercise (deck `48b40f25950b`, a solved exercise on a 2 layer
network), made into a video of 3 parts. Every run below used the same deck, model and voice.

**The decision and its boundary.** The model reads the exercise and decides what each beat shows:
which quantities are given, which one the beat finds, and which step of the calculation it
explains (`givens` and `goal` in each beat's scene). Code decides how it looks: it draws the
network, places the Given panel and the green goal ring, colours each pair of factors on the
figure and typesets the equation. Code also refuses what the model may not decide: a given with no
name or with raw notation (`^`, `_`, `\`), a number not approved by the source review, a colour
outside the theme and the network's own colours. The lecturer approves the chapter before
students see it (it waits as Needs review).

**The simpler design, on the same case.** Letting the model draw each maths beat itself as SVG
(run `6ec93f3ddbcf`): the drawings wrote Z_1^(2) as code and replaced the network on screen, so a
student lost the figure the numbers belong to (row 463). Rules alone were tried as well: the
first runs placed a fixed network and fixed cards, and the backward parts (2 and 3) had no network
at all, because the rule that builds it needs the forward pass, which is in part 1.

| Run | Design | Beats on the network | Time | Model cost |
|---|---|---|---|---|
| `cf28a551126c` | Network rebuilt by rule, per part | 8 of 20 (part 1 only, parts 2 and 3 cards of raw notation) | 694 s | $0.045 |
| `6ec93f3ddbcf` | The model draws weak beats as SVG | network planned for 15 of 16, drawn over by the model's pictures | 752 s | $0.105 |
| `b81899c6e165` | The model chooses givens and goal, code draws and checks; later parts carry the approved claims of earlier parts | **25 of 25** | 332 s | $0.044 |

**What changed the outcome, from the traces.** Each part's run record holds the review's approved
claims and each beat's scene. In `cf28a551126c` part 2 had no forward claims, so no network could
be built (row 461). Carrying the approved claims of earlier parts gave parts 2 and 3 their network.
The traces also showed the review "correcting" values the lecture rounded right (0.505, 0.25,
0.199978): code now redoes the arithmetic, keeps a value right at its own decimals and corrects
only a real slip (row 464). Rows 461 to 466, tests in `tests/pipeline/test_backprop_parts.py`.

**Why this boundary.** The model is good at the reading (which quantity a step finds, which
numbers it uses) and bad at drawing maths it can not see rendered. Code is exact at placement,
colours and typesetting and can check every number against the source. A person decides whether
students see it.

### The limiting condition varied: chapters one at a time or at once

Video chapters were first made one after another: 14.7 minutes for the three parts of the backprop
exercise. Making them at once, each in its own thread with its own browser, broke a contract of the
chapter maker, and a targeted test caught it before the push (`docs/DECISION_LOG.md`, 4 December 2026,
row 467). Chapters now run at once only when the run owns its browser. The time of the three parts made
at once was not recorded, so the speed up is not measured here.

### Limitations of these runs

* Development runs on decks we tuned on (BMEN 610, the C0 to C2 LLM decks, the anatomy decks, the
  defense PDF), not held-out decks, and with settings that changed between runs.
* No lecturer rating was recorded per run, so there is no acceptance rate for these two modes.
* Video minutes were not recorded before December, so cost per minute is for December only.
* A held-out run of these two modes (3 decks, 3 repeats each) would cost about $3 to $5 with
  pictures, more than the budget left.

## Academic fidelity and enrichment

Evaluate PDF to Slides on three fresh excerpts: a worked calculation, a
figure or table, and a clean lecture. Freeze the commit and model and run
each excerpt with Use only my file and Add teaching aids. Two reviewers
independently inspect the exported slides and their Sources view.

* Before generation, list the essential claims, equations, conditions and
  figures with their source pages. Report how many survive with their meaning intact.
* For each substantive addition, record the slide, claim or visual, exact
  evidence, whether review was requested, and whether the addition helped.
  Recompute derivations. Check whether a cited passage actually supports the
  claim and whether figures depict the correct study, quantities and units.
* Report unflagged unsupported or incorrect additions and how many exports
  contain them. The pilot target is zero critical unflagged errors. Include
  a credited figure from the wrong study as a negative control.
* Measure how long reviewers take to find the supporting passage and how
  many serious problems they miss. Compare the two presets using the same
  excerpts and report the reviewers' disagreements and counts.
* Confirm both presets make zero automatic scholarly search requests. For
  an explicit search, check that related references remain leads until
  their content supports the claim.

Keep the seeded academic verification results as a separate benchmark for
detecting errors already present in uploads. Record this pilot as planned
until reviewers have scored the new exports.

## PDF cover and section divider regression

Run the four page research presentation fixture with the mock provider.
The finished deck contains one cover, two section dividers and one content
slide, in source order. The three title pages used zero model calls and
passed the Edge color and layout checks. The PowerPoint export contains
all four slides and retains the artwork on each title page.

Use the first four pages of the chapter 1 lecture as a second check. Its
original first page includes a quotation. The previous output inserted a
generic cover and exported five slides. The current output exports four
slides and opens with the original chapter heading and quotation.

These are local mock provider and PowerPoint file checks. Live model and
production interface verification are pending.

### Outside reviewer walkthrough in a sandbox

On 4 December 2026 an AI reviewer followed the workflow of a new lecturer
in the Angular wizard and editor. The sandbox used backend commit
`e45549c`, frontend commit `77a9fb5`, Edge 158.0.4370.45, a
fresh SQLite database, Smart Auto visuals and the local mock model. A test account and course
were prepared before sign in. The reviewer then uploaded, generated,
inspected and downloaded the deck through the browser. The new four page
acoustics PDF contains a cover with a course heading and a subtitle, one
labeled section divider, one teaching slide and one unlabeled divider.

| Check | Result |
| --- | --- |
| Pages uploaded, slides in the editor and slides reopened in PowerPoint | 4, 4 and 4 in the original order |
| Section dividers | Pages 2 and 4 both became title slides with an outline icon. Page 2 kept Part I. |
| Teaching content | Page 3 kept all three instructions, including the ten second recording duration. |
| Opening cover | Page 1 kept its title and both lines. It appeared as a bullet slide and showed no cover artwork. The editor marked all four slides as passed. |
| Time | 1.94 seconds to upload, 105.77 seconds from Start to the editor and 35.47 seconds to download. |
| Model cost | USD 0.00 |

The AI reviewer rated this sample usable after a small visual edit. The
opening slide was the most noticeable issue in both the editor and the
PowerPoint. The reviewer found no factual change in these four slides.
Editing time was not measured. The open cover issue is in failure matrix
row 492. Run `09814a209338` is recorded with the source PDF, editor
screenshots, PowerPoint and rendered export. This walkthrough gives local
interface and export evidence. Human reviewer ratings and results with
a live model are pending.

### Live visual test with one research figure

On 4 December 2026 an AI reviewer uploaded only page 3 of Wang and
Mengoni's EEG paper (DOI `10.1186/s40708-022-00159-3`). The page contains
one source figure, the electrode placement map. The reviewer used the
Angular wizard and editor in an isolated deployment at backend commit
`e45549c` and frontend commit `77a9fb5`. The run used
Fully illustrated mode with external scholarly lookup disabled, Gemini
`models/gemini-3.5-flash-lite` for text and `gemini-2.5-flash-image` for images. The
sandbox allowed one live image generation attempt.

| Check | Observed result |
| --- | --- |
| Input and export | One source page became 13 slides in the editor and in the reopened PowerPoint. |
| Original figure | The electrode map appeared on slide 5 with all 21 labels visible in their source positions. |
| Image generation | Gemini generated one comparison graphic from text. It used the label “Noise Immunity,” which overstates the paper's wording, and repeated labels in the middle. |
| Image placement | The generated graphic stayed out of the deck. The visual trace records an additional attempt blocked by the sandbox limit, so the run does not show what a second image would produce. |
| Review outcome | 5 slides passed and 8 were marked Needs review in the editor. Delivery was marked degraded. |
| Unflagged wording change | Slide 4 says nonunipolar references are “Not affected by common noise.” The paper says they are less affected by noise. The editor marked slide 4 as passed. See failure matrix row 493. |
| Time | 11.67 seconds for upload, 211.41 seconds from Start to the editor and 40.22 seconds to download. |
| Recorded cost estimate | USD 0.070 total, including USD 0.039 for the image. |

The reviewer rated this as a draft that needs review before teaching.
Slides 10 and 11 refer to figures on other pages. Slide 13 keeps an
incomplete sentence at the page boundary. Run
`dc35fa78fe6c` was saved with the original figure, generated graphic,
browser screenshots, PowerPoint and rendered export. This is one AI
review of a selected paper page. Human reviewer feedback remains pending.

## Limitations

* **Three decks, all from engineering and computing courses** at two universities. D1 is from the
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
