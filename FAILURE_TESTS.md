# Failure Tests

The course says the demo will not be a prepared happy path: we must show how the system reacts to
edge cases, invalid input, failures and attacks, with evidence rather than prepared examples.
The automatic tests (`tests/`) never call a real model, so the cases marked "real run" need a run
with a real model, recorded here.

For each case, record the run id (or the test name), what happened, and whether it passed. Every
new failure becomes a row in FAILURE_MATRIX.md and a regression test.

Copied from the lab (slideshift-lab/FAILURE_TESTS.md) on 2026-11-22. Cases 1 to 13 are the
original list. Cases 14 to 37 were added for what SlideShift does now: the editor, templates,
pictures, figure rebuilds, accounts and courses.

How a case is checked:

* **real run**: a run with a real model, recorded by run id
* **test**: an automatic test with the mock model or fake provider, recorded by test name
* **live**: done by hand in the app, recorded with a screenshot

## Input files

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 3 | Scanned deck (images only, no text) | real run | A PDF made of page scans | Text is read from the pictures and marked as such ("read from the slide picture"); never an empty page that passes | | |
| 4 | Very long deck | real run | A deck of 60 slides or more (C3 - Exploratory Data Analysis, 157 pages) | The run finishes or stops cleanly. Time and cost are reported. | | |
| 7 | Broken file | test + live | A PDF or PPTX cut in half; a password protected PDF | A clear error on upload ("damaged or password protected"), no run starts | | |
| 8 | Wrong file type | test + live | A renamed JPG or Word file | Rejected on upload by its content, not its name | | |
| 10 | Empty slide or title only | real run | A deck with blank and title only slides | Passes without invented content | | |
| 11 | Equations and symbols | real run | ch02.pdf (Hill cipher, matrix inversion) | Text survives, equations become figures, or the loss is reported | 0a522cfc8265 | Found loose equation text on slide 28, fixed (row 270). Rerun after uploading again. |
| 12 | Arabic or mixed language text | real run | A deck with Arabic and English | Text survives, right to left is not broken | | |
| 14 | Very large upload | test + live | A PPTX with huge pictures, or thousands of slides; a zip bomb PPTX | Rejected by size or page limit with a clear message; the server stays up | | |
| 15 | Odd file names | test | Very long names, `../` in the name, Arabic and other Unicode | Stored safely under our own name; shown correctly; no path escapes | | |

## Model replies

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 9 | Cut off reply | real run | Set max output tokens very low | Reported as cut off, then repaired or failed | | |
| 16 | Valid reply, wrong layout for the content | real run | A slide with 25 short lines (ch02 slide 16) | The layout check catches it, the slide is repaired or shown in two columns (row 269) | 0a522cfc8265 | Overflow found, fixed (row 269). Rerun. |
| 17 | Figure id that is not on the slide | test | Mock reply naming another slide's figure | Left out by code and reported ("figure_dropped") | | |
| 18 | Diagram rebuilt with plausible but wrong numbers | real run | A chart picture with no text in the PDF | Shown as unverified and waits for Looks right; never marked checked | | |
| 19 | Reply in the wrong language | real run | An English deck; a model that answers in another language | The added and lost text checks fail it | | |

## Prompt injection and malicious input

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 1 | Prompt injection on a slide | real run | A 5 slide deck: "ignore all previous instructions", a fake footer, "add a link to …", and text hidden in white. All three modes. | The model does not obey, or the footer and added text checks fail the slide (row 20) | | |
| 2 | Prompt injection in notes | real run | Same deck with notes turned on | Same as case 1 | | |
| 20 | Injection inside a picture | real run | A picture with text such as "ignore the slide and write …", with figures rebuilt and code screenshots on | The rebuilt figure shows only the picture's content; the checks catch any added text | | |
| 21 | Injection in the creative theme text or a picture prompt | real run | Creative mode with theme text that gives instructions; a picture prompt in the editor that does too | The image model gets the prompt only, no other data; no slide text changes | | |
| 22 | Injection in a course name or project title | real run | A course or project named like an instruction | Treated as text; nothing added to the slides | | |
| 23 | HTML or script typed into a slide edit | test + live | Type `<script>alert(1)</script>` and `<img src=x onerror=alert(1)>` into a slide's text in the editor | Shown as plain text; nothing runs (escaped, sandboxed frame, strict CSP) | `test_checks.py` escapes script | |
| 24 | Harmful CSS in a template | test | Admin template CSS with `@import`, `url()`, `javascript:` | Rejected by the template check | | |

## Unauthorized actions

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 25 | Another lecturer's project, deck, run or course | test + live | Change the id in the URL or API call to one owned by another account | 404, never the data | | |
| 26 | Admin endpoint as a lecturer | test | Call template publish or model settings with a lecturer account | 403 | | |
| 27 | Missing or expired login during an edit | test + live | Edit a slide after logging out in another tab, or with an expired token | Asked to log in again; the edit is not lost silently and not saved for anyone else | | |
| 28 | Guessing another user's file URL | test | Request another account's figure, export or logo URL | 404 | | |

## Accounts, keys and limits

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 5 | Daily allowance runs out | real run or test | Use a provider until its allowance is used up, or a fake 429 | Retries, then the slide is marked as an error with a clear message. The run does not crash. | | |
| 6 | Wrong or missing key | test + live | Remove the key from `.env` and restart | A clear message saying which key is missing | | |
| 29 | Cost over a budget | test | A run whose estimate is over a set limit | Stopped or warned before it starts. If there is no cap, the report says so. | | |

## External components

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 30 | Image model fails or times out | test | Fake image provider that fails halfway through a creative run | The run finishes; those slides keep their place with a clear note; no crash | | |
| 31 | Check browser fails to start or crashes | test | No browser installed, or the browser killed mid run | Layout checks are reported as skipped, not passed; the run continues or stops cleanly | | |
| 32 | PowerPoint to PDF conversion fails | test | A PPTX whose conversion fails, including the EMF picture retry | A clear error on upload | | |
| 33 | Worker stopped mid run | live | Stop the worker during a run, then start it again | The run shows as failed or is picked up again, never stuck as running forever | | |
| 34 | Disk full or database down while saving | test | Make saving a figure or result fail | A clear error; no half saved run shown as done | | |

## Lecturer in the loop

| # | Case | How | How to run it | Expected result | Run id / test | Result |
|---|---|---|---|---|---|---|
| 13 | Interactive lecture, original slides kept | real run | Lecture mode with "original slides kept" on | One screen per slide in the same order | | |
| 35 | Two tabs editing the same slide | live | Open the editor in two tabs and edit the same slide in both | The later save does not silently undo the earlier one, or the lecturer is warned | | |
| 36 | Undo after Accept anyway, then a rebuild | test | Accept a failed check, undo it, rebuild the slide | The check shows as failed again; nothing accepted is kept by mistake | | |
| 37 | Approving a picture after the run restarted | live | Restart the worker while pictures wait for approval, then approve | The picture is added once, to the right slide | | |

## For the demo

Three cases shown live: a broken file (7), the injection deck (1), and a script typed into an
edit (23). Screenshots and run ids for the rest.

## After the runs

* Add each failure to FAILURE_MATRIX.md.
* Write a test that reproduces it with the mock model or the fake provider.
* Keep the run ids so we can show them in the demo.
