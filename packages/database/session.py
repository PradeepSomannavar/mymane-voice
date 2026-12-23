"""SQLAlchemy engine and session helpers."""

from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def database_url() -> str:
    return os.getenv("DATABASE_URL", "").strip()


@lru_cache(maxsize=4)
def get_engine(url: str | None = None) -> Engine:
    resolved = (url or database_url()).strip()
    if not resolved:
        raise RuntimeError("DATABASE_URL is not configured.")
    connect_args = {"check_same_thread": False} if resolved.startswith("sqlite") else {}
    return create_engine(resolved, pool_pre_ping=True, connect_args=connect_args)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
