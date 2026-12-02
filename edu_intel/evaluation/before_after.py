"""Score saved SlideShift chapters (before) and the composition prototypes (after) with the same checks.

    python -m edu_intel.evaluation.before_after <runs_dir>   ->  edu_intel/evaluation/before_after.json
"""
import glob
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

from edu_intel.quality.checks import overall, score_saved_chapter, score_spec

here = Path(__file__).parent


def main(runs: str) -> dict:
    before, after = [], []
    for folder in sorted(Path(runs).glob("*/chapters/*")):
        try:
            script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
            measure = json.loads((folder / "measure.json").read_text(encoding="utf-8"))
            deck = json.loads((folder.parent.parent / "run.json").read_text(encoding="utf-8")).get("deck_name", "")
        except (OSError, ValueError):
            continue
        res = score_saved_chapter(script, measure)
        before.append({"run": folder.parent.parent.name, "chapter": folder.name, "deck": deck, **overall(res),
                       "results": {r.name: [r.status, round(r.score, 2), r.reasons] for r in res}})
    for p in sorted(glob.glob(str(here.parent / "prototypes/specs/*.json"))):
        spec = json.loads(Path(p).read_text(encoding="utf-8"))
        res = score_spec(spec)
        after.append({"spec": spec["id"], "discipline": spec["discipline"], **overall(res),
                      "results": {r.name: [r.status, round(r.score, 2), r.reasons] for r in res}})

    def agg(rows):
        names = Counter(); fails = Counter(); scores = {}
        for r in rows:
            for k, (status, score, _) in r["results"].items():
                names[k] += 1; fails[k] += status == "fail"; scores.setdefault(k, []).append(score)
        return {k: {"fail_share": round(fails[k] / names[k], 3), "mean_score": round(statistics.mean(scores[k]), 3)} for k in names}

    out = {"before": {"n": len(before), "per_check": agg(before), "mean": round(statistics.mean(r["score"] for r in before), 3)},
           "after": {"n": len(after), "per_check": agg(after), "mean": round(statistics.mean(r["score"] for r in after), 3)},
           "before_rows": before, "after_rows": after}
    (here / "before_after.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    o = main(sys.argv[1])
    print(json.dumps({k: {kk: vv for kk, vv in v.items()} for k, v in o.items() if k in ("before", "after")}, indent=1, ensure_ascii=False))
