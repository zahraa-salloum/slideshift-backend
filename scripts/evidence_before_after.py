"""Phase 4 before and after: look up a saved chapter's facts in published papers, without changing
the run.

    .venv\\Scripts\\python.exe scripts\\evidence_before_after.py OUT.json RUN_ID[:CHAPTER] ...

For each chapter: the claims as the review record shows them today (before), the same claims after
the paper
search and the judging call (after), and the chapter label both ways. The API key is read from .env,
never printed.
Only the claim's own short query is sent to the paper indexes.
"""

import copy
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


def items(approved: dict, model) -> list[dict]:
    return [
        vc.claim_item(sm._claim(cid, claim, "pass"), None, model) for cid, claim in approved.items()
    ]


def main(out_path: str, targets: list[str]) -> None:
    report = []
    for target in targets:
        run_id, _, number = target.partition(":")
        run = json.loads((config.RUNS_DIR / run_id / "run.json").read_text(encoding="utf-8"))
        provider, model_name = config.get_provider(run["provider"]), run["model"]
        spent = []

        def ask(
            system, user, context, provider=provider, model_name=model_name, run=run, spent=spent
        ):
            result = call_llm(
                provider, model_name, system, user, [], {**run["knobs"], "temperature": 0}, context
            )
            spent.append(result)
            return result

        folders = sorted((config.RUNS_DIR / run_id / "chapters").glob("ch*"))
        for folder in folders:
            n = int(folder.name[2:])
            if (number and n != int(number)) or not (folder / "education_plan.json").exists():
                continue
            plan = json.loads((folder / "education_plan.json").read_text(encoding="utf-8"))
            model = sm.from_chapter(run_id, n)
            before = items(plan["approved"], model)
            after_plan = copy.deepcopy(plan)
            summary = claim_evidence.attach(after_plan, ask)
            after = items(after_plan["approved"], model)
            rec_before = {"items": before, "summary": vc.academic_verify.compute_summary(before)}
            rec_after = {"items": after, "summary": vc.academic_verify.compute_summary(after)}
            report.append(
                {
                    "run": run_id,
                    "deck": run.get("deck_name"),
                    "chapter": n,
                    "evidence": summary,
                    "label_before": vc.verified_label(rec_before),
                    "label_after": vc.verified_label(rec_after),
                    "summary_before": rec_before["summary"],
                    "summary_after": rec_after["summary"],
                    "claims": [
                        {
                            "id": b["provenance"]["claim"],
                            "statement": b["current_generated"],
                            "before": b["verification_status"],
                            "after": a["verification_status"],
                            "evidence": after_plan["approved"][b["provenance"]["claim"]].get(
                                "evidence"
                            ),
                        }
                        for b, a in zip(before, after, strict=False)
                    ],
                }
            )
            print(run_id, n, summary, flush=True)
        tokens = sum(r.input_tokens + r.output_tokens for r in spent)
        print(run_id, "judging calls:", len(spent), "tokens:", tokens)
    Path(out_path).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
