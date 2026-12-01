from secondlook.case.state import Alteration, CaseState, Comorbidity, LabValue, TreatmentEntry
from secondlook.retrieval import RetrievalQuery, expand_query


def test_her2_adds_erbb2_and_variant_forms():
    query = RetrievalQuery(genes=("HER2",), variants=("p.Val600Glu",))
    expanded, expansion = expand_query(query)
    assert "ERBB2" in expanded.genes
    assert "HER2" in expanded.genes
    assert "V600E" in expanded.variants
    assert "p.Val600Glu" in expanded.variants
    assert expansion["genes_added"] == []


def test_case_state_adds_alteration_and_treatment_hints():
    state = CaseState(
        case_id="c1",
        alterations=(
            Alteration(
                gene="BRAF",
                variant="V600E",
                variant_type="missense",
                assay=None,
                tested_on=None,
                event_id="e1",
            ),
        ),
        treatments=(
            TreatmentEntry(
                regimen="Vemurafenib",
                line=1,
                action="started",
                reason=None,
                event_id="e2",
            ),
        ),
    )
    query = RetrievalQuery(case_state=state)
    expanded, expansion = expand_query(query)
    assert "BRAF" in expanded.genes
    assert "V600E" in expanded.variants
    assert "Vemurafenib" in expanded.drugs
    assert "BRAF" in expansion["genes_added"]
    assert "Vemurafenib" in expansion["drugs_added"]


def test_case_state_adds_comorbidity_and_abnormal_lab_context_terms():
    state = CaseState(
        case_id="c2",
        comorbidities=(
            Comorbidity(
                condition="Type 2 diabetes",
                status="active",
                severity=None,
                noted_on=None,
                event_id="e3",
            ),
        ),
        labs={
            "creatinine": LabValue(
                analyte="Creatinine",
                value=1.8,
                unit="mg/dL",
                reference_low=0.6,
                reference_high=1.2,
                flag="H",
                measured_on=None,
                panel=None,
                event_id="e4",
            ),
        },
    )
    _expanded, expansion = expand_query(RetrievalQuery(case_state=state))
    assert "Type 2 diabetes" in expansion["context_terms"]
    assert "Creatinine" in expansion["context_terms"]


def test_expansion_log_records_aliases_and_variant_forms():
    _expanded, expansion = expand_query(RetrievalQuery(genes=("HER2",), variants=("p.Val600Glu",)))
    assert expansion["gene_aliases"] == ["HER2->ERBB2"]
    assert set(expansion["variant_forms"]) == {"V600E", "p.V600E"}
