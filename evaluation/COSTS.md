# Cost of the real runs

Written by `scripts/cost_report.py` from every real model run on the development machine (97 runs, 2026-11-14 to 2026-12-02, all with the product model, `models/gemini-3.5-flash-lite`), 27 of them the held-out evaluation. These are development runs: operating evidence of cost and time, not results (those are in `RESULTS.md`). Every model call is counted, repairs and calls for slides that still failed too.

Total spent: **$8.11**. Runs that did not finish: 1 ($0.00 spent on them).

PDF to Slides and video runs, kept apart and with the cost of pictures and voice, are in `evaluation/PDF_SLIDES_AND_VIDEO.md` (`scripts/pdf_video_report.py`).

## By mode

| Mode | Runs | Slides | Total cost ($) | Cost per slide ($), mean of runs | Cost per passed slide ($) | Seconds per slide | Slides passed |
|---|---|---|---|---|---|---|---|
| Slides | 57 | 2704 | 4.80 | 0.0023 (min 0.0000, max 0.0351) | 0.0026 | 3.7 | 67% |
| Interactive lecture | 30 | 1836 | 2.72 | 0.0014 (min 0.0006, max 0.0024) | 0.0037 | 3.5 | 40% |
| Raw HTML baseline | 9 | 258 | 0.59 | 0.0023 (min 0.0022, max 0.0026) | none passed | 3.5 | 0% |

## By deck size

| Mode and size | Runs | Slides | Total cost ($) | Cost per slide ($), mean of runs | Cost per passed slide ($) | Seconds per slide | Slides passed |
|---|---|---|---|---|---|---|---|
| Slides, 1 to 15 slides | 20 | 141 | 0.34 | 0.0030 (min 0.0000, max 0.0351) | 0.0034 | 3.5 | 72% |
| Slides, 16 to 35 slides | 9 | 205 | 0.68 | 0.0035 (min 0.0008, max 0.0142) | 0.0045 | 3.9 | 74% |
| Slides, 36 slides or more | 28 | 2358 | 3.79 | 0.0014 (min 0.0009, max 0.0025) | 0.0024 | 3.8 | 66% |
| Interactive lecture, 1 to 15 slides | 4 | 44 | 0.08 | 0.0017 (min 0.0007, max 0.0022) | 0.0044 | 2.6 | 43% |
| Interactive lecture, 16 to 35 slides | 5 | 122 | 0.16 | 0.0013 (min 0.0011, max 0.0015) | 0.0027 | 2.9 | 48% |
| Interactive lecture, 36 slides or more | 21 | 1670 | 2.48 | 0.0014 (min 0.0006, max 0.0024) | 0.0038 | 3.8 | 40% |
| Raw HTML baseline, 1 to 15 slides | 3 | 39 | 0.10 | 0.0026 (min 0.0025, max 0.0026) | none passed | 3.5 | 0% |
| Raw HTML baseline, 16 to 35 slides | 3 | 72 | 0.17 | 0.0023 (min 0.0022, max 0.0023) | none passed | 3.5 | 0% |
| Raw HTML baseline, 36 slides or more | 3 | 147 | 0.32 | 0.0022 (min 0.0022, max 0.0022) | none passed | 3.3 | 0% |

## Where the money goes

| Mode | Repairs: share of the cost | Spent on slides that still failed | Calls per slide |
|---|---|---|---|
| Slides | 40% | 27% | 1.91 |
| Interactive lecture | 43% | n/a (one page) | 0.57 |
| Raw HTML baseline | 0% | 99% | 1.00 |

Repairs and failed slides are split by the tokens of each call, at the run's own price per token. A lecture is planned and checked as one page, so its spending is not split by slide.

## By day

| Day | Runs | Cost ($) |
|---|---|---|
| 2026-11-14 | 3 | 0.02 |
| 2026-11-15 | 7 | 0.40 |
| 2026-11-16 | 6 | 0.33 |
| 2026-11-17 | 3 | 0.41 |
| 2026-11-18 | 4 | 0.42 |
| 2026-11-19 | 4 | 0.30 |
| 2026-11-20 | 2 | 0.22 |
| 2026-11-21 | 4 | 0.20 |
| 2026-11-22 | 5 | 1.27 |
| 2026-11-23 | 6 | 0.93 |
| 2026-11-24 | 6 | 1.13 |
| 2026-11-27 | 3 | 0.63 |
| 2026-11-29 | 12 | 0.34 |
| 2026-12-02 | 32 | 1.52 |
