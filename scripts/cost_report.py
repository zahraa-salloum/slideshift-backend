"""The cost of every real model run on this machine, from each run's own record.

    uv run python scripts/cost_report.py

Writes evaluation/COSTS.md. These are development runs too, tuned on as they were made, so they are
operating evidence (what a run costs and how long it takes as the deck and the mode change), never
results: the held-out results are in evaluation/RESULTS.md. Every model call is counted, repairs and
calls for slides that still failed too. Runs with the offline mock model are left out. No model is
called.
"""

import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.pipeline_runner import slide_states
from pipeline import config

OUT = ROOT / "evaluation" / "COSTS.md"
# PDF to Slides and video, with the cost of pictures and voice, are in PDF_SLIDES_AND_VIDEO.md (pdf_video_report.py).
COMPANION = ("PDF to Slides and video runs, kept apart and with the cost of pictures and voice, are in "
             "`evaluation/PDF_SLIDES_AND_VIDEO.md` (`scripts/pdf_video_report.py`).")
SHEET = ROOT / "evaluation" / "runs.csv"
MODES = {"template": "Slides", "lesson": "Interactive lecture", "raw_html": "Raw HTML baseline"}
SIZES = [(1, 15, "1 to 15 slides"), (16, 35, "16 to 35 slides"), (36, 10_000, "36 slides or more")]


def _tokens(attempt: dict) -> int:
    return int(attempt.get("input_tokens") or 0) + int(attempt.get("output_tokens") or 0)


def measure(run: dict) -> dict | None:
    """The numbers of one finished real model run, or None for a mock or unfinished one."""
    if run.get("provider") in (None, "mock") or "mock" in str(run.get("model")):
        return None
    if run.get("status") in ("running", "queued"):
        return None
    summary = run.get("summary") or {}
    cost = float(summary.get("cost") or 0)
    states = slide_states(run) if run.get("status") == "done" else {}
    slides = len(run.get("slides") or []) or len(states)
    # Spending split by the tokens of each call: the same price per token within a run.
    repair = everything = failed_slides = 0
    for result in run.get("results") or []:
        for attempt in result.get("attempts") or []:
            used = _tokens(attempt)
            everything += used
            if attempt.get("kind") == "repair":
                repair += used
            if result.get("slide") and states.get(str(result["slide"])) == "fail":
                failed_slides += used
    share = (lambda part: cost * part / everything) if everything else (lambda part: 0.0)
    return {
        "id": run["id"],
        "mode": run["knobs"].get("output_mode"),
        "status": run.get("status"),
        "slides": slides,
        "passed": sum(state == "pass" for state in states.values()),
        "failed": sum(state == "fail" for state in states.values()),
        "cost": cost,
        "repair_cost": share(repair),
        "failed_slide_cost": share(failed_slides),
        "seconds": float(summary.get("wall_seconds") or 0),
        "calls": int(summary.get("calls") or 0),
        "date": str(run.get("created", ""))[:10],
    }


def _row(label: str, group: list[dict]) -> str:
    slides = sum(n["slides"] for n in group) or 1
    passed = sum(n["passed"] for n in group)
    cost = sum(n["cost"] for n in group)
    per_slide = [n["cost"] / n["slides"] for n in group if n["slides"]]
    seconds = [n["seconds"] / n["slides"] for n in group if n["slides"] and n["seconds"]]
    per_pass = f"{cost / passed:.4f}" if passed else "none passed"
    return (
        f"| {label} | {len(group)} | {slides} | {cost:.2f} | {statistics.mean(per_slide):.4f} "
        f"(min {min(per_slide):.4f}, max {max(per_slide):.4f}) | {per_pass} | "
        f"{statistics.mean(seconds):.1f} | {passed / slides:.0%} |"
    )


def main() -> None:
    evaluation = set()
    if SHEET.exists():
        evaluation = {row["run_id"] for row in csv.DictReader(SHEET.open(encoding="utf-8"))}
    runs = []
    for path in sorted(config.RUNS_DIR.glob("*/run.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        numbers = measure(run)
        if numbers:
            runs.append(numbers)
    if not runs:
        raise SystemExit("No real model runs found.")
    done = [n for n in runs if n["status"] == "done"]
    unfinished = [n for n in runs if n["status"] != "done"]
    total = sum(n["cost"] for n in runs)
    dates = sorted(n["date"] for n in runs)
    header = (
        "| {first} | Runs | Slides | Total cost ($) | Cost per slide ($), mean of runs | "
        "Cost per passed slide ($) | Seconds per slide | Slides passed |"
    )
    rule = "|---|---|---|---|---|---|---|---|"
    lines = [
        "# Cost of the real runs",
        "",
        "Written by `scripts/cost_report.py` from every real model run on the development machine "
        f"({len(runs)} runs, {dates[0]} to {dates[-1]}, all with the product model, "
        f"`models/gemini-3.5-flash-lite`), {len(evaluation & {n['id'] for n in runs})} of them the "
        "held-out evaluation. These are development runs: operating evidence of cost and time, not "
        "results (those are in `RESULTS.md`). Every model call is counted, repairs and calls for "
        "slides that still failed too.",
        "",
        f"Total spent: **${total:.2f}**. Runs that did not finish: {len(unfinished)} "
        f"(${sum(n['cost'] for n in unfinished):.2f} spent on them).",
        "",
        COMPANION,
        "",
        "## By mode",
        "",
        header.format(first="Mode"),
        rule,
    ]
    for mode, label in MODES.items():
        group = [n for n in done if n["mode"] == mode]
        if group:
            lines.append(_row(label, group))
    lines += ["", "## By deck size", "", header.format(first="Mode and size"), rule]
    for mode, label in MODES.items():
        for low, high, size in SIZES:
            group = [n for n in done if n["mode"] == mode and low <= n["slides"] <= high]
            if group:
                lines.append(_row(f"{label}, {size}", group))
    lines += [
        "",
        "## Where the money goes",
        "",
        "| Mode | Repairs: share of the cost | Spent on slides that still failed | "
        "Calls per slide |",
        "|---|---|---|---|",
    ]
    for mode, label in MODES.items():
        group = [n for n in done if n["mode"] == mode]
        if not group:
            continue
        cost = sum(n["cost"] for n in group) or 1
        slides = sum(n["slides"] for n in group) or 1
        failed = sum(n["failed_slide_cost"] for n in group)
        failed_note = f"{failed / cost:.0%}" if mode != "lesson" else "n/a (one page)"
        lines.append(
            f"| {label} | {sum(n['repair_cost'] for n in group) / cost:.0%} | {failed_note} | "
            f"{sum(n['calls'] for n in group) / slides:.2f} |"
        )
    lines += [
        "",
        "Repairs and failed slides are split by the tokens of each call, at the run's own price "
        "per token. A lecture is planned and checked as one page, so its spending is not split by "
        "slide.",
        "",
    ]
    by_day: dict[str, float] = defaultdict(float)
    for n in runs:
        by_day[n["date"]] += n["cost"]
    lines += ["## By day", "", "| Day | Runs | Cost ($) |", "|---|---|---|"]
    for day in sorted(by_day):
        count = sum(1 for n in runs if n["date"] == day)
        lines.append(f"| {day} | {count} | {by_day[day]:.2f} |")
    lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} from {len(runs)} runs, ${total:.2f} in all.")


if __name__ == "__main__":
    main()
