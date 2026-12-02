"""Case summary for MCP and REST GET /api/cases/{id}."""

from __future__ import annotations

from typing import Any

from secondlook.query.contracts import (
    AlterationView,
    AssessmentView,
    BiomarkerView,
    CaseSummary,
    ComorbidityView,
    CurrentStateView,
    LabValueView,
    PerformanceStatusView,
    QuestionView,
    TimelineEventView,
    TreatmentView,
)
from secondlook.query.fact_provenance import fact_provenance_for_event
from secondlook.query.fold import fold_store_events
from secondlook.query.question_counts import question_status_counts
from secondlook.query.result import QueryResult


def _event_index(events) -> dict[str, Any]:
    return {str(e.id): e for e in events}


def _vaf_for_event(event) -> float | None:
    if event is None:
        return None
    payload = getattr(event, "payload", {}) or {}
    vaf = payload.get("vaf")
    if isinstance(vaf, (int, float)) and not isinstance(vaf, bool):
        return float(vaf)
    return None


def _attach(event_id: str, events_by_id, proposals_by_event) -> tuple:
    event = events_by_id.get(event_id)
    proposal = proposals_by_event.get(event_id)
    if event is None:
        return None, None
    occurred_at, source = fact_provenance_for_event(event, proposal=proposal)
    return occurred_at, source


def get_case_summary(
    store,
    case_id,
    *,
    proposals_by_event: dict[str, Any] | None = None,
) -> QueryResult[CaseSummary]:
    case = store.get_case(case_id)
    if case is None:
        return QueryResult(empty_reason=f"no case with id {case_id}")

    events = store.list_events(case_id)
    proposals_by_event = proposals_by_event or {}
    events_by_id = _event_index(events)
    state = fold_store_events(case_id, events)
    questions = store.list_questions(case_id)
    findings = store.list_active_findings(case_id)
    question_counts = question_status_counts(questions)

    alteration_views = []
    for a in state.alterations:
        occurred_at, source = _attach(a.event_id, events_by_id, proposals_by_event)
        alteration_views.append(
            AlterationView(
                gene=a.gene,
                variant=a.variant,
                vaf=_vaf_for_event(events_by_id.get(a.event_id)),
                event_id=a.event_id,
                occurred_at=occurred_at,
                source=source,
            )
        )

    open_questions = list(reversed(state.clinical_questions))

    summary = CaseSummary(
        case_id=str(case.id),
        label=case.label,
        cancer_type=case.cancer_type,
        age_years=case.age_years,
        primary_site=case.primary_site,
        histology=case.histology,
        stage=case.stage,
        doid=case.doid,
        latest_assessment=state.latest_assessment,
        alterations=alteration_views,
        current_state=CurrentStateView(
            alterations=alteration_views,
            biomarkers=[
                BiomarkerView(
                    name=b.name,
                    value=b.value,
                    unit=b.unit,
                    event_id=b.event_id,
                    occurred_at=_attach(b.event_id, events_by_id, proposals_by_event)[0],
                    source=_attach(b.event_id, events_by_id, proposals_by_event)[1],
                )
                for b in state.biomarkers.values()
            ],
            treatments=[
                TreatmentView(
                    regimen=t.regimen,
                    action=t.action,
                    line=t.line,
                    event_id=t.event_id,
                    occurred_at=_attach(t.event_id, events_by_id, proposals_by_event)[0],
                    source=_attach(t.event_id, events_by_id, proposals_by_event)[1],
                )
                for t in state.treatments
            ],
            assessments=[
                AssessmentView(
                    status=a.status,
                    event_id=a.event_id,
                    occurred_at=_attach(a.event_id, events_by_id, proposals_by_event)[0],
                    source=_attach(a.event_id, events_by_id, proposals_by_event)[1],
                )
                for a in state.assessments
            ],
            performance_status=(
                PerformanceStatusView(
                    scale=state.performance_status.scale,
                    value=state.performance_status.value,
                    event_id=state.performance_status.event_id,
                    occurred_at=_attach(
                        state.performance_status.event_id, events_by_id, proposals_by_event
                    )[0],
                    source=_attach(
                        state.performance_status.event_id, events_by_id, proposals_by_event
                    )[1],
                )
                if state.performance_status
                else None
            ),
            labs=[
                LabValueView(
                    analyte=lab.analyte,
                    value=lab.value,
                    unit=lab.unit,
                    flag=lab.flag,
                    event_id=lab.event_id,
                    occurred_at=_attach(lab.event_id, events_by_id, proposals_by_event)[0],
                    source=_attach(lab.event_id, events_by_id, proposals_by_event)[1],
                )
                for lab in state.labs.values()
            ],
            comorbidities=[
                ComorbidityView(
                    condition=c.condition,
                    status=c.status,
                    event_id=c.event_id,
                    occurred_at=_attach(c.event_id, events_by_id, proposals_by_event)[0],
                    source=_attach(c.event_id, events_by_id, proposals_by_event)[1],
                )
                for c in state.comorbidities
            ],
        ),
        timeline=[
            TimelineEventView(
                id=str(e.id),
                event_type=e.event_type,
                payload=e.payload,
                occurred_at=e.occurred_at,
                recorded_at=e.recorded_at,
                source_document=getattr(e, "source_document", None),
            )
            for e in events
        ],
        questions=[
            QuestionView(id=str(q.id), text=q.text, status=q.status, priority=q.priority)
            for q in questions
        ],
        question_counts=question_counts,
        active_finding_count=len(findings),
        open_questions=open_questions,
        empty_reason=None if events else "no events recorded for this case",
    )
    return QueryResult(items=(summary,))
