# ruff: noqa: E501  (document templates: long HTML lines are content)
"""Generate the documents for the demo patient "Demo · Breast 01 (synthetic)".

Everything here is fictional. The documents carry planted, made-up patient
identifiers (name, UHID, phone, DOB, Aadhaar-format number, address) so the
demo can show Athena removing them before anything is stored or read by a model.

Clinical story (no ESR1 variants, so nothing overlaps the doctor-study cases):
  52-year-old woman, metastatic HR+ breast cancer, progressed on letrozole +
  palbociclib (first line since Jan 2025). NGS: PIK3CA p.E542K (VAF 18%).
  HER2 IHC 1+ on the 2023 pathology report but 2+ in the hospital FHIR export
  -> a deliberate conflict to settle. Raised ALT/AST on the latest labs, ECOG 1,
  CT shows new liver lesions (RECIST progressive disease), type 2 diabetes.

Outputs (demo/case_breast01/):
  01_pathology_scanned.jpg   scanned histopathology report (image, OCR path)
  02_ngs_variants.vcf        NGS variant calls (structured path)
  03_lab_report.csv          Indian-lab-style results table (structured path)
  04_ct_report.pdf           CT report (digital PDF, text path)
  05_discharge_summary.pdf   discharge summary (digital PDF, text path)
  06_hospital_export.json    FHIR R4 bundle from the hospital system
  manifest.json              what each file contains and what to expect

Run:  python demo/build_demo_case.py
"""

from __future__ import annotations

import base64
import io
import json
import random
import subprocess
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parent / "case_breast01"
CHROME = (
    Path.home()
    / "Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64"
    / "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
)

# Fictional patient identifiers, planted on purpose so redaction is visible.
PATIENT = {
    "name": "Kavya Raghunathan",
    "uhid": "KMH4471902",
    "phone": "+91 98451 22007",
    "dob": "14/08/1974",
    "aadhaar": "4821 7730 5196",
    "address": "Flat 12B, Lakeview Residency, 4th Cross Road, Jayanagar, Bengaluru 560041",
    "doctor": "Dr. Anand Krishnamurthy",
}

CSS = """
body { font-family: 'Times New Roman', serif; color: #111; margin: 36px 44px; font-size: 15px; }
.hdr { text-align: center; border-bottom: 2px solid #222; padding-bottom: 8px; margin-bottom: 14px; }
.hdr h1 { font-size: 22px; margin: 0; letter-spacing: 1px; }
.hdr p { margin: 2px 0; font-size: 13px; }
table.meta { width: 100%; font-size: 14px; margin-bottom: 12px; border-collapse: collapse; }
table.meta td { padding: 3px 6px; vertical-align: top; }
h2 { font-size: 16px; text-decoration: underline; margin: 14px 0 6px; }
table.res { width: 100%; border-collapse: collapse; font-size: 14px; }
table.res td, table.res th { border: 1px solid #555; padding: 4px 6px; text-align: left; }
.sig { margin-top: 26px; font-size: 13px; }
.foot { margin-top: 20px; font-size: 11px; color: #444; border-top: 1px solid #999; padding-top: 6px; }
"""


def _meta_table() -> str:
    p = PATIENT
    return f"""
<table class="meta">
<tr><td>Patient Name: {p['name']}</td><td>Age/Sex: 52/F</td><td>UHID: {p['uhid']}</td></tr>
<tr><td>DOB: {p['dob']}</td><td>Mobile: {p['phone']}</td><td>Aadhaar: {p['aadhaar']}</td></tr>
<tr><td colspan="3">Address: {p['address']}</td></tr>
<tr><td colspan="3">Referred by: {p['doctor']}</td></tr>
</table>"""


