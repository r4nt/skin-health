import os
from io import BytesIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

from app.config import get_settings
from app.database import Base, create_db_engine, reset_engine
from app.main import create_app


def make_synthetic_jpeg(color: tuple[int, int, int] = (180, 120, 100), size=(120, 90)) -> bytes:
    """Create a synthetic in-memory JPEG fixture (never real clinical photos)."""
    img = Image.new("RGB", size, color=color)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage_root = tmp_path / "storage"
    external_db = os.environ.get("TEST_DATABASE_URL", "").strip()
    if external_db:
        database_url = external_db
        db_path = None
    else:
        db_path = tmp_path / "test_skin_health.sqlite3"
        database_url = f"sqlite:///{db_path}"

    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("STORAGE_ROOT", str(storage_root))
    monkeypatch.setenv("CF_ACCESS_TEAM_DOMAIN", "")
    monkeypatch.setenv("CF_ACCESS_AUD", "")
    monkeypatch.setenv("FRONTEND_DIST_DIR", "")

    get_settings.cache_clear()
    reset_engine()

    # Run actual Alembic migrations to verify migration parity on SQLite or PostgreSQL
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(alembic_cfg, "head")

    # Clean tables between tests when reusing an external PostgreSQL test database
    if external_db:
        eng = create_db_engine(database_url)
        with eng.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(text(f"DELETE FROM {table.name}"))
        eng.dispose()

    yield {
        "db_path": db_path,
        "storage_root": storage_root,
        "database_url": database_url,
    }

    reset_engine()
    get_settings.cache_clear()


@pytest.fixture()
def client(test_env) -> TestClient:
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
