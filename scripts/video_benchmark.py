"""Educational Video benchmark: the product against a simple baseline on the same decks.

    python scripts/video_benchmark.py <PDF, folder or deck:<id>> [...] --settings <video run id>
    python scripts/video_benchmark.py --past [--since 2026-11-27]

Each deck is made twice with the same model and voice, from the settings of a saved video run
(its chapter list is dropped, so chapters are found by code for every deck):

* product: those settings (illustrated stage, director, storyboard, critic, evidence review).
* baseline: narrated slides. The stage is drawn by code only (animation "code") and the director,
  storyboard, critic, AI pictures and online art are off. Narration checks are the same.

Every attempt is recorded, failed ones included: chapters made, chapters with an MP4, chapters
failed, check results, beats, AI texts waiting for approval, voice used (a fallback shows),
narration seconds, model calls, cost and wall time. `--past` makes the same table from the video
runs already in data/runs, without new model calls. Results go to `<out>/video_<date>.csv` and
a Markdown summary. Deck files are named by SHA-256 so the report need not publish them. The
API key is read from .env and never printed.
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
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))

from pipeline import config

BASELINE = {
    "video_animation": "code",
    "video_director": False,
    "video_storyboard": False,
    "video_critic": False,
    "video_ai_images": False,
    "video_online_art": False,
    "video_illustrations": False,
    "video_mp4": True,
}


def chapter_row(chapter: dict) -> dict:
    """One chapter's measures from its record in run.json."""
    checks = chapter.get("checks") or []
    status = [check.get("status") for check in checks]
    return {
        "state": chapter.get("state"),
        "mp4": bool(chapter.get("has_mp4")),
        "failure": bool(chapter.get("failure")) or chapter.get("state") == "fail",
        "checks_fail": [c.get("name") for c in checks if c.get("status") == "fail"],
        "checks_warn": status.count("warn"),
        "checks_pass": status.count("pass"),
        "beats": len(chapter.get("measure") or []),
        "approvals": sum(1 for text in chapter.get("ai_texts") or [] if not text.get("approved")),
        "fallback_voice": any(c.get("name") == "voice" for c in checks),
        "seconds": float(chapter.get("seconds") or 0),
    }


def run_row(record: dict) -> dict:
    """A run's totals: chapters, MP4s, failures, checks, approvals, cost and time."""
    chapters = [chapter_row(c) for c in (record.get("video") or {}).get("chapters") or []]
    summary = record.get("summary") or {}
    failed = sorted({name for c in chapters for name in c["checks_fail"]})
    return {
        "run": record.get("id"),
        "status": record.get("status"),
        "error": (record.get("error") or "")[:120],
        "subject": (record.get("subject_profile") or {}).get("subject", ""),
        "chapters": len(chapters),
        "with_mp4": sum(c["mp4"] for c in chapters),
        "chapters_failed": sum(c["failure"] for c in chapters),
        "chapters_all_pass": sum(not c["checks_fail"] and not c["failure"] for c in chapters),
        "failed_checks": " ".join(failed),
        "warnings": sum(c["checks_warn"] for c in chapters),
        "beats": sum(c["beats"] for c in chapters),
        "approvals": sum(c["approvals"] for c in chapters),
        "fallback_voice": sum(c["fallback_voice"] for c in chapters),
        "narration_seconds": round(sum(c["seconds"] for c in chapters), 1),
        "calls": summary.get("calls", 0),
        "cost": round(float(summary.get("cost") or 0), 6),
        "seconds": round(float(summary.get("wall_seconds") or 0), 1),
    }


def _inputs(items: list[str]) -> list[tuple[str, Path | str]]:
    found: list[tuple[str, Path | str]] = []
    for item in items:
        if item.startswith("deck:"):
            found.append(("deck", item[5:]))
            continue
        path = Path(item)
        found += [("pdf", pdf) for pdf in (sorted(path.glob("*.pdf")) if path.is_dir() else [path])]
    return found


def _deck(kind: str, value: Path | str):
    """A fresh copy of the deck, so one system's figures never reach the other."""
    from pipeline.ingest import ingest
    from pipeline.schemas import Deck

    deck_id = uuid.uuid4().hex[:12]
    folder = config.DECKS_DIR / deck_id
    folder.mkdir(parents=True)
    source = (
        Path(value) if kind == "pdf" else next((config.DECKS_DIR / str(value)).glob("source.*"))
    )
    target = folder / f"source{source.suffix}"
    shutil.copyfile(source, target)
    if kind == "deck":
        name = Deck.model_validate_json(
            (config.DECKS_DIR / str(value) / "deck.json").read_text(encoding="utf-8")
        ).original_name
    else:
        name = source.name
    deck = ingest(target, deck_id, name)
    (folder / "deck.json").write_text(deck.model_dump_json(), encoding="utf-8")
    return deck, hashlib.sha256(source.read_bytes()).hexdigest()


