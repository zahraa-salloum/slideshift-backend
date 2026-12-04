"""Rerun the main claims of the submission from the repository alone and compare with the report.

    uv run python scripts/reproduce.py            # about 2 minutes, no model key, no course PDFs
    uv run python scripts/reproduce.py --out reproduce.md

Four checks, each with the number the report states and the number this machine gets:

1. The offline test selection of docs/SUBMISSION_INDEX.md (malformed uploads, truncated replies,
   authentication, lecturer decisions, source evidence, video API, teaching graphics).
2. One failure replayed: every model reply cut off (FAILURE_MATRIX.md, case 9).
3. evaluation/RESULTS.md rebuilt from the redacted traces in evaluation/traces and compared line by
   line with the committed file (27 held out runs, Slides against the raw HTML baseline).
4. The security audit: every API route called by a stranger and by another lecturer, then the owner
   still able to work (docs/SECURITY_AUDIT.md).

The tolerance is exact: every check is deterministic (offline fixtures, saved traces), so any
difference is a real change and is printed. Exit code 0 when all four match.
"""

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable
SELECTION = [
    "tests/test_failure_cases.py",
    "tests/test_accept_check.py",
    "tests/test_auth.py",
    "tests/test_pdf_slides_mode.py",
    "tests/test_lesson_screens.py",
    "tests/test_video_api.py",
    "tests/pipeline/test_academic_verification_e2e.py",
    "tests/pipeline/test_pdf_illustrated_opening.py",
    "tests/pipeline/test_verification_contract.py",
    "tests/pipeline/test_pdf_infographics.py",
    "tests/pipeline/test_visual_scene.py",
]
EXPECTED_SELECTION = 157
EXPECTED_CASE_9 = 2
AUDIT_LINES = [
    "Routes audited: 121; public by design: 9.",
    "Anonymous caller refused on every other route: True.",
    "Owner-scoped or admin routes tried by the other lecturer: 90; all refused: True.",
    "Owner's database rows and stored files unchanged afterwards: True.",
]


def pytest(arguments: list[str], env: dict[str, str] | None = None) -> tuple[int, int, float]:
    """Run pytest offline and return passed, failed and seconds."""
    start = time.monotonic()
    done = subprocess.run(  # noqa: S603 (our own interpreter and test paths)
        [PYTHON, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        check=False,
    )
    seconds = time.monotonic() - start
    tail = done.stdout[-2000:]
    passed = int(m.group(1)) if (m := re.search(r"(\d+) passed", tail)) else 0
    failed = int(m.group(1)) if (m := re.search(r"(\d+) (?:failed|error)", tail)) else 0
    return passed, failed, seconds


def normalized(path: Path) -> list[str]:
    return [line.rstrip() for line in path.read_text(encoding="utf-8").splitlines()]


def main(arguments: list[str]) -> int:
    rows: list[tuple[str, str, str, bool]] = []

    passed, failed, seconds = pytest(SELECTION)
    rows.append(
        (
            "Offline test selection",
            f"{EXPECTED_SELECTION} passed",
            f"{passed} passed, {failed} failed, {seconds:.0f} s",
            passed == EXPECTED_SELECTION and failed == 0,
        )
    )

    passed, failed, seconds = pytest(["tests/test_failure_cases.py", "-k", "case_9"])
    rows.append(
        (
            "Failure replay: every reply cut off (case 9)",
            f"{EXPECTED_CASE_9} passed",
            f"{passed} passed, {failed} failed",
            passed == EXPECTED_CASE_9 and failed == 0,
        )
    )

    with tempfile.TemporaryDirectory() as folder:
        rebuilt = Path(folder) / "RESULTS.md"
        subprocess.run(  # noqa: S603
            [PYTHON, "scripts/evaluation_results.py", "--traces", "--out", str(rebuilt)],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        committed = normalized(ROOT / "evaluation" / "RESULTS.md")
        ours = normalized(rebuilt)
        differ = [n for n, (a, b) in enumerate(zip(committed, ours, strict=False), 1) if a != b]
        differ += [] if len(committed) == len(ours) else [min(len(committed), len(ours)) + 1]
        rows.append(
            (
                "evaluation/RESULTS.md rebuilt from evaluation/traces",
                f"{len(committed)} lines, identical",
                "identical" if not differ else f"lines {differ[:5]} differ",
                not differ,
            )
        )

        audit = Path(folder) / "SECURITY_AUDIT.md"
        passed, failed, _ = pytest(
            ["tests/test_security_audit.py"], env={"SECURITY_AUDIT_REPORT": str(audit)}
        )
        found = audit.read_text(encoding="utf-8") if audit.exists() else ""
        missing = [line for line in AUDIT_LINES if line not in found]
        rows.append(
            (
                "Security audit of every route, then the owner's own work",
                "121 routes, strangers refused, owner unchanged, 2 tests passed",
                f"{passed} passed, {failed} failed"
                + ("" if not missing else f", missing: {missing}"),
                failed == 0 and passed >= 2 and not missing,
            )
        )

    lines = [
        "| Check | Report says | This machine | Match |",
        "| --- | --- | --- | --- |",
        *(f"| {name} | {want} | {got} | {'yes' if ok else 'NO'} |" for name, want, got, ok in rows),
    ]
    text = "\n".join(lines)
    print(text)
    if "--out" in arguments:
        Path(arguments[arguments.index("--out") + 1]).write_text(text + "\n", encoding="utf-8")
    return 0 if all(ok for *_, ok in rows) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
