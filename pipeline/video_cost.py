"""What each video costs, by stage: python -m pipeline.video_cost [run ids] [--json out.json]

Reads saved runs only (data/runs/<id>/run.json and the app database for wall time). Token prices come from
providers.json; image prices from the chapter's recorded image_cost. Edge voices are free. Nothing is called.

Stages:
  lesson        the chapter lesson plans (run summary tokens)
  understand    video_understanding + video_verify (source review)
  script        generate + repair (the narration script)
  storyboard    storyboard, director, anchors, math_scenes, coverage (choosing visuals)
  animation     animation_generate + animation_repair (model written animation code)
  critic        critic + critic_replan (frame review and re-planning)
  images        generated pictures (recorded cost)
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import config

STAGE_OF = {
    "video_understanding": "understand", "video_verify": "understand",
    "generate": "script", "repair": "script", "ear": "script",
    "storyboard": "storyboard", "director": "storyboard", "anchors": "storyboard", "math_scenes": "storyboard",
    "coverage": "storyboard",
    "animation_generate": "animation", "animation_repair": "animation",
    "critic": "critic", "critic_replan": "critic",
}
STAGES = ["lesson", "understand", "script", "storyboard", "animation", "critic", "other", "images"]


def _prices(provider_id: str, model: str) -> tuple[float, float]:
    try:
        provider = config.get_provider(provider_id)
    except KeyError:
        return 0.0, 0.0
    for m in provider.get("models") or []:
        if m.get("id") == model:
            return float(m.get("input_price") or 0), float(m.get("output_price") or 0)
    return 0.0, 0.0


def _wall_seconds(run_id: str, db_path: Path) -> float | None:
    if not db_path.exists():
        return None
    try:
        row = sqlite3.connect(db_path).execute(
            "select started_at, finished_at from runs where pipeline_run_id = ?", (run_id,)).fetchone()
    except sqlite3.Error:
        return None
    if not row or not row[0] or not row[1]:
        return None
    try:
        return (datetime.fromisoformat(str(row[1])) - datetime.fromisoformat(str(row[0]))).total_seconds()
    except ValueError:
        return None


def run_cost(run_id: str, runs_dir: Path | None = None, db_path: Path | None = None) -> dict | None:
    runs_dir = runs_dir or config.RUNS_DIR
    path = runs_dir / run_id / "run.json"
    if not path.exists():
        return None
    run = json.loads(path.read_text(encoding="utf-8"))
    chapters = (run.get("video") or {}).get("chapters") or []
    if not chapters:
        return None
    pin, pout = _prices(run.get("provider", ""), run.get("model", ""))
    tokens = defaultdict(lambda: [0, 0])
    calls = defaultdict(int)
    summary = run.get("summary") or {}
    tokens["lesson"] = [int(summary.get("input_tokens") or 0), int(summary.get("output_tokens") or 0)]
    calls["lesson"] = int(summary.get("calls") or 0)
    images = 0.0
    image_count = 0
    made, failed, video_seconds = 0, 0, 0.0
    for ch in chapters:
        for a in ch.get("attempts") or []:
            stage = STAGE_OF.get(a.get("kind", ""), "other")
            tokens[stage][0] += int(a.get("input_tokens") or 0)
            tokens[stage][1] += int(a.get("output_tokens") or 0)
            calls[stage] += 1
        images += float(ch.get("image_cost") or 0)
        image_count += len(ch.get("ai_images") or [])
        if ch.get("has_player"):
            made += 1
            video_seconds += float(ch.get("seconds") or 0)
        else:
            failed += 1
    cost = {s: round((tokens[s][0] * pin + tokens[s][1] * pout) / 1e6, 5) for s in STAGES if s != "images"}
    cost["images"] = round(images, 5)
    total = round(sum(cost.values()), 4)
    return {
        "run": run_id, "deck": run.get("deck_name", ""), "model": run.get("model", ""),
        "animation": (run.get("knobs") or {}).get("video_animation", ""),
        "chapters": len(chapters), "chapters_made": made, "chapters_failed": failed,
        "video_minutes": round(video_seconds / 60, 2),
        "cost_usd": cost, "total_usd": total,
        "usd_per_video_minute": round(total / (video_seconds / 60), 4) if video_seconds else None,
        "calls": dict(calls), "tokens": {k: v for k, v in tokens.items()}, "images": image_count,
        "recorded_summary_cost": summary.get("cost"), "recorded_extra_cost": run.get("extra_cost"),
        "wall_minutes": round(w / 60, 1) if (w := _wall_seconds(run_id, db_path or config.ROOT / "local_dev.db")) else None,
        "prices_per_million": [pin, pout],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="*")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    ids = args.runs or sorted(p.name for p in config.RUNS_DIR.iterdir() if (p / "run.json").exists())
    rows = [r for r in (run_cost(i) for i in ids) if r]
    rows.sort(key=lambda r: r["run"])
    print(f"{'run':13} {'deck':34} {'ch':>5} {'min':>5} {'total$':>7} {'$/min':>6} {'wall':>5}  " + " ".join(f"{s[:7]:>7}" for s in STAGES))
    for r in rows:
        print(f"{r['run']:13} {r['deck'][:34]:34} {r['chapters_made']}/{r['chapters']:<3} {r['video_minutes']:>5} {r['total_usd']:>7} "
              f"{(r['usd_per_video_minute'] or 0):>6} {str(r['wall_minutes'] or '-'):>5}  " + " ".join(f"{r['cost_usd'][s]:>7}" for s in STAGES))
    if args.json:
        args.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
