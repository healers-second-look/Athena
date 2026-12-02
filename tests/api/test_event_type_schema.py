"""GET /api/schema/event-types mirrors case/payloads EVENT_TYPE_SPECS."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from secondlook.api.app import create_app
from secondlook.case.models import EVENT_TYPES
from secondlook.case.payloads import FIELD_SPECS


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ATHENA_API_AUTH_DISABLED", "true")
    return TestClient(create_app())


def test_event_type_schema_lists_all_types(client):
    res = client.get("/api/schema/event-types")
    assert res.status_code == 200
    body = res.json()
    types = {row["event_type"] for row in body}
    assert types == set(EVENT_TYPES)
    for row in body:
        spec = FIELD_SPECS[row["event_type"]]
        assert row["label_key"] == spec["label_key"]
        assert len(row["fields"]) == len(spec["fields"])
        vaf = next((f for f in row["fields"] if f["name"] == "vaf"), None)
        if vaf:
            assert vaf["max"] == 1
