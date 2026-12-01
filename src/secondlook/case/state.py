"""Event log -> derived `CaseState`.

Pure. No I/O, no database session. Takes an ordered sequence of `RawEvent`
(a plain dataclass, not a SQLAlchemy row) and folds it into a `CaseState`.
This is deliberate: the diff engine (`case/diff.py`, subsystem D) consumes
`CaseState` objects directly and must stay offline-testable per the
project-wide DI invariant (`IMPLEMENTATION_PLAN.md` SS13.2) -- it should
never need a live Postgres connection to run its test suite. `store.py`
is the only module that bridges `CaseEvent` rows to `RawEvent` and calls
`fold_events`.

Payload shapes follow the event taxonomy in `models.py`'s `EVENT_TYPES` --
see `IMPLEMENTATION_PLAN.md` SS2.3 and `patient-schema-mvp.md` P1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class RawEvent:
    """The minimal shape `fold_events` needs from a `CaseEvent` row."""

    id: str
    event_type: str
    payload: dict[str, Any]
    occurred_at: datetime


@dataclass(frozen=True)
class Alteration:
    gene: str
    variant: str
    variant_type: str | None
    assay: str | None
    tested_on: str | None
    event_id: str


@dataclass(frozen=True)
class BiomarkerValue:
    name: str
    value: float
    unit: str | None
    measured_on: str | None
    event_id: str


@dataclass(frozen=True)
class TreatmentEntry:
    regimen: str
    line: int | None
    action: str  # "started" | "stopped"
    reason: str | None
    event_id: str


@dataclass(frozen=True)
class DiseaseAssessment:
    status: str  # "response" | "stable" | "progression"
    sites: list[str] | None
    assessed_on: str | None
    event_id: str
    modality: str | None = None
    recist: str | None = None
    lesion_sites: list[str] | None = None


@dataclass(frozen=True)
class PerformanceStatus:
    scale: str  # "ECOG" | "KPS"
    value: int
    assessed_on: str | None
    event_id: str


@dataclass(frozen=True)
class LabValue:
    analyte: str
    value: int | float | str
    unit: str | None
    reference_low: float | None
    reference_high: float | None
    flag: str | None
    measured_on: str | None
    panel: str | None
    event_id: str


@dataclass(frozen=True)
class Comorbidity:
    condition: str
    status: str | None
    severity: str | None
    noted_on: str | None
    event_id: str


@dataclass(frozen=True)
class CaseState:
    """Current state of a case, derived by folding its event log.

    Two states of the same case (`previous`, `current`) are exactly what
    `case/diff.py`'s `compute_diff()` takes as input -- this dataclass's
    shape is a contract with that module, not just internal bookkeeping.
    """

    case_id: str
    alterations: tuple[Alteration, ...] = field(default_factory=tuple)
    biomarkers: dict[str, BiomarkerValue] = field(default_factory=dict)
    treatments: tuple[TreatmentEntry, ...] = field(default_factory=tuple)
    assessments: tuple[DiseaseAssessment, ...] = field(default_factory=tuple)
    clinical_questions: tuple[str, ...] = field(default_factory=tuple)
    performance_status: PerformanceStatus | None = None
    labs: dict[str, LabValue] = field(default_factory=dict)
    lab_history: tuple[LabValue, ...] = field(default_factory=tuple)
    comorbidities: tuple[Comorbidity, ...] = field(default_factory=tuple)

    @property
    def latest_assessment(self) -> str | None:
        """Most recent disease-assessment status, or None if never assessed.

        `DiseaseNotProgressing.holds()` in `case/diff.py` reads exactly
        this property.
        """
        return self.assessments[-1].status if self.assessments else None


def fold_events(case_id: str, events: list[RawEvent]) -> CaseState:
    """Deterministic. Same event list, in the same order, in -> byte-identical
    CaseState, always. Events are expected pre-sorted by `occurred_at`
    (ascending) by the caller (`store.py`, which sorts at the query level) --
    this function does not re-sort, since re-sorting silently masks a caller
    bug in event ordering rather than surfacing it.
    """
    alterations: list[Alteration] = []
    biomarkers: dict[str, BiomarkerValue] = {}
    treatments: list[TreatmentEntry] = []
    assessments: list[DiseaseAssessment] = []
    clinical_questions: list[str] = []
    performance_status: PerformanceStatus | None = None
    labs: dict[str, LabValue] = {}
    lab_history: list[LabValue] = []
    comorbidities: list[Comorbidity] = []

    for event in events:
        payload = event.payload

        if event.event_type == "ALTERATION_OBSERVED":
            alterations.append(
                Alteration(
                    gene=payload["gene"],
                    variant=payload["variant"],
                    variant_type=payload.get("variant_type"),
                    assay=payload.get("assay"),
                    tested_on=payload.get("tested_on"),
                    event_id=event.id,
                )
            )

        elif event.event_type == "BIOMARKER_MEASURED":
            name = payload["name"]
            biomarkers[name] = BiomarkerValue(
                name=name,
                value=payload["value"],
                unit=payload.get("unit"),
                measured_on=payload.get("measured_on"),
                event_id=event.id,
            )

        elif event.event_type == "TREATMENT_LINE":
            treatments.append(
                TreatmentEntry(
                    regimen=payload["regimen"],
                    line=payload.get("line"),
                    action=payload["action"],
                    reason=payload.get("reason"),
                    event_id=event.id,
                )
            )

        elif event.event_type == "DISEASE_ASSESSMENT":
            assessments.append(
                DiseaseAssessment(
                    status=payload["status"],
                    sites=payload.get("sites"),
                    assessed_on=payload.get("assessed_on"),
                    event_id=event.id,
                    modality=payload.get("modality"),
                    recist=payload.get("recist"),
                    lesion_sites=payload.get("lesion_sites"),
                )
            )

        elif event.event_type == "CLINICAL_QUESTION":
            clinical_questions.append(payload["text"])

        elif event.event_type == "PERFORMANCE_STATUS":
            performance_status = PerformanceStatus(
                scale=payload["scale"],
                value=payload["value"],
                assessed_on=payload.get("assessed_on"),
                event_id=event.id,
            )

        elif event.event_type == "LAB_RESULT":
            analyte = payload["analyte"]
            ref_low = payload.get("reference_low")
            ref_high = payload.get("reference_high")
            lab = LabValue(
                analyte=analyte,
                value=payload["value"],
                unit=payload.get("unit"),
                reference_low=float(ref_low) if ref_low is not None else None,
                reference_high=float(ref_high) if ref_high is not None else None,
                flag=payload.get("flag"),
                measured_on=payload.get("measured_on"),
                panel=payload.get("panel"),
                event_id=event.id,
            )
            labs[analyte] = lab
            lab_history.append(lab)

        elif event.event_type == "COMORBIDITY":
            comorbidities.append(
                Comorbidity(
                    condition=payload["condition"],
                    status=payload.get("status"),
                    severity=payload.get("severity"),
                    noted_on=payload.get("noted_on"),
                    event_id=event.id,
                )
            )

        else:
            # Unknown event_type. Fail loudly rather than silently drop it --
            # per the project's "no silent gaps" rule (IMPLEMENTATION_PLAN.md
            # SS13.1). A new event type must be added to models.EVENT_TYPES
            # and handled here in the same PR.
            raise ValueError(f"Unknown event_type {event.event_type!r} on event {event.id}")

    return CaseState(
        case_id=case_id,
        alterations=tuple(alterations),
        biomarkers=biomarkers,
        treatments=tuple(treatments),
        assessments=tuple(assessments),
        clinical_questions=tuple(clinical_questions),
        performance_status=performance_status,
        labs=labs,
        lab_history=tuple(lab_history),
        comorbidities=tuple(comorbidities),
    )
