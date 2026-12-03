"""PDF to Slides and the educational video: what the real runs on this machine cost and how they ended.

    uv run python scripts/pdf_video_report.py

Writes evaluation/PDF_SLIDES_AND_VIDEO.md. cost_report.py groups runs by their output type only, so a PDF to
Slides run counts as Slides and a video as Interactive lecture, and it leaves out the money spent on pictures
and voice. This report keeps the two modes apart and counts that money too. Like cost_report.py these are
development runs, tuned on as they were made: operating evidence, never held-out results. No model is called.
"""

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.pipeline_runner import slide_states
from pipeline import config, pipeline

OUT = ROOT / "evaluation" / "PDF_SLIDES_AND_VIDEO.md"
PERIODS = [("2026-11-01", "2026-11-30", "November (first versions)"),
           ("2026-12-01", "2026-12-31", "December (current pipeline)")]


def _real(run: dict) -> bool:
    return (run.get("provider") not in (None, "mock") and "mock" not in str(run.get("model"))
            and run.get("status") == "done")


def _period(run: dict) -> str:
    day = str(run.get("created", ""))[:10]
    return next((label for start, end, label in PERIODS if start <= day <= end), "other")


def _split_cost(run: dict, name: str) -> dict:
    """The run's cost already holds its pictures and voice (pipeline_runner adds extra_cost): the text model's
    share is the rest."""
    total = float((run.get("summary") or {}).get("cost") or 0)
    extra = float(run.get("extra_cost") or 0)
    return {"model": max(0.0, total - extra), name: extra}


def pdf_slides(run: dict) -> dict:
    """One PDF to Slides run: its slides as the project page shows them, and what it spent."""
    states = slide_states(run)
    knobs = run["knobs"]
    visual = (((run.get("generation_config") or {}).get("effective_config") or {}).get("visualization") or {})
    return {
        "id": run["id"], "period": _period(run), "slides": len(run.get("slides") or []) or len(states),
        "passed": sum(s == "pass" for s in states.values()), "review": sum(s == "review" for s in states.values()),
        "failed": sum(s == "fail" for s in states.values()),
        **_split_cost(run, "pictures"),
        "seconds": float((run.get("summary") or {}).get("wall_seconds") or 0),
        "visuals": visual.get("visual_density") == "visual_rich" and "Fully illustrated" or (
            "Only my file" if visual.get("visual_mode") in ("source_only", "none") else "Let the AI decide"),
        "presentation": bool(knobs.get("_presentation")),
        "pictures_made": len((run.get("visual_progress") or {}).get("slides") or []),
        "pictures_refused": len((run.get("visual_progress") or {}).get("rejected") or []),
    }


def video(run: dict) -> dict:
    """One video run: its chapters, how each ended, and what it spent (model, pictures, voice)."""
    from app.services.video_service import _state

    chapters = (run.get("video") or {}).get("chapters") or []
    checks = Counter()
    reasons = Counter()
    for chapter in chapters:
        for check in chapter.get("checks") or []:
            if check.get("status") == "fail":
                checks[check.get("name")] += 1
        if _state(chapter) == "fail":
            reasons[_fail_reason(chapter)] += 1
    # The state the app shows (video_service._state): a chapter waits for review while an AI explanation is not
    # approved, and its other warnings are information. The stored "state" also turned on every warning.
    states = [_state(c) for c in chapters]
    return {
        "id": run["id"], "period": _period(run), "chapters": len(chapters),
        "pass": states.count("pass"), "review": states.count("review"), "fail": states.count("fail"),
        "waiting": sum(1 for c in chapters for t in c.get("ai_texts") or [] if not t.get("approved")),
        "reasons": reasons,
        "mp4": sum(bool(c.get("has_mp4")) for c in chapters),
        "minutes": sum(float(c.get("minutes") or 0) for c in chapters),
        **_split_cost(run, "extra"),
        "seconds": sum(float(c.get("seconds") or 0) for c in chapters), "failed_checks": checks,
    }


def _fail_reason(chapter: dict) -> str:
    failure = chapter.get("failure")
    if isinstance(failure, dict) and failure.get("type"):
        return f"Code error ({failure['type']} in {(failure.get('location') or {}).get('file', '?')})"
    note = str(chapter.get("note") or "")
    if "animation failed" in note:
        return "The animation failed its checks"
    if "script still failed" in note:
        return "The script failed its checks, no video made"
    if "Source review stopped" in note:
        return "The source review stopped the chapter"
    return "Other"


def academic(folder: Path) -> Counter:
    """How the academic review of one run marked its items (academic_verify.compute_summary)."""
    path = folder / "academic_verification.json"
    if not path.is_file():
        return Counter()
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Counter()
    return Counter(str(item.get("verification_status") or "none") for item in record.get("items") or [])


def _pct(part: int, whole: int) -> str:
    return f"{part} ({100 * part / whole:.1f}%)" if whole else "0"


