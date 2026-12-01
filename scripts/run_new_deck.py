"""Make a video of a new PDF or PPTX outside the app, with the settings of a saved video run.

    python scripts/run_new_deck.py <file> <settings run id> [knob=value ...]

The file is copied into a new deck folder and read like an upload; the run uses the settings run's provider, model,
theme and knobs (a knob=value overrides one, as JSON). Prints the new deck and run ids and waits until the run ends.
The API key is read from .env and never printed.
"""
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))

from pipeline import config, pipeline  # noqa: E402
from pipeline.ingest import ingest  # noqa: E402
from pipeline.schemas import RunRequest, Theme  # noqa: E402


def main() -> None:
    source, settings = Path(sys.argv[1]), sys.argv[2]
    deck_id = uuid.uuid4().hex[:12]
    folder = config.DECKS_DIR / deck_id
    folder.mkdir(parents=True)
    target = folder / ("source" + source.suffix.lower())
    shutil.copyfile(source, target)
    deck = ingest(target, deck_id, source.name)
    (folder / "deck.json").write_text(deck.model_dump_json(), encoding="utf-8")
    print("new deck", deck_id, len(deck.slides), "pages", flush=True)
    old = json.loads((config.RUNS_DIR / settings / "run.json").read_text(encoding="utf-8"))
    knobs = dict(old["knobs"])
    knobs["video_chapters"] = ""                  # found by code for this deck, within the 10 minute limit
    for item in sys.argv[3:]:
        key, value = item.split("=", 1)
        knobs[key] = json.loads(value)
    request = RunRequest(deck_id=deck_id, slides=[s.number for s in deck.slides], provider=old["provider"],
                         model=old["model"], theme=Theme(**old["theme"]), knobs=knobs, label=f"new deck {source.name}")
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
