#!/usr/bin/env python3
"""End-to-end doctor workspace flow against a running API.

Requires env: ATHENA_E2E_BASE_URL, ATHENA_E2E_EMAIL, ATHENA_E2E_PASSWORD.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "case_breast01"
UPLOADS = (
    ("02_ngs_variants.vcf", "application/octet-stream"),
    ("03_lab_report.csv", "text/csv"),
)


def _env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise SystemExit(f"missing required env var {name}")
    return val


@dataclass
class StepResult:
    name: str
    ok: bool
    detail: str = ""
    ms: float = 0.0


@dataclass
class RunLog:
    steps: list[StepResult] = field(default_factory=list)

    def record(self, name: str, ok: bool, detail: str = "", started: float | None = None) -> None:
        ms = (time.perf_counter() - started) * 1000 if started is not None else 0.0
        self.steps.append(StepResult(name=name, ok=ok, detail=detail, ms=ms))
        mark = "PASS" if ok else "FAIL"
        print(f"{mark}\t{name}\t{ms:7.0f} ms\t{detail}")

    def print_table(self) -> None:
        print("\n--- step table ---")
        print(f"{'status':<6} {'step':<32} {'ms':>8}  detail")
        for s in self.steps:
            mark = "PASS" if s.ok else "FAIL"
            print(f"{mark:<6} {s.name:<32} {s.ms:8.0f}  {s.detail[:120]}")


def _csrf_headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def run() -> int:
    base = _env("ATHENA_E2E_BASE_URL").rstrip("/")
    email = _env("ATHENA_E2E_EMAIL")
    password = _env("ATHENA_E2E_PASSWORD")
    log = RunLog()

    client = httpx.Client(base_url=base, timeout=600.0, follow_redirects=True)
    csrf = ""

    t0 = time.perf_counter()
    try:
        r = client.post("/api/auth/login", json={"email": email, "password": password})
        log.record("sign in", r.status_code == 200, r.text[:80] if r.status_code != 200 else "", t0)
        if r.status_code != 200:
            return 1
        data = r.json()
        csrf = data.get("csrf_token", "")

        t0 = time.perf_counter()
        cr = client.post(
            "/api/cases",
            json={
                "label": "E2E workspace",
                "cancer_type": "breast cancer",
                "stage": "IIIA",
                "age_years": 52,
            },
            headers=_csrf_headers(csrf),
        )
        case_id = cr.json().get("id", "") if cr.status_code == 200 else ""
        log.record("create case", cr.status_code == 200 and bool(case_id), case_id, t0)
        if not case_id:
            return 1

        for fname, mime in UPLOADS:
            path = DEMO / fname
            t0 = time.perf_counter()
            with path.open("rb") as fh:
                ur = client.post(
                    f"/api/cases/{case_id}/documents",
                    files={"file": (fname, fh, mime)},
                    headers=_csrf_headers(csrf),
                )
            log.record(
                f"upload {fname}", ur.status_code == 200, str(ur.json().get("status", ""))[:60], t0
            )

        deadline = time.time() + 120
        props: list[dict] = []
        while time.time() < deadline:
            pr = client.get(f"/api/cases/{case_id}/proposals", headers=_csrf_headers(csrf))
            if pr.status_code == 200:
                props = pr.json()
                if len(props) >= 3:
                    break
            time.sleep(2)
        t0 = time.perf_counter()
        log.record("list proposals", len(props) >= 3, f"{len(props)} proposals", t0)

        pending = [p for p in props if p.get("status") in ("pending", "edited")]
        if len(pending) < 3:
            log.record("proposal backlog", False, f"only {len(pending)} actionable")
            return 1

        structured = [p for p in pending if p.get("extractor") == "structured"]
        ordered = structured + [p for p in pending if p not in structured]
        accept_id = ordered[0]["id"]
        edit_id = ordered[1]["id"]
        reject_id = ordered[2]["id"]

        accept_body: dict = {}
        if not ordered[0].get("occurred_on"):
            accept_body["occurred_at"] = "2024-06-01T00:00:00Z"

        t0 = time.perf_counter()
        ar = client.post(
            f"/api/proposals/{accept_id}/accept",
            json=accept_body,
            headers=_csrf_headers(csrf),
        )
        detail = accept_id[:8] if ar.status_code == 200 else f"{ar.status_code} {ar.text[:80]}"
        log.record("accept proposal", ar.status_code == 200, detail, t0)

        edit_payload = pending[1].get("payload") or {}
        edit_field = next(iter(edit_payload), "value")
        edit_value = edit_payload.get(edit_field)
        t0 = time.perf_counter()
        er = client.post(
            f"/api/proposals/{edit_id}/edit",
            json={"fields": {edit_field: edit_value}, "input_mode": "direct"},
            headers=_csrf_headers(csrf),
        )
        log.record("edit proposal", er.status_code == 200, edit_id[:8], t0)

        t0 = time.perf_counter()
        rr = client.post(f"/api/proposals/{reject_id}/reject", json={}, headers=_csrf_headers(csrf))
        log.record("reject proposal", rr.status_code == 200, reject_id[:8], t0)

        remaining = [
            p
            for p in client.get(
                f"/api/cases/{case_id}/proposals", headers=_csrf_headers(csrf)
            ).json()
            if p.get("status") in ("pending", "edited")
        ]
        target = remaining[0] if remaining else None

        if target:
            t0 = time.perf_counter()
            ir = client.post(
                f"/api/cases/{case_id}/review/interpret",
                json={
                    "instruction": "note this row for physician review",
                    "proposal_ids": [target["id"]],
                    "input_mode": "typed",
                },
                headers=_csrf_headers(csrf),
            )
            if ir.status_code == 503:
                log.record("correction interpret", True, "skipped — model unavailable (503)", t0)
            elif ir.status_code == 200:
                plan = ir.json().get("plan")
                ap = client.post(
                    f"/api/cases/{case_id}/review/apply",
                    json={"plan": plan, "input_mode": "typed"},
                    headers=_csrf_headers(csrf),
                )
                log.record(
                    "correction apply",
                    ap.status_code == 200,
                    "applied" if ap.status_code == 200 else ap.text[:80],
                    t0,
                )
            else:
                log.record("correction interpret", False, ir.text[:120], t0)
        else:
            log.record("correction interpret", True, "skipped — no pending proposals", t0)

        t0 = time.perf_counter()
        ask = client.post(
            f"/api/cases/{case_id}/ask",
            json={"question": "What alterations were documented?"},
            headers=_csrf_headers(csrf),
        )
        if ask.status_code == 503:
            log.record("ask question", True, "skipped — model unavailable (503)", t0)
        else:
            log.record(
                "ask question",
                ask.status_code == 200,
                (
                    f"thread={ask.json().get('thread_id', '')[:8]}"
                    if ask.status_code == 200
                    else ask.text[:80]
                ),
                t0,
            )

        t0 = time.perf_counter()
        tr = client.get(f"/api/cases/{case_id}/trials", headers=_csrf_headers(csrf))
        log.record(
            "trials list", tr.status_code == 200, f"items={len(tr.json().get('items', []))}", t0
        )

        t0 = time.perf_counter()
        ov = client.get(f"/api/cases/{case_id}", headers=_csrf_headers(csrf))
        ch = client.get(f"/api/cases/{case_id}/changes?since=seen", headers=_csrf_headers(csrf))
        log.record(
            "overview + changes",
            ov.status_code == 200 and ch.status_code == 200,
            f"changes={len(ch.json().get('changes', []))}",
            t0,
        )

        t0 = time.perf_counter()
        lo = client.post("/api/auth/logout", json={}, headers=_csrf_headers(csrf))
        log.record("sign out", lo.status_code == 200, "", t0)

    finally:
        client.close()

    log.print_table()
    failed = [s for s in log.steps if not s.ok]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run())
