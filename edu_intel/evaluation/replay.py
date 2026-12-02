"""Replay the saved held-out session without contacting a model or overwriting its files."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from edu_intel.evaluation.heldout import HELD_OUT, HERE, decode_reply, run_deck


def recorded_files(raw: Path, prompts: list[str]) -> list[Path]:
    """Match one complete call sequence, excluding replies left over from earlier runs."""
    matches = []
    for first in raw.glob("*_understand.txt"):
        start = int(first.name.split("_", 1)[0])
        paths = [raw / f"{start + index:02d}_{prompt}.txt" for index, prompt in enumerate(prompts)]
        if all(path.is_file() for path in paths):
            matches.append(paths)
    if len(matches) != 1:
        raise ValueError(f"Expected one complete saved call sequence under {raw}. Found {len(matches)}.")
    return matches[0]


class RecordedReplies:
    def __init__(self, raw: Path, calls: list[dict]):
        self.prompts = [c["prompt"] for c in calls]
        self.paths = recorded_files(raw, self.prompts)
        self.used = 0

    def __call__(self, name: str, _data: dict) -> dict:
        if self.used >= len(self.paths) or name != self.prompts[self.used]:
            raise ValueError(f"Recorded replies diverge at call {self.used + 1}: {name}.")
        path = self.paths[self.used]
        self.used += 1
        return decode_reply(name, path.read_text(encoding="utf-8"))


def replay(reference: Path, out: Path) -> list[dict]:
    historical = json.loads(reference.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=False)
    replayed = []
    for record in historical:
        deck_id = record["deck"]
        title, numbers = HELD_OUT[deck_id]
        original = HERE / "heldout" / deck_id
        selected = {scene["step"]: scene["family"] for scene in record["scenes"]}
        ask = RecordedReplies(original / "raw", record["calls"])
        deck_output = out / deck_id
        deck_output.mkdir()
        result = run_deck(ask, deck_id, title, numbers, len(selected), deck_output, replay_steps=selected)
        if ask.used != len(ask.paths) or [s["step"] for s in result["scenes"]] != list(selected):
            raise ValueError(f"{title}: the replay did not consume the exact recorded scene sequence.")
        result["recorded_calls"] = len(ask.paths)
        result["provider_calls"] = 0
        replayed.append(result)
    (out / "results.json").write_text(json.dumps(replayed, ensure_ascii=False, indent=2), encoding="utf-8")
    return replayed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=HERE / "heldout_results.json")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    records = replay(args.reference, args.out)
    scenes = [scene for record in records for scene in record["scenes"]]
    print(json.dumps({
        "decks": len(records), "scenes": len(scenes),
        "first_valid": sum((s.get("first_try") or {}).get("errors") == 0 for s in scenes),
        "final_valid": sum((s.get("final") or {}).get("errors") == 0 for s in scenes),
        "renderable": sum(s.get("renderable", False) for s in scenes),
        "crashes": sum(bool(s.get("error")) for s in scenes),
        "provider_calls": 0,
    }))


if __name__ == "__main__":
    main()
