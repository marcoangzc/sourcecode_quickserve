"""Test set-up.

* Uses a separate database (TEST_DATABASE_URL, default quickserve_test on localhost).
* At the start of the run the database is rebuilt from database/01_schema.sql and
  database/02_seed.sql, so tests run against the real schema.
* Every test runs inside a transaction that is rolled back afterwards, so tests
  never see each other's changes.
* The clock is frozen at 2026-11-19 12:00 Malaysia time (the seed vouchers are valid then).
"""
import os
from datetime import datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/quickserve_test"))
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-for-hs256-0123456789")
os.environ["STORAGE_BACKEND"] = "memory"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core import clock  # noqa: E402
from app.core.database import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402

DB_DIR = Path(__file__).resolve().parents[2] / "database"
FROZEN = datetime(2026, 11, 19, 12, 0, 0, tzinfo=clock.MY_TZ)


@pytest.fixture(scope="session", autouse=True)
def fresh_database():
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("drop schema public cascade; create schema public;")
        files = [DB_DIR / "01_schema.sql", DB_DIR / "02_seed.sql", *sorted(DB_DIR.glob("03_*.sql"))]
        for f in files:
            cur.execute(f.read_text())
        raw.commit()
    finally:
        raw.close()
    yield


class Clock:
    def __init__(self):
        self.t = FROZEN

    def __call__(self):
        return self.t

    def advance(self, **kw):
        from datetime import timedelta
        self.t = self.t + timedelta(**kw)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(clock, "now", c)
    monkeypatch.setattr(clock, "today", lambda: c().date())
    return c


@pytest.fixture()
def db():
    conn = engine.connect()
    outer = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint", autoflush=False, expire_on_commit=False)
    yield session
    session.close()
    outer.rollback()
    conn.close()


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _login(client, login_id):
    r = client.post("/api/auth/login", json={"login_id": login_id, "password": "Demo@1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def owner(client):
    return _login(client, "meiling")


@pytest.fixture()
def cashier(client):
    return _login(client, "aina")


@pytest.fixture()
def kitchen(client):
    return _login(client, "kitchen")


def sql(db, query_, **params):
    return db.execute(text(query_), params)
