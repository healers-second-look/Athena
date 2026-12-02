#!/usr/bin/env python3
"""Upload demo/case_breast01 documents to a case via the intake API (cookie session)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "case_breast01"
FILES = [
    "01_pathology_scanned.jpg",
    "02_ngs_variants.vcf",
    "03_lab_report.csv",
    "04_ct_report.pdf",
    "05_discharge_summary.pdf",
    "06_hospital_export.json",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--case-id", default=None)
    args = parser.parse_args()

    client = httpx.Client(base_url=args.base, timeout=600.0)
    r = client.post("/api/auth/login", json={"email": args.email, "password": args.password})
    r.raise_for_status()
    csrf = r.json().get("csrf_token", "")

    if args.case_id:
        case_id = args.case_id
    else:
        cr = client.post(
            "/api/cases",
            json={
                "label": "Screenshot breast demo",
                "cancer_type": "breast cancer",
                "stage": "IIIA",
            },
            headers={"X-CSRF-Token": csrf},
        )
        cr.raise_for_status()
        case_id = cr.json()["id"]
        print(f"created case {case_id}")

    headers = {"X-CSRF-Token": csrf}

    for name in FILES:
        path = DEMO / name
        if not path.is_file():
            print(f"skip missing {path}", file=sys.stderr)
            continue
        print(f"uploading {name} …", flush=True)
        with path.open("rb") as fh:
            res = client.post(
                f"/api/cases/{case_id}/documents",
                files={"file": (name, fh, "application/octet-stream")},
                headers=headers,
            )
        print(f"  → {res.status_code} {res.json().get('status', res.text[:80])}")

    print(f"case_id={case_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
