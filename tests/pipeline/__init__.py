"""Pipeline tests, first copied from the lab. Kept and changed here now."""

import os
from pathlib import Path

LAB_SAMPLES = Path(
    os.environ.get("SLIDESHIFT_LAB_DIR", Path(__file__).resolve().parents[3] / "slideshift-lab")
) / "samples"
