"""Educational audit of saved SlideShift video runs (read only).

Reads data/runs/<run>/chapters/<ch>/{script.json, measure.json, animation.json} and reports
measurable signs of weak teaching, separated from rendering and playback problems.

    python -m edu_intel.assessment.audit <runs_dir> [--out results.json]

Nothing here calls a model or changes a run.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
from pathlib import Path

MARK = re.compile(r"\[\[[a-z]\]\]")
AGENDA = re.compile(r"\b(lecture outline|our outline|in this (lecture|chapter) we (will )?(cover|study|learn)|"
                    r"^(first|second|third|fourth|fifth|next|finally),? we (cover|study|learn|explore|examine))", re.I)
EXPLAIN = re.compile(r"\b(because|so that|which means|this means|that is why|therefore|as a result|"
                     r"in other words|notice|imagine|for example|why|the reason)\b", re.I)
MATHY = re.compile(r"[=+\-*/^_]|\b(equals|plus|minus|times|over|squared)\b")
LABEL = re.compile(r'"text":\s*"([^"]*)",\s*"x":\s*([\d.]+),\s*"y":\s*([\d.]+),\s*"anchored":\s*(true|false)')
SUBJECT = re.compile(r'"key":\s*"((?:ai|icon|s\d+f\d+|lib)[^"]*)"')

# Warning kinds that belong to drawing or playback, not to teaching.
RENDER_KINDS = {"empty_stage", "overlap", "offstage", "too_small", "contrast", "font", "audio", "timing", "clip"}
TEACH_CHECKS = {"critic", "pace", "spoken_words", "narration", "teacher", "math_narration", "source"}


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", MARK.sub("", text or ""))


def audit_chapter(folder: Path) -> dict | None:
    try:
        script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
        measure = json.loads((folder / "measure.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(script, list) or not script:
        return None
    anim = {}
    if (folder / "animation.json").exists():
        try:
            anim = json.loads((folder / "animation.json").read_text(encoding="utf-8"))
        except ValueError:
            anim = {}
    code = {**(anim.get("fallbacks") or {}), **(anim.get("codes") or {})}

    says = [MARK.sub("", b.get("spoken") or b.get("say") or "") for b in script]
    nwords = [len(words(s)) for s in says]
    secs = [float(b.get("duration") or 0) for b in script]
    agenda = sum(1 for s in says if AGENDA.search(s))
    short = sum(1 for n in nwords if n < 12)
    explain_hits = sum(len(EXPLAIN.findall(s)) for s in says)
    total_words = sum(nwords) or 1
    math_dense = sum(1 for s in says if len(MATHY.findall(s)) >= 6)
    wps = [n / t for n, t in zip(nwords, secs) if t > 0]

    visuals = collections.Counter((m.get("visual") or "none") for m in measure)
    scenes = collections.Counter(m.get("scene") or "?" for m in measure)
    quality = [m["quality"] for m in measure if isinstance(m.get("quality"), int)]

    labels = [(t, float(x), float(y), a == "true") for c in code.values() for t, x, y, a in LABEL.findall(c)]
    unanchored = sum(1 for *_, a in labels if not a)
    stacked = collections.Counter((x, y) for _, x, y, a in labels if not a)
    stacked_pairs = sum(n - 1 for n in stacked.values() if n > 1)

    subject_use = collections.Counter(k for c in code.values() for k in set(SUBJECT.findall(c)))
    reused_subjects = {k: n for k, n in subject_use.items() if n > 1 and not k.startswith("icon:")}
    icon_beats = sum(1 for c in code.values() if "icon:" in c)

    warn = collections.Counter()
    teach_warn = render_warn = other_warn = 0
    for m in measure:
        for w in (m.get("warnings") or []) + (m.get("failures") or []):
            kind, check = w.get("kind", ""), w.get("check", "")
            warn[f"{check}:{kind}"] += 1
            if kind in RENDER_KINDS or check == "stage":
                render_warn += 1
            elif check in TEACH_CHECKS:
                teach_warn += 1
            else:
                other_warn += 1
    return {
        "beats": len(script),
        "seconds": round(sum(secs), 1),
        "agenda_beats": agenda,
        "short_beats": short,
        "explain_per_100_words": round(100 * explain_hits / total_words, 2),
        "formula_reading_beats": math_dense,
        "words_per_second_median": round(statistics.median(wps), 2) if wps else None,
        "rushed_beats": sum(1 for v in wps if v > 3.0),
        "visuals": dict(visuals),
        "scenes": dict(scenes),
        "critic_quality": quality,
        "labels": len(labels),
        "unanchored_labels": unanchored,
        "stacked_labels": stacked_pairs,
        "reused_subjects": reused_subjects,
        "icon_beats": icon_beats,
        "warnings": dict(warn),
        "teaching_warnings": teach_warn,
        "render_warnings": render_warn,
        "other_warnings": other_warn,
    }


def audit(runs: Path) -> dict:
    chapters = []
    for folder in sorted(runs.glob("*/chapters/*")):
        result = audit_chapter(folder)
        if result is None:
            continue
        run = folder.parent.parent
        try:
            meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        result.update(run=run.name, chapter=folder.name, deck=meta.get("deck_name", ""),
                      model=meta.get("model", ""), created=meta.get("created", ""),
                      animation=(meta.get("knobs") or {}).get("video_animation", ""))
        chapters.append(result)
    total = collections.Counter()
    visuals = collections.Counter()
    quality: list[int] = []
    for c in chapters:
        for k in ("beats", "agenda_beats", "short_beats", "formula_reading_beats", "rushed_beats", "labels",
                  "unanchored_labels", "stacked_labels", "icon_beats", "teaching_warnings", "render_warnings",
                  "other_warnings"):
            total[k] += c[k]
        visuals.update(c["visuals"])
        quality += c["critic_quality"]
    beats = total["beats"] or 1
    summary = {
        "chapters": len(chapters),
        "beats": total["beats"],
        "agenda_beat_share": round(total["agenda_beats"] / beats, 3),
        "short_beat_share": round(total["short_beats"] / beats, 3),
        "formula_reading_share": round(total["formula_reading_beats"] / beats, 3),
        "rushed_beat_share": round(total["rushed_beats"] / beats, 3),
        "unanchored_label_share": round(total["unanchored_labels"] / max(1, total["labels"]), 3),
        "stacked_labels": total["stacked_labels"],
        "visual_mix": {k: round(v / beats, 3) for k, v in visuals.most_common()},
        "critic_scores": dict(sorted(collections.Counter(quality).items())),
        "critic_low_share": round(sum(1 for q in quality if q <= 2) / max(1, len(quality)), 3),
        "explain_per_100_words_median": statistics.median([c["explain_per_100_words"] for c in chapters])
        if chapters else None,
        "chapters_reusing_one_picture": sum(1 for c in chapters if c["reused_subjects"]),
        "teaching_vs_render_warnings": [total["teaching_warnings"], total["render_warnings"],
                                        total["other_warnings"]],
    }
    return {"summary": summary, "chapters": chapters}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit(args.runs)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
