"""Fold, diff, and projection coverage for P1 event types."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from secondlook.case.diff import ChangeKind, compute_diff
from secondlook.case.projection import plan_projection
from secondlook.case.state import RawEvent, fold_events

CASE_ID = "case-p1"
_BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _event(eid: str, etype: str, payload: dict, day: int) -> RawEvent:
    return RawEvent(
        id=eid,
        event_type=etype,
        payload=payload,
        occurred_at=_BASE + timedelta(days=day),
    )


def test_fold_p1_fields():
    events = [
        _event("e1", "PERFORMANCE_STATUS", {"scale": "ECOG", "value": 1}, 1),
        _event(
            "e2",
            "LAB_RESULT",
            {"analyte": "creatinine", "value": 1.4, "flag": "high"},
            2,
        ),
        _event("e3", "LAB_RESULT", {"analyte": "creatinine", "value": 1.1, "flag": "normal"}, 5),
        _event("e4", "COMORBIDITY", {"condition": "COPD", "status": "active"}, 3),
        _event(
            "e5",
            "DISEASE_ASSESSMENT",
            {
                "status": "stable",
                "modality": "PET-CT",
                "recist": "SD",
                "lesion_sites": ["liver"],
            },
            6,
        ),
    ]
    state = fold_events(CASE_ID, events)
    assert state.performance_status is not None
    assert state.performance_status.value == 1
    assert state.labs["creatinine"].flag == "normal"
    assert len(state.lab_history) == 2
    assert state.comorbidities[0].condition == "COPD"
    assert state.assessments[-1].modality == "PET-CT"


def test_diff_new_change_kinds():
    prev = fold_events(
        CASE_ID,
        [_event("e0", "LAB_RESULT", {"analyte": "WBC", "value": 4.0, "flag": "normal"}, 0)],
    )
    cur = fold_events(
        CASE_ID,
        [
            _event("e0", "LAB_RESULT", {"analyte": "WBC", "value": 4.0, "flag": "normal"}, 0),
            _event("e1", "PERFORMANCE_STATUS", {"scale": "ECOG", "value": 2}, 1),
            _event("e2", "LAB_RESULT", {"analyte": "WBC", "value": 2.0, "flag": "low"}, 2),
            _event("e3", "COMORBIDITY", {"condition": "HTN"}, 3),
        ],
    )
    diff = compute_diff(prev, cur, (), biomarker_thresholds={})
    kinds = {c.kind for c in diff.changes}
    assert ChangeKind.PERFORMANCE_STATUS_CHANGE in kinds
    assert ChangeKind.LAB_FLAG_CHANGE in kinds
    assert ChangeKind.NEW_COMORBIDITY in kinds


def test_diff_unchanged_when_state_identical():
    events = [_event("e1", "PERFORMANCE_STATUS", {"scale": "ECOG", "value": 1}, 1)]
    state = fold_events(CASE_ID, events)
    diff = compute_diff(state, state, (), biomarker_thresholds={})
    assert diff.is_empty


def test_projection_includes_p1_nodes():
    state = fold_events(
        CASE_ID,
        [
            _event("e1", "PERFORMANCE_STATUS", {"scale": "KPS", "value": 80}, 1),
            _event("e2", "LAB_RESULT", {"analyte": "ALT", "value": 22, "flag": "normal"}, 2),
            _event("e3", "COMORBIDITY", {"condition": "diabetes"}, 3),
        ],
    )
    plan = plan_projection(CASE_ID, state, cancer_type="NSCLC")
    labels = {node.label for node in plan.nodes}
    assert {"PerformanceStatus", "LabResult", "Comorbidity"}.issubset(labels)


def test_lab_flag_change_fires_for_first_abnormal_result():
    prev = fold_events(CASE_ID, [])
    cur = fold_events(
        CASE_ID,
        [_event("e1", "LAB_RESULT", {"analyte": "ALT", "value": 210, "flag": "high"}, 1)],
    )
    diff = compute_diff(prev, cur, (), biomarker_thresholds={})
    assert ChangeKind.LAB_FLAG_CHANGE in {c.kind for c in diff.changes}


def test_lab_flag_change_silent_for_first_normal_result():
    prev = fold_events(CASE_ID, [])
    cur = fold_events(
        CASE_ID,
        [_event("e1", "LAB_RESULT", {"analyte": "ALT", "value": 30, "flag": "normal"}, 1)],
    )
    diff = compute_diff(prev, cur, (), biomarker_thresholds={})
    assert ChangeKind.LAB_FLAG_CHANGE not in {c.kind for c in diff.changes}


def test_categorical_biomarker_values_do_not_break_thresholds():
    from secondlook.case.assumptions import BiomarkerBelow

    prev = fold_events(
        CASE_ID, [_event("e1", "BIOMARKER_MEASURED", {"name": "Ki-67", "value": "30%"}, 1)]
    )
    cur = fold_events(
        CASE_ID,
        [
            _event("e1", "BIOMARKER_MEASURED", {"name": "Ki-67", "value": "30%"}, 1),
            _event("e2", "BIOMARKER_MEASURED", {"name": "Ki-67", "value": "Positive"}, 2),
        ],
    )
    diff = compute_diff(prev, cur, (), biomarker_thresholds={"Ki-67": 20.0})
    assert ChangeKind.BIOMARKER_SHIFT not in {c.kind for c in diff.changes}
    assert BiomarkerBelow("Ki-67", 20.0).holds(cur, None) is True
    assert BiomarkerBelow("Ki-67", 20.0).holds(prev, None) is False  # "30%" read as 30


def test_case_summary_view_accepts_categorical_biomarkers():
    from secondlook.query.contracts import BiomarkerView

    assert BiomarkerView(name="HER2", value="3+").value == "3+"
    assert BiomarkerView(name="Ki-67", value=30).value == 30
