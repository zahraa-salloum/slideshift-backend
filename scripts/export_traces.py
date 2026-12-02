"""Redacted copies of the evaluation runs' records, safe to commit (EVALUATION_PLAN.md).

    uv run python scripts/export_traces.py            # every run in evaluation/runs.csv
    uv run python scripts/export_traces.py 5b05ed7b8cc3 b421ffb5800a

A run's record (data/runs/<run id>/run.json) holds the lecturer's slides: their text, the model's
replies written from them and the checks' findings quoting them. The decks are the lecturers' own
work, so the records stay private. This writes evaluation/traces/<run id>.json with the same
structure and none of that content:

* kept: the settings, the model, every call's tokens, cost, latency, retries and truncation, the
  layout and kind each slide was given, every check's name, result and scores, each slide's state
  as the project page shows it, and the run's totals
* replaced by a fingerprint (the first 12 characters of its SHA-256 and its number of words): every
  free text, such as slide text, model replies, findings and error messages. Anyone holding the
  deck can recompute a fingerprint to confirm a trace belongs to it; nobody can read it back
* left out: screenshots, pages and the progress message

Free text is found by shape, not by name: a string is kept only when it is a short code value
(lower case, digits and _ . : / # + -, at most 40 characters, such as "fail" or "smart_auto") or
one of the check labels the code itself writes. Before a trace is written, every run of 6 words in
it is compared with the deck's own text; one shared run of words stops the export.

scripts/evaluation_results.py reads these traces when data/runs is absent, so RESULTS.md can be
rebuilt from the repository alone. No model is called.
"""

import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.pipeline_runner import slide_states
from pipeline import config

SHEET = ROOT / "evaluation" / "runs.csv"
OUT_DIR = ROOT / "evaluation" / "traces"
VERSION = 1

CODE_VALUE = re.compile(r"^[a-z0-9_.:/#+\-]{0,40}$")
WORD = re.compile(r"[^\W_]+", re.UNICODE)
WINDOW = 6  # words in a run that may not appear in both the deck and a trace

# Top level values copied as they are: ids, times, numbers and the run's own status.
KEEP_TOP = (
    "id",
    "created",
    "status",
    "provider",
    "model",
    "deck_id",
    "browser",
    "browser_start_seconds",
    "deck_read_seconds",
    "slides",
    "theme",
    "spent",
)
# Per slide values copied as they are.
KEEP_RESULT = (
    "slide",
    "repeat",
    "status",
    "error_type",
    "has_html",
    "has_screenshot",
    "scale",
    "input_tokens",
    "output_tokens",
    "latency",
    "calls",
    "timings",
)


def fingerprint(text: str) -> dict[str, Any]:
    """A text nobody can read back, but anyone holding it can match."""
    return {
        "sha": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12],
        "words": len(WORD.findall(text)),
    }


