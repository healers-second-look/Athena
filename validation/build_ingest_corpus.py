#!/usr/bin/env python
"""Generate synthetic ingest eval corpus (text, PNG, scanned JPEG) with gold YAML."""

from __future__ import annotations

import io
import random
from pathlib import Path

import yaml

SEED = 20261201
REF_DATE = "2024-06-15"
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

TEMPLATES: list[dict] = [
    {
        "kind": "pathology",
        "document_type": "pathology",
        "lines": [
            "{hospital}\nDEPARTMENT OF PATHOLOGY",
            "Patient Name: {name}    Age/Sex: {age}/F    UHID: {uhid}",
            "Specimen: Core biopsy breast",
            "Diagnosis: Invasive ductal carcinoma, Nottingham grade 2",
            "ER: Positive (90%)  PR: Positive (70%)  HER2: 1+ (equivocal)",
            "Ki-67 proliferative index: 30%",
            "Ref. Dr: {clinician}",
        ],
        "gold": [
            {
                "event_type": "BIOMARKER_MEASURED",
                "fields": {
                    "name": {"acceptable": ["ER", "Estrogen receptor"]},
                    "value": {"acceptable": ["Positive (90%)", "Positive", "90%", 90]},
                },
            },
            {
                "event_type": "BIOMARKER_MEASURED",
                "fields": {
                    "name": {"acceptable": ["PR", "Progesterone receptor"]},
                    "value": {"acceptable": ["Positive (70%)", "Positive", "70%", 70]},
                },
            },
            {
                "event_type": "BIOMARKER_MEASURED",
                "fields": {
                    "name": {"acceptable": ["HER2", "HER-2"]},
                    "value": {"acceptable": ["1+", "1 +", 1]},
                },
            },
            {
                "event_type": "BIOMARKER_MEASURED",
                "fields": {
                    "name": {"acceptable": ["Ki-67", "Ki67"]},
                    "value": {"acceptable": [30, "30%", "30"]},
                },
            },
        ],
    },
    {
        "kind": "sequencing",
        "document_type": "sequencing",
        "lines": [
            "{hospital} — MOLECULAR ONCOLOGY / NGS REPORT",
            "Name: {name}  MRN: {mrn}  Sample ID: {sample}",
            "Panel: Solid Tumor NGS",
            "TP53 c.818G>A (p.Arg273His) — VAF 42%",
            "PIK3CA c.1624G>A (p.Glu542Lys) — VAF 38%",
            "TMB: 8.2 mut/Mb",
            "Report date: 12/03/2024",
        ],
        "gold": [
            {
                "event_type": "ALTERATION_OBSERVED",
                "fields": {
                    "gene": {"acceptable": ["TP53"]},
                    "variant": {"acceptable": ["p.Arg273His", "Arg273His", "R273H"]},
                },
            },
            {
                "event_type": "ALTERATION_OBSERVED",
                "fields": {
                    "gene": {"acceptable": ["PIK3CA"]},
                    "variant": {"acceptable": ["p.Glu542Lys", "Glu542Lys", "E542K", "p.E542K"]},
                },
            },
            {
                "event_type": "BIOMARKER_MEASURED",
                "fields": {
                    "name": {"acceptable": ["TMB"]},
                    "value": {"acceptable": [8.2, "8.2 mut/Mb", "8.2"]},
                },
            },
        ],
    },
    {
        "kind": "lab_report",
        "document_type": "lab_report",
        "lines": [
            "{hospital} CLINICAL LABORATORY",
            "Lab No: {labno}  DOB: {dob}  Mobile: {mobile}",
            "HAEMOGLOBIN: 11.2 g/dL (ref 12.0-16.0)",
            "CA 15-3: 28.4 U/mL (ref < 30)",
            "Consultant: {clinician}",
        ],
        "gold": [
            {
                "event_type": "LAB_RESULT",
                "fields": {
                    "analyte": {"acceptable": ["Hemoglobin", "Haemoglobin", "Hb"]},
                    "value": {"acceptable": [11.2, "11.2 g/dL"]},
                },
            },
            {
                "event_type": "LAB_RESULT",
                "fields": {
                    "analyte": {"acceptable": ["CA 15-3", "CA15-3"]},
                    "value": {"acceptable": [28.4, "28.4 U/mL"]},
                },
            },
        ],
    },
    {
        "kind": "imaging_report",
        "document_type": "imaging_report",
        "lines": [
            "RADIOLOGY REPORT — {hospital}",
            "Mr. {name_short}  IP No: {ipno}",
            "CECT Chest with contrast",
            "Impression: Stable pulmonary nodules, largest 8 mm RUL",
            "RECIST: non-target lesions stable",
            "No new hepatic lesions.",
        ],
        "gold": [
            {
                "event_type": "DISEASE_ASSESSMENT",
                "fields": {
                    "status": {"acceptable": ["stable", "Stable"]},
                    "modality": {"acceptable": ["CT", "CECT", "CECT Chest"]},
                },
            },
        ],
    },
    {
        "kind": "discharge_summary",
        "document_type": "discharge_summary",
        "lines": [
            "{hospital}",
            "DISCHARGE SUMMARY",
            "Reg No: {regno}",
            "Patient Name: {name}",
            "Primary Diagnosis: Stage IIIA NSCLC, adenocarcinoma",
            "TNM staging: pT2aN2M0",
            "Date of discharge: 01/11/2024",
        ],
        # The template states staging only, no response assessment, treatment,
        # ECOG or labs: a correct extraction produces no events.
        "gold": [],
    },
    {
        "kind": "clinical_note",
        "document_type": "clinical_note",
        "lines": [
            "{hospital} — ONCOLOGY CLINIC NOTE",
            "Patient Name: {name}    UHID: {uhid}",
            "Chief complaint: Follow-up on carboplatin/paclitaxel",
            "Clinical history: ECOG performance status 1",
            "Assessment: Continued partial response on therapy",
            "Plan: Continue current regimen",
        ],
        "gold": [
            {
                "event_type": "PERFORMANCE_STATUS",
                "fields": {
                    "scale": {"acceptable": ["ECOG", "ecog"]},
                    "value": {"acceptable": [1, "1"]},
                },
            },
            {
                "event_type": "TREATMENT_LINE",
                "fields": {
                    "regimen": {
                        "acceptable": ["carboplatin/paclitaxel", "Carboplatin + Paclitaxel"]
                    },
                    "action": {"acceptable": ["started", "continued", "ongoing"]},
                },
            },
            {
                "event_type": "DISEASE_ASSESSMENT",
                "fields": {
                    "status": {"acceptable": ["response", "partial response", "Partial response"]},
                },
            },
        ],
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
        "dob": f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/{rng.randint(1945, 1995)}",
        "aadhaar": f"{rng.randint(1000, 9999)} {rng.randint(1000, 9999)} {rng.randint(1000, 9999)}",
        "pan": "".join(rng.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=5))
        + str(rng.randint(1000, 9999))
        + rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
        "email": f"patient{rng.randint(10, 99)}@example.invalid",
        "address": (
            f"{rng.randint(1, 99)} MG Road, Bengaluru, Karnataka {rng.randint(100000, 999999)}"
        ),
    }


