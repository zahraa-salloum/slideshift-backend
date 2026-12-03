# PDF to Slides and the educational video: real runs

Written by `scripts/pdf_video_report.py` from every finished real model run of the two modes on the development machine. These are development runs, changed and tuned on as they were made: operating evidence of cost, time and how runs end, not held-out results. Text model, pictures (Gemini image model) and voice are all counted. A slide or chapter fails when a check fails on it, and needs review when none failed but one warned.

Total spent: **$20.58** (PDF to Slides $13.86, video $6.72).

## PDF to Slides

| Period | Runs | Slides | Passed | Needs review | Failed | Text model ($) | Pictures ($) | Cost per passed slide ($) | Seconds per slide |
|---|---|---|---|---|---|---|---|---|---|
| December (current pipeline) | 35 | 654 | 229 (35.0%) | 395 (60.4%) | 30 (4.6%) | 1.66 | 8.60 | 0.0448 | 14.9 |
| November (first versions) | 59 | 797 | 255 (32.0%) | 410 (51.4%) | 130 (16.3%) | 1.60 | 2.01 | 0.0141 | 10.3 |

### By visual choice (wizard step 5)

| Visual choice | Runs | Slides | Passed | Needs review | Failed | Text model ($) | Pictures ($) | Cost per passed slide ($) | Seconds per slide |
|---|---|---|---|---|---|---|---|---|---|
| Fully illustrated | 20 | 418 | 140 (33.5%) | 266 (63.6%) | 12 (2.9%) | 1.01 | 6.66 | 0.0548 | 14.3 |
| Let the AI decide | 71 | 986 | 325 (33.0%) | 511 (51.8%) | 148 (15.0%) | 2.18 | 3.81 | 0.0184 | 11.6 |
| Only my file | 3 | 47 | 19 (40.4%) | 28 (59.6%) | 0 (0.0%) | 0.07 | 0.14 | 0.0108 | 7.4 |

Generated pictures kept: 277; refused by the checks (words not on the slide, the title written in the picture, a wrong figure): 107.

### Academic review

How the review marked every claim, equation and figure in these runs:

| Status | Items |
|---|---|
| unverified | 443 |
| source_supported | 402 |
| figure_checked | 72 |
| ai_explanation | 31 |
| potential_error | 17 |
| externally_supported | 13 |
| outdated | 3 |
| source_figure | 2 |

## Educational video

| Period | Runs | Chapters | Passed | Needs review | Failed | MP4 made | Minutes of video | Text model ($) | Pictures and voice ($) | Cost per minute ($) | Work seconds per video minute |
|---|---|---|---|---|---|---|---|---|---|---|---|
| November (first versions) | 45 | 62 | 0 (0.0%) | 39 (62.9%) | 23 (37.1%) | 12 (19.4%) | not recorded | 3.14 | 0.90 | n/a | n/a |
| December (current pipeline) | 48 | 94 | 6 (6.4%) | 71 (75.5%) | 17 (18.1%) | 11 (11.7%) | 109.2 | 1.03 | 1.65 | 0.025 | 107 |

Checks that failed most often on a chapter:

| Check | Chapters |
|---|---|
| stage | 11 |
| education_review | 6 |
| education_scenes | 5 |
| generation | 5 |
| video_length | 2 |
| narration_source | 2 |
| math_narration | 1 |