def pdf_table(rows: list[dict], key: str, header: str) -> list[str]:
    out = [f"| {header} | Runs | Slides | Passed | Needs review | Failed | Text model ($) | Pictures ($) | "
           "Cost per passed slide ($) | Seconds per slide |", "|---|---|---|---|---|---|---|---|---|---|"]
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    for label, group in sorted(groups.items()):
        slides = sum(r["slides"] for r in group)
        passed = sum(r["passed"] for r in group)
        cost = sum(r["model"] + r["pictures"] for r in group)
        seconds = [r["seconds"] / r["slides"] for r in group if r["slides"] and r["seconds"]]
        out.append(f"| {label} | {len(group)} | {slides} | {_pct(passed, slides)} | "
                   f"{_pct(sum(r['review'] for r in group), slides)} | {_pct(sum(r['failed'] for r in group), slides)} | "
                   f"{sum(r['model'] for r in group):.2f} | {sum(r['pictures'] for r in group):.2f} | "
                   f"{(cost / passed) if passed else 0:.4f} | {statistics.mean(seconds) if seconds else 0:.1f} |")
    return out


def video_table(rows: list[dict]) -> list[str]:
    out = ["| Period | Runs | Chapters | Passed | Needs review | Failed | MP4 made | Minutes of video | "
           "Text model ($) | Pictures and voice ($) | Cost per minute ($) | Work seconds per video minute |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    groups = defaultdict(list)
    for row in rows:
        groups[row["period"]].append(row)
    for label, group in sorted(groups.items(), key=lambda item: item[0], reverse=True):
        chapters = sum(r["chapters"] for r in group)
        minutes = sum(r["minutes"] for r in group)
        cost = sum(r["model"] + r["extra"] for r in group)
        work = sum(r["seconds"] for r in group)
        per_minute = f"{cost / minutes:.3f}" if minutes else "n/a"
        work_per_minute = f"{work / minutes:.0f}" if minutes else "n/a"
        out.append(f"| {label} | {len(group)} | {chapters} | {_pct(sum(r['pass'] for r in group), chapters)} | "
                   f"{_pct(sum(r['review'] for r in group), chapters)} | {_pct(sum(r['fail'] for r in group), chapters)} | "
                   f"{_pct(sum(r['mp4'] for r in group), chapters)} | "
                   f"{f'{minutes:.1f}' if minutes else 'not recorded'} | "
                   f"{sum(r['model'] for r in group):.2f} | {sum(r['extra'] for r in group):.2f} | "
                   f"{per_minute} | {work_per_minute} |")
    return out


def main() -> None:
    pdf_rows, video_rows, reviews = [], [], Counter()
    for path in sorted(config.RUNS_DIR.glob("*/run.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not _real(run):
            continue
        knobs = run.get("knobs") or {}
        if pipeline.video_on(knobs):
            video_rows.append(video(run))
        elif knobs.get("enhancement") == "pdf_enhance" and knobs.get("output_mode") == "template":
            pdf_rows.append(pdf_slides(run))
            reviews += academic(path.parent)
    failed_checks = Counter()
    reasons = Counter()
    for row in video_rows:
        failed_checks += row["failed_checks"]
        reasons += row["reasons"]
    waiting = sum(r["waiting"] for r in video_rows if r["period"].startswith("December"))
    spent_pdf = sum(r["model"] + r["pictures"] for r in pdf_rows)
    spent_video = sum(r["model"] + r["extra"] for r in video_rows)
    lines = [
        "# PDF to Slides and the educational video: real runs",
        "",
        "Written by `scripts/pdf_video_report.py` from every finished real model run of the two modes on the "
        "development machine. These are development runs, changed and tuned on as they were made: operating "
        "evidence of cost, time and how runs end, not held-out results. Text model, pictures (Gemini image "
        "model) and voice are all counted. A slide or chapter fails when a check fails on it, and needs review "
        "when none failed but one warned.",
        "",
        f"Total spent: **${spent_pdf + spent_video:.2f}** (PDF to Slides ${spent_pdf:.2f}, video ${spent_video:.2f}).",
        "",
        "## PDF to Slides",
        "",
        *pdf_table(pdf_rows, "period", "Period"),
        "",
        "### By visual choice (wizard step 5)",
        "",
        *pdf_table(pdf_rows, "visuals", "Visual choice"),
        "",
        f"Generated pictures kept: {sum(r['pictures_made'] for r in pdf_rows)}; refused by the checks (words not "
        f"on the slide, the title written in the picture, a wrong figure): {sum(r['pictures_refused'] for r in pdf_rows)}.",
        "",
        "### Academic review",
        "",
        "How the review marked every claim, equation and figure in these runs:",
        "",
        "| Status | Items |",
        "|---|---|",
        *[f"| {status} | {count} |" for status, count in reviews.most_common()],
        "",
        "## Educational video",
        "",
        *video_table(video_rows),
        "",
        "A chapter's state is the one the app shows: it needs review while an AI written explanation waits for "
        f"the lecturer's approval ({waiting} explanations were waiting in December's chapters); its other "
        "warnings are information. Why chapters failed, in every run:",
        "",
        "| Reason | Chapters |",
        "|---|---|",
        *[f"| {name} | {count} |" for name, count in reasons.most_common()],
        "",
        "Checks that failed most often on a chapter:",
        "",
        "| Check | Chapters |",
        "|---|---|",
        *[f"| {name} | {count} |" for name, count in failed_checks.most_common(8)],
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(pdf_rows)} PDF to Slides runs, {len(video_rows)} video runs)")


if __name__ == "__main__":
    main()