def scrub(value: Any) -> Any:
    """Keep numbers, booleans and short code values; replace every other text by its fingerprint."""
    if isinstance(value, dict):
        return {
            (key if CODE_VALUE.fullmatch(str(key)) else fingerprint(str(key))["sha"]): scrub(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, str):
        return value if CODE_VALUE.fullmatch(value) else fingerprint(value)
    return value


def scrub_check(check: dict[str, Any]) -> dict[str, Any]:
    """A check keeps its name, its code written label, its result and scores; its words go."""
    out: dict[str, Any] = scrub({k: v for k, v in check.items() if k not in ("label", "findings")})
    out["label"] = str(check.get("label", ""))  # written by the code, never by the deck
    out["findings"] = [scrub(finding) for finding in check.get("findings") or []]
    return out


def redact_result(result: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {key: result[key] for key in KEEP_RESULT if key in result}
    for key in ("error", "raw", "text"):
        if result.get(key):
            out[key] = fingerprint(str(result[key]))
    spec = result.get("spec") or {}
    out["spec"] = scrub(spec)
    out["checks"] = [scrub_check(check) for check in result.get("checks") or []]
    out["attempts"] = []
    for attempt in result.get("attempts") or []:
        kept = scrub({k: v for k, v in attempt.items() if k != "raw"})
        if attempt.get("raw"):
            kept["raw"] = fingerprint(str(attempt["raw"]))
        out["attempts"].append(kept)
    for key in ("render_failures", "lock_violations", "visual_rejections", "parts"):
        if key in result:
            out[key] = scrub(result[key])
    return out


def source_text(run: dict[str, Any]) -> str:
    """The deck's own words as the run read them."""
    slides = run.get("slide_input") or {}
    parts = [str(slides[key]) for key in sorted(slides, key=lambda k: int(k) if k.isdigit() else 0)]
    parts.append(json.dumps(run.get("document_ir") or {}, ensure_ascii=False))
    return "\n".join(parts)


def redact(run: dict[str, Any]) -> dict[str, Any]:
    """The redacted trace of one run record."""
    out: dict[str, Any] = {key: run[key] for key in KEEP_TOP if key in run}
    out["knobs"] = scrub(run.get("knobs") or {})
    out["generation_config"] = scrub(run.get("generation_config") or {})
    out["subject_profile"] = scrub(run.get("subject_profile") or {})
    if run.get("error"):
        out["error"] = fingerprint(str(run["error"]))
    out["slide_input"] = {
        str(number): fingerprint(str(text))
        for number, text in (run.get("slide_input") or {}).items()
    }
    document = run.get("document_ir") or {}
    out["document_ir"] = {
        key: (len(value) if isinstance(value, list) else value)
        for key, value in document.items()
        if isinstance(value, (list, int, float)) and not isinstance(value, bool)
    }
    out["diagrams"] = []
    for diagram in run.get("diagrams") or []:
        kept = scrub({k: v for k, v in diagram.items() if k != "raw"})
        if diagram.get("raw"):
            kept["raw"] = fingerprint(str(diagram["raw"]))
        out["diagrams"].append(kept)
    out["logo_figures"] = len(run.get("logo_figures") or [])
    out["results"] = [redact_result(result) for result in run.get("results") or []]
    out["summary"] = scrub(run.get("summary") or {})
    out["redaction"] = {
        "version": VERSION,
        "from": f"data/runs/{run.get('id')}/run.json",
        "source": fingerprint(source_text(run)),
        # Worked out from the full record: a lecture's states need the findings' words.
        "slide_states": slide_states(run),
    }
    return out


def windows(text: str) -> set[tuple[str, ...]]:
    words = [word.lower() for word in WORD.findall(text)]
    return {tuple(words[i : i + WINDOW]) for i in range(len(words) - WINDOW + 1)}


def strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [str(k), *strings(v)]]
    if isinstance(value, list):
        return [s for item in value for s in strings(item)]
    return [value] if isinstance(value, str) else []


def leaks(run: dict[str, Any], trace: dict[str, Any]) -> list[str]:
    """Runs of words found both in the deck and in the trace. Must be empty."""
    deck = windows(source_text(run))
    found = set()
    for text in strings(trace):
        found |= windows(text) & deck
    return sorted(" ".join(window) for window in found)


def run_ids(arguments: list[str]) -> list[str]:
    if arguments:
        return arguments
    rows = csv.DictReader(SHEET.open(encoding="utf-8"))
    return [row["run_id"].strip() for row in rows if row["run_id"].strip()]


def main(arguments: list[str]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ids = run_ids(arguments)
    for run_id in ids:
        path = config.RUNS_DIR / run_id / "run.json"
        if not config.ID_PATTERN.fullmatch(run_id) or not path.exists():
            raise SystemExit(f"Run {run_id!r} was not found in {config.RUNS_DIR}.")
        run = json.loads(path.read_text(encoding="utf-8"))
        trace = redact(run)
        shared = leaks(run, trace)
        if shared:
            raise SystemExit(
                f"Run {run_id}: {len(shared)} runs of {WINDOW} words from the deck are still in "
                f"the trace, nothing written for it. First: {shared[0]!r}"
            )
        target = OUT_DIR / f"{run_id}.json"
        target.write_text(json.dumps(trace, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{run_id}: {path.stat().st_size // 1024} KB -> {target.stat().st_size // 1024} KB")
    print(f"Wrote {len(ids)} traces to {OUT_DIR.relative_to(ROOT)}.")


if __name__ == "__main__":
    main(sys.argv[1:])
