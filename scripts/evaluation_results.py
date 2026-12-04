"""The evaluation results (EVALUATION_PLAN.md), from the runs listed in evaluation/runs.csv.

    uv run python scripts/evaluation_results.py
    uv run python scripts/evaluation_results.py --traces    # from evaluation/traces only
    uv run python scripts/evaluation_results.py --traces --out other.md   # RESULTS.md untouched

Reads each run's own record and writes evaluation/RESULTS.md. A slide is counted as the project page
shows it (pipeline_runner.slide_states): passed, needs review or failed. No model is called.

The full records (data/runs) hold the lecturers' slides and are not committed. Without them, or with
--traces, it reads the redacted traces in evaluation/traces (scripts/export_traces.py), which carry
every number used here and each slide's state, so a reviewer can rebuild RESULTS.md from the
repository alone.
"""

import csv
import json
import random
import statistics
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.pipeline_runner import slide_states
from pipeline import config

SHEET = ROOT / "evaluation" / "runs.csv"
TRACES = ROOT / "evaluation" / "traces"
OUT = ROOT / "evaluation" / "RESULTS.md"
ACCEPTED_RATINGS = {"usable", "small edits"}
MODES = {
    "slides": "Slides",
    "lesson": "Interactive lecture",
    "baseline": "Baseline (raw HTML, no repairs)",
}


def first_attempt_passed(result: dict) -> bool:
    """Whether the first model reply passed every check, before any repair."""
    attempts = result.get("attempts") or []
    checks = (attempts[0].get("checks") if attempts else None) or {}
    return bool(checks) and "fail" not in checks.values()


def measure(run: dict) -> dict:
    """The numbers of one finished run, from its full record or its redacted trace."""
    redaction = run.get("redaction") or {}
    states = redaction["slide_states"] if "slide_states" in redaction else slide_states(run)
    slides = len(states) or 1
    passed = sum(state == "pass" for state in states.values())
    summary = run.get("summary") or {}
    results = [r for r in run.get("results", []) if r.get("repeat", 1) == 1]
    lecture = any(r.get("slide") == 0 for r in results)
    first = (sum(first_attempt_passed(r) for r in results) / len(results)) if results else 0.0
    failed_checks: dict[str, int] = {}
    for name, counts in (summary.get("checks") or {}).items():
        if counts.get("fail"):
            failed_checks[name] = counts["fail"]
    cost = float(summary.get("cost") or 0)
    return {
        "status": run.get("status"),
        "slides": len(states),
        "passed": passed,
        "review": sum(state == "review" for state in states.values()),
        "failed": sum(state == "fail" for state in states.values()),
        "pass_rate": passed / slides,
        "first_attempt": first,
        "first_attempt_unit": "page" if lecture else "slides",
        "cost": cost,
        "cost_per_pass": cost / passed if passed else None,
        "seconds": float(summary.get("wall_seconds") or 0),
        "failed_checks": failed_checks,
    }


def spread(values: list[float]) -> str:
    if not values:
        return "n/a"
    mean = statistics.mean(values)
    if len(values) == 1:
        return f"{mean:.2f}"
    sd = statistics.stdev(values)
    return f"{mean:.2f} (min {min(values):.2f}, max {max(values):.2f}, sd {sd:.2f})"


def interval(
    group: list[tuple[dict, dict]], value: Callable[[dict], tuple[float, float]], draws: int = 10000
) -> tuple[float, float, float]:
    """A 95% interval by a two stage bootstrap: decks drawn with replacement, then the repeats of
    each drawn deck. Slides of one deck are not independent, so the deck is what is resampled.
    value(numbers) gives (numerator, denominator) for one run. A fixed seed keeps RESULTS.md
    reproducible."""
    get = value
    decks: dict[str, list[tuple[float, float]]] = {}
    for row, n in group:
        decks.setdefault(row["deck"], []).append(get(n))
    names = sorted(decks)
    rng = random.Random(503)  # noqa: S311 (a fixed seed for a statistic, not for security)
    estimates = []
    for _ in range(draws):
        top = bottom = 0.0
        for deck in rng.choices(names, k=len(names)):
            for a, b in rng.choices(decks[deck], k=len(decks[deck])):
                top += a
                bottom += b
        estimates.append(top / bottom if bottom else 0.0)
    estimates.sort()
    all_top = sum(get(n)[0] for _, n in group)
    all_bottom = sum(get(n)[1] for _, n in group)
    point = all_top / all_bottom if all_bottom else 0.0
    return point, estimates[int(0.025 * draws)], estimates[int(0.975 * draws) - 1]


