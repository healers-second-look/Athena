"""General questions: PubMed abstracts in, a cited summary out, no patient data anywhere."""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from secondlook.api.app import create_app
from secondlook.api.principal import get_staff_store
from secondlook.api.routes import research as research_routes
from secondlook.llm.testing import FakeChatModel
from secondlook.llm.types import ModelResponse
from secondlook.research.summarise import answer_general_question, parse_claims


def R(text):
    return ModelResponse(text=text)


PAPERS = [
    {
        "pmid": "111",
        "title": "Osimertinib in EGFR NSCLC",
        "journal": "J Onc",
        "year": 2024,
        "pub_type": ["Review"],
        "abstract": "Osimertinib improved survival in EGFR-mutant NSCLC.",
    },
    {
        "pmid": "222",
        "title": "Resistance to osimertinib",
        "journal": "Lancet",
        "year": 2023,
        "pub_type": [],
        "abstract": "C797S emerges after osimertinib.",
    },
]


def _search(query, k):
    return PAPERS


def test_parse_claims_keeps_cited_and_drops_uncited_or_unknown():
    text = (
        "Osimertinib improves survival in EGFR NSCLC [1]. This sentence has no citation at all. "
        "Resistance mutations such as C797S are described [2][1]. A made up claim [7]."
    )
    kept, dropped = parse_claims(text, 2)
    assert [(t, n) for t, n in kept] == [
        ("Osimertinib improves survival in EGFR NSCLC.", [1]),
        ("Resistance mutations such as C797S are described.", [1, 2]),
    ]
    assert {d["reason"] for d in dropped} == {"uncited", "unknown_citation"}


def test_answer_builds_sources_and_links():
    model = FakeChatModel(
        [
            R("osimertinib AND EGFR"),
            R(
                "Osimertinib improves survival in EGFR-mutant NSCLC [1]. "
                "C797S is a resistance mutation [2]."
            ),
        ]
    )
    answer = answer_general_question(model, "role of osimertinib?", search=_search)
    assert answer.refusal is None and len(answer.claims) == 2
    assert answer.claims[0].source_ids == ("pubmed:111",)
    assert answer.sources["pubmed:222"]["citation_url"].endswith("/222/")
    assert answer.query == "osimertinib AND EGFR"


def test_model_saying_not_enough_gives_refusal():
    model = FakeChatModel([R("q terms here"), R("NOT_ENOUGH_EVIDENCE")])
    answer = answer_general_question(model, "unrelated?", search=_search)
    assert answer.refusal == "not_answered_by_papers" and not answer.claims


def test_all_sentences_uncited_gives_refusal_not_text():
    model = FakeChatModel([R("q terms here"), R("It works well. It is safe.")])
    answer = answer_general_question(model, "is it safe?", search=_search)
    assert answer.refusal == "not_answered_by_papers" and not answer.claims


def test_no_papers_refuses_without_calling_summary_model():
    model = FakeChatModel([R("q terms here")])
    answer = answer_general_question(model, "nothing exists", search=lambda q, k: [])
    assert answer.refusal == "no_papers"


def _client(monkeypatch, model):
    monkeypatch.setenv("ATHENA_API_KEY", "k")
    monkeypatch.delenv("ATHENA_API_AUTH_DISABLED", raising=False)
    app = create_app()
    store = MagicMock()
    app.dependency_overrides[get_staff_store] = lambda: store
    app.dependency_overrides[research_routes.get_research_model] = lambda: model
    app.dependency_overrides[research_routes.get_search] = lambda: _search
    return TestClient(app), store


def test_route_returns_cited_summary_and_audits_without_question_text(monkeypatch):
    model = FakeChatModel([R("osimertinib AND EGFR"), R("Osimertinib improves survival [1].")])
    client, store = _client(monkeypatch, model)
    resp = client.post(
        "/api/research/ask",
        json={"question": "What is osimertinib used for?"},
        headers={"X-Athena-Api-Key": "k"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["turn"]["claims"][0]["source_ids"] == ["pubmed:111"]
    assert "not verified evidence" in body["note"]
    detail = store.append_audit.call_args.kwargs["detail"]
    assert "osimertinib" not in str(detail).lower()


def test_route_masks_phone_numbers_before_the_model_sees_the_question(monkeypatch):
    model = FakeChatModel([R("osimertinib AND EGFR"), R("Osimertinib is used [1].")])
    client, _ = _client(monkeypatch, model)
    resp = client.post(
        "/api/research/ask",
        json={"question": "Patient phone 9876543210, what is osimertinib used for?"},
        headers={"X-Athena-Api-Key": "k"},
    )
    assert resp.status_code in (200, 422)
    assert "9876543210" not in str(model.calls)


def test_route_requires_auth(monkeypatch):
    client, _ = _client(monkeypatch, FakeChatModel([]))
    assert client.post("/api/research/ask", json={"question": "what is HER2-low?"}).status_code in (
        401,
        403,
    )
