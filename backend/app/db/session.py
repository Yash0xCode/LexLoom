"""
SQLAlchemy engine, session factory, and declarative Base.
Resilient with automatic SQLite fallback when remote PostgreSQL is unreachable.
"""

import os
os.environ["DISABLE_SQLALCHEMY_CEXT"] = "1"

import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

logger = logging.getLogger("lexloom.db")

db_url = settings.DATABASE_URL


def create_database_engine(database_url: str | None):
    """Use the configured database URL; fall back to local SQLite only on DB failure."""
    if database_url and "postgresql" in database_url:
        try:
            configured_engine = create_engine(
                database_url,
                echo=settings.DEBUG,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 3},
            )
            with configured_engine.connect():
                pass
            return configured_engine
        except Exception as exc:
            logger.warning(
                "Remote PostgreSQL connection failed (%s). Falling back to local SQLite.",
                exc,
            )

    if database_url and database_url.startswith("sqlite:"):
        sqlite_url = database_url
    else:
        sqlite_url = "sqlite:///./lexloom.db"

    return create_engine(
        sqlite_url,
        echo=settings.DEBUG,
        connect_args={"check_same_thread": False},
    )


engine = create_database_engine(db_url)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass
