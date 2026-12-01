#!/usr/bin/env python
"""Generate synthetic de-identification eval fixtures (fictional PHI only)."""

from __future__ import annotations

import random
from pathlib import Path

import yaml

SEED = 20261201
NAMES = [
    "Arjun Mehta",
    "Priya Sharma",
    "Rahul Nair",
    "Kavita Desai",
    "Vikram Singh",
    "Ananya Iyer",
    "Sanjay Patel",
    "Deepa Reddy",
    "Mohammed Farooq",
    "Lakshmi Krishnan",
]
HOSPITALS = [
    "Tata Memorial Hospital",
    "AIIMS New Delhi",
    "Rajiv Gandhi Cancer Institute",
    "Kidwai Memorial Institute",
    "ACTREC",
]
REF_DATE = "2024-06-15"

TEMPLATES: list[dict] = [
    {
        "kind": "pathology",
        "lines": [
            "{hospital}\nDEPARTMENT OF PATHOLOGY",
            "Patient Name: {name}    Age/Sex: {age}/F    UHID: {uhid}",
            "Specimen: Core biopsy breast",
            "Diagnosis: Invasive ductal carcinoma, Nottingham grade 2",
            "ER: Positive (90%)  PR: Positive (70%)  HER2: 1+ (equivocal)",
            "Ki-67 proliferative index: 30%",
            "Ref. Dr: {clinician}",
        ],
        "clinical": [
            "HER2",
            "Ki-67 proliferative index: 30%",
            "Nottingham grade 2",
            "Invasive ductal carcinoma",
        ],
    },
    {
        "kind": "ngs",
        "lines": [
            "{hospital} — MOLECULAR ONCOLOGY",
            "Name: {name}  MRN: {mrn}  Sample ID: {sample}",
            "Panel: Solid Tumor NGS",
            "TP53 c.818G>A (p.Arg273His) — VAF 42%",
            "PIK3CA c.1624G>A (p.Glu542Lys) — VAF 38%",
            "TMB: 8.2 mut/Mb",
            "Report date: 12/03/2024",
        ],
        "clinical": ["TP53", "p.Arg273His", "c.818G>A", "PIK3CA", "TMB: 8.2 mut/Mb"],
    },
    {
        "kind": "lab",
        "lines": [
            "{hospital} CLINICAL LAB",
            "Lab No: {labno}  DOB: {dob}  Mobile: {mobile}",
            "CA 15-3: 28.4 U/mL (ref < 30)",
            "Hemoglobin: 11.2 g/dL",
            "Consultant: {clinician}",
        ],
        "clinical": ["CA 15-3: 28.4 U/mL", "Hemoglobin: 11.2 g/dL"],
    },
    {
        "kind": "imaging",
        "lines": [
            "RADIOLOGY REPORT — {hospital}",
            "Mr. {name_short}",
            "IP No: {ipno}",
            "CECT Chest: Stable pulmonary nodules, largest 8 mm RUL",
            "No new hepatic lesions.",
        ],
        "clinical": ["CECT Chest", "8 mm RUL", "hepatic lesions"],
    },
    {
        "kind": "discharge",
        "lines": [
            "{hospital}",
            "DISCHARGE SUMMARY",
            "Reg No: {regno}",
            "Patient Name: {name}",
            "Address: {address}",
            "Primary: Stage IIIA NSCLC, adenocarcinoma",
            "TNM: pT2aN2M0",
            "Discharge date: 01/11/2024",
        ],
        "clinical": ["Stage IIIA NSCLC", "pT2aN2M0", "adenocarcinoma"],
    },
]


def _ids(rng: random.Random) -> dict[str, str]:
    return {
        "uhid": f"UHD{rng.randint(100000, 999999)}",
        "mrn": f"MRN{rng.randint(10000, 99999)}",
        "sample": f"SMP-{rng.randint(1000, 9999)}",
        "labno": f"LAB{rng.randint(100000, 999999)}",
        "ipno": f"IP{rng.randint(100000, 999999)}",
        "regno": f"REG{rng.randint(100000, 999999)}",
        "mobile": f"+91 {rng.choice([6, 7, 8, 9])}{rng.randint(100000000, 999999999)}",
        "dob": f"{rng.randint(1,28):02d}/{rng.randint(1,12):02d}/{rng.randint(1945,1995)}",
        "aadhaar": f"{rng.randint(1000,9999)} {rng.randint(1000,9999)} {rng.randint(1000,9999)}",
        "pan": "".join(rng.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=5))
        + str(rng.randint(1000, 9999))
        + rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
        "email": f"patient{rng.randint(10,99)}@example.invalid",
        "address": (
            f"{rng.randint(1,99)} MG Road, Bengaluru, Karnataka {rng.randint(100000, 999999)}"
        ),
    }


def main() -> None:
    rng = random.Random(SEED)
    root = Path(__file__).resolve().parents[1] / "tests" / "ingest" / "fixtures" / "deid"
    root.mkdir(parents=True, exist_ok=True)

    docs: list[dict] = []
    for i in range(24):
        tpl = TEMPLATES[i % len(TEMPLATES)]
        name = NAMES[i % len(NAMES)]
        ids = _ids(rng)
        hospital = HOSPITALS[i % len(HOSPITALS)]
        clinician = "Dr. A. Kumar MD"
        age = rng.randint(35, 75)
        ctx = {
            "hospital": hospital,
            "name": name,
            "name_short": name.split()[0] + " " + name.split()[-1],
            "age": str(age),
            "clinician": clinician,
            **ids,
        }
        body = "\n".join(line.format(**ctx) for line in tpl["lines"])
        if i % 5 == 0:
            body += f"\nAadhaar: {ids['aadhaar']}\nPAN: {ids['pan']}\nEmail: {ids['email']}"
        if i % 7 == 0:
            body += f"\nPortal: https://portal.example.invalid/reports/{ids['mrn']}"

        planted = [
            {"value": name, "category": "NAME"},
            {"value": ids["uhid"], "category": "ID"},
            {"value": ids["mrn"], "category": "ID"},
            {"value": ids["mobile"], "category": "PHONE"},
            {"value": ids["dob"], "category": "DOB"},
            {"value": clinician.replace("Dr. ", "").split(" MD")[0], "category": "CLINICIAN"},
        ]
        if tpl["kind"] == "discharge":
            planted.append({"value": ids["address"], "category": "ADDRESS"})
        if i % 5 == 0:
            planted.extend(
                [
                    {"value": ids["aadhaar"], "category": "AADHAAR"},
                    {"value": ids["pan"], "category": "PAN"},
                    {"value": ids["email"], "category": "EMAIL"},
                ]
            )
        if i % 7 == 0:
            planted.append({"value": ids["mrn"], "category": "URL"})

        doc_id = f"{tpl['kind']}_{i:02d}"
        docs.append({"id": doc_id, "planted": planted, "clinical": tpl["clinical"]})
        (root / f"{doc_id}.txt").write_text(body + "\n", encoding="utf-8")
        (root / f"{doc_id}.yaml").write_text(
            yaml.safe_dump(
                {
                    "id": doc_id,
                    "reference_date": REF_DATE,
                    "planted_identifiers": planted,
                    "clinical_strings": tpl["clinical"],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )

    manifest = root / "manifest.yaml"
    manifest.write_text(
        yaml.safe_dump({"version": 1, "count": len(docs), "documents": docs}, sort_keys=False),
        encoding="utf-8",
    )
    print(f"wrote {len(docs)} fixtures to {root}")


if __name__ == "__main__":
    main()
