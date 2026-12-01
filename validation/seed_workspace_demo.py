#!/usr/bin/env python3
"""Seed synthetic demo patients for the doctor workspace UI (HTTP + optional ingest)."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STRUCT = REPO / "tests/ingest/fixtures/structured"
CORPUS = REPO / "tests/ingest/fixtures/corpus"

sys.path.insert(0, str(REPO / "src"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from secondlook.staff.store import StaffStore  # noqa: E402

DEMO_CASES = [
    ("Demo · Breast 01", "breast cancer", "IIIA", 52),
    ("Demo · Breast 02", "breast cancer", "IIB", 61),
    ("Demo · Lung 01", "lung cancer", "IV", 68),
    ("Demo · Lung 02", "lung cancer", "IIIB", 57),
    ("Demo · CRC 01", "colorectal", "III", 49),
    ("Demo · Ovarian 01", "ovarian", "IIIC", 63),
]

UPLOAD_PLAN = [
    ("Demo · Breast 01", ["snpeff_tp53.vcf", "lab_indian_hl.csv", "fhir_bundle.json"]),
    ("Demo · Breast 02", ["lab_indian_range.csv", "ngs_generic.json"]),
    ("Demo · Lung 01", ["vep_egfr.vcf.gz", "lab_results.json"]),
    ("Demo · CRC 01", ["fhir_bundle.json", "ngs_syntheticsoma.json"]),
]


def _parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        key, val = line.split("=", 1)
        out[key.strip()] = val.strip().strip('"')
    return out


def _session_headers(base: str, env_file: Path) -> dict[str, str]:
    env = {**_parse_env_file(env_file), **os.environ}
    email = env.get("ATHENA_DEV_LOGIN_EMAIL")
    password = env.get("ATHENA_DEV_LOGIN_PASSWORD")
    if not email or not password:
        api_key = env.get("ATHENA_API_KEY", "")
        if api_key:
            return {"X-Athena-Api-Key": api_key}
        raise SystemExit("set ATHENA_DEV_LOGIN_EMAIL/PASSWORD or ATHENA_API_KEY for HTTP seeding")
    payload = json.dumps({"email": email, "password": password}).encode()
    req = urllib.request.Request(
        f"{base}/api/auth/login",
        data=payload,
        method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as res:
        data = json.loads(res.read().decode())
        cookies = res.headers.get_all("Set-Cookie") or []
    cookie = "; ".join(c.split(";", 1)[0] for c in cookies)
    return {"Cookie": cookie, "X-CSRF-Token": data.get("csrf_token", "")}


def _request(
    base: str,
    session: dict[str, str],
    method: str,
    path: str,
    body: dict | None = None,
) -> dict | list:
    url = f"{base}{path}"
    data = None if body is None else json.dumps(body).encode()
    hdrs = {"Accept": "application/json", "Content-Type": "application/json", **session}
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    with urllib.request.urlopen(req, timeout=300) as res:
        raw = res.read().decode()
        return json.loads(raw) if raw else {}


def _multipart_upload(
    base: str,
    session: dict[str, str],
    path: str,
    filename: str,
    data: bytes,
    content_type: str,
) -> dict:
    url = f"{base}{path}"
    boundary = f"----athena{uuid.uuid4().hex}"
    buf = BytesIO()
    buf.write(f"--{boundary}\r\n".encode())
    buf.write(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode())
    buf.write(f"Content-Type: {content_type}\r\n\r\n".encode())
    buf.write(data)
    buf.write(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        url,
        data=buf.getvalue(),
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            **session,
        },
    )
    with urllib.request.urlopen(req, timeout=300) as res:
        return json.loads(res.read().decode())


def _list_cases(base: str, session: dict[str, str]) -> list[dict]:
    out = _request(base, session, "GET", "/api/cases?limit=100")
    return out.get("items", [])


def _grant_access(email: str, case_id: str, role: str = "owner") -> None:
    db_url = os.environ["ATHENA_DATABASE_URL"]
    engine = create_engine(db_url)
    with Session(engine) as session:
        store = StaffStore(session)
        account = store.get_by_email(email)
        if account is None:
            raise SystemExit(f"no staff account for {email}")
        store.grant_case_access(uuid.UUID(case_id), account.id, role=role)
        session.commit()


def _seed_case(
    base: str,
    session: dict[str, str],
    label: str,
    cancer_type: str,
    stage: str,
    age: int,
) -> str:
    existing = {c["label"]: c["id"] for c in _list_cases(base, session)}
    if label in existing:
        print(f"skip existing {label}")
        return existing[label]
    created = _request(
        base,
        session,
        "POST",
        "/api/cases",
        {
            "label": label,
            "cancer_type": cancer_type,
            "stage": stage,
            "age_years": age,
        },
    )
    case_id = created["id"]
    now = datetime.now(tz=UTC).isoformat()
    _request(
        base,
        session,
        "POST",
        f"/api/cases/{case_id}/events",
        {
            "event_type": "CLINICAL_QUESTION",
            "payload": {"text": f"What is the best next line for {label}?"},
            "occurred_at": now,
            "recorded_by": "staff:demo",
        },
    )
    print(f"created {label} id={case_id}")
    return case_id


def _upload_structured(base: str, session: dict[str, str], case_id: str, filename: str) -> None:
    path = STRUCT / filename
    if not path.is_file():
        print(f"skip missing fixture {filename}")
        return
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    try:
        _multipart_upload(
            base,
            session,
            f"/api/cases/{case_id}/documents",
            filename,
            path.read_bytes(),
            ctype,
        )
        print(f"  uploaded {filename}")
    except urllib.error.HTTPError as exc:
        print(f"  upload {filename} HTTP {exc.code}")


def _upload_corpus(base: str, session: dict[str, str], case_id: str, path: Path) -> None:
    try:
        _multipart_upload(
            base,
            session,
            f"/api/cases/{case_id}/documents",
            path.name,
            path.read_bytes(),
            "text/plain",
        )
        print(f"  uploaded corpus {path.name}")
    except urllib.error.HTTPError as exc:
        print(f"  corpus {path.name} HTTP {exc.code}")


def _reconcile_proposals(base: str, session: dict[str, str], case_id: str) -> None:
    proposals = _request(base, session, "GET", f"/api/cases/{case_id}/proposals")
    if not isinstance(proposals, list):
        return
    pending = [p for p in proposals if p.get("status") == "pending"]
    if not pending:
        return
    accept_n = max(1, len(pending) // 2)
    for p in pending[:accept_n]:
        try:
            _request(base, session, "POST", f"/api/proposals/{p['id']}/accept", {})
            print(f"  accepted proposal {p['id']}")
        except urllib.error.HTTPError as exc:
            print(f"  accept {p['id']} HTTP {exc.code}")
    conflicts = [p for p in proposals if p.get("conflict")]
    print(f"  pending left {len(pending) - accept_n}, conflicts {len(conflicts)}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--doctor-email", default="dr.test@athena.local")
    parser.add_argument(
        "--env-file",
        default=os.environ.get(
            "ATHENA_ENV_FILE",
            str(Path.home() / ".swarm/worktrees/Athena/ui-integration/.env.dev.local"),
        ),
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    session = _session_headers(base, Path(args.env_file))
    ids_by_label: dict[str, str] = {}
    for row in DEMO_CASES:
        try:
            cid = _seed_case(base, session, *row)
            ids_by_label[row[0]] = cid
        except urllib.error.HTTPError as exc:
            body = exc.read().decode()
            raise SystemExit(f"HTTP {exc.code} seeding {row[0]}: {body}") from exc

    for label, files in UPLOAD_PLAN:
        cid = ids_by_label.get(label)
        if not cid:
            continue
        print(f"ingest for {label}")
        for name in files:
            _upload_structured(base, session, cid, name)
        corp = next(iter(sorted(CORPUS.glob("*.txt"))[:1]), None)
        if corp and label.startswith("Demo · Breast 01"):
            _upload_corpus(base, session, cid, corp)
        _reconcile_proposals(base, session, cid)

    if "ATHENA_DATABASE_URL" in os.environ:
        for case_id in ids_by_label.values():
            try:
                _grant_access(args.doctor_email, case_id, role="owner")
            except (SystemExit, urllib.error.HTTPError, OSError) as exc:
                print(f"grant skipped for {case_id}: {exc}")
    print(f"seeded {len(ids_by_label)} demo cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
