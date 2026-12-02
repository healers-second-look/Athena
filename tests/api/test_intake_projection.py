"""Unit tests for patient projection hook after proposal accept."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

from secondlook.api.intake_helpers import maybe_rebuild_patient_projection
from secondlook.case.state import CaseState
from secondlook.case.store import CaseStore


def test_projection_skipped_without_flag(monkeypatch):
    monkeypatch.delenv("ATHENA_PATIENT_PROJECTION", raising=False)
    store = MagicMock(spec=CaseStore)
    maybe_rebuild_patient_projection(store, uuid.uuid4(), graph=object())
    store.derive_state.assert_not_called()


def test_projection_runs_when_enabled(monkeypatch):
    monkeypatch.setenv("ATHENA_PATIENT_PROJECTION", "1")
    called: list[str] = []

    def fake_rebuild(graph, plan):
        called.append(plan.case_id)
        from secondlook.case.projection_writer import WriteResult

        return WriteResult(0, 0, 0, None)

    monkeypatch.setattr(
        "secondlook.api.intake_helpers.rebuild_case_projection",
        fake_rebuild,
    )
    case_id = uuid.uuid4()
    store = MagicMock(spec=CaseStore)
    store.get_case.return_value = type(
        "C",
        (),
        {
            "id": case_id,
            "cancer_type": "NSCLC",
            "primary_site": None,
            "histology": None,
            "stage": None,
        },
    )()
    store.derive_state.return_value = CaseState(case_id=str(case_id))
    maybe_rebuild_patient_projection(store, case_id, graph=object())
    assert called
