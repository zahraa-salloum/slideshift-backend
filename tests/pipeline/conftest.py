"""Pipeline tests, first copied from the lab. Kept and changed here now."""

import pytest

from tests.pipeline import LAB_SAMPLES


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if LAB_SAMPLES.exists():
        return
    skip = pytest.mark.skip(reason="needs the sample decks from slideshift-lab")
    for item in items:
        if getattr(item.module, "USES_LAB_SAMPLES", False):
            item.add_marker(skip)