def accepted(row: dict, numbers: dict) -> bool | None:
    rating = row["rating"].strip().lower()
    if not rating:
        return None
    return rating in ACCEPTED_RATINGS


def record_path(run_id: str, traces_only: bool) -> Path | None:
    """The run's full record, or else its redacted trace."""
    if not config.ID_PATTERN.fullmatch(run_id):
        return None
    full: Path = config.RUNS_DIR / run_id / "run.json"
    trace = TRACES / f"{run_id}.json"
    if not traces_only and full.exists():
        return full
    return trace if trace.exists() else None


def main(arguments: list[str]) -> None:
    traces_only = "--traces" in arguments
    out = Path(arguments[arguments.index("--out") + 1]) if "--out" in arguments else OUT
    rows = [row for row in csv.DictReader(SHEET.open(encoding="utf-8")) if row["run_id"].strip()]
    if not rows:
        raise SystemExit(f"No run ids in {SHEET} yet.")
    measured = []
    for row in rows:
        run_id = row["run_id"].strip()
        path = record_path(run_id, traces_only)
        if path is None:
            raise SystemExit(
                f"Run {run_id!r} ({row['deck']} {row['mode']} {row['repeat']}) was not found."
            )
        run = json.loads(path.read_text(encoding="utf-8"))
        if run.get("status") in {"running", "queued"}:
            raise SystemExit(f"Run {run_id} has not finished.")
        measured.append((row, measure(run)))

    lines = [
        "# Evaluation results",
        "",
        "Written by `scripts/evaluation_results.py` from `evaluation/runs.csv` "
        f"({len(measured)} runs). "
        "A run is accepted when the lecturer rates it Usable or Small edits (EVALUATION_PLAN.md).",
        "",
    ]

    lines += [
        "## By mode",
        "",
        "| Mode | Runs | Slides | Passed | Needs review | Failed | Pass rate per run "
        "| First attempt passed | Cost per run ($) | Cost per passed slide ($) | Time (s) "
        "| Accepted |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mode, label in MODES.items():
        group = [(row, n) for row, n in measured if row["mode"] == mode]
        if not group:
            continue
        total = sum(n["slides"] for _, n in group)
        passed = sum(n["passed"] for _, n in group)
        review = sum(n["review"] for _, n in group)
        failed = sum(n["failed"] for _, n in group)
        cost = sum(n["cost"] for _, n in group)
        decided = [accepted(row, n) for row, n in group if accepted(row, n) is not None]
        unit = group[0][1]["first_attempt_unit"]
        # With no slide passed there is no cost per passed slide; the cost and time still count.
        per_pass = f"{cost / passed:.4f}" if passed else f"none passed ({cost:.3f} spent)"
        lines.append(
            f"| {label} | {len(group)} | {total} | {passed} ({passed / total:.1%}) | "
            f"{review} ({review / total:.1%}) | {failed} ({failed / total:.1%}) | "
            f"{spread([n['pass_rate'] for _, n in group])} | "
            f"{spread([n['first_attempt'] for _, n in group])} "
            f"({'whole lecture page' if unit == 'page' else 'share of slides'}) | "
            f"{spread([n['cost'] for _, n in group])} | {per_pass} | "
            f"{spread([n['seconds'] for _, n in group])} | "
            f"{(f'{sum(decided)} of {len(decided)}' if decided else 'not rated')} |"
        )
    lines.append(
        "\nCounted as the project page shows them (pipeline_runner.slide_states). A slide fails "
        "when a check fails on it. It needs review when no check failed but one warned (Slides), "
        "or, in a lecture, when some of its words changed, a screen made from it holds text the "
        "model wrote, or a diagram from it could not be verified."
    )
    lines.append("")

    lines += [
        "## By deck",
        "",
        "| Deck | Mode | Pass rate per repeat | Cost per repeat ($) | Time per repeat (s) "
        "| Ratings |",
        "|---|---|---|---|---|---|",
    ]
    for deck in sorted({row["deck"] for row, _ in measured}):
        for mode in MODES:
            group = [(row, n) for row, n in measured if row["deck"] == deck and row["mode"] == mode]
            if group:
                rates = ", ".join(format(n["pass_rate"], ".0%") for _, n in group)
                costs = ", ".join(format(n["cost"], ".3f") for _, n in group)
                times = ", ".join(format(n["seconds"], ".0f") for _, n in group)
                ratings = ", ".join(row["rating"] or "-" for row, _ in group)
                lines.append(
                    f"| {deck} | {MODES[mode]} | {rates} | {costs} | {times} | {ratings} |"
                )
    lines.append("")

    lines += [
        "## Uncertainty",
        "",
        "95% intervals by a two stage bootstrap (10,000 draws, seed 503): the 3 decks drawn "
        "with replacement, then the repeats of each drawn deck. The deck is the unit because "
        "slides of one deck pass or fail together. With 3 decks these intervals are wide on "
        "purpose: they say how much a fourth deck could move the result.",
        "",
        "| Measure | Estimate | 95% interval |",
        "|---|---|---|",
    ]
    by_mode = {mode: [(row, n) for row, n in measured if row["mode"] == mode] for mode in MODES}
    for mode, label in MODES.items():
        if by_mode[mode]:
            point, low, high = interval(by_mode[mode], lambda n: (n["passed"], n["slides"]))
            lines.append(f"| {label}: slides passed | {point:.1%} | {low:.1%} to {high:.1%} |")
            point, low, high = interval(
                by_mode[mode], lambda n: (n["passed"] + n["review"], n["slides"])
            )
            lines.append(
                f"| {label}: slides not failed (passed or flagged) | {point:.1%} | "
                f"{low:.1%} to {high:.1%} |"
            )
    if by_mode["slides"] and by_mode["baseline"]:
        base = {(row["deck"], row["repeat"]): n for row, n in by_mode["baseline"]}
        paired = [
            (
                row,
                {
                    "gain": n["passed"] - base[(row["deck"], row["repeat"])]["passed"],
                    "slides": n["slides"],
                },
            )
            for row, n in by_mode["slides"]
            if (row["deck"], row["repeat"]) in base
        ]
        point, low, high = interval(paired, lambda n: (n["gain"], n["slides"]))
        lines.append(
            f"| Slides minus the baseline, same deck and repeat | {point:+.1%} | "
            f"{low:+.1%} to {high:+.1%} |"
        )
    lines.append("")

    lines += [
        "## Every run",
        "",
        "| Deck | Mode | Repeat | Run | Slides | Passed | Needs review | Failed "
        "| Checks failed (slides) | "
        "Cost ($) | Time (s) | Rating |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row, n in measured:
        checks = (
            ", ".join(f"{name} {count}" for name, count in sorted(n["failed_checks"].items()))
            or "none"
        )
        lines.append(
            f"| {row['deck']} | {MODES.get(row['mode'], row['mode'])} | {row['repeat']} | "
            f"{row['run_id']} | {n['slides']} | {n['passed']} | {n['review']} | {n['failed']} | "
            f"{checks} | {n['cost']:.4f} | "
            f"{n['seconds']:.0f} | {row['rating'] or '-'} |"
        )
    lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out} from {len(measured)} runs.")


if __name__ == "__main__":
    main(sys.argv[1:])
