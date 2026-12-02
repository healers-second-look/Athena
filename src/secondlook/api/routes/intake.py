"""Intake documents, proposals, and clinician review-edit routes."""

from __future__ import annotations

import os
import re
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from secondlook.api.audio_prep import AudioPrepError, prepare_review_audio
from secondlook.api.deps import (
    get_existing_case,
    get_existing_document,
    get_existing_proposal,
    get_graph,
    get_review_edit_model,
    get_session,
    get_speech_model_for_task,
    get_store,
)
from secondlook.api.dev_fake_models import (
    DEV_TRANSCRIPT_HEADER,
    dev_fake_models_enabled,
    dev_transcript_header,
)
from secondlook.api.intake_helpers import (
    accept_proposal_with_changes,
    bulk_accept_eligible,
    doctor_entries_document_id,
    document_view,
    merged_payload_validated,
    proposal_view,
)
from secondlook.api.principal import Principal, get_principal, get_staff_store, recorded_by
from secondlook.api.schemas import (
    AcceptProposalRequest,
    AcceptProposalResponse,
    ApplyResultItem,
    BulkAcceptRequest,
    BulkAcceptResponse,
    DocumentDetailView,
    DocumentView,
    EditProposalRequest,
    ProposalView,
    RejectProposalRequest,
    ReviewApplyRequest,
    ReviewApplyResponse,
    ReviewInterpretRequest,
    ReviewInterpretResponse,
    TranscribeResponse,
)
from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import EVENT_TYPES, ProposedEvent, SourceDocument
from secondlook.case.store import CaseStore
from secondlook.ingest import pipeline as ingest_pipeline
from secondlook.ingest.convert import ConvertError, convert
from secondlook.ingest.drafts import MAX_INGEST_BYTES
from secondlook.ingest.free_text import clean_free_text
from secondlook.ingest.pipeline import IngestModels, IngestOptions, ingest_document
from secondlook.ingest.review_edit import (
    call_review_edit_model,
    detect_raw_safety_violations,
    new_proposal_model,
    plan_stale,
    validate_interpretation,
)
from secondlook.ingest.speech_terms import fix_clinical_terms
from secondlook.staff.store import StaffStore
from secondlook.synthesis.llm_client import LLMClientError

cases_router = APIRouter(prefix="/api/cases", tags=["intake"])
documents_router = APIRouter(prefix="/api/documents", tags=["intake"])
proposals_router = APIRouter(prefix="/api/proposals", tags=["intake"])


def _max_ingest_bytes() -> int:
    raw = os.environ.get("ATHENA_INGEST_MAX_BYTES", "").strip()
    if raw.isdigit():
        return int(raw)
    return MAX_INGEST_BYTES


