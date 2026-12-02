"""Run a saved video run again with the current code, outside the app: python scripts/rerun_video.py
<run id> [knob=value ...]

Uses the saved run's deck, slides, provider, model, theme and knobs; `knob=value` overrides one
(JSON values).
Prints the new run id and waits until it finishes. The API key is read from .env and never printed.
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))

from pipeline import config, pipeline
from pipeline.schemas import RunRequest, Theme


def main() -> None:
    old = json.loads((config.RUNS_DIR / sys.argv[1] / "run.json").read_text(encoding="utf-8"))
    knobs = dict(old["knobs"])
    for item in sys.argv[2:]:
        key, value = item.split("=", 1)
        knobs[key] = json.loads(value)
    request = RunRequest(
        deck_id=old["deck_id"],
        slides=old["slides"],
        provider=old["provider"],
        model=old["model"],
        theme=Theme(**old["theme"]),
        knobs=knobs,
        label=f"rerun of {sys.argv[1]}",
    )
    run = pipeline.start_run(request)
    print("new run", run["id"], flush=True)
    while True:
        time.sleep(10)
        state = pipeline.get_run(run["id"]) or {}
        if state.get("status") not in {"running", "queued"}:
            break
    print("finished", run["id"], state.get("status"), state.get("error", "")[:300], flush=True)


if __name__ == "__main__":
    main()
