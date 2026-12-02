"""Synchronous ingest orchestrator: convert → extract → reconcile → persist."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import ProposedEvent, SourceDocument
from secondlook.case.store import CaseStore
from secondlook.ingest.classify import classify
from secondlook.ingest.convert import ConvertError, convert
from secondlook.ingest.convert.text_convert import text_to_raw
from secondlook.ingest.convert.types import RawDocument
from secondlook.ingest.deid import DEID_VERSION, deidentify
from secondlook.ingest.drafts import ProposalDraft
from secondlook.ingest.extract_text import extract_from_text
from secondlook.ingest.fhir import parse_fhir_bundle
from secondlook.ingest.merge import merge
from secondlook.ingest.page_images import persist_review_page_images
from secondlook.ingest.reconcile import ReconcileResult, reconcile
from secondlook.ingest.repos import EventsRepo, IntakeRepo, pending_proposals_for
from secondlook.ingest.structured.labs import parse_lab_csv, parse_lab_json
from secondlook.ingest.structured.ngs_json import parse_ngs_json
from secondlook.ingest.structured.vcf import parse_vcf
from secondlook.ingest.text_boxes import attach_text_boxes
from secondlook.ingest.vision import extract_from_images
from secondlook.llm.base import ChatModel, ModelCapabilityError
from secondlook.llm.routing import get_model_for_task
from secondlook.llm.trace import set_attributes, span
from secondlook.synthesis.llm_client import LLMClientError

VisionMode = Literal["auto", "always", "never"]


@dataclass
class IngestModels:
    """Injectable chat models for tests."""

    text: ChatModel | None = None
    vision: ChatModel | None = None
    classify: ChatModel | None = None


@dataclass
class IngestOptions:
    """Runtime options for ingest."""

    vision: VisionMode = "auto"


@dataclass
class IngestOutcome:
    """Result of one document ingest."""

    document_id: uuid.UUID
    status: str
    document_type: str | None
    counts: dict[str, int]
    proposal_ids: tuple[uuid.UUID, ...]
    idempotent_replay: bool = False


def _content_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _peek_text(data: bytes, limit: int = 4096) -> str:
    if data[:2] == b"\x1f\x8b":
        try:
            with gzip.open(io.BytesIO(data), mode="rb") as handle:
                return handle.read(limit).decode("utf-8", errors="replace")
        except OSError:
            return ""
    try:
        return data[:limit].decode("utf-8", errors="replace")
    except UnicodeDecodeError:
        return ""


def _is_vcf(data: bytes) -> bool:
    return "##fileformat=VCF" in _peek_text(data, 2048)


def _is_fhir_bundle(data: bytes) -> bool:
    if not data.lstrip()[:1] == b"{":
        return False
    try:
        doc = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(doc, dict) and doc.get("resourceType") == "Bundle"


def _is_ngs_json(data: bytes) -> bool:
    if not data.lstrip()[:1] == b"{":
        return False
    try:
        doc = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(doc, dict):
        return False
    from secondlook.ingest.structured.ngs_json import _detect_vendor, _load_vendor_config

    return _detect_vendor(doc, _load_vendor_config()) is not None


def _is_lab_table(data: bytes) -> bool:
    text = _peek_text(data, 8192)
    if not text.strip():
        return False
    if data.lstrip()[:1] == b"{":
        try:
            payload = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return False
        report = parse_lab_json(payload)
        return bool(report.drafts) or report.warnings != ("missing_required_columns",)
    report = parse_lab_csv(text)
    if report.drafts:
        return True
    return "missing_required_columns" not in report.warnings


def _vision_route_available() -> bool:
    try:
        get_model_for_task("intake_vision")
    except LLMClientError:
        return False
    return True


def _should_run_vision(raw: RawDocument, *, mode: VisionMode, route_exists: bool) -> bool:
    if mode == "never":
        return False
    if mode == "always":
        return route_exists
    has_ocr = any(p.source == "ocr" for p in raw.pages) or raw.kind in {
        "pdf_scanned",
        "image",
    }
    return has_ocr and route_exists


def _ocr_page_numbers(raw: RawDocument) -> list[int]:
    return [p.number for p in raw.pages if p.source == "ocr"]


def _deid_page_offsets(deid_result) -> list[dict[str, int]] | None:
    """Page boundaries in the STORED (de-identified) text, so evidence spans and
    UI highlights index the same string that is persisted."""
    offsets = deid_result.text.page_offsets
    if not offsets:
        return None
    return [{"page": page, "start": start, "end": end} for page, start, end in offsets]


def _proposals_from_reconcile(
    reconciled: ReconcileResult,
    *,
    case_id: uuid.UUID,
    document_id: uuid.UUID,
) -> list[ProposedEvent]:
    proposals: list[ProposedEvent] = []
    for item in reconciled.drafts:
        model = item.draft.to_model(case_id, document_id)
        model.status = item.status
        model.duplicate_of = item.duplicate_of
        proposals.append(model)
    return proposals


def _existing_outcome(
    doc: SourceDocument,
    intake: IntakeRepo,
) -> IngestOutcome:
    proposals = [p for p in intake.list_proposals(doc.case_id) if p.document_id == doc.id]
    return IngestOutcome(
        document_id=doc.id,
        status=doc.status,
        document_type=doc.document_type,
        counts={"idempotent_replay": 1},
        proposal_ids=tuple(p.id for p in proposals),
        idempotent_replay=True,
    )


def ingest_document(
    session: Session,
    case_id: uuid.UUID,
    data: bytes,
    *,
    filename: str | None = None,
    media_type: str | None = None,
    kind_hint: str | None = None,
    known_identifiers: tuple[str, ...] = (),
    reference_date: date | None = None,
    models: IngestModels | None = None,
    options: IngestOptions | None = None,
    intake: IntakeRepo | None = None,
    events: EventsRepo | None = None,
) -> IngestOutcome:
    """Run the full ingest pipeline for one document (flush only; caller commits)."""
    opts = options or IngestOptions()
    model_cfg = models or IngestModels()
    case_store = CaseStore(session)
    intake_store = intake or IntakeStore(session, case_store)
    events_repo = events or case_store

    content_hash = _content_sha256(data)
    existing_doc: SourceDocument | None = None
    for prior in intake_store.list_documents(case_id):
        if prior.content_sha256 == content_hash:
            existing_doc = prior
            break
    if existing_doc is not None and existing_doc.status != "received":
        return _existing_outcome(existing_doc, intake_store)

    counts: dict[str, int] = {}
    status_detail: str | None = None
    document_type: str | None = None
    drafts: list[ProposalDraft] = []
    reuse_doc_id = existing_doc.id if existing_doc is not None else None

    with span(
        "ingest",
        "ingest_document",
        content_sha256=content_hash[:16],
        kind_hint=kind_hint,
    ):
        try:
            if _is_vcf(data):
                kind = "vcf"
                report = parse_vcf(data=data)
                drafts.extend(report.drafts)
                for k, v in report.skipped.items():
                    counts[f"skipped_{k}"] = counts.get(f"skipped_{k}", 0) + v
                doc = intake_store.add_source_document(
                    case_id,
                    kind=kind,
                    content_sha256=content_hash,
                    deid_version=DEID_VERSION,
                    redaction_counts={},
                    status="received",
                    doc_id=reuse_doc_id,
                )
                intake_store.set_document_status(doc.id, status="processed", document_type=kind)
                reconciled = reconcile(
                    drafts,
                    existing_events=events_repo.list_events(case_id),
                    pending_proposals=pending_proposals_for(case_id, intake_store),
                )
                proposals = _proposals_from_reconcile(
                    reconciled, case_id=case_id, document_id=doc.id
                )
                saved = intake_store.add_proposals(proposals)
                set_attributes(
                    drafts=len(drafts),
                    duplicates=reconciled.duplicate_count,
                    conflicts=reconciled.conflict_count,
                    blocked=False,
                )
                return IngestOutcome(
                    document_id=doc.id,
                    status="processed",
                    document_type=kind,
                    counts=counts,
                    proposal_ids=tuple(p.id for p in saved),
                )

            if _is_fhir_bundle(data):
                bundle = json.loads(data)
                fhir_result = parse_fhir_bundle(bundle, reference_date=reference_date)
                drafts.extend(fhir_result.report.drafts)
                kind = "fhir"
                for attachment in fhir_result.attachments:
                    att_raw = text_to_raw(attachment.text, media_type="text/plain")
                    att_deid = deidentify(
                        att_raw,
                        known_identifiers=known_identifiers,
                        reference_date=reference_date,
                    )
                    if att_deid.blocked:
                        counts["attachment_deid_blocked"] = (
                            counts.get("attachment_deid_blocked", 0) + 1
                        )
                        continue
                    att_type = classify(att_deid.text, model=model_cfg.classify)
                    try:
                        extraction = extract_from_text(
                            att_deid.text,
                            att_type.document_type,
                            model=model_cfg.text,
                        )
                    except (LLMClientError, ModelCapabilityError):
                        counts["model_unavailable:extract_text"] = 1
                        continue
                    drafts.extend(extraction.drafts)
                doc = intake_store.add_source_document(
                    case_id,
                    kind=kind,
                    content_sha256=content_hash,
                    deid_version=DEID_VERSION,
                    redaction_counts={},
                    status="received",
                    doc_id=reuse_doc_id,
                )
                intake_store.set_document_status(doc.id, status="processed", document_type=kind)
                reconciled = reconcile(
                    drafts,
                    existing_events=events_repo.list_events(case_id),
                    pending_proposals=pending_proposals_for(case_id, intake_store),
                )
                proposals = _proposals_from_reconcile(
                    reconciled, case_id=case_id, document_id=doc.id
                )
                saved = intake_store.add_proposals(proposals)
                set_attributes(
                    drafts=len(drafts),
                    duplicates=reconciled.duplicate_count,
                    conflicts=reconciled.conflict_count,
                    blocked=False,
                )
                return IngestOutcome(
                    document_id=doc.id,
                    status="processed",
                    document_type=kind,
                    counts=counts,
                    proposal_ids=tuple(p.id for p in saved),
                )

            if _is_ngs_json(data):
                kind = "ngs_json"
                doc_json = json.loads(data)
                report = parse_ngs_json(doc_json)
                drafts.extend(report.drafts)
                doc = intake_store.add_source_document(
                    case_id,
                    kind=kind,
                    content_sha256=content_hash,
                    deid_version=DEID_VERSION,
                    redaction_counts={},
                    status="received",
                    doc_id=reuse_doc_id,
                )
                intake_store.set_document_status(doc.id, status="processed", document_type=kind)
                reconciled = reconcile(
                    drafts,
                    existing_events=events_repo.list_events(case_id),
                    pending_proposals=pending_proposals_for(case_id, intake_store),
                )
                proposals = _proposals_from_reconcile(
                    reconciled, case_id=case_id, document_id=doc.id
                )
                saved = intake_store.add_proposals(proposals)
                return IngestOutcome(
                    document_id=doc.id,
                    status="processed",
                    document_type=kind,
                    counts=counts,
                    proposal_ids=tuple(p.id for p in saved),
                )

            if _is_lab_table(data):
                kind = "lab_table"
                if data.lstrip()[:1] == b"{":
                    report = parse_lab_json(json.loads(data))
                else:
                    report = parse_lab_csv(data.decode("utf-8", errors="replace"))
                drafts.extend(report.drafts)
                doc = intake_store.add_source_document(
                    case_id,
                    kind=kind,
                    content_sha256=content_hash,
                    deid_version=DEID_VERSION,
                    redaction_counts={},
                    status="received",
                    doc_id=reuse_doc_id,
                )
                intake_store.set_document_status(doc.id, status="processed", document_type=kind)
                reconciled = reconcile(
                    drafts,
                    existing_events=events_repo.list_events(case_id),
                    pending_proposals=pending_proposals_for(case_id, intake_store),
                )
                proposals = _proposals_from_reconcile(
                    reconciled, case_id=case_id, document_id=doc.id
                )
                saved = intake_store.add_proposals(proposals)
                return IngestOutcome(
                    document_id=doc.id,
                    status="processed",
                    document_type=kind,
                    counts=counts,
                    proposal_ids=tuple(p.id for p in saved),
                )

            raw = convert(data, filename=filename, media_type=media_type)
            kind = {
                "text": "text",
                "pdf_digital": "pdf",
                "pdf_scanned": "pdf",
                "image": "image",
            }[raw.kind]

            deid_result = deidentify(
                raw,
                known_identifiers=known_identifiers,
                reference_date=reference_date,
            )

            if deid_result.blocked:
                status_detail = "blocked:" + ",".join(sorted(set(deid_result.block_reasons)))
                doc = intake_store.add_source_document(
                    case_id,
                    kind=kind,
                    content_sha256=content_hash,
                    deid_version=DEID_VERSION,
                    redaction_counts=deid_result.counts,
                    deid_text=None,
                    page_offsets=None,
                    ocr_pages=_ocr_page_numbers(raw),
                    status="received",
                    doc_id=reuse_doc_id,
                )
                intake_store.set_document_status(
                    doc.id, status="blocked", status_detail=status_detail
                )
                set_attributes(blocked=True, drafts=0)
                return IngestOutcome(
                    document_id=doc.id,
                    status="blocked",
                    document_type=None,
                    counts={**counts, "blocked": 1},
                    proposal_ids=(),
                )

            classification = classify(deid_result.text, model=model_cfg.classify)
            document_type = classification.document_type
            text_drafts: list[ProposalDraft] = []
            try:
                text_extract = extract_from_text(
                    deid_result.text,
                    document_type,
                    model=model_cfg.text,
                )
                text_drafts = list(text_extract.drafts)
                for k, v in text_extract.dropped.items():
                    counts[f"dropped_{k}"] = counts.get(f"dropped_{k}", 0) + v
            except (LLMClientError, ModelCapabilityError) as exc:
                status_detail = "model_unavailable:extract_text"
                counts["model_unavailable:extract_text"] = 1
                _ = exc

            vision_drafts: list[ProposalDraft] = []
            route_ok = _vision_route_available() or model_cfg.vision is not None
            if _should_run_vision(raw, mode=opts.vision, route_exists=route_ok):
                try:
                    vision_extract = extract_from_images(
                        raw,
                        deid_result,
                        document_type,
                        data=data,
                        known_identifiers=known_identifiers,
                        model=model_cfg.vision,
                    )
                    vision_drafts = list(vision_extract.drafts)
                    for k, v in vision_extract.dropped.items():
                        counts[f"dropped_{k}"] = counts.get(f"dropped_{k}", 0) + v
                except (LLMClientError, ModelCapabilityError):
                    detail = "model_unavailable:extract_vision"
                    status_detail = status_detail or detail
                    counts[detail] = 1

            merged_drafts = merge(text_drafts, vision_drafts)
            drafts.extend(merged_drafts)

            doc = intake_store.add_source_document(
                case_id,
                kind=kind,
                content_sha256=content_hash,
                deid_version=DEID_VERSION,
                redaction_counts=deid_result.counts,
                deid_text=str(deid_result.text),
                document_type=document_type,
                page_offsets=_deid_page_offsets(deid_result),
                ocr_pages=_ocr_page_numbers(raw),
                status="received",
                doc_id=reuse_doc_id,
            )
            final_status = "processed"
            intake_store.set_document_status(
                doc.id,
                status=final_status,
                status_detail=status_detail,
                document_type=document_type,
            )

            stored_words: dict = {}
            page_refusals = persist_review_page_images(
                session,
                doc.id,
                data=data,
                raw=raw,
                known_identifiers=known_identifiers,
                collect_words=stored_words,
            )
            attach_text_boxes(drafts, str(deid_result.text), stored_words, scale=1.0)
            if page_refusals:
                intake_store.set_page_image_refusals(doc.id, page_refusals)

            reconciled = reconcile(
                drafts,
                existing_events=events_repo.list_events(case_id),
                pending_proposals=pending_proposals_for(case_id, intake_store),
            )
            proposals = _proposals_from_reconcile(reconciled, case_id=case_id, document_id=doc.id)
            saved = intake_store.add_proposals(proposals)

            set_attributes(
                kind=raw.kind,
                pages=len(raw.pages),
                ocr_pages=len(_ocr_page_numbers(raw)),
                redaction_categories=len(deid_result.counts),
                drafts=len(drafts),
                duplicates=reconciled.duplicate_count,
                conflicts=reconciled.conflict_count,
                blocked=False,
            )

            return IngestOutcome(
                document_id=doc.id,
                status=final_status,
                document_type=document_type,
                counts=counts,
                proposal_ids=tuple(p.id for p in saved),
            )

        except ConvertError as exc:
            doc = intake_store.add_source_document(
                case_id,
                kind=kind_hint or "text",
                content_sha256=content_hash,
                deid_version=DEID_VERSION,
                redaction_counts={},
                status="received",
                doc_id=reuse_doc_id,
            )
            intake_store.set_document_status(doc.id, status="failed", status_detail=str(exc))
            set_attributes(blocked=False, drafts=0, failed=True)
            return IngestOutcome(
                document_id=doc.id,
                status="failed",
                document_type=None,
                counts={**counts, "failed": 1},
                proposal_ids=(),
            )


__all__ = [
    "IngestModels",
    "IngestOptions",
    "IngestOutcome",
    "ingest_document",
]
