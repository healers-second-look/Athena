"""Structured ingest parsers — VCF, labs, NGS JSON, FHIR, and PHI guards."""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

import pytest

from secondlook.case.payloads import validate_payload
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.fhir import parse_fhir_bundle
from secondlook.ingest.structured.labs import parse_lab_csv, parse_lab_json
from secondlook.ingest.structured.ngs_json import parse_ngs_json
from secondlook.ingest.structured.vcf import parse_vcf

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "structured"
PHI = json.loads((FIXTURES / "phi_manifest.json").read_text(encoding="utf-8"))
FAKE_BIRTH = PHI["forbidden_values"][3]


def _serialise_output(*parts) -> str:
    return json.dumps(parts, default=str)


def _assert_no_phi(report_or_drafts) -> None:
    blob = _serialise_output(report_or_drafts)
    for token in PHI["forbidden_values"]:
        assert token not in blob, f"PHI leak: {token!r}"


@pytest.fixture(scope="module")
def fixtures_built():
    if not (FIXTURES / "snpeff_tp53.vcf").exists():
        pytest.skip("run validation/build_structured_fixtures.py first")


def test_snpeff_vcf_alteration(fixtures_built):
    report = parse_vcf(path=FIXTURES / "snpeff_tp53.vcf")
    alts = [d for d in report.drafts if d.event_type == "ALTERATION_OBSERVED"]
    assert len(alts) >= 1
    tp53 = next(d for d in alts if d.payload["gene"] == "TP53")
    assert tp53.payload["variant"] == "p.Arg273His"
    assert tp53.payload["assay"] == "NGS (VCF)"
    assert tp53.field_confidences.get("vaf") == 1.0
    assert report.skipped.get("filtered_record", 0) >= 1
    assert report.skipped.get("no_protein_annotation", 0) >= 1
    _assert_no_phi(report)
    assert PHI["forbidden_sample_header"] not in _serialise_output(report)


def test_vep_vcf_gz(fixtures_built):
    report = parse_vcf(path=FIXTURES / "vep_egfr.vcf.gz")
    genes = {d.payload["gene"] for d in report.drafts}
    assert "EGFR" in genes
    egfr = next(d for d in report.drafts if d.payload["gene"] == "EGFR")
    assert "Leu858Arg" in egfr.payload["variant"] or "L858R" in egfr.payload["variant"]
    _assert_no_phi(report)


def test_lab_csv_hl_and_biomarker_routing(fixtures_built):
    text = (FIXTURES / "lab_indian_hl.csv").read_text(encoding="utf-8")
    report = parse_lab_csv(text)
    types = {d.event_type for d in report.drafts}
    assert "LAB_RESULT" in types
    assert "PERFORMANCE_STATUS" in types
    assert "BIOMARKER_MEASURED" in types
    hb = next(d for d in report.drafts if d.payload.get("analyte") == "hemoglobin")
    assert hb.payload["unit"] == "g/dL"
    assert hb.payload["flag"] == "low"
    _assert_no_phi(report)


def test_lab_csv_ignores_identifier_columns(fixtures_built):
    text = (FIXTURES / "lab_indian_range.csv").read_text(encoding="utf-8")
    report = parse_lab_csv(text)
    _assert_no_phi(report)
    wbc = next(d for d in report.drafts if d.payload.get("analyte") == "WBC")
    assert wbc.payload["flag"] == "normal"
    assert wbc.field_confidences["flag"] == 0.6


def test_lab_json(fixtures_built):
    rows = json.loads((FIXTURES / "lab_results.json").read_text(encoding="utf-8"))
    report = parse_lab_json(rows)
    cea = next(d for d in report.drafts if d.payload.get("analyte") == "CEA")
    assert cea.payload["value"] == 4.2
    _assert_no_phi(report)


@pytest.mark.parametrize(
    "name",
    ["ngs_generic.json", "ngs_syntheticsoma.json", "ngs_genomewave.json"],
)
def test_ngs_vendors(fixtures_built, name: str):
    doc = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    report = parse_ngs_json(doc)
    assert report.drafts
    assert "unknown_vendor" not in report.warnings
    _assert_no_phi(report)


def test_ngs_unknown_vendor_fails_closed():
    report = parse_ngs_json({"vendor_id": "not-a-real-vendor", "foo": 1})
    assert report.drafts == ()
    assert report.warnings == ("unknown_vendor",)


def test_fhir_bundle_mappings(fixtures_built):
    bundle = json.loads((FIXTURES / "fhir_bundle.json").read_text(encoding="utf-8"))
    result = parse_fhir_bundle(bundle, reference_date=date(2026, 2, 15))
    report = result.report
    types = {d.event_type for d in report.drafts}
    assert "COMORBIDITY" in types
    assert "PERFORMANCE_STATUS" in types
    assert "BIOMARKER_MEASURED" in types
    assert "LAB_RESULT" in types
    assert "ALTERATION_OBSERVED" in types
    assert "TREATMENT_LINE" in types
    assert result.age_years is not None
    assert FAKE_BIRTH not in _serialise_output(result)
    assert result.attachments
    assert all(a.requires_deidentification for a in result.attachments)
    _assert_no_phi(result)


def test_every_draft_validates(fixtures_built):
    reports = [
        parse_vcf(path=FIXTURES / "snpeff_tp53.vcf"),
        parse_lab_csv((FIXTURES / "lab_indian_hl.csv").read_text(encoding="utf-8")),
        parse_ngs_json(json.loads((FIXTURES / "ngs_generic.json").read_text(encoding="utf-8"))),
        parse_fhir_bundle(
            json.loads((FIXTURES / "fhir_bundle.json").read_text(encoding="utf-8")),
            reference_date=date(2026, 2, 15),
        ).report,
    ]
    for report in reports:
        for draft in report.drafts:
            validate_payload(draft.event_type, draft.payload)


def test_proposal_draft_to_model(fixtures_built):
    report = parse_vcf(path=FIXTURES / "vep_egfr.vcf.gz")
    draft: ProposalDraft = report.drafts[0]
    model = draft.to_model(uuid.uuid4(), uuid.uuid4())
    assert model.status == "pending"
    assert model.extractor == "structured"
    validate_payload(model.event_type, model.payload)


def test_input_size_limit():
    huge = "Investigation,Result\n" + ("x,y\n" * 60_000)
    report = parse_lab_csv(huge)
    assert "maximum record count" in report.warnings[0]


def test_parse_report_repr_phi_free(fixtures_built):
    report = parse_lab_csv((FIXTURES / "lab_indian_range.csv").read_text(encoding="utf-8"))
    _assert_no_phi(repr(report))
