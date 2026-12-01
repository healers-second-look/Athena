"""Pydantic shapes for doctor workspace endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from secondlook.ingest.page_images import EVIDENCE_RENDER_DPI, STORE_DPI


class CaseListCountsView(BaseModel):
    pending_proposals: int
    conflicts: int
    unseen_changes: int


class CaseListItemView(BaseModel):
    id: str
    label: str
    cancer_type: str
    stage: str | None = None
    age_years: int | None = None
    created_at: datetime
    last_activity_at: datetime
    counts: CaseListCountsView
    needs_review: bool


class CaseListResponse(BaseModel):
    items: list[CaseListItemView] = Field(default_factory=list)
    next_cursor: str | None = None


class DocumentPageMeta(BaseModel):
    """Review page metadata.

      Evidence boxes on proposals use coordinates at ``evidence_render_dpi`` (200).
      Stored images are rendered at ``store_dpi`` (150) then optionally downscaled;
    multiply box coordinates by ``coord_scale`` to map onto the returned image.
    """

    page_number: int
    width: int
    height: int
    available: bool
    refusal_reason: str | None = None
    coord_scale: float | None = None
    evidence_render_dpi: int = EVIDENCE_RENDER_DPI
    store_dpi: int = STORE_DPI


class DocumentPagesResponse(BaseModel):
    items: list[DocumentPageMeta] = Field(default_factory=list)
    refusals: dict[str, int] = Field(default_factory=dict)


class AskAthenaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=2000)
    thread_id: str | None = None


class AskClaimView(BaseModel):
    text: str
    source_ids: list[str]


class AskDroppedView(BaseModel):
    reason: str
    text: str | None = None


class AskTurnView(BaseModel):
    claims: list[AskClaimView] = Field(default_factory=list)
    dropped: list[AskDroppedView] = Field(default_factory=list)
    refusal: str | None = None
    sources: dict[str, dict[str, Any]] = Field(default_factory=dict)
    trace_id: str | None = None


class AskAthenaResponse(BaseModel):
    thread_id: str
    turn: AskTurnView


class ThreadSummaryView(BaseModel):
    id: str
    case_id: str
    title: str
    created_at: datetime


class ThreadListResponse(BaseModel):
    items: list[ThreadSummaryView] = Field(default_factory=list)


class ThreadTurnView(BaseModel):
    id: str
    role: Literal["doctor", "athena"]
    text: str
    claims: list[AskClaimView] | None = None
    dropped_count: int | None = None
    refusal: str | None = None
    sources: dict[str, dict[str, Any]] | None = None
    trace_id: str | None = None
    created_at: datetime


class ThreadDetailResponse(BaseModel):
    id: str
    case_id: str
    title: str
    created_at: datetime
    turns: list[ThreadTurnView] = Field(default_factory=list)


class TrialItemView(BaseModel):
    trial_id: str
    title: str | None = None
    status: str | None = None
    phase: str | None = None
    bucket: str
    reasons: list[str] = Field(default_factory=list, max_length=5)
    url: str | None = None


class TrialListResponse(BaseModel):
    items: list[TrialItemView] = Field(default_factory=list)
    empty_reason: str | None = None


class AccessPathwayItemView(BaseModel):
    pathway_id: str
    country: str
    pathway_type: str
    instrument: str
    description: str
    source_url: str
    regulator: str | None = None
    precedent_strength: str | None = None
    review_status: str | None = None
    resolved_drug_name: str | None = None
    resolved_chembl_id: str | None = None


class AccessPathwayListResponse(BaseModel):
    items: list[AccessPathwayItemView] = Field(default_factory=list)
    empty_reason: str | None = None


__all__ = [
    "AccessPathwayListResponse",
    "AskAthenaRequest",
    "AskAthenaResponse",
    "CaseListResponse",
    "DocumentPagesResponse",
    "ThreadDetailResponse",
    "ThreadListResponse",
    "TrialListResponse",
]