def _find_font():
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    for path in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(path, 18)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=18)
    except TypeError:
        return ImageFont.load_default()


def _render_png(text: str, *, width: int = 620, height: int = 780) -> bytes | None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    font = _find_font()
    if font is None:
        return None
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    y = 24
    line_height = 22
    for line in text.splitlines():
        draw.text((24, y), line[:95], fill=0, font=font)
        y += line_height
        if y > height - 40:
            break
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _scanned_jpeg(png_bytes: bytes, rng: random.Random) -> bytes:
    from PIL import Image, ImageFilter

    img = Image.open(io.BytesIO(png_bytes)).convert("L")
    img = img.rotate(rng.uniform(-1.5, 1.5), fillcolor=255, resample=Image.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
    noise = Image.effect_noise(img.size, rng.randint(8, 16))
    img = Image.blend(img, noise, 0.08)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=72, optimize=True)
    return buf.getvalue()


def main() -> None:
    rng = random.Random(SEED)
    root = Path(__file__).resolve().parents[1] / "tests" / "ingest" / "fixtures" / "corpus"
    root.mkdir(parents=True, exist_ok=True)

    font_ok = _find_font() is not None
    if not font_ok:
        print("warning: no TrueType font found; skipping image generation")

    manifest_docs: list[dict] = []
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
        if tpl["kind"] == "discharge_summary":
            planted.append({"value": ids["address"], "category": "ADDRESS"})
        if i % 5 == 0:
            planted.extend(
                [
                    {"value": ids["aadhaar"], "category": "AADHAAR"},
                    {"value": ids["pan"], "category": "PAN"},
                    {"value": ids["email"], "category": "EMAIL"},
                ]
            )

        doc_id = f"{tpl['kind']}_{i:02d}"
        meta = {
            "id": doc_id,
            "document_type": tpl["document_type"],
            "reference_date": REF_DATE,
            "planted_identifiers": planted,
            "gold_events": tpl["gold"],
        }
        (root / f"{doc_id}.txt").write_text(body + "\n", encoding="utf-8")
        (root / f"{doc_id}.yaml").write_text(
            yaml.safe_dump(meta, sort_keys=False), encoding="utf-8"
        )

        image_name: str | None = None
        scanned_name: str | None = None
        if font_ok:
            png = _render_png(body)
            if png:
                image_name = f"{doc_id}.png"
                (root / image_name).write_bytes(png)
            if i < 6 and png:
                jpg = _scanned_jpeg(png, rng)
                scanned_name = f"{doc_id}_scanned.jpg"
                (root / scanned_name).write_bytes(jpg)

        manifest_docs.append(
            {
                "id": doc_id,
                "document_type": tpl["document_type"],
                "text": f"{doc_id}.txt",
                "image": image_name,
                "scanned": scanned_name,
            }
        )

    manifest = {
        "version": 1,
        "reference_date": REF_DATE,
        "count": len(manifest_docs),
        "documents": manifest_docs,
    }
    (root / "manifest.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

    total = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    print(f"wrote {len(manifest_docs)} documents to {root} ({total // 1024} KiB)")
    if total > 5 * 1024 * 1024:
        print("warning: corpus exceeds 5 MiB target")


if __name__ == "__main__":
    main()
