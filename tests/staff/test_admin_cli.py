from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PYTHON = sys.executable
SCRIPT = REPO / "validation" / "staff_admin.py"
DATABASE_URL = os.environ.get(
    "ATHENA_DATABASE_URL",
    "postgresql+psycopg://athena:athena@localhost:5433/athena",
)


@pytest.fixture
def staff_tables(pg_session):
    del pg_session
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError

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
    yield
    StaffBase.metadata.drop_all(engine)
    CaseBase.metadata.drop_all(engine)


@pytest.mark.integration
def test_staff_admin_create_and_list(staff_tables):
    email = f"cli-{uuid.uuid4().hex[:8]}@example.com"
    env = {**os.environ, "ATHENA_DATABASE_URL": DATABASE_URL, "PYTHONPATH": str(REPO / "src")}
    create = subprocess.run(
        [
            PYTHON,
            str(SCRIPT),
            "create",
            "--email",
            email,
            "--name",
            "CLI",
            "--role",
            "doctor",
            "--password-stdin",
        ],
        input="ValidPassphrase9\n",
        text=True,
        capture_output=True,
        cwd=REPO,
        env=env,
        check=False,
    )
    assert create.returncode == 0, create.stderr
    listing = subprocess.run(
        [PYTHON, str(SCRIPT), "list", "--email", email],
        capture_output=True,
        text=True,
        cwd=REPO,
        env=env,
        check=False,
    )
    assert listing.returncode == 0
    assert email in listing.stdout