def pathology_html() -> str:
    return f"""<html><head><style>{CSS}</style></head><body>
<div class="hdr"><h1>SYNTHETIC CITY CANCER HOSPITAL</h1>
<p>Department of Histopathology · NABL accredited (fictional)</p></div>
{_meta_table()}
<p>Lab No: HP-23-08812 &nbsp;&nbsp; Specimen received: 14-03-2023 &nbsp;&nbsp; Reported: 16-03-2023</p>
<h2>HISTOPATHOLOGY REPORT</h2>
<p><b>Specimen:</b> Core biopsy, left breast, 10 o'clock.</p>
<p><b>Microscopy:</b> Infiltrating ductal carcinoma, NOS. Nottingham grade 2 (3+2+1).
No lymphovascular invasion seen in the cores.</p>
<h2>IMMUNOHISTOCHEMISTRY</h2>
<table class="res">
<tr><th>Marker</th><th>Result</th><th>Interpretation</th></tr>
<tr><td>ER</td><td>Positive (90%, strong)</td><td>Allred 8/8</td></tr>
<tr><td>PR</td><td>Positive (40%, moderate)</td><td>Allred 6/8</td></tr>
<tr><td>HER2 (IHC)</td><td>1+</td><td>HER2-low (score 1+)</td></tr>
<tr><td>Ki-67</td><td>25%</td><td>Intermediate</td></tr>
</table>
<p><b>Impression:</b> Invasive ductal carcinoma, grade 2, ER positive, PR positive, HER2 1+.</p>
<div class="sig">Dr. Meenakshi Sundaram, MD (Pathology) — synthetic signatory</div>
<div class="foot">This is a synthetic document generated for software demonstration. Not a real patient.</div>
</body></html>"""


def ct_html() -> str:
    return f"""<html><head><style>{CSS}</style></head><body>
<div class="hdr"><h1>SYNTHETIC CITY CANCER HOSPITAL</h1>
<p>Department of Radiology · Contrast-enhanced CT</p></div>
{_meta_table()}
<p>Study date: 18-11-2026 &nbsp;&nbsp; Accession No: RD-26-41177</p>
<h2>CT CHEST, ABDOMEN AND PELVIS (CONTRAST)</h2>
<p><b>Comparison:</b> CT dated 02-06-2026.</p>
<p><b>Findings:</b> Two new hypodense lesions in liver segments VI (2.1 cm) and VII (1.4 cm),
not present previously. Known sclerotic lesion in L3 vertebra, stable. Lungs clear.
No pleural effusion.</p>
<p><b>Impression:</b> New hepatic metastases. Overall response per RECIST 1.1:
progressive disease (PD).</p>
<div class="sig">Reported by: Dr. R. Venkatesh, DMRD — synthetic signatory</div>
<div class="foot">Synthetic document for software demonstration. Not a real patient.</div>
</body></html>"""


def discharge_html() -> str:
    return f"""<html><head><style>{CSS}</style></head><body>
<div class="hdr"><h1>SYNTHETIC CITY CANCER HOSPITAL</h1>
<p>Department of Medical Oncology</p></div>
{_meta_table()}
<p>Date of admission: 19-11-2026 &nbsp;&nbsp; Date of discharge: 21-11-2026 &nbsp;&nbsp; IP No: IP-26-77310</p>
<h2>DISCHARGE SUMMARY</h2>
<p><b>Diagnosis:</b> Carcinoma left breast, ER+/PR+, HER2-low, with bone and new liver
metastases (stage IV).</p>
<p><b>Oncological history:</b> Diagnosed March 2023 (IDC, grade 2). Bone metastasis detected
January 2025; started letrozole 2.5 mg daily plus palbociclib 125 mg (21/7) as first-line
therapy from 10-01-2025. Next-generation sequencing (November 2026) showed PIK3CA p.E542K.</p>
<p><b>Course in hospital:</b> Admitted for evaluation of raised liver enzymes. CT on
18-11-2026 showed new liver lesions consistent with progression. Letrozole and palbociclib
stopped on 20-11-2026 due to disease progression.</p>
<p><b>Comorbidities:</b> Type 2 diabetes mellitus (on metformin).</p>
<p><b>Performance status at discharge:</b> ECOG 1.</p>
<p><b>Clinical question for the tumour board:</b> What are the documented options after
progression on a CDK4/6 inhibitor for PIK3CA-mutant, HER2-low disease?</p>
<div class="sig">{PATIENT['doctor']}, DM (Medical Oncology) — synthetic</div>
<div class="foot">Synthetic document for software demonstration. Not a real patient.</div>
</body></html>"""


