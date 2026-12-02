"""Check the saved pages of finished runs again with today's text checks, without any model call.

    uv run python scripts/recheck_saved_pages.py                  # every product run in evaluation/runs.csv
    uv run python scripts/recheck_saved_pages.py <run id> [...]   # these runs

For each slide the added and lost text checks run again on the page the run saved, against the slide's source
text as the deck reads it now (the reader fixes apply too). A slide that failed either check before and passes
both now is counted as recovered; one that passed before and fails now is counted as broken, and listed. Used
after the evaluation's check and reader fixes (EVALUATION_PLAN.md, "What follows"): the same pages, measured
again.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import config  # noqa: E402
from pipeline.checks.text_source import check_text  # noqa: E402
from pipeline.figures import AI_IMAGE_LABEL  # noqa: E402
from pipeline.schemas import Deck  # noqa: E402

TEXT_CHECKS = ("added_text", "lost_text")


def _run_ids() -> list[str]:
    if sys.argv[1:]:
        return sys.argv[1:]
    with (ROOT / "evaluation" / "runs.csv").open(encoding="utf-8") as handle:
        return [row["run_id"] for row in csv.DictReader(handle) if row["mode"] == "slides" and row["run_id"]]


def recheck(run_id: str) -> dict:
    run = json.loads((config.RUNS_DIR / run_id / "run.json").read_text(encoding="utf-8"))
    deck = Deck.model_validate_json((config.DECKS_DIR / run["deck_id"] / "deck.json").read_text(encoding="utf-8"))
    slides = {slide.number: slide for slide in deck.slides}
    knobs = run.get("knobs") or {}
    if knobs.get("enhancement") == "pdf_enhance":
        # PDF to Slides checks against its split source and allows teaching prose: not reproduced here.
        raise ValueError("a PDF to Slides run: its checks are not reproduced by this script")
    # As run_checks calls the text check (pipeline/checks/__init__.py).
    ui_words = [w.strip() for w in str(knobs.get("ui_text", "")).split(",")] + [AI_IMAGE_LABEL,
                                                                                str(knobs.get("footer_text") or "")]
    strictness = knobs.get("text_match", 0.6)
    if knobs.get("enhancement") == "pdf_enhance":
        strictness = min(float(strictness), 0.45)
    out = {"run": run_id, "slides": 0, "failed_before": 0, "failed_now": 0, "recovered": [], "broken": []}
    for entry in run.get("results") or []:
        page = config.RUNS_DIR / run_id / f"s{entry['slide']}_r{entry.get('repeat', 1)}.html"
        slide = slides.get(entry["slide"])
        if entry.get("deleted") or slide is None or not page.exists():
            continue
        before = {c["name"]: c["status"] for c in entry.get("checks") or [] if c["name"] in TEXT_CHECKS}
        if not before:
            continue
        shown = set((entry.get("spec") or {}).get("figures") or [])
        now = {c["name"]: c["status"] for c in check_text(
            page.read_text(encoding="utf-8"), slide.source_texts(knobs.get("include_notes", False), shown),
            strictness, ui_words, allowed_texts=slide.source_texts(knobs.get("include_notes", False)),
            blank=slide.blank)}
        failed_before = any(status == "fail" for status in before.values())
        failed_now = any(now.get(name) == "fail" for name in before)
        out["slides"] += 1
        out["failed_before"] += failed_before
        out["failed_now"] += failed_now
        if failed_before and not failed_now:
            out["recovered"].append(entry["slide"])
        if failed_now and not failed_before:
            out["broken"].append(entry["slide"])
    return out


def main() -> None:
    totals = {"slides": 0, "failed_before": 0, "failed_now": 0}
    for run_id in _run_ids():
        try:
            row = recheck(run_id)
        except FileNotFoundError as error:
            print(f"{run_id}: not on this machine ({error.filename})")
            continue
        except ValueError as error:
            print(f"{run_id}: skipped, {error}")
            continue
        for key in totals:
            totals[key] += row[key]
        print(f"{run_id}: {row['slides']} slides, text checks failed on {row['failed_before']} before and "
              f"{row['failed_now']} now; recovered {row['recovered'] or 'none'}; broken {row['broken'] or 'none'}")
    print(f"All: {totals['slides']} slides, failed before {totals['failed_before']}, now {totals['failed_now']}")


if __name__ == "__main__":
    main()
