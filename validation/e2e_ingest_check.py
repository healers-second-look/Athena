"""End-to-end check of patient-data ingestion through the real API.

Usage: ATHENA_DATABASE_URL=<migrated test db> PYTHONPATH=src python validation/e2e_ingest_check.py .
Needs tesseract, ffmpeg, macOS `say`, and FalkorDB with a scratch graph named harness_check.

Fresh Postgres DB (migrated with alembic), FalkorDB scratch graph harness_check,
scripted fake chat/vision/speech models (no real model available here).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1])
CORPUS = ROOT / "tests/ingest/fixtures/corpus"
STRUCT = ROOT / "tests/ingest/fixtures/structured"

os.environ["ATHENA_API_KEY"] = "e2e-key"
os.environ["ATHENA_PATIENT_PROJECTION"] = "1"
os.environ["FALKORDB_HOST"] = "localhost"
os.environ["FALKORDB_GRAPH_NAME"] = "harness_check"

from fastapi.testclient import TestClient  # noqa: E402

from secondlook.api import deps  # noqa: E402
from secondlook.api.app import create_app  # noqa: E402
from secondlook.api.routes import intake as intake_routes  # noqa: E402
from secondlook.ingest.pipeline import IngestModels  # noqa: E402
from secondlook.llm.speech import Transcript  # noqa: E402
from secondlook.llm.testing import FakeChatModel, FakeSpeechModel  # noqa: E402
from secondlook.llm.types import Capabilities, ModelResponse  # noqa: E402

H = {"X-Athena-Api-Key": "e2e-key"}
sent_texts: list[str] = []
sent_images: list[bytes] = []
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def _resp(payload: dict) -> ModelResponse:
    return ModelResponse(text=json.dumps(payload), parsed_json=payload)


def classify_fn(messages, params, tools):
    for m in messages:
        sent_texts.append(m.content)
    return _resp({"document_type": "pathology"})


def text_extract_fn(messages, params, tools):
    """Pretends to be a model: finds the HER2 line in the de-identified text it
    was sent and quotes it verbatim."""
    body = "\n".join(m.content for m in messages)
    sent_texts.append(body)
    events = []
    m = re.search(r"HER2:\s*(\d\+)[^\n]*", body)
    if m:
        quote = m.group(0).strip()
        events.append(
            {
                "event_type": "BIOMARKER_MEASURED",
                "occurred_at": "2024-06-10",
                "fields": {
                    "name": {"value": "HER2", "confidence": 0.95, "quote": quote},
                    "value": {"value": m.group(1), "confidence": 0.95, "quote": quote},
                },
            }
        )
    return _resp({"events": events})


def vision_fn(messages, params, tools):
    """Reads (pretends to) the page image and reports HER2 as 3+, disagreeing
    with the text extraction, to exercise conflict detection."""
    for m in messages:
        sent_texts.append(m.content)
        sent_images.extend(img.data for img in m.images)
    return _resp(
        {
            "events": [
                {
                    "event_type": "BIOMARKER_MEASURED",
                    "occurred_at": "2024-06-10",
                    "fields": {
                        "name": {
                            "value": "HER2",
                            "confidence": 0.8,
                            "quote": "HER2: 1+",
                            "page": 1,
                        },
                        "value": {"value": "3+", "confidence": 0.8, "quote": "HER2: 1+", "page": 1},
                    },
                }
            ]
        }
    )


def models() -> IngestModels:
    json_caps = Capabilities(json_schema=True)
    return IngestModels(
        text=FakeChatModel([text_extract_fn] * 20, capabilities=json_caps),
        vision=FakeChatModel(
            [vision_fn] * 20, capabilities=Capabilities(json_schema=True, vision=True)
        ),
        classify=FakeChatModel([classify_fn] * 20, capabilities=json_caps),
    )


def main() -> None:
    app = create_app()
    app.dependency_overrides[intake_routes._ingest_models] = models
    client = TestClient(app)

    case = client.post(
        "/api/cases", json={"label": "E2E synthetic", "cancer_type": "Breast cancer"}, headers=H
    )
    assert case.status_code in (200, 201), case.text
    cid = case.json()["id"]

    gold = yaml.safe_load((CORPUS / "pathology_00.yaml").read_text())
    planted = [p["value"] for p in gold["planted_identifiers"]]

    # 1. scanned pathology report (OCR + text extraction + masked vision)
    scanned = (CORPUS / "pathology_00_scanned.jpg").read_bytes()
    r = client.post(
        f"/api/cases/{cid}/documents",
        files={"file": ("path.jpg", scanned, "image/jpeg")},
        data={"vision": "always"},
        headers=H,
    )
    check(
        "scanned upload accepted", r.status_code == 200, f"{r.status_code} {r.json().get('status')}"
    )
    doc_id = r.json()["id"]
    detail = client.get(f"/api/documents/{doc_id}", headers=H).json()
    stored = detail.get("deid_text") or ""
    leaked = [p for p in planted if p in stored]
    check("stored text has no planted identifier", not leaked and bool(stored), f"leaked={leaked}")
    check(
        "redaction counts recorded",
        bool(detail.get("redaction_counts")),
        json.dumps(detail.get("redaction_counts")),
    )

    # 2. VCF, lab CSV, FHIR bundle
    for name, path, mt in [
        ("vcf", STRUCT / "snpeff_tp53.vcf", "text/plain"),
        ("lab csv", STRUCT / "lab_indian_hl.csv", "text/csv"),
        ("fhir", STRUCT / "fhir_bundle.json", "application/json"),
    ]:
        rr = client.post(
            f"/api/cases/{cid}/documents",
            files={"file": (path.name, path.read_bytes(), mt)},
            headers=H,
        )
        body = rr.json()
        check(
            f"{name} upload → proposals",
            rr.status_code == 200 and bool(body.get("proposal_counts")),
            f"{body.get('kind')} {body.get('proposal_counts')}",
        )

    # 3. the text version of the same report → duplicates of pending proposals
    rr = client.post(
        f"/api/cases/{cid}/documents",
        files={"file": ("path.txt", (CORPUS / "pathology_00.txt").read_bytes(), "text/plain")},
        headers=H,
    )
    check(
        "text version upload", rr.status_code == 200, json.dumps(rr.json().get("proposal_counts"))
    )

    props = client.get(f"/api/cases/{cid}/proposals", headers=H).json()
    her2 = [
        p
        for p in props
        if p["event_type"] == "BIOMARKER_MEASURED" and p["payload"].get("name") == "HER2"
    ]
    check("HER2 proposals extracted", bool(her2), f"{len(her2)} HER2 proposals")
    verified = [p for p in her2 if p["evidence_spans"].get("value", {}).get("verified")]
    check("a HER2 value carries a verified evidence span", bool(verified))
    check(
        "text/vision disagreement flagged as conflict",
        any(p.get("conflict") for p in her2),
        json.dumps([p.get("conflict") for p in her2])[:200],
    )
    dups = [p for p in props if p["status"] == "duplicate"]
    check("re-uploaded facts marked duplicate", bool(dups), f"{len(dups)} duplicates")
    all_blob = json.dumps(props)
    check("no planted identifier in any proposal", not [p for p in planted if p in all_blob])

    # 4. nothing sent to a model contains an identifier; masked images re-OCR clean
    sent_blob = "\n".join(sent_texts)
    check("no planted identifier in any model message", not [p for p in planted if p in sent_blob])
    check(
        "vision model received masked page images", bool(sent_images), f"{len(sent_images)} images"
    )
    from secondlook.ingest.convert.ocr import ocr_png_bytes

    reread = "\n".join(ocr_png_bytes(img, timeout_sec=60)[0] for img in sent_images)
    name_parts = [w for p in planted[:1] for w in p.split()]
    check(
        "re-OCR of sent images finds no name/UHID",
        not [t for t in [*name_parts, "UHD248716"] if t in reread],
    )

    # 5. typed correction: "HER2 is 2+" on the verified text proposal → interpret → apply
    text_her2 = [
        p for p in verified if p["extractor"] in ("llm_text", "merged") and p["status"] == "pending"
    ]
    check(
        "text-extracted HER2 proposal is pending with a date",
        bool(text_her2) and bool(text_her2[0].get("occurred_on")),
    )
    target = text_her2[0]
    plan_payload = {
        "edits": [{"proposal_id": target["id"], "field": "value", "new_value": "two plus"}],
        "accept": [],
        "reject": [],
        "new": [],
        "unclear": None,
    }
    app.dependency_overrides[deps.get_review_edit_model] = lambda: FakeChatModel(
        [lambda *a, **k: _resp(plan_payload)] * 5, capabilities=Capabilities(json_schema=True)
    )
    interp = client.post(
        f"/api/cases/{cid}/review/interpret",
        json={
            "instruction": "HER2 is two plus",
            "proposal_ids": [target["id"]],
            "input_mode": "typed",
        },
        headers=H,
    )
    plan = interp.json().get("plan", {})
    check(
        "typed instruction interpreted to before/after",
        interp.status_code == 200 and plan.get("edits") and plan["edits"][0]["after"] == "2+",
        json.dumps(plan.get("edits")),
    )
    ap = client.post(
        f"/api/cases/{cid}/review/apply", json={"plan": plan, "input_mode": "typed"}, headers=H
    )
    check("typed correction applied", ap.status_code == 200, ap.text[:200])

    # 6. voice: synthetic clip from macOS `say` → transcribe (ffmpeg transcode) → interpret → apply
    with tempfile.TemporaryDirectory() as tmp:
        aiff = Path(tmp) / "v.aiff"
        m4a = Path(tmp) / "v.m4a"
        subprocess.run(["say", "-o", str(aiff), "E C O G is one"], check=True)
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(aiff), str(m4a)], check=True
        )
        audio = m4a.read_bytes()
    speech = FakeSpeechModel([Transcript(text="ECOG is one", duration_s=1.2)])
    app.dependency_overrides[deps.get_speech_model_for_task] = lambda: speech
    tr = client.post(
        f"/api/cases/{cid}/review/transcribe",
        files={"file": ("v.m4a", audio, "audio/mp4")},
        headers=H,
    )
    check("voice clip transcribed (via ffmpeg transcoding)", tr.status_code == 200, tr.text[:120])
    check(
        "speech model got 16 kHz mono wav",
        bool(speech.calls) and speech.calls[0].get("media_type") == "audio/wav",
        json.dumps(
            {k: v for k, v in (speech.calls[0] if speech.calls else {}).items() if k != "sha256"}
        ),
    )
    ecog = [
        p
        for p in client.get(f"/api/cases/{cid}/proposals", headers=H).json()
        if p["event_type"] == "PERFORMANCE_STATUS" and p["status"] in ("pending", "edited")
    ]
    if ecog:
        voice_plan = {
            "edits": [{"proposal_id": ecog[0]["id"], "field": "value", "new_value": "one"}],
            "accept": [ecog[0]["id"]],
            "reject": [],
            "new": [],
            "unclear": None,
        }
        app.dependency_overrides[deps.get_review_edit_model] = lambda: FakeChatModel(
            [lambda *a, **k: _resp(voice_plan)] * 5, capabilities=Capabilities(json_schema=True)
        )
        vi = client.post(
            f"/api/cases/{cid}/review/interpret",
            json={
                "instruction": tr.json()["text"],
                "proposal_ids": [ecog[0]["id"]],
                "input_mode": "voice",
            },
            headers=H,
        )
        vplan = vi.json().get("plan", {})
        va = client.post(
            f"/api/cases/{cid}/review/apply", json={"plan": vplan, "input_mode": "voice"}, headers=H
        )
        check(
            "voice correction + accept applied",
            va.status_code == 200 and all(x["status"] == "ok" for x in va.json()["results"]),
            va.text[:300],
        )
    else:
        check("ECOG proposal available for voice test", False, "no PERFORMANCE_STATUS proposal")

    # 7. accept the corrected HER2 proposal → event, change set, timeline, projection
    acc = client.post(f"/api/proposals/{target['id']}/accept", json={}, headers=H)
    check("accept creates an event and returns changes", acc.status_code == 200, acc.text[:200])
    summary = client.get(f"/api/cases/{cid}", headers=H).json()
    check(
        "case summary shows the accepted facts",
        "2+" in json.dumps(summary) and "ECOG" in json.dumps(summary),
    )

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from secondlook.agent.tools import ToolContext, execute, tool_by_name
    from secondlook.case.store import CaseStore

    engine = create_engine(os.environ["ATHENA_DATABASE_URL"])
    with Session(engine) as s:
        store = CaseStore(s)
        tool = tool_by_name("case_timeline")
        res = execute(tool, {"case_id": cid}, ToolContext(case_store=store))
        tl = json.dumps(res.content)
        check(
            "agent case_timeline sees accepted events",
            res.error is None and "PERFORMANCE_STATUS" in tl and "BIOMARKER_MEASURED" in tl,
            (res.error or "")[:120],
        )
        check("no planted identifier in timeline", not [p for p in planted if p in tl])

    from secondlook.tier1.graph_connection import connect_graph

    g = connect_graph("harness_check")
    rows = g.query(
        "MATCH (c {case_id: $cid})-[r]->(n) RETURN type(r), labels(n)[0]", {"cid": cid}
    ).result_set
    check("patient subgraph written to harness_check", bool(rows), json.dumps(rows)[:200])

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
