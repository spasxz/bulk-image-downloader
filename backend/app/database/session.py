from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeVar

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_config
from app.models import ApplicationSettings

T = TypeVar("T")

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        cfg = get_config()
        cfg.ensure_dirs()
        _engine = create_engine(
            cfg.db_url, connect_args={"timeout": 30, "check_same_thread": False}, pool_size=20
        )

        @event.listens_for(_engine, "connect")
        def _pragmas(conn, _record):
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()

        _factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def new_session() -> Session:
    get_engine()
    assert _factory is not None
    return _factory()


def reset_engine() -> None:
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = _factory = None


def get_db() -> Iterator[Session]:
    with new_session() as session:
        yield session


async def run_db(fn: Callable[[Session], T]) -> T:
    """Run a unit of work in a thread, committing on success."""

    def _work() -> T:
        with new_session() as session, session.begin():
            return fn(session)

    return await asyncio.to_thread(_work)


def init_db() -> None:
    """Apply migrations, then make sure the settings row exists."""
    get_engine()
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = AlembicConfig()
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", get_config().db_url.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")
    with new_session() as session, session.begin():
        load_settings(session)


def load_settings(session: Session) -> ApplicationSettings:
    row = session.get(ApplicationSettings, 1)
    if row is None:
        row = ApplicationSettings(id=1)
        session.add(row)
        session.flush()
    return row