def vcf_text() -> str:
    header = [
        "##fileformat=VCFv4.2",
        "##source=SyntheticPanel-v1",
        '##INFO=<ID=ANN,Number=.,Type=String,Description="SnpEff annotations">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        '##FORMAT=<ID=AF,Number=A,Type=Float,Description="Allele fraction">',
        '##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">',
        # The sample column name is an identifier on purpose: Athena never reads it.
        f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{PATIENT['uhid']}_TUMOR",
    ]
    rows = [
        "3\t179218294\t.\tG\tA\t.\tPASS\t"
        "ANN=A|missense_variant|MODERATE|PIK3CA|5290|transcript|ENST00000263967|protein_coding|"
        "10/21|c.1624G>A|p.Glu542Lys|1806/9093|1624/3207|542/1068||\tGT:AF:AD\t0/1:0.18:410,90",
        "17\t7675088\t.\tC\tT\t.\tPASS\t"
        "ANN=T|synonymous_variant|LOW|TP53|7157|transcript|ENST00000269305|protein_coding|"
        "5/11|c.474C>T|p.=|||||\tGT:AF:AD\t0/1:0.07:350,26",
    ]
    return "\n".join(header + rows) + "\n"


def lab_csv() -> str:
    rows = [
        "Investigation,Result,Units,Biological Reference Interval,Flag,Sample Collected On",
        "Haemoglobin,10.9,g/dL,12.0-15.5 g/dL,L,2026-11-19",
        "Total Leucocyte Count,6.8,10^3/uL,4.0-11.0,,2026-11-19",
        "Platelet Count,212,10^3/uL,150-410,,2026-11-19",
        "ALT (SGPT),112,U/L,7-56,H,2026-11-19",
        "AST (SGOT),98,U/L,10-40,H,2026-11-19",
        "Total Bilirubin,0.9,mg/dL,0.3-1.2,,2026-11-19",
        "Creatinine,0.8,mg/dL,0.6-1.1,,2026-11-19",
        "HbA1c,7.4,%,4.0-5.6,H,2026-11-19",
        "CA 15-3,86,U/mL,< 30,H,2026-11-19",
    ]
    return "\n".join(rows) + "\n"


def fhir_bundle() -> dict:
    note = (
        "Tumour board note 21-11-2026: progression on letrozole + palbociclib. "
        "PIK3CA p.E542K on NGS. HER2 re-tested on liver core: IHC 2+, ISH not amplified."
    )
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [
            {
                "resource": {
                    "resourceType": "Patient",
                    "id": "pat-demo",
                    "birthDate": "1974-08-14",
                    "name": [{"text": PATIENT["name"]}],
                    "identifier": [{"value": PATIENT["uhid"]}],
                    "telecom": [{"value": PATIENT["phone"]}],
                }
            },
            {
                "resource": {
                    "resourceType": "Condition",
                    "id": "cond-cancer",
                    "code": {"text": "Invasive ductal carcinoma of breast, metastatic"},
                    "clinicalStatus": {"text": "active"},
                }
            },
            {
                "resource": {
                    "resourceType": "Condition",
                    "id": "cond-dm",
                    "code": {"text": "Type 2 diabetes mellitus"},
                    "clinicalStatus": {"text": "active"},
                    "onsetDateTime": "2019-06-01",
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "obs-her2-liver",
                    "code": {"text": "HER2 by IHC"},
                    "valueString": "2+",
                    "effectiveDateTime": "2026-11-21",
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "obs-er",
                    "code": {"text": "Estrogen receptor"},
                    "valueString": "Positive",
                    "effectiveDateTime": "2023-03-16",
                }
            },
            {
                "resource": {
                    "resourceType": "MedicationStatement",
                    "id": "med-letrozole",
                    "status": "stopped",
                    "medicationCodeableConcept": {"text": "Letrozole"},
                    "effectivePeriod": {"start": "2025-01-10", "end": "2026-11-20"},
                }
            },
            {
                "resource": {
                    "resourceType": "MedicationStatement",
                    "id": "med-palbo",
                    "status": "stopped",
                    "medicationCodeableConcept": {"text": "Palbociclib"},
                    "effectivePeriod": {"start": "2025-01-10", "end": "2026-11-20"},
                }
            },
            {
                "resource": {
                    "resourceType": "DiagnosticReport",
                    "id": "dx-tb-note",
                    "presentedForm": [
                        {
                            "contentType": "text/plain",
                            "data": base64.b64encode(note.encode()).decode(),
                        }
                    ],
                }
            },
        ],
    }


