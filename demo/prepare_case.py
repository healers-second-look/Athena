"""Create the demo patient and upload its reports through the API (fallback / rehearsal).

In the live demo the presenter creates "Demo · Breast 01 (synthetic)" and drags the
reports in. Use this script instead when time is short or the models are slow: it
does the same through the same API, as the demo doctor, so the review queue is ready.

Usage (API running, demo/reset_demo.sh done):
  python demo/prepare_case.py                # create the patient + upload all six reports
  python demo/prepare_case.py --skip-scan    # leave the scanned pathology report for the live demo

Credentials come from demo/.env.demo.local (written by reset_demo.sh). All data is synthetic.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
CASE_DIR = ROOT / "case_breast01"
ENV_FILE = ROOT / ".env.demo.local"

# Quick structured files first; the scanned report (vision model, ~2 min) last.
ORDER = [
    "02_ngs_variants.vcf",
    "03_lab_report.csv",
    "06_hospital_export.json",
    "04_ct_report.pdf",
    "05_discharge_summary.pdf",
    "01_pathology_scanned.jpg",
]
KNOWN_IDENTIFIERS = "Kavya Raghunathan\nKMH4471902"


def _env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in ENV_FILE.read_text().splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--skip-scan", action="store_true")
    args = parser.parse_args()

    env = _env()
    client = httpx.Client(base_url=args.base_url, timeout=600)
    login = client.post(
        "/api/auth/login",
        json={"email": env["ATHENA_DEMO_EMAIL"], "password": env["ATHENA_DEMO_PASSWORD"]},
    )
    login.raise_for_status()
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]

    case = client.post(
        "/api/cases",
        json={
            "label": "Demo · Breast 01 (synthetic)",
            "cancer_type": "breast cancer",
            "stage": "IV",
            "age_years": 52,
            "primary_site": "breast",
            "histology": "invasive ductal carcinoma",
        },
    )
    case.raise_for_status()
    case_id = case.json()["id"]
    client.post(
        f"/api/cases/{case_id}/events",
        json={
            "event_type": "CLINICAL_QUESTION",
            "payload": {"text": "Options after progression on letrozole + palbociclib?"},
            "occurred_at": datetime.now(UTC).isoformat(),
        },
    ).raise_for_status()
    print(f"created Demo · Breast 01 (synthetic) {case_id}")

    names = [n for n in ORDER if not (args.skip_scan and n.startswith("01_"))]
    for name in names:
        start = time.monotonic()
        with (CASE_DIR / name).open("rb") as fh:
            resp = client.post(
                f"/api/cases/{case_id}/documents",
                files={"file": (name, fh)},
                data={"known_identifiers": KNOWN_IDENTIFIERS},
            )
        resp.raise_for_status()
        doc = resp.json()
        hidden = sum((doc.get("redaction_counts") or {}).values())
        detail = f" ({doc['status_detail']})" if doc.get("status_detail") else ""
        print(
            f"  {name:28s} {doc['status']}{detail} · "
            f"{(doc.get('proposal_counts') or {}).get('pending', 0)} facts · "
            f"{hidden} identifiers hidden · {time.monotonic() - start:.0f}s"
        )
    print(f"open http://localhost:5180/w/cases/{case_id}/review")
    return 0


if __name__ == "__main__":
    sys.exit(main())
