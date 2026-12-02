"""Trial linker: planning, writes, and scheduler integration."""

from __future__ import annotations

import pytest

from secondlook.tier1 import trial_linker
from secondlook.tier1.graph_schema import INVESTIGATES, RECRUITS_FOR, TARGETS_BIOMARKER
from secondlook.tier1.trial_linker import (
    LinkSummary,
    plan_links,
    run_link,
    write_links,
)

BREAST = {"name": "Breast Cancer", "doid": "1612"}
GENES = ["ESR1", "ERBB2", "PIK3CA", "ER"]
DRUGS = ["Palbociclib"]


def trial(**overrides):
    base = {
        "registry_id": "NCT00000001",
        "brief_title": "",
        "conditions": [],
        "eligibility_criteria": "",
        "interventions": [],
    }
    base.update(overrides)
    return base


SYNONYMS = {"1612": ["Breast Neoplasms", "breast carcinoma"]}


class TestPlanLinksDisease:
    def test_synonym_links_breast_neoplasms(self):
        links = plan_links(
            trial(conditions=["Breast Neoplasms"]),
            [BREAST],
            [],
            [],
            SYNONYMS,
        )
        assert len(links) == 1
        assert links[0].edge_type == RECRUITS_FOR
        assert links[0].target_key == "Breast Cancer"
        assert links[0].basis == "condition"

    def test_exact_name_links(self):
        links = plan_links(trial(conditions=["Breast Cancer"]), [BREAST], [], [], SYNONYMS)
        assert links[0].target_key == "Breast Cancer"

    def test_substring_does_not_link(self):
        links = plan_links(
            trial(conditions=["breast cancer survivors"]),
            [BREAST],
            [],
            [],
            SYNONYMS,
        )
        assert links == []


class TestPlanLinksGene:
    def test_inclusion_line_links_esr1(self):
        criteria = "Inclusion Criteria:\n* ESR1 mutation present\n"
        links = plan_links(
            trial(eligibility_criteria=criteria),
            [],
            GENES,
            [],
            {},
        )
        bio = [lnk for lnk in links if lnk.edge_type == TARGETS_BIOMARKER]
        assert len(bio) == 1
        assert bio[0].target_key == "ESR1"
        assert bio[0].basis == "inclusion_criteria"

    def test_exclusion_line_does_not_link(self):
        criteria = "Exclusion Criteria:\n* ESR1 mutation\n"
        links = plan_links(trial(eligibility_criteria=criteria), [], GENES, [], {})
        assert links == []

    def test_title_her2_alias_links_erbb2(self):
        links = plan_links(
            trial(brief_title="Study in HER2-positive patients"),
            [],
            GENES,
            [],
            {},
        )
        bio = [lnk for lnk in links if lnk.target_key == "ERBB2"]
        assert len(bio) == 1
        assert bio[0].basis == "title"

    def test_short_gene_ignored(self):
        criteria = "Inclusion Criteria:\n* ER positive\n"
        links = plan_links(trial(eligibility_criteria=criteria), [], GENES, [], {})
        assert all(lnk.target_key != "ER" for lnk in links)

    def test_no_subtoken_match_pik3ca(self):
        links = plan_links(
            trial(brief_title="PIK3CAX variant cohort"),
            [],
            GENES,
            [],
            {},
        )
        assert links == []


class TestPlanLinksDrug:
    def test_intervention_links_drug(self):
        links = plan_links(
            trial(interventions=["Palbociclib"]),
            [],
            [],
            DRUGS,
            {},
        )
        assert links[0].edge_type == INVESTIGATES
        assert links[0].target_key == "Palbociclib"

    def test_placebo_links_nothing(self):
        links = plan_links(trial(interventions=["Placebo"]), [], [], DRUGS, {})
        assert links == []


class FakeGraph:
    def __init__(self, trials=None, diseases=None, genes=None, drugs=None):
        self.trials = trials or []
        self.diseases = diseases or []
        self.genes = genes or []
        self.drugs = drugs or []
        self.queries: list[tuple[str, dict]] = []

    def query(self, cypher: str, params: dict | None = None):
        self.queries.append((cypher, params or {}))
        if "MATCH (t:Trial) RETURN" in cypher:
            rows = [
                (
                    t["registry_id"],
                    t.get("brief_title"),
                    t.get("conditions"),
                    t.get("eligibility_criteria"),
                    t.get("interventions"),
                )
                for t in self.trials
            ]
            return _Result(rows)
        if "MATCH (d:Disease)" in cypher:
            return _Result([(d["name"], d.get("doid")) for d in self.diseases])
        if "MATCH (g:Gene)" in cypher:
            return _Result([(g,) for g in self.genes])
        if "MATCH (d:Drug)" in cypher:
            return _Result([(d,) for d in self.drugs])
        return _Result([])


class _Result:
    def __init__(self, rows):
        self.result_set = rows


