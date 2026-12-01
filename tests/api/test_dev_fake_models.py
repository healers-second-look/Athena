"""Guard and behaviour for ATHENA_DEV_FAKE_MODELS."""

from __future__ import annotations

import pytest

from secondlook.api import dev_fake_models


def test_dev_fake_refuses_without_loopback(monkeypatch):
    monkeypatch.setenv(dev_fake_models.ENV_FLAG, "1")
    monkeypatch.delenv("ATHENA_API_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("ATHENA_API_HOST", "0.0.0.0")
    with pytest.raises(RuntimeError, match="loopback"):
        dev_fake_models.configure_dev_fake_models()


def test_dev_fake_refuses_with_auth_disabled(monkeypatch):
    monkeypatch.setenv(dev_fake_models.ENV_FLAG, "1")
    monkeypatch.setenv("ATHENA_API_AUTH_DISABLED", "true")
    monkeypatch.setenv("ATHENA_API_HOST", "127.0.0.1")
    with pytest.raises(RuntimeError, match="authentication"):
        dev_fake_models.configure_dev_fake_models()


def test_dev_fake_parses_biomarker_and_ecog():
    proposals = [
        {
            "id": "p-her2",
            "event_type": "BIOMARKER_MEASURED",
            "fields": {"name": "HER2", "value": "3+"},
        },
        {
            "id": "p-ecog",
            "event_type": "PERFORMANCE_STATUS",
            "fields": {"scale": "ECOG", "value": 2},
        },
    ]
    raw = dev_fake_models.dev_parse_review_instruction(
        "HER2 is two plus and ECOG was one", proposals
    )
    assert any(e["proposal_id"] == "p-her2" for e in raw["edits"])
    assert any(e["proposal_id"] == "p-ecog" for e in raw["edits"])


def test_dev_fake_speech_uses_header():
    dev_fake_models.dev_transcript_header.set("custom phrase")
    try:
        out = dev_fake_models.DevFakeSpeechModel().transcribe(b"x", media_type="audio/wav")
        assert out.text == "custom phrase"
    finally:
        dev_fake_models.dev_transcript_header.set(None)


def test_configure_noop_when_unset(monkeypatch):
    monkeypatch.delenv(dev_fake_models.ENV_FLAG, raising=False)
    dev_fake_models.configure_dev_fake_models()


def test_dev_scripted_agent_refusal():
    out = dev_fake_models.dev_scripted_agent_result("What about ZZFAKE1?")
    assert out.refusal == "no_verified_evidence"


def test_dev_scripted_agent_cites_pik3ca():
    out = dev_fake_models.dev_scripted_agent_result("Options after palbociclib for PIK3CA E542K?")
    assert out.claims
    assert "civic:310" in out.claims[0].source_ids
    assert "civic:310" in out.sources


def test_dev_scripted_agent_dropped():
    out = dev_fake_models.dev_scripted_agent_result("Please drop one claim for the UI test")
    assert len(out.claims) == 1
    assert len(out.dropped_claims) == 1