async def _read_upload(file: UploadFile, *, limit: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        piece = await file.read(1024 * 1024)
        if not piece:
            break
        total += len(piece)
        if total > limit:
            raise HTTPException(status_code=413, detail="upload exceeds size limit")
        chunks.append(piece)
    return b"".join(chunks)


def _parse_known_identifiers(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    return tuple(lines)


def _intake_store(session: Session = Depends(get_session), store: CaseStore = Depends(get_store)):
    return IntakeStore(session, store)


def _structured_skip_convert(data: bytes) -> bool:
    return (
        ingest_pipeline._is_vcf(data)
        or ingest_pipeline._is_fhir_bundle(data)
        or ingest_pipeline._is_ngs_json(data)
        or ingest_pipeline._is_lab_table(data)
    )


def _preflight_convert(data: bytes, *, filename: str | None, media_type: str | None) -> None:
    if _structured_skip_convert(data):
        return
    try:
        convert(data, filename=filename, media_type=media_type)
    except ConvertError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc


def _load_proposals(
    session: Session,
    case_id: uuid.UUID,
    ids: list[str] | None = None,
    *,
    status: str | None = None,
) -> list[ProposedEvent]:
    stmt = (
        select(ProposedEvent)
        .options(joinedload(ProposedEvent.edits))
        .where(ProposedEvent.case_id == case_id)
    )
    if status is not None:
        stmt = stmt.where(ProposedEvent.status == status)
    if ids is not None:
        uuids = [uuid.UUID(i) for i in ids]
        stmt = stmt.where(ProposedEvent.id.in_(uuids))
    return list(session.scalars(stmt).unique().all())


def _ingest_models() -> IngestModels:
    return IngestModels()


def _audit(
    staff_store: StaffStore,
    principal: Principal,
    *,
    action: str,
    case_id: uuid.UUID,
    target_kind: str,
    target_id: str,
    detail: dict | None = None,
) -> None:
    if principal.kind == "staff" and principal.staff_id is not None:
        staff_store.append_audit(
            actor_kind="staff",
            actor_id=str(principal.staff_id),
            action=action,
            case_id=case_id,
            target_kind=target_kind,
            target_id=target_id,
            detail=detail,
        )
    else:
        staff_store.append_audit(
            actor_kind="service",
            actor_id="api_key",
            action=action,
            case_id=case_id,
            target_kind=target_kind,
            target_id=target_id,
            detail=detail,
        )


@cases_router.post("/{case_id}/documents", response_model=DocumentView)
async def upload_document(
    case=Depends(get_existing_case),
    file: UploadFile = File(...),
    kind_hint: str | None = Form(default=None),
    known_identifiers: str | None = Form(default=None),
    vision: str = Form(default="auto"),
    session: Session = Depends(get_session),
    store: CaseStore = Depends(get_store),
    models: IngestModels = Depends(_ingest_models),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> DocumentView:
    idents = _parse_known_identifiers(known_identifiers)
    if vision not in {"auto", "always", "never"}:
        raise HTTPException(status_code=422, detail="vision must be auto, always, or never")
    data = await _read_upload(file, limit=_max_ingest_bytes())
    _preflight_convert(data, filename=file.filename, media_type=file.content_type)
    intake = IntakeStore(session, store)
    outcome = ingest_document(
        session,
        case.id,
        data,
        filename=file.filename,
        media_type=file.content_type,
        kind_hint=kind_hint,
        known_identifiers=idents,
        models=models,
        options=IngestOptions(vision=vision),  # type: ignore[arg-type]
        intake=intake,
        events=store,
    )
    doc = intake.get_document(outcome.document_id)
    if doc is None:
        raise HTTPException(status_code=500, detail="document missing after ingest")
    proposals = [p for p in intake.list_proposals(case.id) if p.document_id == doc.id]
    _audit(
        staff_store,
        principal,
        action="document.upload",
        case_id=case.id,
        target_kind="document",
        target_id=str(doc.id),
        detail={"proposal_count": len(proposals)},
    )
    return document_view(doc, proposals=proposals)


@cases_router.get("/{case_id}/documents", response_model=list[DocumentView])
def list_documents(
    case=Depends(get_existing_case),
    intake: IntakeStore = Depends(_intake_store),
    _: Principal = Depends(get_principal),
) -> list[DocumentView]:
    docs = intake.list_documents(case.id)
    proposals = intake.list_proposals(case.id)
    by_doc: dict[uuid.UUID, list[ProposedEvent]] = {}
    for p in proposals:
        by_doc.setdefault(p.document_id, []).append(p)
    return [document_view(d, proposals=by_doc.get(d.id, [])) for d in docs]


@documents_router.get("/{document_id}", response_model=DocumentDetailView)
def get_document(
    doc: SourceDocument = Depends(get_existing_document),
    session: Session = Depends(get_session),
    store: CaseStore = Depends(get_store),
    _: Principal = Depends(get_principal),
) -> DocumentDetailView:
    intake = IntakeStore(session, store)
    proposals = [p for p in intake.list_proposals(doc.case_id) if p.document_id == doc.id]
    base = document_view(doc, proposals=proposals)
    page_offsets = None
    if doc.page_offsets:
        page_offsets = [dict(row) for row in doc.page_offsets]
    return DocumentDetailView(
        **base.model_dump(),
        deid_text=doc.deid_text,
        page_offsets=page_offsets,
    )


@cases_router.get("/{case_id}/proposals", response_model=list[ProposalView])
def list_proposals(
    case=Depends(get_existing_case),
    status: str | None = Query(default=None),
    session: Session = Depends(get_session),
    _: Principal = Depends(get_principal),
) -> list[ProposalView]:
    rows = _load_proposals(session, case.id, status=status)
    return [proposal_view(p) for p in rows]


@proposals_router.post("/{proposal_id}/accept", response_model=AcceptProposalResponse)
def accept_proposal(
    body: AcceptProposalRequest,
    proposal: ProposedEvent = Depends(get_existing_proposal),
    session: Session = Depends(get_session),
    store: CaseStore = Depends(get_store),
    graph: Any = Depends(get_graph),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> AcceptProposalResponse:
    intake = IntakeStore(session, store)
    proposal_id = proposal.id
    rb = recorded_by(principal)
    try:
        view, changes = accept_proposal_with_changes(
            intake,
            store,
            proposal.case_id,
            proposal_id,
            occurred_at=body.occurred_at,
            graph=graph,
            recorded_by=rb,
        )
    except ValueError as exc:
        message = str(exc)
        if "already accepted" in message or "cannot be accepted" in message:
            raise HTTPException(status_code=409, detail=message) from exc
        if "no clinical date" in message:
            raise HTTPException(status_code=422, detail=message) from exc
        raise HTTPException(status_code=422, detail=message) from exc
    _audit(
        staff_store,
        principal,
        action="proposal.accept",
        case_id=proposal.case_id,
        target_kind="proposal",
        target_id=str(proposal_id),
        detail=None,
    )
    return AcceptProposalResponse(proposal=view, changes=changes)


@proposals_router.post("/{proposal_id}/edit", response_model=ProposalView)
def edit_proposal(
    body: EditProposalRequest,
    proposal: ProposedEvent = Depends(get_existing_proposal),
    session: Session = Depends(get_session),
    store: CaseStore = Depends(get_store),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> ProposalView:
    intake = IntakeStore(session, store)
    proposal_id = proposal.id
    proposal = session.get(ProposedEvent, proposal_id, options=(joinedload(ProposedEvent.edits),))
    assert proposal is not None
    from secondlook.ingest.review_edit import allowed_fields as fields_for

    allowed = fields_for(proposal.event_type)
    unknown = set(body.fields) - allowed
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"unknown fields for {proposal.event_type}: {sorted(unknown)}",
        )
    try:
        validated = merged_payload_validated(proposal, body.fields)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    for field in body.fields:
        old = proposal.payload.get(field)
        if old == validated.get(field):
            continue
        try:
            intake.record_edit(
                proposal_id,
                field=field,
                old_value=old,
                new_value=validated[field],
                input_mode=body.input_mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.refresh(proposal)
    _audit(
        staff_store,
        principal,
        action="proposal.edit",
        case_id=proposal.case_id,
        target_kind="proposal",
        target_id=str(proposal_id),
        detail={"field_count": len(body.fields)},
    )
    return proposal_view(proposal)


@proposals_router.post("/{proposal_id}/reject", response_model=ProposalView)
def reject_proposal(
    body: RejectProposalRequest,
    proposal: ProposedEvent = Depends(get_existing_proposal),
    intake: IntakeStore = Depends(_intake_store),
    session: Session = Depends(get_session),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> ProposalView:
    proposal_id = proposal.id
    proposal = session.get(ProposedEvent, proposal_id, options=(joinedload(ProposedEvent.edits),))
    assert proposal is not None
    try:
        intake.reject(proposal_id, reviewer_note=body.note)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.refresh(proposal)
    _audit(
        staff_store,
        principal,
        action="proposal.reject",
        case_id=proposal.case_id,
        target_kind="proposal",
        target_id=str(proposal_id),
        detail=None,
    )
    return proposal_view(proposal)


@cases_router.post("/{case_id}/proposals/accept-bulk", response_model=BulkAcceptResponse)
def accept_bulk(
    body: BulkAcceptRequest,
    case=Depends(get_existing_case),
    session: Session = Depends(get_session),
    store: CaseStore = Depends(get_store),
    graph: Any = Depends(get_graph),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> BulkAcceptResponse:
    intake = IntakeStore(session, store)
    accepted: list[str] = []
    skipped: dict[str, str] = {}
    for raw_id in body.proposal_ids:
        try:
            pid = uuid.UUID(raw_id)
        except ValueError:
            skipped[raw_id] = "invalid_id"
            continue
        proposal = intake.get_proposal(pid)
        if proposal is None or proposal.case_id != case.id:
            skipped[raw_id] = "not_found"
            continue
        reason = bulk_accept_eligible(proposal)
        if reason:
            skipped[raw_id] = reason
            continue
        try:
            accept_proposal_with_changes(
                intake,
                store,
                case.id,
                pid,
                occurred_at=None,
                graph=graph,
                recorded_by=recorded_by(principal),
            )
            _audit(
                staff_store,
                principal,
                action="proposal.accept",
                case_id=case.id,
                target_kind="proposal",
                target_id=raw_id,
                detail=None,
            )
            accepted.append(raw_id)
        except ValueError as exc:
            skipped[raw_id] = str(exc)
    return BulkAcceptResponse(accepted=accepted, skipped=skipped)


@cases_router.post("/{case_id}/review/transcribe", response_model=TranscribeResponse)
async def transcribe_review(
    case=Depends(get_existing_case),
    file: UploadFile = File(...),
    speech_model=Depends(get_speech_model_for_task),
    _: Principal = Depends(get_principal),
    x_dev_transcript: str | None = Header(default=None, alias=DEV_TRANSCRIPT_HEADER),
) -> TranscribeResponse:
    del case
    if dev_fake_models_enabled():
        dev_transcript_header.set(x_dev_transcript)
    data = await _read_upload(file, limit=10 * 1024 * 1024)
    try:
        wav, duration = prepare_review_audio(
            data, media_type=file.content_type or "application/octet-stream"
        )
    except AudioPrepError as exc:
        message = str(exc)
        if "ffmpeg" in message and "required" in message:
            raise HTTPException(
                status_code=503, detail="ffmpeg is required for audio transcoding"
            ) from exc
        if "exceeds" in message:
            raise HTTPException(status_code=413, detail=message) from exc
        raise HTTPException(status_code=415, detail=message) from exc
    try:
        transcript = speech_model.transcribe(wav, media_type="audio/wav")
    except LLMClientError as exc:
        # The speech model (e.g. a local whisper-server) is down or failed: say
        # so, rather than an unhandled 500 the app reads as "no connection".
        raise HTTPException(
            status_code=503, detail="speech model unavailable; type the instruction instead"
        ) from exc
    return TranscribeResponse(
        text=fix_clinical_terms(_strip_whisper_markers(transcript.text)),
        language=transcript.language,
        duration_s=duration or transcript.duration_s,
    )


_WHISPER_MARKER = re.compile(
    r"\[(?:BLANK_AUDIO|MUSIC|NOISE|SILENCE|INAUDIBLE)[^\]]*\]|\((?:silence|music|noise)\)",
    re.I,
)


def _strip_whisper_markers(text: str) -> str:
    """Drop whisper.cpp non-speech markers such as [BLANK_AUDIO]."""
    return " ".join(_WHISPER_MARKER.sub(" ", text or "").split())


@cases_router.post("/{case_id}/review/interpret", response_model=ReviewInterpretResponse)
def interpret_review(
    body: ReviewInterpretRequest,
    case=Depends(get_existing_case),
    session: Session = Depends(get_session),
    review_model=Depends(get_review_edit_model),
    _: Principal = Depends(get_principal),
) -> ReviewInterpretResponse:
    if not body.proposal_ids:
        raise HTTPException(status_code=422, detail="proposal_ids required")
    proposals = _load_proposals(session, case.id, body.proposal_ids)
    found = {str(p.id) for p in proposals}
    missing = [pid for pid in body.proposal_ids if pid not in found]
    if missing:
        raise HTTPException(status_code=422, detail=f"unknown proposal ids: {missing}")
    instruction = body.instruction
    if body.input_mode == "voice":
        instruction = fix_clinical_terms(instruction)
    cleaned = clean_free_text(instruction)
    if cleaned.blocked:
        raise HTTPException(
            status_code=422,
            detail="The instruction seems to contain a patient identifier (for example a phone "
            "or ID number). Please remove it and try again.",
        )
    try:
        raw, _responses = call_review_edit_model(
            review_model,
            instruction=cleaned.text,
            proposals=proposals,
        )
    except LLMClientError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if raw is None:
        raise HTTPException(status_code=502, detail="model returned unparseable JSON")
    by_id = {str(p.id): p for p in proposals}
    safety = detect_raw_safety_violations(raw, by_id)
    plan = validate_interpretation(raw, proposals)
    return ReviewInterpretResponse(plan=plan, safety_drops=safety)


@cases_router.post("/{case_id}/review/apply", response_model=ReviewApplyResponse)
def apply_review(
    body: ReviewApplyRequest,
    case=Depends(get_existing_case),
    session: Session = Depends(get_session),
    store: CaseStore = Depends(get_store),
    graph: Any = Depends(get_graph),
    principal: Principal = Depends(get_principal),
    staff_store: StaffStore = Depends(get_staff_store),
) -> ReviewApplyResponse:
    intake = IntakeStore(session, store)
    view_ids = body.plan.proposal_ids or sorted(
        {
            *(e.proposal_id for e in body.plan.edits),
            *(a.proposal_id for a in body.plan.accept),
            *(r.proposal_id for r in body.plan.reject),
        }
    )
    proposals = _load_proposals(session, case.id, view_ids) if view_ids else []
    if plan_stale(body.plan, proposals):
        raise HTTPException(status_code=409, detail="plan is stale; re-run interpret")

    # The plan comes back from the client, so it is re-validated here with the
    # same deterministic rules interpret used: only the validated result is
    # applied, and anything the client added or altered that fails is refused.
    revalidated = validate_interpretation(
        {
            "edits": [
                {"proposal_id": e.proposal_id, "field": e.field, "new_value": e.after}
                for e in body.plan.edits
            ],
            "accept": [a.proposal_id for a in body.plan.accept],
            "reject": [r.proposal_id for r in body.plan.reject],
            "new": [{"event_type": n.event_type, "fields": n.fields} for n in body.plan.new],
        },
        proposals,
    )
    if revalidated.drops:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "plan failed server-side validation; re-run interpret",
                "drops": [d.model_dump() for d in revalidated.drops],
            },
        )
    body = body.model_copy(update={"plan": revalidated})

    results: list[dict[str, Any]] = []
    for edit in body.plan.edits:
        pid = uuid.UUID(edit.proposal_id)
        proposal = intake.get_proposal(pid)
        if proposal is None:
            results.append(
                {"kind": "edit", "id": edit.proposal_id, "status": "error", "detail": "not_found"}
            )
            continue
        try:
            intake.record_edit(
                pid,
                field=edit.field,
                old_value=edit.before,
                new_value=edit.after,
                input_mode=body.input_mode,
            )
            results.append({"kind": "edit", "id": edit.proposal_id, "status": "ok"})
        except ValueError as exc:
            results.append(
                {"kind": "edit", "id": edit.proposal_id, "status": "error", "detail": str(exc)}
            )

    for item in body.plan.reject:
        pid = uuid.UUID(item.proposal_id)
        try:
            intake.reject(pid)
            results.append({"kind": "reject", "id": item.proposal_id, "status": "ok"})
        except ValueError as exc:
            results.append(
                {"kind": "reject", "id": item.proposal_id, "status": "error", "detail": str(exc)}
            )

    for item in body.plan.accept:
        pid = uuid.UUID(item.proposal_id)
        try:
            _view, changes = accept_proposal_with_changes(
                intake,
                store,
                case.id,
                pid,
                occurred_at=body.accept_dates.get(item.proposal_id),
                graph=graph,
                recorded_by=recorded_by(principal),
            )
            results.append(
                {
                    "kind": "accept",
                    "id": item.proposal_id,
                    "status": "ok",
                    "changes": changes,
                }
            )
        except ValueError as exc:
            results.append(
                {"kind": "accept", "id": item.proposal_id, "status": "error", "detail": str(exc)}
            )

    if body.plan.new:
        doc_id = doctor_entries_document_id(intake, case.id)
        for item in body.plan.new:
            if item.event_type not in EVENT_TYPES:
                results.append(
                    {
                        "kind": "new",
                        "id": None,
                        "status": "error",
                        "detail": "unknown_event_type",
                    }
                )
                continue
            model = new_proposal_model(case.id, doc_id, item)
            intake.add_proposals([model])
            results.append({"kind": "new", "id": str(model.id), "status": "ok"})

    _audit(
        staff_store,
        principal,
        action="review.apply",
        case_id=case.id,
        target_kind="review_plan",
        target_id=str(case.id),
        detail={"result_count": len(results)},
    )
    return ReviewApplyResponse(results=[ApplyResultItem(**row) for row in results])


def include_intake_routers(app) -> None:
    app.include_router(cases_router)
    app.include_router(documents_router)
    app.include_router(proposals_router)


__all__ = ["cases_router", "documents_router", "include_intake_routers", "proposals_router"]