def _chrome(args: list[str], expect: Path) -> None:
    # Headless Chrome on macOS often exits non-zero during teardown even after
    # writing its output, so success is judged by the output file.
    expect.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(
            [
                str(CHROME),
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                f"--user-data-dir={profile}",
                *args,
            ],
            check=False,
            capture_output=True,
            timeout=120,
        )
    if not expect.exists() or expect.stat().st_size == 0:
        raise RuntimeError(f"headless Chrome did not produce {expect.name}")


def html_to_pdf(html: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "doc.html"
        src.write_text(html, encoding="utf-8")
        _chrome([f"--print-to-pdf={out}", "--no-pdf-header-footer", src.as_uri()], out)


def html_to_scanned_jpeg(html: str, out: Path) -> None:
    from PIL import Image, ImageFilter

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "doc.html"
        png = Path(tmp) / "page.png"
        src.write_text(html, encoding="utf-8")
        _chrome([f"--screenshot={png}", "--window-size=1240,940", src.as_uri()], png)
        img = Image.open(png).convert("L")
    rng = random.Random(7)
    # A phone-photo look: slight rotation, blur, uneven paper tone and speckle.
    img = img.rotate(-1.2, expand=True, fillcolor=245)
    img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
    px = img.load()
    w, h = img.size
    for _ in range(int(w * h * 0.002)):
        x, y = rng.randrange(w), rng.randrange(h)
        px[x, y] = rng.choice((150, 190, 220))
    tone = Image.new("L", img.size, 236)
    img = Image.blend(img, tone, 0.08)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=82)
    out.write_bytes(buf.getvalue())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    html_to_scanned_jpeg(pathology_html(), OUT / "01_pathology_scanned.jpg")
    (OUT / "02_ngs_variants.vcf").write_text(vcf_text(), encoding="utf-8")
    (OUT / "03_lab_report.csv").write_text(lab_csv(), encoding="utf-8")
    html_to_pdf(ct_html(), OUT / "04_ct_report.pdf")
    html_to_pdf(discharge_html(), OUT / "05_discharge_summary.pdf")
    (OUT / "06_hospital_export.json").write_text(
        json.dumps(fhir_bundle(), indent=2), encoding="utf-8"
    )
    manifest = {
        "patient": "Demo · Breast 01 (synthetic)",
        "planted_identifiers": PATIENT,
        "expected": {
            "01_pathology_scanned.jpg": "OCR; ER 90% / PR 40% / HER2 1+ / Ki-67 25%; identifiers redacted",
            "02_ngs_variants.vcf": "PIK3CA p.E542K VAF 0.18 (TP53 synonymous skipped)",
            "03_lab_report.csv": "Hb low, ALT/AST high, HbA1c high, CA 15-3 high",
            "04_ct_report.pdf": "new liver lesions; RECIST PD on 2026-11-18",
            "05_discharge_summary.pdf": "letrozole+palbociclib stopped (progression), ECOG 1, T2DM, question",
            "06_hospital_export.json": "HER2 IHC 2+ (conflicts with 1+), ER positive, meds, T2DM",
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for f in sorted(OUT.iterdir()):
        print(f"{f.name:32} {f.stat().st_size:>9,} bytes")


if __name__ == "__main__":
    main()
