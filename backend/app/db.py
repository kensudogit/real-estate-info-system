from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.models import AUDIT_APPEND_ONLY, Base

_engine = None
_Session: sessionmaker[Session] | None = None


def engine():
    global _engine, _Session
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def session_factory() -> sessionmaker[Session]:
    engine()
    assert _Session is not None
    return _Session


def init_db() -> None:
    """PoC は create_all（本番化では Alembic へ）。api と worker の同時起動に備えてロックする。

    初回起動の PostgreSQL は初期化後に一度再起動するため、接続できるまで最大 60 秒待つ。
    """
    import time

    from sqlalchemy.exc import OperationalError

    for attempt in range(30):
        try:
            with engine().connect() as c:
                c.execute(text("SELECT 1"))
            break
        except OperationalError:
            if attempt == 29:
                raise
            time.sleep(2)
    with engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(8401)"))
        Base.metadata.create_all(conn)
        conn.exec_driver_sql(AUDIT_APPEND_ONLY)


def get_db() -> Iterator[Session]:
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()
