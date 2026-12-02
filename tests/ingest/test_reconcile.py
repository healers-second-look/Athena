"""Unit tests for ingest reconcile (no database)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from secondlook.case.models import CaseEvent, ProposedEvent
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.reconcile import normalise_draft, normalise_regimen, reconcile

STRUCTURED = "structured"
GEN = "ingest.structured/1"


def _draft(
    event_type: str,
    payload: dict,
    *,
    occurred_at: str | None = None,
    conflict: dict | None = None,
) -> ProposalDraft:
    return ProposalDraft(
        event_type=event_type,
        payload=dict(payload),
        field_confidences={k: 1.0 for k in payload},
        evidence_spans={k: {"ref": "t", "verified": True} for k in payload},
        extractor=STRUCTURED,
        generator_version=GEN,
        occurred_at=occurred_at,
        conflict=conflict,
    )


def test_regimen_brand_combo_normalisation():
    assert normalise_regimen("Herceptin + Taxol") == "paclitaxel + trastuzumab"
    assert normalise_regimen("Kadcyla/trastuzumab") == "ado-trastuzumab emtansine + trastuzumab"
    assert normalise_regimen("AC") == "AC"
    assert normalise_regimen("letrozole and Femara") == "letrozole"


def test_gene_and_variant_normalisation():
    d = _draft("ALTERATION_OBSERVED", {"gene": "HER2", "variant": "p.Ser310Phe"})
    out = normalise_draft(d)
    assert out.payload["gene"] == "ERBB2"
    assert out.payload["variant"] in {"S310F", "p.Ser310Phe", "Ser310Phe"}


def test_duplicate_against_existing_event():
    draft = _draft("PERFORMANCE_STATUS", {"scale": "ECOG", "value": 1, "assessed_on": "2026-02-01"})
    event = CaseEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        event_type="PERFORMANCE_STATUS",
        payload={"scale": "ECOG", "value": 1, "assessed_on": "2026-02-01"},
        occurred_at=datetime(2026, 2, 1, tzinfo=UTC),
        recorded_at=datetime.now(UTC),
        source_document=None,
        recorded_by="manual",
    )
    result = reconcile([draft], existing_events=[event], pending_proposals=[])
    assert len(result.drafts) == 1
    assert result.drafts[0].status == "duplicate"
    assert result.drafts[0].duplicate_of == f"event:{event.id}"


def test_duplicate_against_pending_proposal():
    proposal_id = uuid.uuid4()
    draft = _draft("LAB_RESULT", {"analyte": "hemoglobin", "value": 11.0, "unit": "g/dL"})
    pending = ProposedEvent(
        id=proposal_id,
        case_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        event_type="LAB_RESULT",
        payload={"analyte": "hemoglobin", "value": 11.0, "unit": "g/dL"},
        field_confidences={},
        evidence_spans={},
        extractor=STRUCTURED,
        generator_version=GEN,
        status="pending",
        created_at=datetime.now(UTC),
    )
    result = reconcile([draft], existing_events=[], pending_proposals=[pending])
    assert result.drafts[0].status == "duplicate"
    assert result.drafts[0].duplicate_of == f"proposal:{proposal_id}"


def test_ecog_conflict_same_date():
    existing = CaseEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        event_type="PERFORMANCE_STATUS",
        payload={"scale": "ECOG", "value": 0, "assessed_on": "2026-03-01"},
        occurred_at=datetime(2026, 3, 1, tzinfo=UTC),
        recorded_at=datetime.now(UTC),
        source_document=None,
        recorded_by="manual",
    )
    draft = _draft("PERFORMANCE_STATUS", {"scale": "ECOG", "value": 2, "assessed_on": "2026-03-01"})
    result = reconcile([draft], existing_events=[existing], pending_proposals=[])
    item = result.drafts[0]
    assert item.status == "pending"
    assert item.draft.conflict is not None
    assert "value" in item.draft.conflict["fields"]
    assert f"event:{existing.id}" in item.draft.conflict["with"]


def test_her2_ihc_conflict():
    pending = ProposedEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        event_type="BIOMARKER_MEASURED",
        payload={"name": "HER2", "value": "2+", "measured_on": "2026-01-15"},
        field_confidences={},
        evidence_spans={},
        extractor=STRUCTURED,
        generator_version=GEN,
        status="pending",
        created_at=datetime.now(UTC),
    )
    draft = _draft(
        "BIOMARKER_MEASURED",
        {"name": "HER2", "value": "3+", "measured_on": "2026-01-15"},
    )
    result = reconcile([draft], existing_events=[], pending_proposals=[pending])
    assert result.conflict_count == 1
    assert result.drafts[0].draft.conflict is not None


def test_lab_same_analyte_date_conflict():
    existing = CaseEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        event_type="LAB_RESULT",
        payload={
            "analyte": "hemoglobin",
            "value": 12.0,
            "unit": "g/dL",
            "measured_on": "2026-04-01",
        },
        occurred_at=datetime(2026, 4, 1, tzinfo=UTC),
        recorded_at=datetime.now(UTC),
        source_document=None,
        recorded_by="manual",
    )
    draft = _draft(
        "LAB_RESULT",
        {"analyte": "Hb", "value": 10.5, "unit": "g/dL", "measured_on": "2026-04-01"},
    )
    result = reconcile([draft], existing_events=[existing], pending_proposals=[])
    assert result.drafts[0].status == "pending"
    assert "value" in result.drafts[0].draft.conflict["fields"]


def test_within_batch_collapse():
    a = _draft("ALTERATION_OBSERVED", {"gene": "EGFR", "variant": "L858R"})
    b = _draft("ALTERATION_OBSERVED", {"gene": "EGFR", "variant": "L858R"})
    result = reconcile([a, b], existing_events=[], pending_proposals=[])
    assert len(result.drafts) == 1


def _pending(payload: dict, event_type: str = "BIOMARKER_MEASURED") -> ProposedEvent:
    return ProposedEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        event_type=event_type,
        payload=payload,
        field_confidences={},
        evidence_spans={},
        extractor=STRUCTURED,
        generator_version=GEN,
        status="pending",
        created_at=datetime.now(UTC),
    )


def test_duplicate_found_among_several_pending_with_same_key():
    """HER2 is pending as 1+ (text) and 3+ (vision); re-uploading the 1+ report
    is a duplicate of the 1+ proposal, not a fresh conflict."""
    one, three = _pending({"name": "HER2", "value": "1+"}), _pending(
        {"name": "HER2", "value": "3+"}
    )
    for order in ([one, three], [three, one]):
        result = reconcile(
            [_draft("BIOMARKER_MEASURED", {"name": "HER2", "value": "1+"})],
            existing_events=[],
            pending_proposals=order,
        )
        assert result.drafts[0].status == "duplicate"
        assert result.drafts[0].duplicate_of == f"proposal:{one.id}"


def test_conflict_lists_every_disagreeing_proposal():
    one, three = _pending({"name": "HER2", "value": "1+"}), _pending(
        {"name": "HER2", "value": "3+"}
    )
    result = reconcile(
        [_draft("BIOMARKER_MEASURED", {"name": "HER2", "value": "2+"})],
        existing_events=[],
        pending_proposals=[one, three],
    )
    refs = set(result.drafts[0].draft.conflict["with"])
    assert {f"proposal:{one.id}", f"proposal:{three.id}"} <= refs


def test_ihc_scores_normalised_from_spoken_and_typed_forms():
    from secondlook.ingest.reconcile import normalise_ihc_score

    for raw, want in [
        ("two plus", "2+"),
        ("2 +", "2+"),
        ("IHC 3+", "3+"),
        ("1+ (equivocal)", "1+"),
        ("zero", "0"),
        (3, "3+"),
        ("Positive", "Positive"),
    ]:
        assert normalise_ihc_score(raw) == want, raw
    draft = normalise_draft(_draft("BIOMARKER_MEASURED", {"name": "HER-2", "value": "two plus"}))
    assert draft.payload["value"] == "2+"


def _known_proposal(event_type: str, payload: dict) -> ProposedEvent:
    return ProposedEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        event_type=event_type,
        payload=dict(payload),
        field_confidences={},
        evidence_spans={},
        extractor=STRUCTURED,
        generator_version=GEN,
        status="pending",
        created_at=datetime.now(UTC),
    )


def test_missing_field_is_not_a_conflict_and_partial_restatement_is_duplicate():
    known = _known_proposal(
        "COMORBIDITY",
        {"condition": "Type 2 diabetes mellitus", "status": "active", "noted_on": "2019-06-01"},
    )
    draft = _draft("COMORBIDITY", {"condition": "Type 2 diabetes mellitus", "status": "active"})
    result = reconcile([draft], existing_events=[], pending_proposals=[known])
    item = result.drafts[0]
    assert item.status == "duplicate"
    assert item.duplicate_of == f"proposal:{known.id}"
    assert result.conflict_count == 0


def test_extra_detail_is_kept_without_a_conflict():
    known = _known_proposal("ALTERATION_OBSERVED", {"gene": "PIK3CA", "variant": "E542K"})
    draft = _draft("ALTERATION_OBSERVED", {"gene": "PIK3CA", "variant": "E542K", "vaf": 0.18})
    result = reconcile([draft], existing_events=[], pending_proposals=[known])
    item = result.drafts[0]
    assert item.status == "pending"
    assert item.draft.conflict is None


def test_her2_without_date_still_conflicts_on_value():
    known = _known_proposal("BIOMARKER_MEASURED", {"name": "HER2", "value": "1+"})
    draft = _draft(
        "BIOMARKER_MEASURED", {"name": "HER2", "value": "2+", "measured_on": "2026-11-21"}
    )
    result = reconcile([draft], existing_events=[], pending_proposals=[known])
    assert result.drafts[0].draft.conflict["fields"] == ["value"]


def test_within_batch_partial_restatement_keeps_the_fuller_draft():
    narrative = _draft("BIOMARKER_MEASURED", {"name": "HER2", "value": "2+"})
    coded = _draft(
        "BIOMARKER_MEASURED", {"name": "HER2", "value": "2+", "measured_on": "2026-11-21"}
    )
    result = reconcile([narrative, coded], existing_events=[], pending_proposals=[])
    assert len(result.drafts) == 1
    assert result.drafts[0].draft.payload["measured_on"] == "2026-11-21"


def test_assay_label_alone_is_not_a_conflict():
    known = _known_proposal(
        "ALTERATION_OBSERVED",
        {"gene": "PIK3CA", "variant": "E542K", "assay": "NGS (VCF)", "vaf": 0.18},
    )
    draft = _draft("ALTERATION_OBSERVED", {"gene": "PIK3CA", "variant": "E542K", "assay": "NGS"})
    result = reconcile([draft], existing_events=[], pending_proposals=[known])
    assert result.conflict_count == 0
    assert result.drafts[0].status == "duplicate"
