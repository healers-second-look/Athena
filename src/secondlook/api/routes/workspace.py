"""Doctor workspace routes: case list, ask athena, trials, access pathways."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import Response as PlainResponse
from sqlalchemy.orm import Session

from secondlook.agent.budget import AgentBudget
from secondlook.agent.loop import run_agent
from secondlook.agent.tools import ToolContext, default_tools
from secondlook.api.db import get_session
from secondlook.api.deps import get_existing_case, get_existing_document, get_graph, get_store
from secondlook.api.dev_fake_models import dev_fake_models_enabled, dev_scripted_agent_result
from secondlook.api.principal import Principal, get_principal, get_staff_store
from secondlook.api.schemas_workspace import (
    AccessPathwayItemView,
    AccessPathwayListResponse,
    AskAthenaRequest,
    AskAthenaResponse,
    AskClaimView,
    AskDroppedView,
    AskTurnView,
    CaseListCountsView,
    CaseListItemView,
    CaseListResponse,
    DocumentPageMeta,
    DocumentPagesResponse,
    ThreadDetailResponse,
    ThreadListResponse,
    ThreadSummaryView,
    ThreadTurnView,
    TrialItemView,
    TrialListResponse,
)
from secondlook.case.intake_store import IntakeStore
from secondlook.case.payloads import event_type_schema_for_api
from secondlook.case.store import CaseStore
from secondlook.ingest.free_text import clean_free_text
from secondlook.query.trial_access import match_trials_for_case
from secondlook.query.workspace_cases import FilterKind, list_cases_for_principal
from secondlook.staff.store import StaffStore
from secondlook.synthesis.llm_client import LLMClientError
from secondlook.tier1.access_pathway_query import query_access_pathways
from secondlook.workspace.thread_store import ThreadStore, dropped_for_api

router = APIRouter(tags=["workspace"])
cases_router = APIRouter(prefix="/api/cases", tags=["workspace"])
documents_router = APIRouter(prefix="/api/documents", tags=["workspace"])
threads_router = APIRouter(prefix="/api/threads", tags=["workspace"])
access_router = APIRouter(prefix="/api", tags=["workspace"])


def _thread_store(session: Session = Depends(get_session)) -> ThreadStore:
    return ThreadStore(session)


def get_agent_model():
    from secondlook.llm.routing import get_model_for_task

    try:
        return get_model_for_task("agent")
    except LLMClientError as exc:
        raise HTTPException(status_code=503, detail="no agent model configured") from exc


def _audit_actor(principal: Principal) -> tuple[str, str]:
    if principal.kind == "staff" and principal.staff_id is not None:
        return "staff", str(principal.staff_id)
    return "service", "api_key"


def _intake(
    session: Session = Depends(get_session), store: CaseStore = Depends(get_store)
) -> IntakeStore:
    return IntakeStore(session, store)


def get_existing_thread(
    thread_id: uuid.UUID,
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    threads: ThreadStore = Depends(_thread_store),
):
    from secondlook.api.principal import assert_case_access

    row = threads.get_thread(thread_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no thread with id {thread_id}")
    if store.get_case(row.case_id) is None:
        raise HTTPException(status_code=404, detail=f"no thread with id {thread_id}")
    assert_case_access(principal, row.case_id, staff_store)
    if principal.kind == "staff" and principal.staff_id is not None:
        staff_store.maybe_audit_case_read(principal.staff_id, row.case_id)
    return row


@access_router.get("/schema/event-types")
def read_event_type_schema(
    _: Principal = Depends(get_principal),
) -> list[dict[str, Any]]:
    return event_type_schema_for_api()


@cases_router.get("", response_model=CaseListResponse)
def list_cases(
    q: str | None = Query(default=None),
    filter_kind: FilterKind = Query(default="all", alias="filter"),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> CaseListResponse:
    admin = principal.role == "admin"
    rows, next_cursor = list_cases_for_principal(
        session,
        principal_kind=principal.kind,
        staff_id=principal.staff_id,
        admin=admin or principal.kind == "service",
        q=q,
        filter_kind=filter_kind,
        limit=limit,
        cursor=cursor,
    )
    items = [
        CaseListItemView(
            id=str(r.id),
            label=r.label,
            cancer_type=r.cancer_type,
            stage=r.stage,
            age_years=r.age_years,
            created_at=r.created_at,
            last_activity_at=r.last_activity_at,
            counts=CaseListCountsView(
                pending_proposals=r.counts.pending_proposals,
                conflicts=r.counts.conflicts,
                unseen_changes=r.counts.unseen_changes,
            ),
            needs_review=r.needs_review,
        )
        for r in rows
    ]
    return CaseListResponse(items=items, next_cursor=next_cursor)


@cases_router.post("/{case_id}/seen", status_code=200)
def mark_case_seen(
    case=Depends(get_existing_case),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> dict[str, str]:
    if principal.kind != "staff" or principal.staff_id is None:
        raise HTTPException(status_code=403, detail="staff session required")
    seen_at = staff_store.mark_case_seen(principal.staff_id, case.id)
    kind, actor_id = _audit_actor(principal)
    staff_store.append_audit(
        actor_kind=kind,
        actor_id=actor_id,
        action="case.seen",
        case_id=case.id,
        target_kind="case",
        target_id=str(case.id),
        detail={"seen_at": seen_at.isoformat()},
    )
    return {"seen_at": seen_at.isoformat()}


@cases_router.post("/{case_id}/ask", response_model=AskAthenaResponse)
def ask_athena(
    body: AskAthenaRequest,
    case=Depends(get_existing_case),
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    threads: ThreadStore = Depends(_thread_store),
    graph=Depends(get_graph),
    model=Depends(get_agent_model),
) -> AskAthenaResponse:
    cleaned = clean_free_text(body.question)
    if cleaned.blocked:
        raise HTTPException(
            status_code=422,
            detail="The question seems to contain a patient identifier (for example a phone "
            "or ID number). Please remove it and ask again.",
        )
    question = cleaned.text
    thread_id: uuid.UUID
    if body.thread_id:
        try:
            thread_id = uuid.UUID(body.thread_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid thread_id") from exc
        thread = threads.get_thread(thread_id)
        if thread is None or thread.case_id != case.id:
            raise HTTPException(status_code=404, detail=f"no thread with id {thread_id}")
    else:
        thread = threads.create_thread(
            case.id,
            staff_id=principal.staff_id,
            title=question[:80],
        )
        thread_id = thread.id

    ctx = ToolContext(graph=graph, case_store=store)
    if dev_fake_models_enabled():
        result = dev_scripted_agent_result(question, graph=graph)
    else:
        result = run_agent(
            question,
            model=model,
            tools=default_tools(),
            ctx=ctx,
            case_id=str(case.id),
            # Local 7B models often need a couple more turns than hosted ones before
            # a verified answer; the limit still stops a looping agent.
            budget=AgentBudget(max_steps=8, max_tool_calls=16),
            self_check=True,
        )
    _, athena = threads.append_turns(
        thread_id,
        question=question,
        result=result,
        model_profile=str(getattr(model, "model", "agent")),
    )
    kind, actor_id = _audit_actor(principal)
    staff_store.append_audit(
        actor_kind=kind,
        actor_id=actor_id,
        action="case.ask",
        case_id=case.id,
        target_kind="thread",
        target_id=str(thread_id),
        detail={"trace_id": result.trace_id},
    )
    turn = AskTurnView(
        claims=[AskClaimView(text=c.text, source_ids=list(c.source_ids)) for c in result.claims],
        dropped=[
            AskDroppedView(reason=d["reason"], text=d.get("text"))
            for d in dropped_for_api(result.dropped_claims)
        ],
        refusal=result.refusal,
        sources=athena.sources or {},
        trace_id=result.trace_id,
    )
    return AskAthenaResponse(thread_id=str(thread_id), turn=turn)


@cases_router.get("/{case_id}/threads", response_model=ThreadListResponse)
def list_threads(
    case=Depends(get_existing_case),
    threads: ThreadStore = Depends(_thread_store),
    _: Principal = Depends(get_principal),
) -> ThreadListResponse:
    items = [
        ThreadSummaryView(
            id=str(t.id),
            case_id=str(t.case_id),
            title=t.title,
            created_at=t.created_at,
        )
        for t in threads.list_threads(case.id)
    ]
    return ThreadListResponse(items=items)


@cases_router.get("/{case_id}/trials", response_model=TrialListResponse)
def list_case_trials(
    case=Depends(get_existing_case),
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    graph=Depends(get_graph),
) -> TrialListResponse:
    try:
        outcome = match_trials_for_case(store, case.id, graph=graph)
    except (OSError, ConnectionError, LookupError, ValueError):
        kind, actor_id = _audit_actor(principal)
        staff_store.append_audit(
            actor_kind=kind,
            actor_id=actor_id,
            action="case.trials",
            case_id=case.id,
            target_kind="case",
            target_id=str(case.id),
            detail={"error": "graph_unavailable"},
        )
        return TrialListResponse(items=[], empty_reason="graph unavailable")

    kind, actor_id = _audit_actor(principal)
    staff_store.append_audit(
        actor_kind=kind,
        actor_id=actor_id,
        action="case.trials",
        case_id=case.id,
        target_kind="case",
        target_id=str(case.id),
        detail=None,
    )

    graph_titles: dict[str, tuple[str | None, str | None, str | None]] = {}
    if graph is not None and outcome.items:
        ids = [m.trial_id for m in outcome.items]
        try:
            cypher = (
                "UNWIND $ids AS id "
                "MATCH (t:Trial) WHERE t.registry_id = id OR t.nct_id = id "
                "RETURN coalesce(t.registry_id, t.nct_id), t.brief_title, t.status, t.phase"
            )
            for row in graph.query(cypher, params={"ids": ids}).result_set:
                graph_titles[str(row[0])] = (
                    str(row[1]) if row[1] else None,
                    str(row[2]) if row[2] else None,
                    str(row[3]) if row[3] else None,
                )
        except (OSError, ConnectionError, LookupError, ValueError, AttributeError):
            pass

    items: list[TrialItemView] = []
    for match in outcome.items or ():
        extra = graph_titles.get(match.trial_id, (None, None, None))
        title = match.brief_title or extra[0]
        status = match.status or extra[1]
        phase = match.phase or extra[2]
        reasons = list(match.matched_criteria or [])[:5]
        if not reasons and match.bucket:
            reasons = [match.bucket]
        items.append(
            TrialItemView(
                trial_id=match.trial_id,
                title=title,
                status=status,
                phase=phase,
                bucket=match.bucket,
                reasons=reasons,
                url=match.eligibility_url,
            )
        )
    return TrialListResponse(items=items, empty_reason=outcome.empty_reason)


@threads_router.get("/{thread_id}", response_model=ThreadDetailResponse)
def read_thread(
    thread=Depends(get_existing_thread),
    threads: ThreadStore = Depends(_thread_store),
    _: Principal = Depends(get_principal),
) -> ThreadDetailResponse:
    turns = [
        ThreadTurnView(
            id=str(t.id),
            role=t.role,  # type: ignore[arg-type]
            text=t.text,
            claims=[AskClaimView(**c) for c in (t.claims or [])] if t.claims else None,
            dropped_count=t.dropped_count,
            refusal=t.refusal,
            sources=t.sources,
            trace_id=t.trace_id,
            created_at=t.created_at,
        )
        for t in threads.list_turns(thread.id)
    ]
    return ThreadDetailResponse(
        id=str(thread.id),
        case_id=str(thread.case_id),
        title=thread.title,
        created_at=thread.created_at,
        turns=turns,
    )


#: Curated pathway files store ISO country codes; the UI sends plain names.
_COUNTRY_CODES = {"india": "IN", "in": "IN", "us": "US", "usa": "US", "united states": "US"}


def _country_code(country: str) -> str:
    value = country.strip()
    return _COUNTRY_CODES.get(value.lower(), value.upper())


@access_router.get("/access-pathways", response_model=AccessPathwayListResponse)
def read_access_pathways(
    drug: str = Query(min_length=1),
    country: str = Query(default="india"),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    graph=Depends(get_graph),
) -> AccessPathwayListResponse:
    kind, actor_id = _audit_actor(principal)
    try:
        outcome = query_access_pathways(drug, _country_code(country), graph=graph)
    except (OSError, ConnectionError, LookupError, ValueError):
        staff_store.append_audit(
            actor_kind=kind,
            actor_id=actor_id,
            action="access_pathways",
            case_id=None,
            target_kind="drug",
            target_id=drug,
            detail={"error": "graph_unavailable"},
        )
        return AccessPathwayListResponse(items=[], empty_reason="graph unavailable")

    staff_store.append_audit(
        actor_kind=kind,
        actor_id=actor_id,
        action="access_pathways",
        case_id=None,
        target_kind="drug",
        target_id=drug,
        detail={"country": country},
    )
    items = [
        AccessPathwayItemView(
            pathway_id=p.pathway_id,
            country=p.country,
            pathway_type=p.pathway_type,
            instrument=p.instrument,
            description=p.description,
            source_url=p.source_url,
            regulator=p.regulator,
            precedent_strength=p.precedent_strength,
            review_status=p.review_status,
            resolved_drug_name=p.resolved_drug_name,
            resolved_chembl_id=p.resolved_chembl_id,
        )
        for p in outcome.items or ()
    ]
    return AccessPathwayListResponse(items=items, empty_reason=outcome.empty_reason)


@documents_router.get("/{document_id}/pages", response_model=DocumentPagesResponse)
def list_document_pages(
    doc=Depends(get_existing_document),
    intake: IntakeStore = Depends(_intake),
    _: Principal = Depends(get_principal),
) -> DocumentPagesResponse:
    stored = {p.page_number: p for p in intake.list_document_pages(doc.id)}
    refusals = doc.page_image_refusals or {}
    page_numbers = sorted({*stored.keys(), *(doc.ocr_pages or [])})
    items: list[DocumentPageMeta] = []
    for page_num in page_numbers:
        row = stored.get(page_num)
        if row is not None:
            items.append(
                DocumentPageMeta(
                    page_number=page_num,
                    width=row.width,
                    height=row.height,
                    available=True,
                    coord_scale=row.coord_scale,
                )
            )
        elif refusals:
            dominant = max(refusals, key=refusals.get)
            items.append(
                DocumentPageMeta(
                    page_number=page_num,
                    width=0,
                    height=0,
                    available=False,
                    refusal_reason=dominant,
                )
            )
        else:
            items.append(
                DocumentPageMeta(
                    page_number=page_num,
                    width=0,
                    height=0,
                    available=False,
                    refusal_reason=None,
                )
            )
    return DocumentPagesResponse(items=items, refusals=refusals)


@documents_router.get("/{document_id}/pages/{page_number}")
def read_document_page(
    page_number: int,
    doc=Depends(get_existing_document),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
    intake: IntakeStore = Depends(_intake),
) -> Response:
    row = intake.get_document_page(doc.id, page_number)
    if row is None:
        raise HTTPException(status_code=404, detail="page image not available")
    if principal.kind == "staff" and principal.staff_id is not None:
        staff_store.maybe_audit_page_read(principal.staff_id, doc.case_id, doc.id, page_number)
    etag = hashlib.sha256(row.image).hexdigest()[:32]
    headers = {
        "Cache-Control": "private, max-age=3600",
        "ETag": f'"{etag}"',
    }
    return PlainResponse(content=row.image, media_type=row.media_type, headers=headers)


def include_workspace_routers(app) -> None:
    app.include_router(cases_router)
    app.include_router(documents_router)
    app.include_router(threads_router)
    app.include_router(access_router)


__all__ = ["include_workspace_routers", "get_agent_model", "get_existing_thread"]
