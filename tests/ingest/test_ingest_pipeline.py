"""Ingest pipeline: offline fakes and Postgres integration."""

from __future__ import annotations

import io
import json
import os
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import Base, CaseEvent, ProposedEvent, SourceDocument
from secondlook.case.store import CaseStore
from secondlook.ingest import deid
from secondlook.ingest.pipeline import IngestModels, IngestOptions, ingest_document
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import Capabilities, ModelResponse
from secondlook.synthesis.llm_client import LLMClientError

FIXTURES = Path(__file__).resolve().parent / "fixtures"
STRUCTURED = FIXTURES / "structured"
DEID = FIXTURES / "deid"

DATABASE_URL = os.environ.get(
    "ATHENA_DATABASE_URL", "postgresql+psycopg://athena:athena@localhost:5432/athena"
)

PHI_FORBIDDEN = json.loads((STRUCTURED / "phi_manifest.json").read_text(encoding="utf-8"))[
    "forbidden_values"
]


def _minimal_text_pdf(line: str) -> bytes:
    text_op = f"BT /F1 12 Tf 50 250 Td ({line}) Tj ET"
    stream = text_op.encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n",
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n",
        (
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 4 0 R"
            b"/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        ),
        f"4 0 obj<</Length {len(stream)}>>stream\n".encode() + stream + b"\nendstream\nendobj\n",
        b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n",
    ]
    body = b"".join(objs)
    header = b"%PDF-1.4\n"
    offsets = []
    pos = len(header)
    for obj in objs:
        offsets.append(pos)
        pos += len(obj)
    xref_pos = pos
    xref = [b"xref\n0 6\n", b"0000000000 65535 f \n"]
    for off in offsets:
        xref.append(f"{off:010d} 00000 n \n".encode())
    xref_bytes = b"".join(xref)
    trailer = b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n" + str(xref_pos).encode() + b"\n%%EOF\n"
    return header + body + xref_bytes + trailer


def _assert_no_phi_in_blob(blob: str, identifiers: tuple[str, ...] = ()) -> None:
    for token in PHI_FORBIDDEN:
        assert token not in blob, f"forbidden manifest token {token!r}"
    for token in identifiers:
        if token:
            assert token not in blob, f"planted identifier {token!r}"


def _classify_script(doc_type: str):
    def _inner(messages, params, tools):
        return ModelResponse(
            text=json.dumps({"document_type": doc_type}),
            parsed_json={"document_type": doc_type},
        )

    return _inner


def _extract_script(events: list[dict]):
    def _inner(messages, params, tools):
        for msg in messages:
            body = msg.content if hasattr(msg, "content") else str(msg)
            _assert_no_phi_in_blob(body)
        payload = {"events": events}
        return ModelResponse(text=json.dumps(payload), parsed_json=payload)

    return _inner


@dataclass
class _FakeIntake:
    documents: dict[uuid.UUID, SourceDocument] = field(default_factory=dict)
    proposals: dict[uuid.UUID, ProposedEvent] = field(default_factory=dict)
    _by_sha: dict[tuple[uuid.UUID, str], SourceDocument] = field(default_factory=dict)

    def list_documents(self, case_id: uuid.UUID) -> list[SourceDocument]:
        return [d for d in self.documents.values() if d.case_id == case_id]

    def add_source_document(
        self,
        case_id: uuid.UUID,
        *,
        kind: str,
        content_sha256: str,
        deid_version: str,
        redaction_counts: dict,
        deid_text: str | None = None,
        document_type: str | None = None,
        page_offsets: list | None = None,
        ocr_pages: list | None = None,
        status: str = "received",
        status_detail: str | None = None,
        doc_id: uuid.UUID | None = None,
    ) -> SourceDocument:
        key = (case_id, content_sha256)
        if key in self._by_sha:
            return self._by_sha[key]
        doc = SourceDocument(
            id=doc_id or uuid.uuid4(),
            case_id=case_id,
            kind=kind,
            document_type=document_type,
            content_sha256=content_sha256,
            deid_text=deid_text,
            deid_version=deid_version,
            redaction_counts=redaction_counts,
            page_offsets=page_offsets,
            ocr_pages=ocr_pages,
            status=status,
            status_detail=status_detail,
            created_at=datetime.now(UTC),
        )
        self.documents[doc.id] = doc
        self._by_sha[key] = doc
        return doc

    def set_document_status(
        self,
        document_id: uuid.UUID,
        *,
        status: str,
        status_detail: str | None = None,
        document_type: str | None = None,
    ) -> SourceDocument:
        doc = self.documents[document_id]
        doc.status = status
        if status_detail is not None:
            doc.status_detail = status_detail
        if document_type is not None:
            doc.document_type = document_type
        return doc

    def add_proposals(self, proposals: list[ProposedEvent]) -> list[ProposedEvent]:
        for p in proposals:
            self.proposals[p.id] = p
        return proposals

    def list_proposals(
        self, case_id: uuid.UUID, *, status: str | None = None
    ) -> list[ProposedEvent]:
        out = [p for p in self.proposals.values() if p.case_id == case_id]
        if status is not None:
            out = [p for p in out if p.status == status]
        return out

    def get_document(self, document_id: uuid.UUID) -> SourceDocument | None:
        return self.documents.get(document_id)


