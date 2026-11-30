"""Typed retrieval inputs and outputs (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from secondlook.case.state import CaseState

EvidenceKind = Literal["evidence_item", "publication", "trial"]


@dataclass(frozen=True)
class RetrievalQuery:
    """Structured graph retrieval request."""

    genes: tuple[str, ...] = ()
    variants: tuple[str, ...] = ()
    disease: str | None = None
    drugs: tuple[str, ...] = ()
    free_text: str | None = None
    case_state: CaseState | None = None
    k: int = 10
    include_trials: bool = True


@dataclass(frozen=True)
class Evidence:
    """One citable graph hit with stable identity and fusion metadata."""

    source_id: str
    kind: EvidenceKind
    title: str
    text: str
    citation_url: str | None
    evidence_level: str | None
    gene: str | None
    variant: str | None
    disease: str | None
    drug: str | None
    provenance: dict[str, str | None]
    retrievers: tuple[str, ...] = ()
    scores: dict[str, float] = field(default_factory=dict)
    score: float = 0.0
    path: tuple[str, ...] = ()


@dataclass(frozen=True)
class RetrievalResult:
    """Fused retrieval output plus per-retriever skip reasons."""

    evidence: list[Evidence]
    skipped: dict[str, str]
    query_expansion: dict


@dataclass(frozen=True)
class ExpandedQuery:
    """Query after normalization, variant expansion, and optional case hints."""

    genes: tuple[str, ...]
    variants: tuple[str, ...]
    disease: str | None
    drugs: tuple[str, ...]
    free_text: str | None
    k: int
    include_trials: bool
    drug_classes: tuple[str, ...] = ()
