import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

current_db = os.environ.get("DATABASE_URL", "")
if "krikbuzz_test" not in current_db:
    os.environ["DATABASE_URL"] = "postgresql+psycopg://krikbuzz:krikbuzz@localhost:5432/krikbuzz_test"
os.environ.setdefault("JWT_SECRET", "test-secret-change-me-please-32b")
os.environ.setdefault("ADMIN_EMAIL", "admin@krikbuzz.com")
os.environ.setdefault("ADMIN_PASSWORD", "admin-change-me")
os.environ.setdefault("ADMIN_NAME", "Admin")
os.environ.setdefault("FAN_EMAIL", "fan@krikbuzz.com")
os.environ.setdefault("FAN_PASSWORD", "fan-change-me")
os.environ.setdefault("FAN_NAME", "Fan")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
os.environ["SIMULATOR_ENABLED"] = "false"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"
os.environ["LLM_PROVIDER"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.seed import seed_data

get_settings.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def prepare_database() -> None:
    from alembic import command
    from alembic.config import Config

    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    db = SessionLocal()
    try:
        seed_data(db)
    finally:
        db.close()


@pytest.fixture(autouse=True)
def clean_fans() -> None:
    db = SessionLocal()
    try:
        db.execute(text("DELETE FROM chat_messages"))
        db.execute(text("DELETE FROM predictions"))
        db.execute(text("DELETE FROM push_subscriptions"))
        db.execute(text("DELETE FROM innings_summaries"))
        db.execute(text("DELETE FROM balls"))
        db.execute(text("DELETE FROM users WHERE role = 'FAN' AND email <> 'fan@krikbuzz.com'"))
        db.execute(text("UPDATE users SET banned = false, timeout_until = NULL WHERE email = 'fan@krikbuzz.com'"))
        db.execute(text("DELETE FROM matches WHERE id <> 'demo'"))
        db.execute(text("DELETE FROM app_settings WHERE key = 'ipl_knockout'"))
        db.execute(
            text(
                "UPDATE matches SET cycle = 1, status = 'scheduled', result = NULL, winner = NULL, stage = NULL WHERE id = 'demo'"
            )
        )
        db.commit()
        seed_data(db)
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        db.execute(text("DELETE FROM chat_messages"))
        db.execute(text("DELETE FROM predictions"))
        db.execute(text("DELETE FROM innings_summaries"))
        db.execute(text("DELETE FROM balls"))
        db.execute(text("DELETE FROM users WHERE role = 'FAN' AND email <> 'fan@krikbuzz.com'"))
        db.execute(text("UPDATE users SET banned = false, timeout_until = NULL WHERE email = 'fan@krikbuzz.com'"))
        db.execute(text("DELETE FROM matches WHERE id <> 'demo'"))
        db.execute(text("DELETE FROM app_settings WHERE key = 'ipl_knockout'"))
        db.execute(
            text(
                "UPDATE matches SET cycle = 1, status = 'scheduled', result = NULL, winner = NULL, stage = NULL WHERE id = 'demo'"
            )
        )
        db.commit()
        seed_data(db)
    finally:
        db.close()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fan_payload() -> dict[str, str]:
    suffix = uuid.uuid4().hex[:8]
    return {
        "email": f"fan-{suffix}@example.com",
        "password": "password123",
        "name": "Test Fan",
    }
