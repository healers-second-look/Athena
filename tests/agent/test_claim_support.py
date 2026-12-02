"""A claim must not name a drug or gene that its cited sources never mention."""

from secondlook.agent.contract import Claim
from secondlook.agent.verify import check_claim_support

SOURCES = {
    "civic:1": {
        "gene": "PIK3CA",
        "variant": "E542K",
        "drug": "Alpelisib + Fulvestrant",
        "disease": "Breast Cancer",
        "summary": "Phase 3 trial after endocrine therapy.",
    },
    "civic:2": {
        "gene": "PIK3CA",
        "variant": "H1047R",
        "drug": "Everolimus",
        "disease": "Breast Cancer",
        "summary": "mTOR inhibitor study.",
    },
}


def test_supported_claim_is_kept():
    claim = Claim(
        text="Alpelisib plus fulvestrant was studied for PIK3CA E542K.", source_ids=("civic:1",)
    )
    kept, dropped = check_claim_support((claim,), SOURCES)
    assert kept == (claim,) and dropped == ()


def test_drug_from_another_source_is_dropped():
    claim = Claim(text="Everolimus is an option for E542K.", source_ids=("civic:1",))
    kept, dropped = check_claim_support((claim,), SOURCES)
    assert kept == ()
    assert "everolimus" in dropped[0].reason


def test_drug_named_in_no_source_is_dropped():
    claim = Claim(text="Sirolimus is documented after palbociclib.", source_ids=("civic:1",))
    kept, dropped = check_claim_support((claim,), SOURCES)
    assert kept == () and "sirolimus" in dropped[0].reason


def test_two_sources_together_support_a_claim():
    claim = Claim(text="Alpelisib and everolimus both appear.", source_ids=("civic:1", "civic:2"))
    kept, _ = check_claim_support((claim,), SOURCES)
    assert kept == (claim,)


def test_drug_the_doctor_named_in_the_question_is_not_held_against_the_claim():
    sources = {**SOURCES, "nct:1": {"drug": "Palbociclib", "summary": "trial"}}
    claim = Claim(
        text="After palbociclib, alpelisib plus fulvestrant is documented.", source_ids=("civic:1",)
    )
    kept, dropped = check_claim_support((claim,), sources, "options after palbociclib?")
    assert kept == (claim,) and dropped == ()
    kept, dropped = check_claim_support((claim,), sources)
    assert kept == () and "palbociclib" in dropped[0].reason
