# Review by people outside the team

The held out evaluation was rated by a developer of SlideShift. This form collects ratings from
people who did not build it, on their own decks or on ours, to check that rating. Results go in
`evaluation/reviews.csv`, one row per reviewer and deck, and are reported in `EVALUATION_PLAN.md`
as they are, including the bad ones.

## Who

Lecturers and teaching assistants first, then students. Three to five reviewers. Each reviewer is
recorded by role only (lecturer, TA, student) and course area, never by name.

## What they review

* **Their own deck (preferred).** They sign in to the review site, upload a deck they teach with,
  choose Slides, and review the result in the editor. This is the fresh case: a deck we never saw.
* **Or one of ours, blind.** The same deck made by two settings (for example two models), sent as
  Version A and Version B in a random order. Which version is which is written down before sending
  and not told to the reviewer.

## The questions

1. Your role and course area.
2. How often do you rebuild or update a lecture deck, and how long does one deck take you?
3. For each version: could you teach with it?
   * **Usable** as it is
   * **Small edits** (under 10 minutes for the deck)
   * **Big edits** (more than 10 minutes)
   * **Not usable**
4. The worst thing you found (one sentence), and the slide number.
5. Did any slide show something wrong that was **not** marked Needs review? Which slide?
6. If you saw two versions: which one would you use, and why?

## How it is scored

* A deck is **accepted** when it is rated Usable or Small edits, the same rule as the held out
  evaluation. The 10 minute line is what separates Small from Big edits: about the time a lecturer
  spends checking a deck before a class, against the 79 hours of preparation per course a term
  reported at UBC (EVALUATION_PLAN.md, who faces this).
* Question 5 is the one that matters most: a wrong slide that was not flagged is a failure of the
  checks, and each one becomes a failure matrix row.
* Agreement with our own rating is reported per deck (the same category or not), with the count of
  reviewers. With 3 to 5 reviewers this is a check of the rating, not a statistic.

## Record

`evaluation/reviews.csv`, with the header:

```
reviewer,role,area,deck,version,setting,rating,minutes_to_fix,worst,unflagged_wrong_slide,preferred
```
