# Evaluation results

Written by `scripts/evaluation_results.py` from `evaluation/runs.csv` (27 runs). A run is accepted when the lecturer rates it Usable or Small edits (EVALUATION_PLAN.md).

## By mode

| Mode | Runs | Slides | Passed | Needs review | Failed | Pass rate per run | First attempt passed | Cost per run ($) | Cost per passed slide ($) | Time (s) | Accepted |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Slides | 9 | 258 | 183 (70.9%) | 42 (16.3%) | 33 (12.8%) | 0.68 (min 0.54, max 0.83, sd 0.12) | 0.58 (min 0.33, max 0.85, sd 0.16) (share of slides) | 0.04 (min 0.02, max 0.07, sd 0.02) | 0.0020 | 76.48 (min 46.05, max 110.98, sd 26.86) | 9 of 9 |
| Interactive lecture | 9 | 258 | 122 (47.3%) | 106 (41.1%) | 30 (11.6%) | 0.44 (min 0.31, max 0.61, sd 0.08) | 0.00 (min 0.00, max 0.00, sd 0.00) (whole lecture page) | 0.04 (min 0.02, max 0.06, sd 0.01) | 0.0027 | 58.53 (min 36.90, max 87.20, sd 19.34) | 9 of 9 |
| Baseline (raw HTML, no repairs) | 9 | 258 | 0 (0.0%) | 3 (1.2%) | 255 (98.8%) | 0.00 (min 0.00, max 0.00, sd 0.00) | 0.01 (min 0.00, max 0.04, sd 0.02) (share of slides) | 0.07 (min 0.03, max 0.11, sd 0.03) | none passed (0.586 spent) | 98.16 (min 44.84, max 184.16, sd 53.01) | not rated |

Counted as the project page shows them (pipeline_runner.slide_states). A slide fails when a check fails on it. It needs review when no check failed but one warned (Slides), or, in a lecture, when some of its words changed, a screen made from it holds text the model wrote, or a diagram from it could not be verified.

## By deck

| Deck | Mode | Pass rate per repeat | Cost per repeat ($) | Time per repeat (s) | Ratings |
|---|---|---|---|---|---|
| D1 | Slides | 69%, 69%, 73% | 0.059, 0.067, 0.066 | 107, 111, 110 | Small edits, Small edits, Small edits |
| D1 | Interactive lecture | 61%, 45%, 49% | 0.057, 0.059, 0.048 | 74, 81, 68 | Small edits, Small edits, Small edits |
| D1 | Baseline (raw HTML, no repairs) | 0%, 0%, 0% | 0.108, 0.106, 0.107 | 153, 155, 184 | -, -, - |
| D2 | Slides | 54%, 54%, 54% | 0.024, 0.028, 0.023 | 50, 48, 46 | Small edits, Small edits, Small edits |
| D2 | Interactive lecture | 46%, 38%, 31% | 0.026, 0.029, 0.025 | 37, 42, 37 | Small edits, Small edits, Small edits |
| D2 | Baseline (raw HTML, no repairs) | 0%, 0%, 0% | 0.034, 0.033, 0.033 | 45, 45, 47 | -, -, - |
| D3 | Slides | 83%, 75%, 83% | 0.031, 0.031, 0.032 | 70, 67, 78 | Small edits, Small edits, Small edits |
| D3 | Interactive lecture | 46%, 42%, 42% | 0.026, 0.035, 0.028 | 47, 87, 53 | Small edits, Small edits, Small edits |
| D3 | Baseline (raw HTML, no repairs) | 0%, 0%, 0% | 0.056, 0.054, 0.056 | 81, 88, 86 | -, -, - |

## Uncertainty

95% intervals by a two stage bootstrap (10,000 draws, seed 503): the 3 decks drawn with replacement, then the repeats of each drawn deck. The deck is the unit because slides of one deck pass or fail together. With 3 decks these intervals are wide on purpose: they say how much a fourth deck could move the result.

| Measure | Estimate | 95% interval |
|---|---|---|
| Slides: slides passed | 70.9% | 53.8% to 79.6% |
| Slides: slides not failed (passed or flagged) | 87.2% | 81.4% to 98.3% |
| Interactive lecture: slides passed | 47.3% | 38.7% to 53.8% |
| Interactive lecture: slides not failed (passed or flagged) | 88.4% | 81.9% to 100.0% |
| Baseline (raw HTML, no repairs): slides passed | 0.0% | 0.0% to 0.0% |
| Baseline (raw HTML, no repairs): slides not failed (passed or flagged) | 1.2% | 0.0% to 2.1% |
| Slides minus the baseline, same deck and repeat | +70.9% | +53.8% to +79.6% |

## Every run