class TestWriteLinks:
    def test_merge_queries_match_both_endpoints(self):
        graph = FakeGraph()
        links = plan_links(
            trial(conditions=["Breast Cancer"]),
            [BREAST],
            [],
            [],
            SYNONYMS,
        )
        write_links(graph, links)
        assert len(graph.queries) == 1
        cypher, params = graph.queries[0]
        assert "MERGE" in cypher
        assert "CREATE" not in cypher.split("MERGE")[0]
        assert "MATCH (t:Trial" in cypher
        assert "MATCH (n:Disease" in cypher
        assert params["props"]["source"] == "trial_linker"
        assert params["props"]["source_version"] == trial_linker.LINKER_VERSION
        assert "linked_at" in params["props"]

    def test_idempotent_merge_twice(self):
        graph = FakeGraph()
        links = plan_links(trial(conditions=["Breast Cancer"]), [BREAST], [], [], SYNONYMS)
        write_links(graph, links)
        write_links(graph, links)
        assert all("MERGE" in q for q, _ in graph.queries)


class TestRunLink:
    def test_summary_counts_and_dry_run_writes_nothing(self):
        graph = FakeGraph(
            trials=[
                trial(
                    conditions=["Breast Cancer"],
                    brief_title="ESR1 study",
                    interventions=["Palbociclib"],
                )
            ],
            diseases=[BREAST],
            genes=["ESR1", "ERBB2"],
            drugs=DRUGS,
        )
        summary = run_link(graph, dry_run=True, synonyms=SYNONYMS)
        assert summary.trials_scanned == 1
        assert summary.planned[RECRUITS_FOR] == 1
        assert summary.planned[INVESTIGATES] == 1
        assert summary.planned[TARGETS_BIOMARKER] == 1
        assert summary.written == {}
        merge_writes = [q for q, _ in graph.queries if "MERGE (t)-[r:" in q]
        assert merge_writes == []

    def test_writes_when_not_dry_run(self):
        graph = FakeGraph(
            trials=[trial(conditions=["Breast Cancer"])],
            diseases=[BREAST],
            genes=[],
            drugs=[],
        )
        summary = run_link(graph, dry_run=False, synonyms=SYNONYMS)
        assert summary.written[RECRUITS_FOR] == 1
        assert any("MERGE" in q for q, _ in graph.queries)


class TestParseInterventions:
    def test_drug_and_biological_only_deduplicated(self):
        from secondlook.tier1.ctgov_loader import LoadSummary, parse_study

        study = {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT1", "briefTitle": "t"},
                "statusModule": {"overallStatus": "RECRUITING"},
                "designModule": {},
                "conditionsModule": {},
                "eligibilityModule": {"eligibilityCriteria": "Inclusion:\n* age"},
                "armsInterventionsModule": {
                    "interventions": [
                        {"type": "DRUG", "name": "Palbociclib"},
                        {"type": "DRUG", "name": "Palbociclib"},
                        {"type": "BIOLOGICAL", "name": "Vaccine A"},
                        {"type": "PROCEDURE", "name": "Surgery"},
                    ]
                },
            }
        }
        parsed = parse_study(study, LoadSummary())
        assert parsed["interventions"] == ["Palbociclib", "Vaccine A"]


class TestSchedulerLinker:
    def test_ctgov_loader_invokes_linker_after_success(self, monkeypatch):
        import secondlook.tier1.scheduler as sched

        order: list[str] = []

        def fake_load(graph, dry_run):
            order.append("load")
            from secondlook.tier1.ctgov_loader import LoadSummary

            return LoadSummary(trials_written=1)

        def fake_link(graph, *, dry_run=False):
            order.append("link")
            return LinkSummary(trials_scanned=1)

        monkeypatch.setattr("secondlook.tier1.ctgov_loader.run_load", fake_load)
        monkeypatch.setattr("secondlook.tier1.trial_linker.run_link", fake_link)

        detail = sched._ctgov_loader(object(), dry_run=False)
        assert order == ["load", "link"]
        assert "trial linker" in detail

    def test_dry_run_skips_linker(self, monkeypatch):
        import secondlook.tier1.scheduler as sched

        called = []

        monkeypatch.setattr(
            "secondlook.tier1.ctgov_loader.run_load",
            lambda g, dry_run: called.append("load"),
        )
        monkeypatch.setattr(
            "secondlook.tier1.trial_linker.run_link",
            lambda g, **kw: called.append("link"),
        )

        sched._ctgov_loader(None, dry_run=True)
        assert called == ["load"]


# Real eligibility and title text from a live ClinicalTrials.gov breast-cancer
# load: negative mentions and drug-class names must not become biomarker targets.
_GENES = ["ERBB2", "CDK4", "PIK3CA", "AKT1", "PTEN", "CCNE1"]


