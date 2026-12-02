"""Request/response models this issue adds on top of query/contracts.py."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from secondlook.case.models import DECISION_ACTIONS, EVENT_TYPES
from secondlook.case.payloads import PayloadError, validate_payload


class CreateCaseRequest(BaseModel):
    """Mirrors CaseStore.create_case kwargs exactly. No extra P0 event fields."""

    model_config = ConfigDict(extra="forbid")

    label: str
    cancer_type: str
    age_years: int | None = None
    primary_site: str | None = None
    histology: str | None = None
    stage: str | None = None
    doid: str | None = None


class AppendEventRequest(BaseModel):
    event_type: str
    payload: dict
    occurred_at: datetime
    source_document: str | None = None
    recorded_by: str | None = None

    @field_validator("event_type")
    @classmethod
    def event_type_must_be_known(cls, value: str) -> str:
        if value not in EVENT_TYPES:
            raise ValueError(f"event_type must be one of {sorted(EVENT_TYPES)}")
        return value

    @model_validator(mode="after")
    def payload_matches_event_type(self) -> AppendEventRequest:
        try:
            validated = validate_payload(self.event_type, self.payload)
        except PayloadError as exc:
            raise ValueError(str(exc)) from exc
        object.__setattr__(self, "payload", validated)
        return self


class RecordDecisionRequest(BaseModel):
    action: str
    reason: str
    decided_by: str

    @field_validator("action")
    @classmethod
    def action_must_be_known(cls, value: str) -> str:
        if value not in DECISION_ACTIONS:
            raise ValueError(f"action must be one of {sorted(DECISION_ACTIONS)}")
        return value


class ResearchFindingView(BaseModel):
    id: str
    claim: str
    question_id: str


class ResearchResponse(BaseModel):
    questions_created: int
    findings_created: int
    findings: list[ResearchFindingView] = Field(default_factory=list)


# -- Patient Timeline -------------------------------------------------------
# Shapes mirror secondlook.timeline.reference_data's converted JSON field
# names exactly, so the API layer stays a thin pass-through rather than a
# second place these field names could drift out of sync.


class TimelineEventView(BaseModel):
    date: str
    end_date: str | None = None
    category: str  # "Treatments" | "Procedures" | "Imaging"
    subcategory: str | None = None
    group: str | None = None
    title: str
    dose: str | None = None
    condition_track: str


class MRDResultView(BaseModel):
    date: str
    assay: str
    value: str | None = None
    kind: str  # "not_detected" | "below_loq" | "numeric" | assay-report kind


class CytometryResultView(BaseModel):
    date: str
    category: str
    measurement: str
    short_name: str
    unit: str
    value: float


class LabResultView(BaseModel):
    date: str
    category: str
    measurement: str
    test_name: str
    panel_name: str | None = None
    unit: str | None = None
    value: str | None = None
    reference_low: str | None = None
    reference_high: str | None = None
    flag: str | None = None
    out_of_range: bool = False


class ProposalEditView(BaseModel):
    field: str
    old_value: Any
    new_value: Any
    input_mode: str
    created_at: datetime


class ProposalView(BaseModel):
    id: str
    document_id: str
    event_type: str
    payload: dict
    field_confidences: dict[str, float]
    evidence_spans: dict[str, dict]
    extractor: str
    status: str
    conflict: dict | None = None
    duplicate_of: str | None = None
    occurred_on: str | None = None
    low_confidence_fields: list[str] = Field(default_factory=list)
    edits: list[ProposalEditView] = Field(default_factory=list)


class DocumentView(BaseModel):
    id: str
    kind: str
    document_type: str | None
    status: str
    status_detail: str | None = None
    redaction_counts: dict[str, int]
    page_count: int
    created_at: datetime
    proposal_counts: dict[str, int] = Field(default_factory=dict)
    conflicts: int = 0


class DocumentDetailView(DocumentView):
    deid_text: str | None = None
    page_offsets: list[dict[str, int]] | None = None


class AcceptProposalRequest(BaseModel):
    occurred_at: datetime | None = None


class AcceptProposalResponse(BaseModel):
    proposal: ProposalView
    changes: dict


class EditProposalRequest(BaseModel):
    fields: dict[str, Any]
    input_mode: str = "direct"

    @field_validator("input_mode")
    @classmethod
    def mode_known(cls, value: str) -> str:
        from secondlook.case.models import PROPOSAL_EDIT_MODES

        if value not in PROPOSAL_EDIT_MODES:
            raise ValueError(f"input_mode must be one of {sorted(PROPOSAL_EDIT_MODES)}")
        return value


class RejectProposalRequest(BaseModel):
    note: str | None = None


class BulkAcceptRequest(BaseModel):
    proposal_ids: list[str] = Field(min_length=1)


class BulkAcceptResponse(BaseModel):
    accepted: list[str]
    skipped: dict[str, str]


class ReviewInterpretRequest(BaseModel):
    instruction: str = Field(max_length=1000)
    proposal_ids: list[str] = Field(max_length=50)
    input_mode: str = "typed"

    @field_validator("input_mode")
    @classmethod
    def mode_typed_or_voice(cls, value: str) -> str:
        if value not in {"typed", "voice"}:
            raise ValueError("input_mode must be typed or voice")
        return value


class PlanEditItem(BaseModel):
    proposal_id: str
    field: str
    before: Any
    after: Any


class PlanAcceptItem(BaseModel):
    proposal_id: str


class PlanRejectItem(BaseModel):
    proposal_id: str


class PlanNewProposal(BaseModel):
    event_type: str
    fields: dict[str, Any]
    before: Any = None
    after: dict[str, Any] | None = None


class InterpretationDrop(BaseModel):
    kind: str
    detail: str
    reason: str


class InterpretationPlan(BaseModel):
    plan_token: str
    proposal_ids: list[str] = Field(default_factory=list)
    edits: list[PlanEditItem] = Field(default_factory=list)
    accept: list[PlanAcceptItem] = Field(default_factory=list)
    reject: list[PlanRejectItem] = Field(default_factory=list)
    new: list[PlanNewProposal] = Field(default_factory=list)
    unclear: str | None = None
    drops: list[InterpretationDrop] = Field(default_factory=list)


class ReviewInterpretResponse(BaseModel):
    plan: InterpretationPlan
    safety_drops: list[InterpretationDrop] = Field(default_factory=list)


class ReviewApplyRequest(BaseModel):
    plan: InterpretationPlan
    input_mode: str = "typed"
    #: Clinical date the doctor gave for an accepted fact that has none
    #: (proposal id -> date). Same rule as a single accept: required, not future.
    accept_dates: dict[str, datetime] = Field(default_factory=dict)

    @field_validator("accept_dates")
    @classmethod
    def dates_not_in_future(cls, value: dict[str, datetime]) -> dict[str, datetime]:
        now = datetime.now(UTC)
        for pid, when in value.items():
            aware = when if when.tzinfo else when.replace(tzinfo=UTC)
            if aware > now:
                raise ValueError(f"date for {pid} is in the future")
        return value

    @field_validator("input_mode")
    @classmethod
    def mode_for_apply(cls, value: str) -> str:
        from secondlook.case.models import PROPOSAL_EDIT_MODES

        if value not in PROPOSAL_EDIT_MODES:
            raise ValueError(f"input_mode must be one of {sorted(PROPOSAL_EDIT_MODES)}")
        return value


class ApplyResultItem(BaseModel):
    kind: str
    id: str | None = None
    status: str
    detail: str | None = None
    changes: dict | None = None


class ReviewApplyResponse(BaseModel):
    results: list[ApplyResultItem]


class TranscribeResponse(BaseModel):
    text: str
    language: str | None = None
    duration_s: float | None = None


class TimelineBundleView(BaseModel):
    """Everything the Patient Timeline section renders, in one response.

    Today every case returns the same reference dataset -- see
    `timeline.reference_data.get_patient_timeline`'s docstring for why, and
    for the seam a real per-patient data source will replace.
    """

    events: list[TimelineEventView] = Field(default_factory=list)
    mrd: list[MRDResultView] = Field(default_factory=list)
    cytometry: list[CytometryResultView] = Field(default_factory=list)
    lab_results: list[LabResultView] = Field(default_factory=list)
