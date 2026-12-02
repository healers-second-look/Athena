#!/usr/bin/env python3
"""Build synthetic structured-ingest fixtures (fixed seed, no PHI in committed outputs)."""

from __future__ import annotations

import gzip
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "ingest" / "fixtures" / "structured"

# Fake identifiers — must never appear in parser outputs (tests assert this).
FAKE_NAME = "Rajesh Kumar"
FAKE_UHID = "UHID991122"
FAKE_MRN = "MRN-445566"
FAKE_BIRTH = "1980-05-14"
FAKE_SAMPLE = "TUMOR_SAMPLE_991122"


def _write_vcf_snpeff(path: Path) -> None:
    lines = [
        "##fileformat=VCFv4.2",
        '##INFO=<ID=ANN,Number=.,Type=String,Description="SnpEff annotations">',
        (
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t"
            f"{FAKE_SAMPLE}\tNORMAL_SAMPLE_001"
        ),
        (
            "7\t140753336\t.\tA\tT\t.\tPASS\tANN=T|missense_variant|MODERATE|TP53|"
            "7157|transcript|ENST00000269305|protein_coding|1/11|c.817C>T|"
            "p.Arg273His|817/2154|273/393||\tGT:AF:AD\t0/1:0.42:18,13\t0/0:0:25,0"
        ),
        (
            "7\t140753400\t.\tC\tG\t.\tLowQual\tANN=T|synonymous|LOW|TP53|7157|"
            "transcript|ENST00000269305|protein_coding|c.900C>G|p.=|\tGT:AF:AD\t"
            "0/1:0.10:20,2\t0/0:0:22,0"
        ),
        ("17\t7578406\t.\tG\tA\t.\tPASS\tGENE=TP53\tGT:AD\t0/1:14,9\t0/0:18,0"),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_vcf_vep_gz(path: Path) -> None:
    header = [
        "##fileformat=VCFv4.2",
        '##INFO=<ID=CSQ,Number=.,Type=String,Description="Consequence|SYMBOL|Gene|'
        "Feature_type|Feature|BIOTYPE|EXON|INTRON|HGVSc|HGVSp|cDNA_position|"
        'CDS_position|Protein_position|Amino_acids|Codons">',
        f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{FAKE_SAMPLE}",
        (
            "17\t41276113\t.\tG\tA\t.\tPASS\tCSQ=missense_variant|EGFR|EGFR|"
            "Transcript|ENST00000275493|protein_coding|||c.2573T>C|p.Leu858Arg||"
            "2573/5623|858/1210|Leu/Arg|\tGT:AF:AD\t1/1:0.38:5,31"
        ),
    ]
    body = "\n".join(header) + "\n"
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(body)


def _write_lab_csv_hl(path: Path) -> None:
    rows = [
        "Investigation,Result,Units,Biological Reference Interval,Flag,Sample Collected On",
        "Haemoglobin,12.5,g/L,13.0-17.0 g/dL,L,2026-02-10",
        "Creatinine,88,µmol/L,0.6-1.2 mg/dL,H,2026-02-10",
        "ECOG Performance Score,1,,,,2026-02-10",
        "HER2 (IHC),2+,score,,,,2026-02-10",
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _write_lab_csv_range(path: Path) -> None:
    rows = [
        "Patient Name,UHID,Test Name,Observed Value,Units,Ref. Range",
        f"{FAKE_NAME},{FAKE_UHID},WBC,7.8,10^9/L,4.0 - 11.0",
        f"Name ignored,{FAKE_UHID},CA 15-3,22.0,U/mL,< 35",
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _write_lab_json(path: Path) -> None:
    doc = [
        {
            "Parameter": "CEA",
            "Result": "4.2",
            "Units": "ng/mL",
            "Ref. Range": "Up to 5",
            "Mobile": "9988776655",
        }
    ]
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _write_ngs_generic(path: Path) -> None:
    doc = {
        "vendor_id": "generic",
        "variants": [
            {
                "gene": "KRAS",
                "protein_change": "G12D",
                "variant_type": "SNV",
                "vaf": 0.25,
            }
        ],
        "biomarkers": [{"name": "TMB", "value": 8.5, "unit": "mut/Mb"}],
        "tmb": 8.5,
        "msi": "MSS",
    }
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _write_ngs_syntheticsoma(path: Path) -> None:
    doc = {
        "vendor_id": "syntheticsoma",
        "report": {
            "somaticVariants": [
                {
                    "geneSymbol": "PIK3CA",
                    "proteinHgvs": "p.Glu545Lys",
                    "alleleFraction": 0.31,
                    "variantClass": "SNV",
                }
            ],
            "immunochemistry": [{"marker": "ER", "result": "Positive", "unit": ""}],
            "tumorMutationalBurden": {"value": 12, "unit": "mut/Mb"},
            "microsatelliteStatus": "MSS",
        },
    }
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _write_ngs_genomewave(path: Path) -> None:
    doc = {
        "vendor_id": "genomewave",
        "molecularResults": {
            "variants": [
                {
                    "gene": "BRAF",
                    "hgvsProtein": "p.Val600Glu",
                    "vafPercent": 42,
                    "type": "SNV",
                }
            ],
            "biomarkers": [{"analyte": "MSI", "measuredValue": "MSI-H"}],
            "tmbScore": 22.0,
            "msiCall": "MSI-H",
        },
    }
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _write_fhir_bundle(path: Path) -> None:
    import base64

    report_text = "Impression: pulmonary nodules stable. No PHI should appear in extracts."
    b64 = base64.b64encode(report_text.encode("utf-8")).decode("ascii")
    bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [
            {
                "resource": {
                    "resourceType": "Patient",
                    "id": "pat-fixture",
                    "birthDate": FAKE_BIRTH,
                    "name": [{"text": FAKE_NAME}],
                    "identifier": [{"value": FAKE_UHID}],
                }
            },
            {
                "resource": {
                    "resourceType": "Practitioner",
                    "id": "prac-fixture",
                    "name": [{"text": "Dr. Synthetic"}],
                    "identifier": [{"value": FAKE_MRN}],
                }
            },
            {
                "resource": {
                    "resourceType": "Condition",
                    "id": "cond-diabetes",
                    "code": {"text": "Type 2 diabetes mellitus"},
                    "clinicalStatus": {"text": "active"},
                    "onsetDateTime": "2020-01-01",
                }
            },
            {
                "resource": {
                    "resourceType": "Condition",
                    "id": "cond-cancer",
                    "code": {"text": "Invasive ductal carcinoma of breast"},
                    "clinicalStatus": {"text": "active"},
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "obs-ecog",
                    "code": {"text": "ECOG performance status"},
                    "valueInteger": 1,
                    "effectiveDateTime": "2026-02-01",
                    "category": [{"coding": [{"code": "survey"}]}],
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "obs-her2",
                    "code": {"text": "HER2 by IHC"},
                    "valueString": "3+",
                    "effectiveDateTime": "2026-02-01",
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "obs-hb",
                    "code": {"text": "Haemoglobin"},
                    "valueQuantity": {"value": 11.2, "unit": "g/dL"},
                    "category": [{"coding": [{"code": "laboratory"}]}],
                    "effectiveDateTime": "2026-02-01",
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "obs-variant",
                    "code": {"text": "Genomic variant assessment"},
                    "component": [
                        {"code": {"text": "Gene studied"}, "valueString": "EGFR"},
                        {
                            "code": {"text": "Amino acid change"},
                            "valueString": "p.Leu858Arg",
                        },
                    ],
                }
            },
            {
                "resource": {
                    "resourceType": "MedicationStatement",
                    "id": "med-trast",
                    "status": "active",
                    "medicationCodeableConcept": {"text": "Trastuzumab"},
                    "effectivePeriod": {"start": "2026-01-15"},
                }
            },
            {
                "resource": {
                    "resourceType": "DiagnosticReport",
                    "id": "dx-ct",
                    "presentedForm": [
                        {
                            "contentType": "text/plain",
                            "data": b64,
                        }
                    ],
                }
            },
        ],
    }
    path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")


def _write_phi_manifest(path: Path) -> None:
    manifest = {
        "forbidden_values": [
            FAKE_NAME,
            FAKE_UHID,
            FAKE_MRN,
            FAKE_BIRTH,
            FAKE_SAMPLE,
            "9988776655",
            "NORMAL_SAMPLE_001",
        ],
        "forbidden_sample_header": FAKE_SAMPLE,
    }
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    random.seed(42)
    OUT.mkdir(parents=True, exist_ok=True)
    _write_vcf_snpeff(OUT / "snpeff_tp53.vcf")
    _write_vcf_vep_gz(OUT / "vep_egfr.vcf.gz")
    _write_lab_csv_hl(OUT / "lab_indian_hl.csv")
    _write_lab_csv_range(OUT / "lab_indian_range.csv")
    _write_lab_json(OUT / "lab_results.json")
    _write_ngs_generic(OUT / "ngs_generic.json")
    _write_ngs_syntheticsoma(OUT / "ngs_syntheticsoma.json")
    _write_ngs_genomewave(OUT / "ngs_genomewave.json")
    _write_fhir_bundle(OUT / "fhir_bundle.json")
    _write_phi_manifest(OUT / "phi_manifest.json")
    print(f"wrote structured fixtures to {OUT}")


if __name__ == "__main__":
    main()
