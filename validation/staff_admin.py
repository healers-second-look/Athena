#!/usr/bin/env python3
"""CLI for staff accounts, passwords, and case access grants."""

from __future__ import annotations

import argparse
import getpass
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from secondlook.staff.models import CaseAccess, StaffAccount  # noqa: E402
from secondlook.staff.passwords import password_policy_violation  # noqa: E402
from secondlook.staff.sessions import revoke_all_for_staff  # noqa: E402
from secondlook.staff.store import StaffStore  # noqa: E402


def _database_url() -> str:
    import os

    return os.environ.get(
        "ATHENA_DATABASE_URL",
        "postgresql+psycopg://athena:athena@localhost:5432/athena",
    )


def _read_password(*, stdin_mode: bool) -> str:
    if stdin_mode:
        line = sys.stdin.readline()
        if not line:
            raise SystemExit("no password on stdin")
        return line.rstrip("\n")
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Confirm: ")
    if first != second:
        raise SystemExit("passwords do not match")
    return first


def cmd_create(args: argparse.Namespace) -> int:
    password = _read_password(stdin_mode=args.password_stdin)
    violation = password_policy_violation(password)
    if violation:
        raise SystemExit(violation)
    engine = create_engine(_database_url())
    with Session(engine) as session:
        store = StaffStore(session)
        account = store.create_account(
            email=args.email,
            display_name=args.name,
            role=args.role,
            password=password,
        )
        session.commit()
        print(f"created staff id={account.id} email={account.login_email} role={account.role}")
    return 0


def cmd_reset_password(args: argparse.Namespace) -> int:
    password = _read_password(stdin_mode=args.password_stdin)
    violation = password_policy_violation(password)
    if violation:
        raise SystemExit(violation)
    engine = create_engine(_database_url())
    with Session(engine) as session:
        store = StaffStore(session)
        account = store.get_by_email(args.email)
        if account is None:
            raise SystemExit("unknown email")
        store.set_password(account.id, password)
        revoke_all_for_staff(session, account.id)
        session.commit()
        print(f"reset password for {account.login_email}")
    return 0


def cmd_deactivate(args: argparse.Namespace) -> int:
    engine = create_engine(_database_url())
    with Session(engine) as session:
        store = StaffStore(session)
        account = store.get_by_email(args.email)
        if account is None:
            raise SystemExit("unknown email")
        store.deactivate(account.id)
        revoke_all_for_staff(session, account.id)
        session.commit()
        print(f"deactivated {account.login_email}")
    return 0


def cmd_grant(args: argparse.Namespace) -> int:
    case_id = uuid.UUID(args.case_id)
    engine = create_engine(_database_url())
    with Session(engine) as session:
        store = StaffStore(session)
        account = store.get_by_email(args.email)
        if account is None:
            raise SystemExit("unknown email")
        store.grant_case_access(case_id, account.id, role=args.role)
        store.append_audit(
            actor_kind="staff",
            actor_id="cli",
            action="access.grant",
            case_id=case_id,
            target_kind="case_access",
            target_id=str(case_id),
            detail={"staff_id": str(account.id), "role": args.role},
        )
        session.commit()
        print(f"granted {args.role} on case {case_id} to {account.login_email}")
    return 0


def cmd_revoke(args: argparse.Namespace) -> int:
    case_id = uuid.UUID(args.case_id)
    engine = create_engine(_database_url())
    with Session(engine) as session:
        store = StaffStore(session)
        account = store.get_by_email(args.email)
        if account is None:
            raise SystemExit("unknown email")
        if not store.revoke_case_access(case_id, account.id):
            raise SystemExit("no access row")
        session.commit()
        print(f"revoked access on case {case_id} from {account.login_email}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    engine = create_engine(_database_url())
    with Session(engine) as session:
        stmt = select(StaffAccount).order_by(StaffAccount.created_at)
        if args.email:
            normalized = StaffStore(session).normalize_email(args.email)
            stmt = stmt.where(StaffAccount.login_email == normalized)
        rows = list(session.scalars(stmt))
        for row in rows:
            active = "active" if row.is_active else "inactive"
            print(f"{row.id}\t{row.login_email}\t{row.display_name}\t{row.role}\t{active}")
        if args.case_id:
            case_id = uuid.UUID(args.case_id)
            access = list(session.scalars(select(CaseAccess).where(CaseAccess.case_id == case_id)))
            print(f"-- access for case {case_id} --")
            for row in access:
                acct = session.get(StaffAccount, row.staff_id)
                email = acct.login_email if acct else row.staff_id
                print(f"  {email}\t{row.role}\t{row.granted_at.isoformat()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="create a staff account")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=("doctor", "admin"), required=True)
    create.add_argument("--password-stdin", action="store_true")
    create.set_defaults(func=cmd_create)

    reset = sub.add_parser("reset-password", help="reset password and revoke sessions")
    reset.add_argument("--email", required=True)
    reset.add_argument("--password-stdin", action="store_true")
    reset.set_defaults(func=cmd_reset_password)

    deact = sub.add_parser("deactivate", help="deactivate account")
    deact.add_argument("--email", required=True)
    deact.set_defaults(func=cmd_deactivate)

    grant = sub.add_parser("grant", help="grant case access")
    grant.add_argument("--email", required=True)
    grant.add_argument("--case-id", required=True)
    grant.add_argument("--role", choices=("owner", "member"), default="member")
    grant.set_defaults(func=cmd_grant)

    revoke = sub.add_parser("revoke", help="revoke case access")
    revoke.add_argument("--email", required=True)
    revoke.add_argument("--case-id", required=True)
    revoke.set_defaults(func=cmd_revoke)

    listing = sub.add_parser("list", help="list staff accounts")
    listing.add_argument("--email", default=None)
    listing.add_argument("--case-id", default=None)
    listing.set_defaults(func=cmd_list)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
