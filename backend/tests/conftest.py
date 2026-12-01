"""テスト共通。外部サービス（ポータル）は fake。PostgreSQL は Docker の db を使う。"""
from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://estate:estate@localhost:5460/estate_test")
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["PORTAL_BACKOFF_SCALE"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.adapters.portal import FakePortal, set_portal  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import init_db, session_factory  # noqa: E402
from app.demo import seed  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    url = make_url(get_settings().database_url)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if not c.execute(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": url.database}).scalar():
            c.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    eng.dispose()
    init_db()


@pytest.fixture(autouse=True)
def fresh(database):
    portal = FakePortal()
    set_portal(portal)
    with session_factory()() as db:
        names = ", ".join(t.name for t in Base.metadata.sorted_tables)
        db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        db.commit()
        seed(db)
    yield portal
    set_portal(None)


@pytest.fixture
def portal(fresh) -> FakePortal:
    return fresh


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with session_factory()() as s:
        yield s


def as_(login: str) -> dict:
    return {"X-User": login}
