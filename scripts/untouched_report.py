"""PDF to Slides and video on decks we never tuned on: the out of sample evidence for the two modes.

A deck counts when it was run once only (never run again after a fix) and its name appears in no failure matrix,
evaluation document or commit message, so no prompt, check or setting was changed for it. Its first and only real
run is reported as it ended. Smoke tests and course handouts are left out, synthetic test PDFs are reported apart.
No model is called: the numbers come from the saved runs (scripts/pdf_video_report.py counts them the same way).

    python scripts/untouched_report.py        writes evaluation/PDF_VIDEO_UNTOUCHED.md
"""
from __future__ import annotations

import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("pvr", ROOT / "scripts" / "pdf_video_report.py")
pvr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pvr)
from pipeline import config, pipeline  # noqa: E402

OUT = ROOT / "evaluation" / "PDF_VIDEO_UNTOUCHED.md"
# Decks run once and never named in a matrix, an evaluation document or a commit (checked 4 December 2026).
# The anatomy decks are left out: EVALUATION_PLAN.md names them as a group among the decks we tuned on.
# A deck counts only when neither its file name nor its topic words ("logarithm", "BJT", "vector algebra",
# "anatomy"...) appear in a failure matrix, an evaluation or design document, an evaluation spec or a commit
# message (checked 4 December 2026). Anatomy, logarithms, BJT, vector algebra, the powers sheet, the RC circuit
# problems, Chapter 5, the ECG paper and the AI course introduction are named there, so they are left out.
LECTURES = {
    "Phys211_Kirchhoff_Solved Problems.pdf": "Physics, Kirchhoff's laws (solved problems)",
    "Gausss Law.pdf": "Physics, Gauss's law",
    "Solved Problems on Ordinary Pts  Euler Equations.pdf": "Mathematics, ODEs at ordinary points, Euler equations",
    "EECE 312L-Experiment 1 Summary slides.pdf": "Electrical engineering lab, experiment summary",
    "BIOM 505_CA 1_Reprs_SP 25.pdf": "Biomedical engineering, course assignment slides",
    "Conference_Paper_2025[1].pdf": "Research paper (conference)",
    "1-s2.0-S1746809424005056-main.pdf": "Research paper (biomedical signal processing journal)",
    "s11571-024-10109-w.pdf": "Research paper (cognitive neurodynamics journal)",
}
SYNTHETIC = {"heldout_chemistry_acid_base.pdf", "heldout_ee_rc_transients.pdf", "heldout_statistics_anova.pdf"}
VIDEOS = {
    "meisel-2020-antiepileptic-drugs-induce-subcritical-dynamics-in-human-cortical-networks.pdf":
        "Research paper (epilepsy, cortical networks)",
}


def main() -> None:
    pdf, synth, vid = [], [], []
    for path in sorted(config.RUNS_DIR.glob("*/run.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not pvr._real(run):
            continue
        name, knobs = run.get("deck_name") or "", run.get("knobs") or {}
        if pipeline.video_on(knobs) and name in VIDEOS:
            vid.append((name, run["id"], str(run.get("created"))[:10], pvr.video(run)))
        elif knobs.get("enhancement") == "pdf_enhance" and knobs.get("output_mode") == "template":
            row = (name, run["id"], str(run.get("created"))[:10], pvr.pdf_slides(run))
            if name in LECTURES:
                pdf.append(row)
            elif name in SYNTHETIC:
                synth.append(row)

    def totals(rows):
        t = defaultdict(float)
        for *_, r in rows:
            for k in ("slides", "passed", "review", "failed", "model", "pictures", "pictures_made", "pictures_refused"):
                t[k] += r.get(k) or 0
        return t

    out = ["# PDF to Slides and the video on decks we never tuned on", "",
           "Written by `scripts/untouched_report.py` from saved runs, no model call. A deck counts when it was run "
           "once only and neither its file name nor its topic words appear in a failure matrix, an evaluation or design "
           "document or a commit, so nothing was changed for it. Each is that deck's first and only real run, with the code of its day "
           "(29 November to 3 December 2026), Gemini 3.5 Flash Lite.", "",
           "## PDF to Slides: lectures and papers", "",
           "| Deck | Subject | Run | Day | Slides | Passed | Needs review | Failed |", "|---|---|---|---|---|---|---|---|"]
    for name, rid, day, r in sorted(pdf, key=lambda x: x[0]):
        out.append(f"| {name} | {LECTURES[name]} | {rid} | {day} | {r['slides']} | {r['passed']} | {r['review']} | {r['failed']} |")
    t = totals(pdf)
    s = t["slides"] or 1
    cost = t["model"] + t["pictures"]
    out += ["", f"**{len(pdf)} decks, {int(t['slides'])} slides: {int(t['passed'])} passed ({t['passed']/s:.1%}), "
            f"{int(t['review'])} need review ({t['review']/s:.1%}), {int(t['failed'])} failed ({t['failed']/s:.1%}).** "
            f"Cost ${cost:.2f} (pictures ${t['pictures']:.2f}), ${cost/max(t['passed'],1):.3f} per passed slide. "
            f"Generated pictures: {int(t['pictures_made'])} made, {int(t['pictures_refused'])} refused by the checks.", ""]
    ts = totals(synth)
    out += ["## Synthetic test PDFs (made to be unseen, very short)", "",
            f"{len(synth)} PDFs, {int(ts['slides'])} slides: {int(ts['passed'])} passed, {int(ts['review'])} need review, "
            f"{int(ts['failed'])} failed.", "", "## Educational video", "",
            "| Deck | Subject | Run | Day | Chapters | Passed | Needs review | Failed |", "|---|---|---|---|---|---|---|---|"]
    for name, rid, day, v in sorted(vid, key=lambda x: x[0]):
        out.append(f"| {name} | {VIDEOS[name]} | {rid} | {day} | {v['chapters']} | {v['pass']} | {v['review']} | {v['fail']} |")
    out += ["", "## Limits", "",
            "* The decks were chosen after the runs, by a rule that can be checked, not before them.",
            "* Only one video deck passes the rule, so the video result is an example, not a rate.",
            "* Several runs used the code of late November, older than the release.",
            "* No lecturer rated these decks: passed, review and failed are the app's own checks.",
            "* A video chapter waits for review whenever the AI wrote an explanation in its own words (the app's rule)."]
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