@dataclass
class _FakeEvents:
    events: dict[uuid.UUID, CaseEvent] = field(default_factory=dict)

    def list_events(self, case_id: uuid.UUID) -> list[CaseEvent]:
        return [e for e in self.events.values() if e.case_id == case_id]


class _BoomModel(FakeChatModel):
    def generate(self, messages, params=None, tools=None):  # noqa: ANN001
        raise LLMClientError("no route")

    def parse(self, messages, schema, tools=None):  # noqa: ANN001
        raise LLMClientError("no route")


def test_offline_text_report_with_fake_models():
    body = (DEID / "pathology_00.txt").read_text(encoding="utf-8")
    planted = tuple(
        line.split(":", 1)[1].strip()
        for line in body.splitlines()
        if "Name:" in line or "UHID:" in line
    )
    data = body.encode("utf-8")
    case_id = uuid.uuid4()
    fake_intake = _FakeIntake()
    fake_events = _FakeEvents()

    classify = FakeChatModel(
        [_classify_script("pathology")],
        capabilities=Capabilities(json_schema=True),
    )
    extract = FakeChatModel(
        [
            _extract_script(
                [
                    {
                        "event_type": "BIOMARKER_MEASURED",
                        "occurred_at": None,
                        "fields": {
                            "name": {
                                "value": "HER2",
                                "confidence": 0.95,
                                "quote": "HER2: 1+",
                            },
                            "value": {
                                "value": "1+",
                                "confidence": 0.95,
                                "quote": "HER2: 1+",
                            },
                        },
                    }
                ]
            )
        ],
        capabilities=Capabilities(json_schema=True),
    )

    outcome = ingest_document(
        session=object(),  # unused with injected repos
        case_id=case_id,
        data=data,
        media_type="text/plain",
        known_identifiers=planted,
        reference_date=date(2024, 6, 15),
        models=IngestModels(text=extract, classify=classify),
        options=IngestOptions(vision="never"),
        intake=fake_intake,
        events=fake_events,
    )
    assert outcome.status == "processed"
    doc = fake_intake.get_document(outcome.document_id)
    assert doc is not None
    assert doc.deid_text is not None
    _assert_no_phi_in_blob(
        json.dumps(
            {"deid": doc.deid_text, "props": [p.payload for p in fake_intake.proposals.values()]}
        ),
        planted,
    )


