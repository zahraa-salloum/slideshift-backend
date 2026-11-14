"""Copy the SlideShift pipeline from the lab into this backend. Not used any more.

Since 14 November 2026 the pipeline is changed here, in `pipeline/`, and the lab belongs to
someone else. Running this would replace the backend's pipeline, its tests and
providers.json with the lab's and lose those changes, so it refuses unless told otherwise:

    uv run python -m scripts.sync_pipeline --overwrite-backend [path/to/slideshift-lab]

To bring the lab's later work over, compare the two by hand (or with git) instead.

What it did on 10 November 2026:

The lab (`slideshift-lab`) stays the test bench: prompts, checks and renderers are tuned
there with every setting exposed. This script brings the result over unchanged:

* lab `app/` modules  -> `pipeline/`   (everything except the lab's web UI and sweep tool)
* `providers.json`, `palettes.json`   -> backend root (the pipeline reads them from there)
* lab `tests/`        -> `tests/pipeline/`, with `app.` imports pointed at `pipeline.`

The pipeline modules only use relative imports and paths relative to their parent
folder, so no module is edited. Decks and runs are stored under `data/` (gitignored).

Lab tests that read the lab's sample decks keep reading them from the lab folder (real
lecture decks are not copied into this repository). Without the lab next to this
repository, for example in CI, those tests are skipped.
"""

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LAB = ROOT.parent / "slideshift-lab"

# The lab's own web UI, its settings sweep and their tests do not belong in the product.
SKIP_MODULES = {"main.py", "sweep.py", "static", "__pycache__"}
SKIP_TESTS = {"test_sweep.py", "test_ui_settings.py", "test_delete_deck.py"}

IMPORT = re.compile(r"\b(from|import) app(?=[\s.])")
SIBLING = re.compile(r"^from (test_\w+) import", re.MULTILINE)
LAB_ONLY = re.compile(r"pipeline\.(main|sweep)\b|from pipeline import [^\n]*\b(main|sweep)\b")
SAMPLES = 'Path(__file__).parent.parent / "samples"'

PACKAGE_INIT = '''"""Pipeline tests, first copied from the lab. Kept and changed here now."""

import os
from pathlib import Path

LAB_SAMPLES = Path(
    os.environ.get("SLIDESHIFT_LAB_DIR", Path(__file__).resolve().parents[3] / "slideshift-lab")
) / "samples"
'''

CONFTEST = '''"""Pipeline tests, first copied from the lab. Kept and changed here now."""

import pytest

from tests.pipeline import LAB_SAMPLES


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if LAB_SAMPLES.exists():
        return
    skip = pytest.mark.skip(reason="needs the sample decks from slideshift-lab")
    for item in items:
        if getattr(item.module, "USES_LAB_SAMPLES", False):
            item.add_marker(skip)
'''


def copy_tree(src: Path, dst: Path, skip: set[str]) -> int:
    if dst.exists():
        shutil.rmtree(dst)
    count = 0
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if any(part in skip for part in rel.parts):
            continue
        target = dst / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            count += 1
    return count


def rewrite_test(text: str) -> str | None:
    """Point a lab test at the copied package, or return None if it tests lab only code."""
    text = IMPORT.sub(lambda m: f"{m.group(1)} pipeline", text)
    text = text.replace('"app.', '"pipeline.').replace("'app.", "'pipeline.")
    if LAB_ONLY.search(text):
        return None
    text = SIBLING.sub(lambda m: f"from tests.pipeline.{m.group(1)} import", text)
    if SAMPLES in text:
        text = text.replace(SAMPLES, "LAB_SAMPLES")
        text = "from tests.pipeline import LAB_SAMPLES\n\nUSES_LAB_SAMPLES = True\n" + text
    return text


def copy_tests(src: Path, dst: Path) -> int:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    (dst / "__init__.py").write_text(PACKAGE_INIT, encoding="utf-8")
    (dst / "conftest.py").write_text(CONFTEST, encoding="utf-8")
    count = 0
    for path in sorted(src.glob("*.py")):
        if path.name in SKIP_TESTS or path.name in ("__init__.py", "conftest.py"):
            continue
        text = rewrite_test(path.read_text(encoding="utf-8"))
        if text is None:
            continue
        (dst / path.name).write_text(text, encoding="utf-8")
        count += 1
    for folder in (p for p in src.iterdir() if p.is_dir() and p.name != "__pycache__"):
        shutil.copytree(folder, dst / folder.name, ignore=shutil.ignore_patterns("__pycache__"))
    return count


def main() -> None:
    args = sys.argv[1:]
    if "--overwrite-backend" not in args:
        raise SystemExit(
            "Stopped. The pipeline is changed in this backend now, and syncing would replace\n"
            "pipeline/, tests/pipeline/ and providers.json with the lab's copies.\n"
            "Compare the two by hand instead. To overwrite anyway, add --overwrite-backend."
        )
    args.remove("--overwrite-backend")
    lab = Path(args[0]) if args else DEFAULT_LAB
    if not (lab / "app" / "pipeline.py").exists():
        raise SystemExit(f"No lab found at {lab}")
    modules = copy_tree(lab / "app", ROOT / "pipeline", SKIP_MODULES)
    for name in ("providers.json", "palettes.json"):
        shutil.copy2(lab / name, ROOT / name)
    tests = copy_tests(lab / "tests", ROOT / "tests" / "pipeline")
    print(f"Copied {modules} pipeline files and {tests} test files from {lab}")  # noqa: T201


if __name__ == "__main__":
    main()
