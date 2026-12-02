"""The evaluation baseline (EVALUATION_PLAN.md): one Slides run done again with the model writing
each page itself, in raw HTML mode, with no repairs.

    uv run python scripts/run_baseline.py <slides run id>

Same deck, slides, provider, model, theme and settings as the Slides run; only the output mode and
the repairs change, so the same checks score both. Prints the new run id and waits until it ends.
The API key is read from .env and never printed. A real model run costs money.
"""

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))

from pipeline import config, pipeline
from pipeline.schemas import RunRequest, Theme

BASELINE = {"output_mode": "raw_html", "repair_loops": 0}


def baseline_request(slides_run: dict) -> RunRequest:
    """The baseline's request for a finished Slides run: all the same but the two knobs."""
    if slides_run["knobs"].get("output_mode") != "template":
        raise SystemExit(
            f"Run {slides_run['id']} is not a Slides run: the baseline compares with Slides."
        )
    numbers = sorted({entry["slide"] for entry in slides_run["results"]})
    return RunRequest(
        deck_id=slides_run["deck_id"],
        slides=numbers,
        provider=slides_run["provider"],
        model=slides_run["model"],
        theme=Theme(**slides_run["theme"]),
        knobs={**slides_run["knobs"], **BASELINE},
        label=f"baseline for {slides_run['id']}",
    )


def main() -> None:
    if len(sys.argv) != 2 or not config.ID_PATTERN.fullmatch(sys.argv[1]):
        raise SystemExit(__doc__)
    slides_run = pipeline.get_run(sys.argv[1])
    if not slides_run:
        raise SystemExit(f"No run {sys.argv[1]}.")
    run = pipeline.start_run(baseline_request(slides_run))
    print("baseline run", run["id"], "for", slides_run["id"], flush=True)
    while True:
        time.sleep(5)
        state = pipeline.get_run(run["id"]) or {}
        if state.get("status") not in {"running", "queued"}:
            break
    summary = state.get("summary") or {}
    print(
        "finished",
        run["id"],
        state.get("status"),
        f"passed {summary.get('passed')} of {summary.get('slides')}",
        f"cost {summary.get('cost')}",
        (state.get("error") or "")[:300],
        flush=True,
    )


if __name__ == "__main__":
    main()
