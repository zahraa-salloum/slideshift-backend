"""The migrations build exactly the schema the models describe, and undo cleanly."""

from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from alembic import command
from app.core.config import get_settings
from app.db.base import Base

ROOT = Path(__file__).resolve().parents[1]


def test_upgrade_matches_models_and_downgrade_is_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "migrations.db"
    monkeypatch.setenv("SLIDESHIFT_DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")
    get_settings.cache_clear()
    config = Config(str(ROOT / "alembic.ini"))
    try:
        command.upgrade(config, "head")
        engine = create_engine(f"sqlite:///{db_file}")
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        assert diff == []
        command.downgrade(config, "base")
        with engine.connect() as conn:
            tables = conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'"
            ).all()
        assert tables == []
        engine.dispose()
    finally:
        get_settings.cache_clear()