def _make(deck, settings: dict, knobs: dict, label: str) -> dict:
    from pipeline import pipeline
    from pipeline.schemas import RunRequest, Theme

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
    row = run_row(record)
    row["seconds"] = round(time.perf_counter() - started, 1)
    return row


def past(since: str) -> list[dict]:
    """The video runs already made, newest first: no new model calls."""
    rows = []
    for path in sorted(config.RUNS_DIR.glob("*/run.json"), key=os.path.getmtime, reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not (record.get("knobs") or {}).get("video") or str(record.get("created", "")) < since:
            continue
        animation = (record.get("knobs") or {}).get("video_animation", "model")
        rows.append(
            {
                "deck": record.get("deck_name", ""),
                "sha256": "",
                "system": f"past ({animation})",
                **run_row(record),
            }
        )
    return rows


def totals(rows: list[dict], system: str) -> str:
    mine = [r for r in rows if r["system"] == system]
    chapters = sum(r.get("chapters", 0) or 0 for r in mine)
    good = sum(r.get("chapters_all_pass", 0) or 0 for r in mine)
    mp4 = sum(r.get("with_mp4", 0) or 0 for r in mine)
    cost = sum(r.get("cost", 0) or 0 for r in mine)
    done = sum(1 for r in mine if r.get("status") == "done")
    share = (100 * good / chapters) if chapters else 0
    return (
        f"**{system}**: {done} of {len(mine)} runs finished; {chapters} chapters, {mp4} with an "
        f"MP4, {good} with no failed check ({share:.0f}%); "
        f"{sum(r.get('approvals', 0) or 0 for r in mine)} AI texts to approve; "
        f"{sum(r.get('fallback_voice', 0) or 0 for r in mine)} chapters on a fallback voice; "
        f"${cost:.4f} in all (${cost / chapters if chapters else 0:.4f} a chapter)."
    )


def write(rows: list[dict], out: Path, stamp: str, intro: str) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(k for row in rows for k in row))
    csv_path = out / f"video_{stamp}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    lines = [
        f"# Educational Video benchmark, {stamp}",
        "",
        intro,
        "",
        "| Deck | System | Status | Chapters | MP4 | All checks pass | Failed checks | "
        "Approvals | Narration s | Cost (USD) | Seconds |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        lines.append(
            f"| {r['deck']} | {r['system']} | {r.get('status')} | {r.get('chapters', 0)} | "
            f"{r.get('with_mp4', 0)} | {r.get('chapters_all_pass', 0)} | "
            f"{r.get('failed_checks') or r.get('error') or 'none'} | {r.get('approvals', 0)} | "
            f"{r.get('narration_seconds', 0)} | {r.get('cost', 0)} | {r.get('seconds', 0)} |"
        )
    lines.append("")
    for system in dict.fromkeys(r["system"] for r in rows):
        lines += [totals(rows, system), ""]
    (out / f"video_{stamp}.md").write_text("\n".join(lines), encoding="utf-8")
    return csv_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="*")
    parser.add_argument("--settings", help="a saved video run whose settings the product uses")
    parser.add_argument("--past", action="store_true", help="summarise the video runs on disk")
    parser.add_argument("--since", default="2026-11-27", help="with --past: runs from this date")
    parser.add_argument("--out", default=str(ROOT / "data" / "video_benchmark"))
    args = parser.parse_args()
    stamp = datetime.date.today().isoformat()
    if args.past:
        rows = past(args.since)
        intro = (
            f"Video runs already made since {args.since}, read from data/runs; no new model "
            "calls. System shows the stage each run used."
        )
        print("wrote", write(rows, Path(args.out), f"{stamp}_past", intro))
        return
    if not (args.inputs and args.settings):
        parser.error("give decks and --settings, or --past")
    settings = json.loads((config.RUNS_DIR / args.settings / "run.json").read_text("utf-8"))
    product = {**settings["knobs"], "video": True, "video_chapters": ""}
    baseline = {**product, **BASELINE}
    rows = []
    for kind, value in _inputs(args.inputs):
        for system, knobs in (("product", product), ("baseline", baseline)):
            try:
                deck, sha = _deck(kind, value)
                row = _make(deck, settings, knobs, f"video benchmark {system}")
                name = deck.original_name
            except Exception as error:
                sha, name = "", str(value)
                row = {
                    "run": "",
                    "status": "error",
                    "error": f"{type(error).__name__}: {error}"[:120],
                }
            rows.append({"deck": name, "sha256": sha, "system": system, **row})
            print(" ", name, system, {k: rows[-1].get(k) for k in ("status", "chapters", "cost")})
    intro = (
        f"Product settings from video run `{args.settings}`, model `{settings['model']}`, voice "
        f"`{product.get('video_voice')}`. Baseline: the same, with the stage drawn by code only "
        "and no director, storyboard, critic or AI pictures."
    )
    print("wrote", write(rows, Path(args.out), stamp, intro))


if __name__ == "__main__":
    main()