def test_offline_digital_pdf_route():
    pdf = _minimal_text_pdf("ER positive. HER2 negative. No identifiers present.")
    outcome = ingest_document(
        session=object(),
        case_id=uuid.uuid4(),
        data=pdf,
        intake=_FakeIntake(),
        events=_FakeEvents(),
        models=IngestModels(
            classify=FakeChatModel(
                [_classify_script("pathology")],
                capabilities=Capabilities(json_schema=True),
            ),
            text=FakeChatModel(
                [_extract_script([])],
                capabilities=Capabilities(json_schema=True),
            ),
        ),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"


def test_offline_structured_ngs_json_route():
    data = (STRUCTURED / "ngs_generic.json").read_bytes()
    intake = _FakeIntake()
    outcome = ingest_document(
        session=object(),
        case_id=uuid.uuid4(),
        data=data,
        intake=intake,
        events=_FakeEvents(),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"
    doc = intake.get_document(outcome.document_id)
    assert doc is not None
    assert doc.kind == "ngs_json"


def test_offline_fhir_bundle_route():
    data = (STRUCTURED / "fhir_bundle.json").read_bytes()
    intake = _FakeIntake()
    outcome = ingest_document(
        session=object(),
        case_id=uuid.uuid4(),
        data=data,
        intake=intake,
        events=_FakeEvents(),
        models=IngestModels(
            classify=FakeChatModel(
                [_classify_script("pathology")],
                capabilities=Capabilities(json_schema=True),
            ),
            text=FakeChatModel(
                [_extract_script([])],
                capabilities=Capabilities(json_schema=True),
            ),
        ),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"
    doc = intake.get_document(outcome.document_id)
    assert doc is not None
    assert doc.kind == "fhir"


def test_offline_structured_vcf_route():
    data = (STRUCTURED / "snpeff_tp53.vcf").read_bytes()
    case_id = uuid.uuid4()
    fake_intake = _FakeIntake()
    outcome = ingest_document(
        session=object(),
        case_id=case_id,
        data=data,
        intake=fake_intake,
        events=_FakeEvents(),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"
    doc = fake_intake.get_document(outcome.document_id)
    assert doc is not None
    assert doc.kind == "vcf"
    assert doc.deid_text is None
    assert outcome.proposal_ids


def test_offline_blocked_deid():
    text = "Clinical note only. Callback on 9812345678 for scheduling.\n"
    intake = _FakeIntake()
    deid._TEST_PATTERN_SKIP.add("PHONE")
    try:
        outcome = ingest_document(
            session=object(),
            case_id=uuid.uuid4(),
            data=text.encode(),
            media_type="text/plain",
            models=IngestModels(text=FakeChatModel([]), classify=FakeChatModel([])),
            intake=intake,
            events=_FakeEvents(),
            options=IngestOptions(vision="never"),
        )
    finally:
        deid._TEST_PATTERN_SKIP.discard("PHONE")
    assert outcome.status == "blocked"
    doc = intake.get_document(outcome.document_id)
    assert doc is not None
    assert doc.deid_text is None
    assert outcome.proposal_ids == ()


def test_offline_model_unavailable_keeps_document():
    body = "Synthetic onc note. ER positive. ECOG 1.\n"
    outcome = ingest_document(
        session=object(),
        case_id=uuid.uuid4(),
        data=body.encode(),
        media_type="text/plain",
        models=IngestModels(
            text=_BoomModel([]),
            classify=FakeChatModel(
                [_classify_script("clinical_note")],
                capabilities=Capabilities(json_schema=True),
            ),
        ),
        intake=_FakeIntake(),
        events=_FakeEvents(),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"
    assert outcome.counts.get("model_unavailable:extract_text") == 1


def test_offline_convert_error_failed():
    outcome = ingest_document(
        session=object(),
        case_id=uuid.uuid4(),
        data=b"\x00\xffbinary",
        intake=_FakeIntake(),
        events=_FakeEvents(),
    )
    assert outcome.status == "failed"


def test_offline_idempotent_reingest():
    body = (STRUCTURED / "lab_indian_hl.csv").read_text(encoding="utf-8")
    data = body.encode()
    case_id = uuid.uuid4()
    intake = _FakeIntake()
    first = ingest_document(
        session=object(),
        case_id=case_id,
        data=data,
        intake=intake,
        events=_FakeEvents(),
        options=IngestOptions(vision="never"),
    )
    n_props = len(intake.proposals)
    second = ingest_document(
        session=object(),
        case_id=case_id,
        data=data,
        intake=intake,
        events=_FakeEvents(),
        options=IngestOptions(vision="never"),
    )
    assert second.idempotent_replay
    assert first.document_id == second.document_id
    assert len(intake.proposals) == n_props


@pytest.fixture
def pg_session():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    Base.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session
        db_session.rollback()
    Base.metadata.drop_all(engine)


@pytest.mark.integration
def test_integration_lab_csv_and_no_phi(pg_session):
    data = (STRUCTURED / "lab_indian_hl.csv").read_text(encoding="utf-8").encode()
    store = CaseStore(pg_session)
    intake = IntakeStore(pg_session, store)
    case = store.create_case(label="Pipeline", cancer_type="NSCLC")
    outcome = ingest_document(
        pg_session,
        case.id,
        data,
        models=IngestModels(
            text=FakeChatModel([], capabilities=Capabilities(json_schema=True)),
            classify=FakeChatModel([], capabilities=Capabilities(json_schema=True)),
        ),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"
    doc = intake.get_document(outcome.document_id)
    blob = json.dumps(
        {
            "deid": doc.deid_text,
            "detail": doc.status_detail,
            "proposals": [
                {
                    "payload": p.payload,
                    "evidence": p.evidence_spans,
                }
                for p in intake.list_proposals(case.id)
            ],
        }
    )
    _assert_no_phi_in_blob(blob)


@pytest.mark.integration
def test_integration_fhir_bundle(pg_session):
    bundle = json.loads((STRUCTURED / "fhir_bundle.json").read_text(encoding="utf-8"))
    data = json.dumps(bundle).encode()
    store = CaseStore(pg_session)
    case = store.create_case(label="FHIR", cancer_type="breast")
    outcome = ingest_document(
        pg_session,
        case.id,
        data,
        models=IngestModels(
            classify=FakeChatModel(
                [_classify_script("pathology")],
                capabilities=Capabilities(json_schema=True),
            ),
            text=FakeChatModel(
                [_extract_script([])],
                capabilities=Capabilities(json_schema=True),
            ),
        ),
        options=IngestOptions(vision="never"),
    )
    assert outcome.status == "processed"
    assert outcome.proposal_ids


@pytest.mark.integration
def test_integration_idempotent(pg_session):
    data = (STRUCTURED / "ngs_generic.json").read_bytes()
    store = CaseStore(pg_session)
    intake = IntakeStore(pg_session, store)
    case = store.create_case(label="Idem", cancer_type="NSCLC")
    first = ingest_document(pg_session, case.id, data, options=IngestOptions(vision="never"))
    second = ingest_document(pg_session, case.id, data, options=IngestOptions(vision="never"))
    assert second.idempotent_replay
    assert first.document_id == second.document_id
    assert len(intake.list_documents(case.id)) == 1


def _report_png(lines: list[str]) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    font_path = "/System/Library/Fonts/Supplemental/Arial.ttf"
    try:
        font = ImageFont.truetype(font_path, 34)
    except OSError:
        font = ImageFont.load_default(size=34)
    canvas = Image.new("RGB", (1400, 90 + 70 * len(lines)), "white")
    draw = ImageDraw.Draw(canvas)
    for i, line in enumerate(lines):
        draw.text((40, 40 + 70 * i), line, fill="black", font=font)
    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="needs tesseract for OCR and re-OCR checks"
)
def test_offline_scanned_image_masks_identifiers_before_vision():
    from secondlook.ingest.convert.ocr import ocr_png_bytes

    name, uhid = "Meera Krishnan", "KMH778812"
    png = _report_png(
        [
            "KASTURBA SYNTHETIC HOSPITAL",
            f"Patient Name: {name}",
            f"UHID: {uhid}",
            "Specimen: Core biopsy, left breast",
            "ER: Positive (90%)",
            "HER2: 3+ by IHC",
        ]
    )
    seen_images: list[bytes] = []

    def vision_script(messages, params, tools):
        for msg in messages:
            seen_images.extend(img.data for img in msg.images)
            assert name not in msg.content and uhid not in msg.content
        payload = {
            "events": [
                {
                    "event_type": "BIOMARKER_MEASURED",
                    "occurred_at": None,
                    "fields": {
                        "name": {"value": "HER2", "confidence": 0.9, "quote": "HER2: 3+"},
                        "value": {"value": "3+", "confidence": 0.9, "quote": "HER2: 3+"},
                    },
                }
            ]
        }
        return ModelResponse(text=json.dumps(payload), parsed_json=payload)

    vision = FakeChatModel(
        [vision_script], capabilities=Capabilities(json_schema=True, vision=True)
    )
    text_model = FakeChatModel([_extract_script([])], capabilities=Capabilities(json_schema=True))
    classify_model = FakeChatModel(
        [_classify_script("pathology")], capabilities=Capabilities(json_schema=True)
    )
    fake_intake, fake_events = _FakeIntake(), _FakeEvents()
    outcome = ingest_document(
        session=object(),
        case_id=uuid.uuid4(),
        data=png,
        media_type="image/png",
        models=IngestModels(text=text_model, vision=vision, classify=classify_model),
        options=IngestOptions(vision="always"),
        intake=fake_intake,
        events=fake_events,
    )
    assert outcome.status == "processed"
    assert seen_images, "the masked page should have been sent to the vision model"
    for image in seen_images:
        reread, _words, _conf = ocr_png_bytes(image, timeout_sec=60)
        assert name.split()[0] not in reread and uhid not in reread

    doc = fake_intake.get_document(outcome.document_id)
    assert name not in doc.deid_text and uhid not in doc.deid_text
    # stored page offsets index the stored (de-identified) text
    first = doc.page_offsets[0]
    assert first["end"] == len(doc.deid_text)
    her2 = [p for p in fake_intake.proposals.values() if p.payload.get("name") == "HER2"]
    assert her2 and her2[0].evidence_spans["value"]["verified"] is True
    assert "box" in her2[0].evidence_spans["value"]
