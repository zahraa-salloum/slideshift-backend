"""Matched holdout comparison: SlideShift against a simple baseline on the same untouched decks.

    python scripts/holdout_compare.py <folder or PDF> [...] --settings <run id> [--out <folder>]

Each PDF is read once (like an upload) and converted twice with the same model:

* SlideShift: the settings of a saved product run (`--settings`), for example a PDF to Slides run.
* Baseline: the model writes each slide's HTML itself (output mode raw_html), one attempt, no
  repair, no planning, no visuals. The same checks judge both, so the difference is the design,
  not the measurement.

Every attempt is recorded, failed runs included: slides, slides that passed every check, the
failures of each check, model calls, tokens, cost and time. Results go to
`<out>/holdout_<date>.csv` and a Markdown summary. The decks must be untouched (never used while
developing) and shareable; the script prints each file's SHA-256 so the report can name them
without publishing them. The API key is read from .env and never printed.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))

from pipeline import config, pipeline
from pipeline.ingest import ingest
from pipeline.schemas import RunRequest, Theme

BASELINE = {
    "output_mode": "raw_html",
    "repair_loops": 0,
    "video": False,
    "academic_lesson": False,
    "figure_mode": "keep",
    "picture_mode": "keep",
    "ai_explanations": False,
}
CHECKS = ("format", "colors", "added_text", "lost_text", "layout", "figures")


def _pdfs(paths: list[str]) -> list[Path]:
    found = []
    for item in map(Path, paths):
        found += sorted(item.glob("*.pdf")) if item.is_dir() else [item]
    return found


def _upload(pdf: Path) -> object:
    deck_id = uuid.uuid4().hex[:12]
    folder = config.DECKS_DIR / deck_id
    folder.mkdir(parents=True)
    target = folder / "source.pdf"
    shutil.copyfile(pdf, target)
    deck = ingest(target, deck_id, pdf.name)
    (folder / "deck.json").write_text(deck.model_dump_json(), encoding="utf-8")
    return deck


def _run(deck, settings: dict, knobs: dict, label: str) -> dict:
    request = RunRequest(
        deck_id=deck.id,
        slides=[s.number for s in deck.slides],
        provider=settings["provider"],
        model=settings["model"],
        theme=Theme(**settings["theme"]),
        knobs=knobs,
        label=label,
    )
    started = time.perf_counter()
    run = pipeline.start_run(request)
    while True:
        time.sleep(5)
        state = pipeline.get_run(run["id"]) or {}
        if state.get("status") not in {"running", "queued"}:
            break
    record = json.loads((config.RUNS_DIR / run["id"] / "run.json").read_text(encoding="utf-8"))
    summary = record.get("summary") or {}
    checks = summary.get("checks") or {}
    row = {
        "run": run["id"],
        "status": record.get("status"),
        "error": (record.get("error") or "")[:120],
        "slides": summary.get("slides", 0),
        "passed": summary.get("passed", 0),
        "calls": summary.get("calls", 0),
        "input_tokens": summary.get("input_tokens", 0),
        "output_tokens": summary.get("output_tokens", 0),
        "cost": round(float(summary.get("cost") or 0) + float(record.get("extra_cost") or 0), 6),
        "seconds": round(time.perf_counter() - started, 1),
    }
    for name in CHECKS:
        row[f"fail_{name}"] = (checks.get(name) or {}).get("fail", 0)
    return row


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+")
    parser.add_argument(
        "--settings", required=True, help="a saved product run whose settings SlideShift uses"
    )
    parser.add_argument("--out", default=str(ROOT / "data" / "holdout"))
    args = parser.parse_args()
    settings = json.loads(
        (config.RUNS_DIR / args.settings / "run.json").read_text(encoding="utf-8")
    )
    product = dict(settings["knobs"])
    baseline = {**product, **BASELINE}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.date.today().isoformat()
    rows = []
    for pdf in _pdfs(args.inputs):
        sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        print("deck", pdf.name, sha[:16], flush=True)
        for system, knobs in (("slideshift", product), ("baseline", baseline)):
            deck = _upload(pdf)  # a fresh copy each time: one run's figures never reach the other
            try:
                row = _run(deck, settings, knobs, f"holdout {system} {pdf.stem}")
            except Exception as error:  # a run that can not start is still an attempt
                row = {
                    "run": "",
                    "status": "error",
                    "error": f"{type(error).__name__}: {error}"[:120],
                }
            rows.append(
                {
                    "deck": pdf.name,
                    "sha256": sha,
                    "system": system,
                    "pages": len(deck.slides),
                    **row,
                }
            )
            print(
                " ",
                system,
                {k: rows[-1].get(k) for k in ("status", "slides", "passed", "cost", "seconds")},
                flush=True,
            )
    keys = list(dict.fromkeys(k for row in rows for k in row))
    csv_path = out / f"holdout_{stamp}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    lines = [
        f"# Holdout comparison, {stamp}",
        "",
        f"SlideShift settings from run `{args.settings}`, model "
        f"`{settings['model']}`. Baseline: raw HTML, one attempt, no repair, no planning, "
        "no visuals.",
        "",
        "| Deck | System | Status | Slides passed | Cost (USD) | Seconds | Failed checks |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        fails = ", ".join(
            f"{name} {row.get('fail_' + name)}" for name in CHECKS if row.get("fail_" + name)
        )
        lines.append(
            f"| {row['deck']} | {row['system']} | {row.get('status')} | {row.get('passed', 0)} / "
            f"{row.get('slides', 0)} | {row.get('cost', 0)} | {row.get('seconds', 0)} | "
            f"{fails or 'none'} |"
        )
    for system in ("slideshift", "baseline"):
        mine = [r for r in rows if r["system"] == system]
        slides = sum(r.get("slides", 0) or 0 for r in mine)
        passed = sum(r.get("passed", 0) or 0 for r in mine)
        cost = sum(r.get("cost", 0) or 0 for r in mine)
        lines.append("")
        lines.append(
            f"**{system}**: {passed} of {slides} slides passed every check "
            f"({(100 * passed / slides) if slides else 0:.0f}%), ${cost:.4f} in all, "
            f"{sum(1 for r in mine if r.get('status') == 'done')} of {len(mine)} runs finished."
        )
    (out / f"holdout_{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote", csv_path)


if __name__ == "__main__":
    main()
