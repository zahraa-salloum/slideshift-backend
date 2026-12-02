"""Replay the saved source review of a video run with the current code: python
scripts/replay_source_review.py <run id>...

Reads the saved understanding and verification replies of chapter 1 and runs code checks again
(check_claim), so a
change to the checks can be measured without new model calls. Prints approved, corrected and
withheld claims.
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import config, pipeline, video_lifecycle
from pipeline import video_plan as vp
from pipeline.replies import read_object


def replay(run_id: str) -> dict:
    run = json.loads((config.RUNS_DIR / run_id / "run.json").read_text(encoding="utf-8"))
    chapter = run["video"]["chapters"][0]
    raw = {
        a["kind"]: a["raw"]
        for a in chapter["attempts"]
        if a["kind"] in {"video_understanding", "video_verify"}
    }
    understanding = vp.Understanding.model_validate(read_object(raw["video_understanding"])[0])
    verification = vp.Verification.model_validate(read_object(raw["video_verify"])[0])
    deck = pipeline.load_deck(run["deck_id"])
    slides = [s for s in deck.slides if s.number in run["slides"]]
    source, _ = vp.source_entries(slides, False)
    verdicts = {v.id: v for v in verification.claims}
    out = Counter()
    withheld = Counter()
    corrections = []
    for topic in understanding.topics:
        for claim in topic.claims:
            verdict = verdicts.get(claim.id)
            if verdict is None:
                out["no verdict"] += 1
                continue
            accepted, problem = vp.check_claim(claim, topic.section, source, verdict)
            if problem:
                out["withheld"] += 1
                withheld[video_lifecycle.claim_cause(problem)] += 1
            elif accepted.get("correction"):
                out["corrected"] += 1
                corrections.append(accepted["correction"])
            else:
                out["approved"] += 1
    return {
        "run": run_id,
        "claims": sum(out.values()),
        **out,
        "withheld_by_cause": dict(withheld),
        "corrections": corrections,
    }


if __name__ == "__main__":
    for run_id in sys.argv[1:]:
        print(json.dumps(replay(run_id), ensure_ascii=False, indent=1))
