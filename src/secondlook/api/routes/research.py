"""General literature questions: PubMed search plus a cited summary. Not tied to any patient."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from secondlook.api.principal import Principal, get_principal, get_staff_store
from secondlook.api.schemas_workspace import AskClaimView, AskDroppedView, AskTurnView
from secondlook.ingest.free_text import clean_free_text
from secondlook.research.pubmed_search import PubmedUnavailable, search_pubmed
from secondlook.research.summarise import answer_general_question
from secondlook.staff.store import StaffStore
from secondlook.synthesis.llm_client import LLMClientError

router = APIRouter(prefix="/api/research", tags=["research"])


class GeneralAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=2000)


class GeneralAskResponse(BaseModel):
    turn: AskTurnView
    pubmed_query: str = ""
    note: str = (
        "Summary of PubMed abstracts, not verified evidence. Nothing from any patient chart "
        "was used. For physician review."
    )


def get_research_model():
    from secondlook.llm.routing import get_model_for_task

    try:
        return get_model_for_task("chat")
    except LLMClientError as exc:
        raise HTTPException(status_code=503, detail="no chat model configured") from exc


def get_search():
    return search_pubmed


@router.post("/ask", response_model=GeneralAskResponse)
def ask_general(
    body: GeneralAskRequest,
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    model=Depends(get_research_model),
    search=Depends(get_search),
) -> GeneralAskResponse:
    cleaned = clean_free_text(body.question)
    if cleaned.blocked:
        raise HTTPException(
            status_code=422,
            detail="The question seems to contain a patient identifier (for example a phone "
            "or ID number). General questions must not include patient details.",
        )
    try:
        answer = answer_general_question(model, cleaned.text, search=search)
    except PubmedUnavailable as exc:
        raise HTTPException(
            status_code=503, detail="PubMed could not be reached. Check the internet connection."
        ) from exc
    except LLMClientError as exc:
        raise HTTPException(status_code=503, detail="the chat model is unavailable") from exc

    trace_id = uuid.uuid4().hex
    kind, actor_id = (
        ("staff", str(principal.staff_id))
        if principal.kind == "staff" and principal.staff_id is not None
        else ("service", "api_key")
    )
    staff_store.append_audit(
        actor_kind=kind,
        actor_id=actor_id,
        action="research.ask",
        target_kind="research",
        target_id=trace_id,
        detail={"n_sources": len(answer.sources), "refusal": answer.refusal},
    )
    turn = AskTurnView(
        claims=[AskClaimView(text=c.text, source_ids=list(c.source_ids)) for c in answer.claims],
        dropped=[AskDroppedView(reason=d["reason"], text=d.get("text")) for d in answer.dropped],
        refusal=answer.refusal,
        sources=answer.sources,
        trace_id=trace_id,
    )
    return GeneralAskResponse(turn=turn, pubmed_query=answer.query)
