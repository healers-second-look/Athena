"""Shared FastAPI dependencies. No business logic."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from secondlook.case.store import CaseStore
from secondlook.signals.registry import dispatch

DEFAULT_DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5432/athena"


def get_session() -> Iterator[Session]:
    from sqlalchemy import create_engine

    url = os.environ.get("ATHENA_DATABASE_URL", DEFAULT_DATABASE_URL)
    engine = create_engine(url)
    session = Session(engine)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_store(session: Session = Depends(get_session)) -> CaseStore:
    return CaseStore(session)


def get_existing_case(case_id: uuid.UUID, store: CaseStore = Depends(get_store)):
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"no case with id {case_id}")
    return case


def get_existing_finding(finding_id: uuid.UUID, store: CaseStore = Depends(get_store)):
    finding = store.get_finding(finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail=f"no finding with id {finding_id}")
    return finding


def get_graph():
    from secondlook.tier1.graph_connection import connect_graph

    return connect_graph()


def get_llm_client():
    from secondlook.synthesis.llm_client import get_llm_client as _get_llm_client

    return _get_llm_client()


def get_dispatch():
    return dispatch


def get_speech_model_for_task():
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
    "get_existing_finding",
    "get_graph",
    "get_llm_client",
    "get_review_edit_model",
    "get_session",
    "get_speech_model_for_task",
    "get_store",
]
