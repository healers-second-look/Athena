"""Unit tests for tier1 entity normalisation helpers."""

import pytest

from secondlook.tier1.normalize import (
    GENE_ALIASES,
    normalize_disease,
    normalize_gene,
    protein_variant_forms,
)


def test_gene_aliases_cover_required_entries():
    assert set(GENE_ALIASES) == {"HER2", "NEU", "HER-2", "HER1", "ERBB1"}


def test_normalize_gene_aliases_and_unknown():
    assert normalize_gene("her2") == "ERBB2"
    assert normalize_gene("NEU") == "ERBB2"
    assert normalize_gene("HER-2") == "ERBB2"
    assert normalize_gene("HER1") == "EGFR"
    assert normalize_gene("ERBB1") == "EGFR"
    assert normalize_gene("  tp53 ") == "TP53"


def test_normalize_disease_collapses_whitespace():
    assert normalize_disease("  Non-Small   Cell Lung Cancer  ") == "non-small cell lung cancer"


@pytest.mark.parametrize(
    "token",
    ["V600E", "p.V600E", "Val600Glu", "p.Val600Glu", "p.(Val600Glu)"],
)
def test_protein_variant_forms_missense_equivalence(token):
    assert protein_variant_forms(token) == ("V600E", "p.V600E", "p.Val600Glu")


def test_protein_variant_forms_nonsense_stop_variants():
    assert protein_variant_forms("R1699*") == ("R1699*", "p.R1699*", "p.Arg1699Ter")
    assert protein_variant_forms("p.Arg1699Ter") == ("R1699*", "p.R1699*", "p.Arg1699Ter")
    assert protein_variant_forms("R1699X") == ("R1699*", "p.R1699*", "p.Arg1699Ter")


@pytest.mark.parametrize(
    "token",
    ["EML4-ALK", "Amplification", "p.Glu746fs"],
)
def test_protein_variant_forms_pass_through(token):
    assert protein_variant_forms(token) == (token,)
