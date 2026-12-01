"""Seed two background patients for the demo, so "My patients" isn't empty.

The demo's main patient ("Demo · Breast 01 (synthetic)") is created live during
the demo, so it is NOT seeded here. All data is fictional.

Usage (the API must be running):
  python demo/seed_background.py --base-url http://localhost:8000 \
      --doctor-email demo.doctor@athena.local
Needs ATHENA_API_KEY (service key) and ATHENA_DATABASE_URL (to grant access).
"""

from __future__ import annotations

import argparse
import os
import sys

import httpx

PATIENTS = [
    {
        "case": {
            "label": "Demo · Lung 01 (synthetic)",
            "cancer_type": "lung cancer",
            "stage": "IV",
            "age_years": 64,
            "histology": "adenocarcinoma",
        },
        "events": [
            (
                "ALTERATION_OBSERVED",
                {"gene": "EGFR", "variant": "p.L858R", "assay": "NGS"},
                "2026-03-02",
            ),
            (
                "TREATMENT_LINE",
                {"regimen": "osimertinib", "action": "started", "line": 1},
                "2026-03-20",
            ),
            ("PERFORMANCE_STATUS", {"scale": "ECOG", "value": 1}, "2026-03-20"),
        ],
    },
    {
        "case": {
            "label": "Demo · CRC 01 (synthetic)",
            "cancer_type": "colorectal cancer",
            "stage": "IIIB",
            "age_years": 58,
        },
        "events": [
            ("BIOMARKER_MEASURED", {"name": "MSI", "value": "MSS"}, "2026-05-11"),
            (
                "TREATMENT_LINE",
                {"regimen": "capecitabine + oxaliplatin", "action": "started", "line": 1},
                "2026-06-01",
            ),
        ],
    },
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--doctor-email", required=True)
    args = parser.parse_args()
    key = os.environ.get("ATHENA_API_KEY")
    if not key:
        print("ATHENA_API_KEY is required", file=sys.stderr)
        return 1
    headers = {"X-Athena-Api-Key": key}

    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from secondlook.staff.store import StaffStore

    engine = create_engine(os.environ["ATHENA_DATABASE_URL"])
    with (
        httpx.Client(base_url=args.base_url, headers=headers, timeout=30) as client,
        Session(engine) as db,
    ):
        staff = StaffStore(db)
        doctor = staff.get_by_email(args.doctor_email)
        if doctor is None:
            print(f"no staff account {args.doctor_email}", file=sys.stderr)
            return 1
        for patient in PATIENTS:
            r = client.post("/api/cases", json=patient["case"])
            r.raise_for_status()
            case_id = r.json()["id"]
            for event_type, payload, day in patient["events"]:
                client.post(
                    f"/api/cases/{case_id}/events",
                    json={
                        "event_type": event_type,
                        "payload": payload,
                        "occurred_at": f"{day}T09:00:00+05:30",
                        "recorded_by": "demo-seed",
                    },
                ).raise_for_status()
            staff.grant_case_access(case_id, doctor.id, role="owner")
            db.commit()
            print(f"seeded {patient['case']['label']} ({case_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
