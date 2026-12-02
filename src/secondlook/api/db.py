"""Database session dependency (shared to avoid import cycles)."""

from __future__ import annotations

import os
from collections.abc import Iterator

from sqlalchemy.orm import Session

DEFAULT_DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5432/athena"


def get_session() -> Iterator[Session]:
    from sqlalchemy import create_engine

    url = os.environ.get("ATHENA_DATABASE_URL", DEFAULT_DATABASE_URL)
    engine = create_engine(url)
    session = Session(engine)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


__all__ = ["DEFAULT_DATABASE_URL", "get_session"]
