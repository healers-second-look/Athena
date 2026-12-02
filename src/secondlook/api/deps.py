"""Shared FastAPI dependencies. No business logic."""

from __future__ import annotations

import uuid

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from secondlook.api.db import get_session
from secondlook.api.principal import Principal, assert_case_access, get_principal, get_staff_store
from secondlook.case.store import CaseStore
from secondlook.signals.registry import dispatch
from secondlook.staff.store import StaffStore


def get_store(session: Session = Depends(get_session)) -> CaseStore:
    return CaseStore(session)


def get_existing_case(
    case_id: uuid.UUID,
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
):
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"no case with id {case_id}")
    assert_case_access(principal, case_id, staff_store)
    if principal.kind == "staff" and principal.staff_id is not None:
        staff_store.maybe_audit_case_read(principal.staff_id, case_id)
    return case


def _case_id_for_finding(finding, session: Session) -> uuid.UUID | None:
    question = getattr(finding, "question", None)
    if question is not None:
        return question.case_id
    from secondlook.case.models import Question

    row = session.get(Question, finding.question_id)
    return row.case_id if row is not None else None


def get_existing_finding(
    finding_id: uuid.UUID,
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    session: Session = Depends(get_session),
):
    finding = store.get_finding(finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail=f"no finding with id {finding_id}")
    case_id = _case_id_for_finding(finding, session)
    if case_id is None or store.get_case(case_id) is None:
        raise HTTPException(status_code=404, detail=f"no finding with id {finding_id}")
    assert_case_access(principal, case_id, staff_store)
    if principal.kind == "staff" and principal.staff_id is not None:
        staff_store.maybe_audit_case_read(principal.staff_id, case_id)
    return finding


def get_existing_document(
    document_id: uuid.UUID,
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    session: Session = Depends(get_session),
):
    from secondlook.case.intake_store import IntakeStore

    intake = IntakeStore(session, store)
    doc = intake.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"no document with id {document_id}")
    assert_case_access(principal, doc.case_id, staff_store)
    if principal.kind == "staff" and principal.staff_id is not None:
        staff_store.maybe_audit_case_read(principal.staff_id, doc.case_id)
    return doc


def get_existing_proposal(
    proposal_id: uuid.UUID,
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    session: Session = Depends(get_session),
):
    from secondlook.case.models import ProposedEvent

    proposal = session.get(ProposedEvent, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail=f"no proposal with id {proposal_id}")
    assert_case_access(principal, proposal.case_id, staff_store)
    return proposal


def get_graph():
    from secondlook.tier1.graph_connection import connect_graph

    return connect_graph()


def get_llm_client():
    from secondlook.synthesis.llm_client import get_llm_client as _get_llm_client

    return _get_llm_client()


def get_dispatch():
    return dispatch


def get_speech_model_for_task():
    from secondlook.api.dev_fake_models import DevFakeSpeechModel, dev_fake_models_enabled

    if dev_fake_models_enabled():
        return DevFakeSpeechModel()
    from secondlook.llm.routing import get_speech_model_for_task as _get

    try:
        return _get("stt")
    except Exception as exc:
        from fastapi import HTTPException

        from secondlook.synthesis.llm_client import LLMClientError

        if isinstance(exc, LLMClientError):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raise


def get_review_edit_model():
    from secondlook.api.dev_fake_models import DevFakeReviewChatModel, dev_fake_models_enabled

    if dev_fake_models_enabled():
        return DevFakeReviewChatModel()
    from secondlook.llm.routing import get_model_for_task as _get

    try:
        return _get("review_edit")
    except Exception as exc:
        from fastapi import HTTPException

        from secondlook.synthesis.llm_client import LLMClientError

        if isinstance(exc, LLMClientError):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raise


__all__ = [
    "get_dispatch",
    "get_existing_case",
    "get_existing_document",
    "get_existing_finding",
    "get_existing_proposal",
    "get_graph",
    "get_llm_client",
    "get_review_edit_model",
    "get_session",
    "get_speech_model_for_task",
    "get_store",
]
