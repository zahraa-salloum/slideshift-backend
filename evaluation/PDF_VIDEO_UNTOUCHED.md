# PDF to Slides and the video on decks we never tuned on

Written by `scripts/untouched_report.py` from saved runs, no model call. A deck counts when it was run once only and neither its file name nor its topic words appear in a failure matrix, an evaluation or design document or a commit, so nothing was changed for it. Each is that deck's first and only real run, with the code of its day (29 November to 3 December 2026), Gemini 3.5 Flash Lite.

## PDF to Slides: lectures and papers

| Deck | Subject | Run | Day | Slides | Passed | Needs review | Failed |
|---|---|---|---|---|---|---|---|
| 1-s2.0-S1746809424005056-main.pdf | Research paper (biomedical signal processing journal) | cd888455a890 | 2026-11-29 | 94 | 33 | 56 | 5 |
| BIOM 505_CA 1_Reprs_SP 25.pdf | Biomedical engineering, course assignment slides | e5bf7690c276 | 2026-12-03 | 8 | 3 | 3 | 2 |
| Conference_Paper_2025[1].pdf | Research paper (conference) | 5747c9fd7d67 | 2026-11-30 | 28 | 5 | 21 | 2 |
| EECE 312L-Experiment 1 Summary slides.pdf | Electrical engineering lab, experiment summary | f3b107cfdb00 | 2026-11-30 | 35 | 17 | 17 | 1 |
| Gausss Law.pdf | Physics, Gauss's law | f77fca55fb3b | 2026-12-02 | 34 | 13 | 17 | 4 |
| Phys211_Kirchhoff_Solved Problems.pdf | Physics, Kirchhoff's laws (solved problems) | 39e6122eb389 | 2026-12-02 | 14 | 5 | 9 | 0 |
| Solved Problems on Ordinary Pts  Euler Equations.pdf | Mathematics, ODEs at ordinary points, Euler equations | 3b18849364ac | 2026-12-02 | 12 | 4 | 8 | 0 |
| s11571-024-10109-w.pdf | Research paper (cognitive neurodynamics journal) | 3ceda423aa26 | 2026-11-29 | 41 | 7 | 34 | 0 |

**8 decks, 266 slides: 87 passed (32.7%), 165 need review (62.0%), 14 failed (5.3%).** Cost $0.76 (pictures $0.14), $0.009 per passed slide. Generated pictures: 5 made, 16 refused by the checks.

## Synthetic test PDFs (made to be unseen, very short)

3 PDFs, 9 slides: 3 passed, 6 need review, 0 failed.

## Educational video

| Deck | Subject | Run | Day | Chapters | Passed | Needs review | Failed |
|---|---|---|---|---|---|---|---|
| meisel-2020-antiepileptic-drugs-induce-subcritical-dynamics-in-human-cortical-networks.pdf | Research paper (epilepsy, cortical networks) | 84ba7578b3b1 | 2026-12-02 | 3 | 2 | 1 | 0 |

## Limits

* The decks were chosen after the runs, by a rule that can be checked, not before them.
* Only one video deck passes the rule, so the video result is an example, not a rate.
* Several runs used the code of late November, older than the release.
* No lecturer rated these decks: passed, review and failed are the app's own checks.
* A video chapter waits for review whenever the AI wrote an explanation in its own words (the app's rule).
