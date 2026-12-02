"""Phase 4 mutation check: wrong statements a book could print, run through the real paper search
and judge.

    .venv\\Scripts\\python.exe scripts\\evidence_mutations.py OUT.json

Each wrong statement is paired with its correct version. Before phase 4 both were "source_supported"
(the
document says so). After, the wrong one should not be externally supported. The API key is read from
.env.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))

from pipeline import claim_evidence, config
from pipeline import scene_model as sm
from pipeline import verification_contract as vc
from pipeline.llm import call_llm

PAIRS = [
    (
        "Batch normalization allows much higher learning rates and "
        "makes deep networks easier to train.",
        "Batch normalization forces much lower learning rates and "
        "makes deep networks harder to train.",
    ),
    (
        "Dropout randomly sets a fraction of unit activations to zero "
        "during training to reduce overfitting.",
        "Dropout randomly sets a fraction of unit activations to zero "
        "during testing to increase overfitting.",
    ),
    (
        "Residual networks use identity shortcut connections that make "
        "very deep networks easier to optimize.",
        "Residual networks remove shortcut connections because they make "
        "very deep networks harder to optimize.",
    ),
    (
        "The vanishing gradient problem makes the early layers of "
        "deep sigmoid networks learn slowly.",
        "The vanishing gradient problem makes the early layers of deep sigmoid "
        "networks learn faster than later layers.",
    ),
]


def main(out_path: str) -> None:
    run = json.loads(
        next(config.RUNS_DIR.glob("bb3a22c2eea0/run.json")).read_text(encoding="utf-8")
    )
    provider = config.get_provider(run["provider"])

    def ask(system, user, context):
        return call_llm(
            provider, run["model"], system, user, [], {**run["knobs"], "temperature": 0}, context
        )

    approved = {}
    for n, (right, wrong) in enumerate(PAIRS, 1):
        approved[f"right{n}"] = {"statement": right, "kind": "fact", "sources": ["p1e1"]}
        approved[f"wrong{n}"] = {"statement": wrong, "kind": "fact", "sources": ["p1e1"]}
    before = {
        cid: vc.claim_item(sm._claim(cid, c, "pass"))["verification_status"]
        for cid, c in approved.items()
    }
    content = {"approved": approved, "findings": []}
    summary = claim_evidence.attach(content, ask)
    rows = []
    for cid, claim in approved.items():
        item = vc.claim_item(sm._claim(cid, claim, "pass"))
        ev = claim["evidence"]
        rows.append(
            {
                "id": cid,
                "statement": claim["statement"],
                "before": before[cid],
                "after": item["verification_status"],
                "evidence": ev["status"],
                "quotes": [
                    {
                        "stance": r["stance"],
                        "paper": f"{r['title']} ({r['year']})",
                        "quote": r["quote"],
                    }
                    for r in ev["references"]
                    if r["stance"] != "related"
                ],
            }
        )
        status = item["verification_status"]
        print(f"{cid:7} {before[cid]:17} -> {status:21} {claim['statement'][:70]}")
    Path(out_path).write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main(sys.argv[1])