def _biomarkers(title: str = "", inclusion: str = "") -> set[tuple[str, str]]:
    trial = {
        "registry_id": "NCT00000000",
        "brief_title": title,
        "conditions": [],
        "eligibility_criteria": f"Inclusion Criteria:\n\n* {inclusion}\n" if inclusion else "",
        "interventions": [],
    }
    links = trial_linker.plan_links(trial, [], _GENES, [], {})
    return {(link.target_key, link.basis) for link in links if link.target_label == "Gene"}


@pytest.mark.parametrize(
    "inclusion",
    [
        "HER2-negative tumor based on local laboratory results",
        "Patients must have estrogen receptor (ER) positive, HER2 negative metastatic disease",
        "Primary tumor human epidermal growth factor receptor 2 (HER-2) negative at study entry.",
        "ER and/or PR-positive disease. Tumors must be HER-2/neu negative or equivocal.",
        "HR+ HER2- breast cancer confirmed by histology or cytology.",
        "Triple-negative breast cancer (human epidermal growth factor receptor 2 [HER2], "
        "estrogen receptor [ER], progesterone receptor negative)",
        "Histologically documented TNBC (negative human epidermal growth factor receptor 2 [HER2])",
    ],
)
def test_negative_her2_mentions_are_not_targets(inclusion: str):
    assert ("ERBB2", "inclusion_criteria") not in _biomarkers(inclusion=inclusion)


@pytest.mark.parametrize(
    "title",
    [
        "Capivasertib+Fulvestrant as Treatment for Metastatic HR+/HER2- Breast Cancer",
        "A Phase 1/2 Trial of ARV-471 in Participants With ER+/HER2- Advanced Breast Cancer",
    ],
)
def test_negative_her2_in_title_is_not_a_target(title: str):
    assert ("ERBB2", "title") not in _biomarkers(title=title)


def test_cdk4_6_drug_class_is_not_a_cdk4_target():
    assert not _biomarkers(
        title="How Medicines Called CDK4/6 Inhibitors Are Used in Advanced Breast Cancer",
        inclusion="Only 1 prior line of CDK4/6 inhibitor therapy in one of the following settings:",
    )


@pytest.mark.parametrize(
    "title",
    [
        "Trastuzumab Deruxtecan + Radiosurgery in HER2+ Breast Cancer Brain Metastases",
        "Dalpiciclib, Anti-HER2 Therapy, and Endocrine Therapy for HER2-Positive Metastatic Breast",
        "A Study of ARX788 in Advanced Solid Tumors Subjects With HER2 Expression",
        "HER2-directed Biosimilar in Breast Cancer",
    ],
)
def test_positive_her2_mentions_still_link(title: str):
    assert ("ERBB2", "title") in _biomarkers(title=title)


def test_listed_alterations_still_link():
    found = _biomarkers(
        inclusion="Patients with PIK3CA/AKT1/PTEN alterations confirmed by central NGS testing."
    )
    assert {("PIK3CA", "inclusion_criteria"), ("AKT1", "inclusion_criteria")} <= found
    assert ("PTEN", "inclusion_criteria") in found
    assert ("CCNE1", "inclusion_criteria") in _biomarkers(
        inclusion="Other solid tumors with CCNE1 amplification as determined by NGS."
    )


def test_rebuild_clears_only_this_linkers_edges_before_writing():
    """Tightened rules or changed trial text must not leave stale edges behind."""
    graph = FakeGraph(trials=[trial(conditions=["Breast Cancer"])], diseases=[BREAST])
    run_link(graph, synonyms=SYNONYMS)
    texts = [q for q, _ in graph.queries]
    delete_at = next(i for i, q in enumerate(texts) if "DELETE r" in q)
    first_merge = next(i for i, q in enumerate(texts) if "MERGE (t)-[r:" in q)
    assert delete_at < first_merge
    assert graph.queries[delete_at][1] == {"source": "trial_linker"}


def test_dry_run_clears_nothing():
    graph = FakeGraph(trials=[trial(conditions=["Breast Cancer"])], diseases=[BREAST])
    run_link(graph, dry_run=True, synonyms=SYNONYMS)
    assert not any("DELETE" in q for q, _ in graph.queries)


@pytest.mark.parametrize(
    ("title", "inclusion"),
    [
        (
            "Palbociclib Combinations for Hormone Receptor Positive (HR+)/Human Epidermal "
            "Growth Factor Receptor 2 Negative (HER2 ) Advanced Breast Cancer",
            "",
        ),
        ("", "HR+/HER2- breast cancer. Assess HER2 expression by IHC before enrolment."),
        ("", "HER2 status will be determined locally only, based upon ASCO/CAP guidelines."),
    ],
)
def test_negative_or_neutral_mentions_veto_a_link(title: str, inclusion: str):
    assert not any(gene == "ERBB2" for gene, _ in _biomarkers(title=title, inclusion=inclusion))
