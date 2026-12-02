"""Lifecycle records and the loss inventory of video chapters (VIDEO_QUALITY_PLAN phase 1).

    python -m pipeline.video_lifecycle [run ids] [--json out.json]

For every chapter: each model call (kind, model, prompt version, request id, tokens, parse and check outcomes),
each claim (taught, approved but never spoken, or withheld, with a named cause), each beat (claims, visual
source, fallback, critic score, warnings) and, when no video was made, which checks blocked it. Works on saved
runs; runs made before the lifecycle fields existed show those fields empty. Reads files only.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from . import config

# Why a claim was withheld by source review, from the review's own wording. Order matters: first match wins.
CLAIM_CAUSES = [
    ("source_error_detected", r"arithmetic error|omitting|recomputed expression|is false|contains an error"),
    ("calculation_not_evaluable", r"could not be independently evaluated"),
    ("operands_not_in_source", r"operands absent"),
    ("no_reproducible_calculation", r"lacks a reproducible calculation"),
    ("symbolic_form_mismatch", r"symbolic relationship in matching form"),
    ("citation_problem", r"citation|cites|own pages|section's own"),
    ("not_verified", r"verification|not verified|unsupported"),
]
# Why a chapter made no video, from its note when no check is named. Order matters.
NO_VIDEO_CAUSES = [
    ("never_finished", r"^$"),
    ("provider_unreachable", r"could not reach|connection|timed out|network"),
    ("voice_unreachable", r"voice could not be reached"),
    ("lesson_gate", r"lesson page failed|lesson failed its checks"),
    ("plan_unreadable", r"could not be planned|could not be read"),
    ("source_review_gate", r"source review could not approve"),
    ("script_gate", r"script still failed its checks"),
]
CREDIT = re.compile(r"\b(copyright|©|all rights reserved|courtesy of|reproduced with permission|licensed under)\b", re.I)


def claim_cause(detail: str) -> str:
    for name, pattern in CLAIM_CAUSES:
        if re.search(pattern, detail, re.I):
            return name
    return "other"


def chapter_record(run_dir: Path, chapter: dict) -> dict:
    folder = run_dir / "chapters" / f"ch{int(chapter['number']):02d}"
    plan = _load(folder / "education_plan.json") or {}
    script = _load(folder / "script.json") or []
    measure = _load(folder / "measure.json") or []
    calls = [{k: a.get(k) for k in ("kind", "model", "prompt_version", "request_id", "input_tokens", "output_tokens",
                                    "latency", "retries", "truncated")} | {"checks": a.get("checks") or {},
                                                                          "parsed": bool((a.get("raw") or "").strip())}
             for a in chapter.get("attempts") or []]
    # Claims.
    approved = plan.get("approved") or {}
    spoken = {c for b in script for c in ((b.get("scene") or {}).get("claim_ids") or [])}
    findings = {f.get("claim"): f.get("detail", "") for f in plan.get("findings") or [] if f.get("claim")}
    claims = []
    for cid, claim in approved.items():
        claims.append({"id": cid, "status": "taught" if cid in spoken else "approved_not_spoken",
                       "cause": "" if cid in spoken else ("no_video" if not script else "script_left_it_out"),
                       "statement": claim.get("statement", "")[:200]})
    for b in plan.get("blocked") or []:
        detail = findings.get(b["id"], "")
        claims.append({"id": b["id"], "status": "withheld", "cause": claim_cause(detail), "detail": detail[:300]})
    # Beats.
    beats = []
    for i, b in enumerate(script):
        m = measure[i] if i < len(measure) else {}
        warnings = (m.get("warnings") or []) + (m.get("failures") or [])
        quality = m.get("quality")
        flags = []
        if isinstance(quality, int) and quality <= 2 and m.get("visual") in {"AI image", "icon", "library illustration"}:
            flags.append("low_scored_picture_kept")
        if m.get("safe_scene"):
            flags.append("safe_scene_fallback")
        if m.get("replanned") and not m.get("replan_kept"):
            flags.append("replan_discarded")
        if CREDIT.search(b.get("say", "")):
            flags.append("credit_line_narrated")
        beats.append({"beat": i + 1, "section": b.get("section"), "claims": (b.get("scene") or {}).get("claim_ids") or [],
                      "visual": m.get("visual"), "scene": m.get("scene"), "quality_first": m.get("quality_first"),
                      "quality": quality, "fallback": m.get("safe_scene", False), "render_reason": m.get("render_reason", ""),
                      "flags": flags, "warnings": [f"{w.get('check')}:{w.get('kind')}" for w in warnings],
                      "words": len((b.get("say") or "").split()), "seconds": b.get("duration")})
    # Outcome.
    made = bool(chapter.get("has_player"))
    blocking = []
    if not made:
        blocking = [c["name"] for c in chapter.get("checks") or [] if c.get("status") == "fail"]
        if not blocking and calls:
            blocking = [name for name, status in calls[-1]["checks"].items() if status == "fail"]
    cause = ""
    if not made:
        note = (chapter.get("note") or "").strip()
        cause = next((name for name, pattern in NO_VIDEO_CAUSES if re.search(pattern, note, re.I)), "other")
    return {
        "chapter": chapter["number"], "title": chapter.get("title", ""), "state": chapter.get("state"),
        "video_made": made, "note": chapter.get("note", ""), "blocked_by": blocking, "no_video_cause": cause,
        "calls": calls, "claims": claims, "beats": beats,
        "counts": {
            "claims": len(claims), "taught": sum(c["status"] == "taught" for c in claims),
            "withheld": sum(c["status"] == "withheld" for c in claims),
            "approved_not_spoken": sum(c["status"] == "approved_not_spoken" for c in claims),
            "beats": len(beats), "flagged_beats": sum(bool(b["flags"]) for b in beats),
        },
    }


def run_record(run_id: str, runs_dir: Path | None = None) -> dict | None:
    run_dir = (runs_dir or config.RUNS_DIR) / run_id
    run = _load(run_dir / "run.json")
    if not run or not (run.get("video") or {}).get("chapters"):
        return None
    chapters = [chapter_record(run_dir, c) for c in run["video"]["chapters"]]
    return {"run": run_id, "deck": run.get("deck_name", ""), "model": run.get("model", ""), "chapters": chapters,
            "silently_incomplete": any(not c["video_made"] for c in chapters) and run.get("status") == "done"}


def inventory(records: list[dict]) -> dict:
    """Where content is lost, summed over runs."""
    causes, flags, blocked, no_video = Counter(), Counter(), Counter(), Counter()
    totals = Counter()
    for r in records:
        for c in r["chapters"]:
            totals.update(c["counts"])
            totals["chapters"] += 1
            totals["chapters_without_video"] += not c["video_made"]
            for cl in c["claims"]:
                if cl["status"] != "taught":
                    causes[f"{cl['status']}:{cl['cause']}"] += 1
            for b in c["beats"]:
                flags.update(b["flags"])
            blocked.update(c["blocked_by"])
            if not c["video_made"]:
                no_video[c["no_video_cause"]] += 1
    return {"totals": dict(totals), "lost_claims_by_cause": dict(causes.most_common()),
            "beat_flags": dict(flags.most_common()), "chapters_blocked_by": dict(blocked.most_common()),
            "chapters_without_video_by_cause": dict(no_video.most_common())}


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="*")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    ids = args.runs or sorted(p.name for p in config.RUNS_DIR.iterdir() if (p / "run.json").exists())
    records = [r for r in (run_record(i) for i in ids) if r]
    inv = inventory(records)
    print(json.dumps(inv, indent=1, ensure_ascii=False))
    for r in records:
        for c in r["chapters"]:
            print(f"{r['run']} ch{c['chapter']:02d} {r['deck'][:30]:30} video={c['video_made']!s:5} {c['counts']} "
                  f"blocked_by={c['blocked_by']}")
    if args.json:
        args.json.write_text(json.dumps({"inventory": inv, "runs": records}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
