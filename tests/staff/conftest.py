from __future__ import annotations

import pytest

DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5433/athena"


@pytest.fixture
def pg_session():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    from secondlook.case.models import Base as CaseBase
    from secondlook.staff.models import StaffBase

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    CaseBase.metadata.create_all(engine)
    StaffBase.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session
        db_session.rollback()
    StaffBase.metadata.drop_all(engine)
    CaseBase.metadata.drop_all(engine)
