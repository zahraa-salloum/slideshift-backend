"""Where and how the video fails, per content kind, scene and subject.

Every chapter records one row per beat (`beat_rows`, saved as measure.json and in the run): the kinds
of content its slides hold, the scene drawn for it, who wrote its narration and animation, and every
check finding that names the beat. `python -m pipeline.video_report` (this module's `main`) reads all
runs and writes a report: failure rates per content kind, per scene and per subject, the chapters that
made no video and why, and a catalogue of problems with an example each, for the failure matrix.

Runs made before beats were measured are measured from what they kept: the lesson plan, the deck and
the check findings. Their scene is "not recorded".
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from . import config
from .content_kinds import primary, section_kinds
from .schemas import Deck

# Chapter level checks: their findings are about the whole lesson, not one beat.
CHAPTER_CHECKS = {"lesson", "plan", "format", "video_length", "sections_covered", "animation", "voice"}
# Not problems: an AI explanation waits for the lecturer's approval, and a beat read from the book by
# code is its own column (narrated_by). Both are counted, apart from the failures.
NOTE_CHECKS = {"ai_text", "narration"}
_BEAT = re.compile(r"^Beat (\d+)\b")
CORPUS = Path(__file__).resolve().parent.parent / "evaluation" / "video_corpus.json"


def _beat_of(finding: dict) -> int | None:
    if isinstance(finding.get("beat"), int):
        return finding["beat"]
    match = _BEAT.match(str(finding.get("detail", "")))
    return int(match[1]) if match else None


def beat_rows(beats: list[dict] | None, spec: dict | None, slides: list, checks: list[dict],
              scenes: dict[int, dict] | None = None) -> list[dict]:
    """One row per beat. A finding counts as a failure when its check failed, else as a warning."""
    sections = (spec or {}).get("sections") or []
    by_beat: dict[int, list[dict]] = defaultdict(list)
    for check in checks or []:
        if (check.get("name") in CHAPTER_CHECKS | NOTE_CHECKS
                or check.get("status") not in ("fail", "warn")):
            continue
        for finding in check.get("findings") or []:
            number = _beat_of(finding)
            if number:
                kind = finding.get("kind", "")
                status = "warn" if kind == "empty_stage" else check["status"]
                by_beat[number].append({"check": check["name"], "kind": kind,
                                        "status": status, "detail": str(finding.get("detail", ""))[:300]})
    rows = []
    for n, beat in enumerate(beats or [], start=1):
        number = beat.get("section") or 0
        section = sections[number - 1] if 0 < number <= len(sections) else None
        kinds = section_kinds(section, slides) if section else {"title": "the chapter opening or closing"}
        scene = (scenes or {}).get(n) or {"scene": "not recorded", "extras": []}
        found = by_beat.get(n, [])
        rows.append({
            "beat": n, "section": number, "slides": list((section or {}).get("source_slides") or []),
            "component": (section or {}).get("component", ""),
            "kind": primary(kinds), "kinds": kinds,
            "scene": scene["scene"], "extras": scene.get("extras", []), "safe_scene": bool(scene.get("safe")),
            "render_mode": scene.get("render_mode"), "render_reason": scene.get("render_reason"),
            "component_cues": scene.get("component_cues") if not scene.get("safe") else None,
            "visual": scene.get("visual", ""),
            "quality": scene.get("quality"), "quality_first": scene.get("quality_first"),
            "quality_replanned": scene.get("quality_replanned"), "replanned": bool(scene.get("replanned")),
            "replan_kept": bool(scene.get("replan_kept")),
            "animation": beat.get("animation", ""), "narrated_by": beat.get("narrated_by", "model"),
            "ai_explanation": bool(beat.get("explain")),
            "seconds": beat.get("duration"),
            "failures": [f for f in found if f["status"] == "fail"],
            "warnings": [f for f in found if f["status"] == "warn"],
        })
    return rows


# ------------------------------------------------------------------ report
def chapter_outcome(chapter: dict) -> str:
    """Where a chapter stopped, in a few words: the column of the report."""
    note = (chapter.get("note") or "").lower()
    state = chapter.get("state") or chapter.get("status") or ""
    if state in ("pass", "review"):
        return "made" if chapter.get("has_mp4") or "mp4" not in note else "made, no MP4"
    if state in ("working", "waiting", "queued", ""):
        return "not finished"
    if "could not reach" in note or "model call" in note:
        return "model unreachable"             # an allowed reason (S7): the network or the provider
    for words, outcome in (("could not be planned", "plan failed"), ("model call", "model call failed"),
                           ("lesson failed its checks", "lesson failed its checks"),
                           ("script still failed", "script failed its checks"), ("voice", "voice failed"),
                           ("animation failed its checks", "stage failed its checks")):
        if words in note:
            return outcome
    return "failed: " + note[:60] if note else "failed"


def _subjects(path: Path) -> list[tuple[re.Pattern, str]]:
    """(pattern, subject) pairs of the corpus file. A pattern is matched against the deck name and the
    title of its first slide, since an uploaded PDF is often only called "source.pdf"."""
    try:
        return [(re.compile(d["match"], re.I), d["subject"])
                for d in json.loads(path.read_text(encoding="utf-8"))["decks"]]
    except (OSError, ValueError, KeyError, TypeError, re.error):
        return []


def subject_of(subjects: list[tuple[re.Pattern, str]], name: str, slides: list) -> str:
    text = name + " " + (slides[0].title if slides else "")
    return next((subject for pattern, subject in subjects if pattern.search(text)), "unlabelled")


def _deck_slides(deck_id: str, cache: dict) -> list:
    if deck_id not in cache:
        try:
            cache[deck_id] = Deck.model_validate_json((config.DECKS_DIR / deck_id / "deck.json")
                                                      .read_text(encoding="utf-8")).slides
        except (OSError, ValueError):
            cache[deck_id] = []
    return cache[deck_id]


def collect(runs_dir: Path, corpus: Path, mock: bool = False, since: str = "", until: str = "") -> tuple[list[dict], list[dict]]:
    """(chapters, beat rows) of every video run, each with its run, deck and subject. Runs of the mock
    model are left out unless `mock`: they test the code, not how a model does."""
    subjects = _subjects(corpus)
    chapters, rows, decks = [], [], {}
    for path in sorted(runs_dir.glob("*/run.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        video = run.get("video") or {}
        if not video.get("chapters"):
            continue
        if not mock and str(run.get("model", "")).startswith("mock"):
            continue
        if since and str(run.get("created", "")) < since or until and str(run.get("created", "")) >= until:
            continue                          # only the runs made from this time on, as a rerun
        name = run.get("deck_name", "")
        style = (run.get("knobs") or {}).get("video_animation", "")
        specs = {r.get("slide"): r.get("spec") for r in run.get("results") or []}
        slides = _deck_slides(run.get("deck_id", ""), decks)
        subject = subject_of(subjects, name, slides)
        for chapter in video["chapters"]:
            base = {"run": run["id"], "created": run.get("created", ""), "deck": name, "subject": subject,
                    "model": run.get("model", ""), "style": style, "chapter": chapter.get("number")}
            outcome = chapter_outcome(chapter)
            if run.get("status") == "error" and outcome == "not finished":
                outcome = "run stopped: " + str(run.get("error") or "")[:60]
            chapters.append({**base, "title": chapter.get("title", ""), "outcome": outcome,
                             "note": chapter.get("note", ""), "beats": len(chapter.get("beats") or [])})
            measured = chapter.get("measure")
            if measured is None and chapter.get("beats"):
                part = [s for s in slides if chapter.get("first", 0) <= s.number <= chapter.get("last", 10**6)]
                measured = beat_rows(chapter["beats"], specs.get(chapter.get("number")), part, chapter.get("checks"))
            rows += [{**base, **row} for row in measured or []]
    return chapters, rows


def _rate(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"


def _table(rows: list[dict], key: str) -> list[str]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row.get(key) or ""].append(row)       # a field older runs did not measure is empty
    lines = [f"| {key.title()} | Beats | Clean | With a failure | With a warning | Narration read by code | Safe scene | AI explanation | With a visual | Clarity before / after (of 5) | Main problems |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, group in sorted(groups.items(), key=lambda item: -len(item[1])):
        failed = sum(1 for r in group if r["failures"])
        warned = sum(1 for r in group if r["warnings"] and not r["failures"])
        clean = len(group) - failed - warned
        by_code = sum(1 for r in group if r["narrated_by"] == "code")
        ai = sum(1 for r in group if r.get("ai_explanation"))
        redrawn = sum(1 for r in group if r.get("safe_scene"))
        pictured = sum(1 for r in group if r.get("visual"))
        def average(field: str) -> str:
            scores = [r[field] for r in group if isinstance(r.get(field), (int, float))]
            return f"{sum(scores) / len(scores):.1f}" if scores else "-"
        clarity = f"{average('quality_first')} / {average('quality')}"
        problems = Counter(f"{f['check']}/{f['kind']}" for r in group for f in r["failures"] + r["warnings"])
        main = ", ".join(f"{p} ({c})" for p, c in problems.most_common(3)) or "none"
        lines.append(f"| {name or 'none'} | {len(group)} | {_rate(clean, len(group))} | {_rate(failed, len(group))} "
                     f"| {_rate(warned, len(group))} | {_rate(by_code, len(group))} | {_rate(redrawn, len(group))} | {_rate(ai, len(group))} | {_rate(pictured, len(group))} | {clarity} | {main} |")
    return lines


def report(chapters: list[dict], rows: list[dict]) -> str:
    made = sum(1 for c in chapters if c["outcome"].startswith("made"))
    lines = ["# Video measurement report", "",
             f"Written {datetime.now():%Y-%m-%d %H:%M}. {len(chapters)} chapter(s) in "
             f"{len({c['run'] for c in chapters})} run(s), {made} made a video. {len(rows)} beat(s) measured.", "",
             "A beat is clean when no check names it. A failure is a finding of a check that failed, a warning "
             "one of a check that only warned. The content kind is read from the slides by code "
             "(pipeline/content_kinds.py) and can be wrong: the kinds column of the CSV gives the reason.", "",
             "## Chapters", "", "| Outcome | Chapters |", "|---|---|"]
    lines += [f"| {o} | {n} |" for o, n in Counter(c["outcome"] for c in chapters).most_common()]
    for key, title in (("kind", "By content kind"), ("scene", "By scene"), ("subject", "By subject"),
                       ("style", "By animation style"), ("model", "By model"), ("visual", "By visual")):
        lines += ["", f"## {title}", ""] + _table(rows, key)
    catalogue: dict[str, dict] = {}
    for row in rows:
        for finding in row["failures"] + row["warnings"]:
            key = f"{finding['check']}/{finding['kind']}"
            entry = catalogue.setdefault(key, {"count": 0, "kinds": Counter(), "example": finding["detail"],
                                               "where": f"run {row['run']} chapter {row['chapter']} beat {row['beat']}"})
            entry["count"] += 1
            entry["kinds"][row["kind"]] += 1
    lines += ["", "## Problems", "", "One line per kind of finding, for the failure matrix.", "",
              "| Problem | Beats | Content kinds | Example | Where |", "|---|---|---|---|---|"]
    for key, entry in sorted(catalogue.items(), key=lambda item: -item[1]["count"]):
        kinds = ", ".join(f"{k} {n}" for k, n in entry["kinds"].most_common(4))
        example = entry["example"].replace("|", "/").replace("\n", " ")[:160]
        lines.append(f"| {key} | {entry['count']} | {kinds} | {example} | {entry['where']} |")
    stopped = [c for c in chapters if not c["outcome"].startswith("made")]
    if stopped:
        lines += ["", "## Chapters with no video", "", "| Run | Deck | Chapter | Outcome | Note |", "|---|---|---|---|---|"]
        lines += [f"| {c['run']} | {c['deck']} | {c['chapter']} | {c['outcome']} | "
                  f"{(c['note'] or '').replace('|', '/')[:120]} |" for c in stopped]
    return "\n".join(lines) + "\n"


def write(chapters: list[dict], rows: list[dict], out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = out / f"video-{stamp}.md"
    path.write_text(report(chapters, rows), encoding="utf-8")
    fields = ["run", "deck", "subject", "model", "style", "chapter", "beat", "section", "slides", "kind", "kinds",
              "component", "scene", "extras", "animation", "narrated_by", "safe_scene", "visual", "ai_explanation", "seconds", "failures", "warnings"]
    with (out / f"video-{stamp}.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "slides": " ".join(map(str, row["slides"])),
                             "kinds": "; ".join(f"{k}: {v}" for k, v in row["kinds"].items()),
                             "extras": " ".join(row["extras"]),
                             "failures": "; ".join(f"{f['check']}/{f['kind']}: {f['detail']}" for f in row["failures"]),
                             "warnings": "; ".join(f"{f['check']}/{f['kind']}: {f['detail']}" for f in row["warnings"])})
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Where and how the chapter videos fail, per content kind.")
    parser.add_argument("--runs", type=Path, default=config.RUNS_DIR)
    parser.add_argument("--corpus", type=Path, default=CORPUS, help="deck names with their subject")
    parser.add_argument("--mock", action="store_true", help="also count runs of the mock model")
    parser.add_argument("--since", default="", help="only runs created at or after this time, e.g. 2026-11-25T20:15")
    parser.add_argument("--until", default="", help="only runs created before this time")
    parser.add_argument("--out", type=Path, default=config.RUNS_DIR.parent / "reports")
    args = parser.parse_args(argv)
    chapters, rows = collect(args.runs, args.corpus, args.mock, args.since, args.until)
    print(write(chapters, rows, args.out))
