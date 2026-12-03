# PDF to Slides and the educational video: real runs

Written by `scripts/pdf_video_report.py` from every finished real model run of the two modes on the development machine. These are development runs, changed and tuned on as they were made: operating evidence of cost, time and how runs end, not held-out results. Text model, pictures (Gemini image model) and voice are all counted. A slide or chapter fails when a check fails on it, and needs review when none failed but one warned.

Total spent: **$21.33** (PDF to Slides $14.61, video $6.72).

## PDF to Slides

| Period | Runs | Slides | Passed | Needs review | Failed | Text model ($) | Pictures ($) | Cost per passed slide ($) | Seconds per slide |
|---|---|---|---|---|---|---|---|---|---|
| December (current pipeline) | 37 | 671 | 232 (34.6%) | 409 (61.0%) | 30 (4.5%) | 1.72 | 9.28 | 0.0474 | 16.1 |
| November (first versions) | 59 | 797 | 255 (32.0%) | 410 (51.4%) | 130 (16.3%) | 1.60 | 2.01 | 0.0141 | 10.3 |

### By visual choice (wizard step 5)

| Visual choice | Runs | Slides | Passed | Needs review | Failed | Text model ($) | Pictures ($) | Cost per passed slide ($) | Seconds per slide |
|---|---|---|---|---|---|---|---|---|---|
| Fully illustrated | 20 | 418 | 140 (33.5%) | 266 (63.6%) | 12 (2.9%) | 1.01 | 6.66 | 0.0548 | 14.3 |
| Let the AI decide | 73 | 1003 | 328 (32.7%) | 525 (52.3%) | 148 (14.8%) | 2.24 | 4.49 | 0.0205 | 12.3 |
| Only my file | 3 | 47 | 19 (40.4%) | 28 (59.6%) | 0 (0.0%) | 0.07 | 0.14 | 0.0108 | 7.4 |

Generated pictures kept: 289; refused by the checks (words not on the slide, the title written in the picture, a wrong figure): 111.

### Academic review

How the review marked every claim, equation and figure in these runs:

| Status | Items |
|---|---|
| unverified | 444 |
| source_supported | 418 |
| figure_checked | 85 |
| ai_explanation | 34 |
| potential_error | 17 |
| externally_supported | 13 |
| outdated | 3 |
| source_figure | 2 |

## Educational video

| Period | Runs | Chapters | Passed | Needs review | Failed | MP4 made | Minutes of video | Text model ($) | Pictures and voice ($) | Cost per minute ($) | Work seconds per video minute |
|---|---|---|---|---|---|---|---|---|---|---|---|
| November (first versions) | 45 | 62 | 1 (1.6%) | 38 (61.3%) | 23 (37.1%) | 12 (19.4%) | not recorded | 3.14 | 0.90 | n/a | n/a |
| December (current pipeline) | 48 | 94 | 20 (21.3%) | 57 (60.6%) | 17 (18.1%) | 11 (11.7%) | 109.2 | 1.03 | 1.65 | 0.025 | 107 |

A chapter's state is the one the app shows: it needs review while an AI written explanation waits for the lecturer's approval (255 explanations were waiting in December's chapters); its other warnings are information. Why chapters failed, in every run:

| Reason | Chapters |
|---|---|
| The animation failed its checks | 11 |
| Other | 10 |
| The script failed its checks, no video made | 9 |
| The source review stopped the chapter | 5 |
| Code error (ValueError in video_plan.py) | 3 |
| Code error (KeyError in pipeline.py) | 1 |
| Code error (IndexError in video_plan.py) | 1 |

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