| Deck | Mode | Repeat | Run | Slides | Passed | Needs review | Failed | Checks failed (slides) | Cost ($) | Time (s) | Rating |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D1 | Slides | 1 | 5b05ed7b8cc3 | 49 | 34 | 5 | 10 | added_text 5, lost_text 7, structure 2 | 0.0593 | 107 | Small edits |
| D1 | Slides | 2 | 52e548be6a58 | 49 | 34 | 5 | 10 | added_text 5, lost_text 5, structure 4 | 0.0665 | 111 | Small edits |
| D1 | Slides | 3 | affa9c6b1414 | 49 | 36 | 5 | 8 | added_text 5, lost_text 5, structure 2 | 0.0656 | 110 | Small edits |
| D1 | Interactive lecture | 1 | dc1f456403b6 | 49 | 30 | 16 | 3 | added_text 1, lost_text 1 | 0.0569 | 74 | Small edits |
| D1 | Interactive lecture | 2 | ffc1e32779b3 | 49 | 22 | 18 | 9 | added_text 1, lost_text 1 | 0.0585 | 81 | Small edits |
| D1 | Interactive lecture | 3 | 3904e39ff665 | 49 | 24 | 20 | 5 | added_text 1, lost_text 1 | 0.0478 | 68 | Small edits |
| D2 | Slides | 1 | c08945ede2cb | 13 | 7 | 6 | 0 | none | 0.0243 | 50 | Small edits |
| D2 | Slides | 2 | 37a02222c478 | 13 | 7 | 5 | 1 | added_text 1 | 0.0277 | 48 | Small edits |
| D2 | Slides | 3 | d4b952c23ac8 | 13 | 7 | 6 | 0 | none | 0.0233 | 46 | Small edits |
| D2 | Interactive lecture | 1 | da9569073d40 | 13 | 6 | 7 | 0 | none | 0.0261 | 37 | Small edits |
| D2 | Interactive lecture | 2 | f1f4a48c5ca1 | 13 | 5 | 8 | 0 | none | 0.0288 | 42 | Small edits |
| D2 | Interactive lecture | 3 | e0d77971306c | 13 | 4 | 9 | 0 | none | 0.0249 | 37 | Small edits |
| D3 | Slides | 1 | 635466c6b1aa | 24 | 20 | 4 | 0 | none | 0.0308 | 70 | Small edits |
| D3 | Slides | 2 | 79c0a7b3a9a6 | 24 | 18 | 3 | 3 | layout 1, lost_text 1, structure 1 | 0.0307 | 67 | Small edits |
| D3 | Slides | 3 | 75c992f061d9 | 24 | 20 | 3 | 1 | structure 1 | 0.0325 | 78 | Small edits |
| D3 | Interactive lecture | 1 | a6aaac205286 | 24 | 11 | 9 | 4 | lost_text 1 | 0.0256 | 47 | Small edits |
| D3 | Interactive lecture | 2 | bbeffeb49e76 | 24 | 10 | 10 | 4 | added_text 1, lost_text 1 | 0.0349 | 87 | Small edits |
| D3 | Interactive lecture | 3 | 3c666f49f002 | 24 | 10 | 9 | 5 | lost_text 1 | 0.0276 | 53 | Small edits |
| D1 | Baseline (raw HTML, no repairs) | 1 | b421ffb5800a | 49 | 0 | 1 | 48 | added_text 13, colors 30, format 10, layout 3, lost_text 9, structure 29 | 0.1076 | 153 | - |
| D1 | Baseline (raw HTML, no repairs) | 2 | a54763cea589 | 49 | 0 | 0 | 49 | added_text 15, colors 39, format 6, layout 3, lost_text 9, structure 32 | 0.1061 | 155 | - |
| D1 | Baseline (raw HTML, no repairs) | 3 | ba036d181d30 | 49 | 0 | 1 | 48 | added_text 15, colors 37, footer_text 1, format 6, lost_text 10, structure 28 | 0.1073 | 184 | - |
| D2 | Baseline (raw HTML, no repairs) | 1 | 238ce678e6c0 | 13 | 0 | 0 | 13 | added_text 8, colors 8, footer_text 7, format 4, layout 2, lost_text 1, structure 5 | 0.0339 | 45 | - |
| D2 | Baseline (raw HTML, no repairs) | 2 | 81a1a6438bec | 13 | 0 | 0 | 13 | added_text 9, colors 9, footer_text 8, format 3, layout 3, lost_text 2, structure 5 | 0.0334 | 45 | - |
| D2 | Baseline (raw HTML, no repairs) | 3 | a4b22105ed4f | 13 | 0 | 0 | 13 | added_text 9, colors 9, footer_text 9, format 2, layout 4, lost_text 3, structure 6 | 0.0329 | 47 | - |
| D3 | Baseline (raw HTML, no repairs) | 1 | c7356ce670f1 | 24 | 0 | 0 | 24 | added_text 6, colors 20, footer_text 2, format 2, lost_text 5, structure 17 | 0.0556 | 81 | - |
| D3 | Baseline (raw HTML, no repairs) | 2 | 8583b6239354 | 24 | 0 | 0 | 24 | added_text 4, colors 17, footer_text 3, format 1, layout 1, lost_text 5, structure 13 | 0.0538 | 88 | - |
| D3 | Baseline (raw HTML, no repairs) | 3 | 2d212bab7d3b | 24 | 0 | 1 | 23 | added_text 5, colors 20, footer_text 2, format 1, layout 1, lost_text 6, structure 15 | 0.0557 | 86 | - |
