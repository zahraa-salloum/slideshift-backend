"""Lab tests, copied by scripts/sync_pipeline.py. Do not edit by hand."""

import os
from pathlib import Path

LAB_SAMPLES = Path(
    os.environ.get("SLIDESHIFT_LAB_DIR", Path(__file__).resolve().parents[3] / "slideshift-lab")
) / "samples"
