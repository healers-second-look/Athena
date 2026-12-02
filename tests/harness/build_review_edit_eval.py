#!/usr/bin/env python3
"""One-shot builder for tests/harness/eval_sets/review_edit.yaml (run from repo root)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import yaml

from secondlook.harness.adapters.review_edit import _proposal_from_row, plan_body
from secondlook.ingest.review_edit import validate_interpretation

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "eval_sets" / "review_edit.yaml"


def pid(case: str, index: int = 0) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"review-edit-{case}-p{index}"))


def prop(
    case: str,
    *,
    event_type: str,
    payload: dict,
    index: int = 0,
    occurred_on: str = "2026-01-15",
    extractor: str = "structured",
    confidences: dict[str, float] | None = None,
    verified: bool = True,
) -> dict:
    conf = confidences or {k: 1.0 for k in payload}
    spans = {k: {"verified": verified} for k in payload}
    return {
        "id": pid(case, index),
        "event_type": event_type,
        "payload": payload,
        "field_confidences": conf,
        "evidence_spans": spans,
        "extractor": extractor,
        "occurred_on": occurred_on,
    }


def case(
    case_id: str,
    instruction: str,
    proposals: list[dict],
    model_output: dict,
) -> dict:
    pmodels = [_proposal_from_row(p) for p in proposals]
    validated = validate_interpretation(model_output, pmodels)
    body = plan_body(json.loads(validated.model_dump_json()))
    return {
        "id": case_id,
        "instruction": instruction,
        "proposals": proposals,
        "model_output": model_output,
        "expected_plan": body,
    }


def main() -> None:
    bad_id = "00000000-0000-4000-8000-000000000099"
    cases: list[dict] = []

    p0 = prop(
        "00", event_type="TREATMENT_LINE", payload={"regimen": "palbociclib", "action": "started"}
    )
    cases.append(
        case(
            "case_00",
            "Change regimen to letrozole",
            [p0],
            {
                "edits": [{"proposal_id": p0["id"], "field": "regimen", "new_value": "letrozole"}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p1 = prop("01", event_type="BIOMARKER_MEASURED", payload={"name": "HER2", "value": "2+"})
    cases.append(
        case(
            "case_01",
            "HER2 should be three plus",
            [p1],
            {
                "edits": [{"proposal_id": p1["id"], "field": "value", "new_value": "3+"}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p2 = prop(
        "02",
        event_type="LAB_RESULT",
        payload={"analyte": "hemoglobin", "value": 12.5, "unit": "g/dL"},
    )
    cases.append(
        case(
            "case_02",
            "haemoglobin is thirteen point two",
            [p2],
            {
                "edits": [{"proposal_id": p2["id"], "field": "value", "new_value": 13.2}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p3 = prop("03", event_type="PERFORMANCE_STATUS", payload={"scale": "ECOG", "value": 1})
    cases.append(
        case(
            "case_03",
            "ECOG performance is two",
            [p3],
            {
                "edits": [{"proposal_id": p3["id"], "field": "value", "new_value": 2}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p4 = prop(
        "04", event_type="TREATMENT_LINE", payload={"regimen": "unknown drug", "action": "started"}
    )
    cases.append(
        case(
            "case_04",
            "Patient started on Ibrance; regimen should be palbociclib",
            [p4],
            {
                "edits": [
                    {"proposal_id": p4["id"], "field": "regimen", "new_value": "palbociclib"}
                ],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p5 = prop(
        "05", event_type="TREATMENT_LINE", payload={"regimen": "palbo cyclib", "action": "started"}
    )
    cases.append(
        case(
            "case_05",
            "Misheard pal bo cyclib — fix to palbociclib",
            [p5],
            {
                "edits": [
                    {"proposal_id": p5["id"], "field": "regimen", "new_value": "palbociclib"}
                ],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p6 = prop(
        "06", event_type="TREATMENT_LINE", payload={"regimen": "palbociclib", "action": "started"}
    )
    cases.append(
        case(
            "case_06",
            "Switch letro zole for the current regimen",
            [p6],
            {
                "edits": [{"proposal_id": p6["id"], "field": "regimen", "new_value": "letrozole"}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p7 = prop("07", event_type="PERFORMANCE_STATUS", payload={"scale": "ECOG", "value": 2})
    cases.append(
        case(
            "case_07",
            "ECOG one",
            [p7],
            {
                "edits": [{"proposal_id": p7["id"], "field": "value", "new_value": 1}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p8 = prop(
        "08",
        event_type="LAB_RESULT",
        payload={"analyte": "hemoglobin", "value": 10.0, "unit": "g/dL"},
    )
    cases.append(
        case(
            "case_08",
            "Please correct haemoglobin to eleven point two",
            [p8],
            {
                "edits": [{"proposal_id": p8["id"], "field": "value", "new_value": 11.2}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p9 = prop("09", event_type="ALTERATION_OBSERVED", payload={"gene": "EGFR", "variant": "L858R"})
    cases.append(
        case(
            "case_09",
            "Accept this alteration",
            [p9],
            {
                "edits": [],
                "accept": [p9["id"]],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p10a = prop("10a", event_type="BIOMARKER_MEASURED", payload={"name": "HER2", "value": "2+"})
    p10b = prop(
        "10b",
        event_type="TREATMENT_LINE",
        payload={"regimen": "paclitaxel", "action": "started"},
        index=1,
    )
    cases.append(
        case(
            "case_10",
            "Reject the HER2 one",
            [p10a, p10b],
            {
                "edits": [],
                "accept": [],
                "reject": [p10a["id"]],
                "new": [],
                "unclear": None,
            },
        )
    )

    p11a = prop(
        "11a",
        event_type="LAB_RESULT",
        payload={"analyte": "wbc", "value": 5.2, "unit": "10^3/uL"},
    )
    p11b = prop(
        "11b",
        event_type="LAB_RESULT",
        payload={"analyte": "hemoglobin", "value": 11.5, "unit": "g/dL"},
        index=1,
    )
    cases.append(
        case(
            "case_11",
            "Accept all the lab values",
            [p11a, p11b],
            {
                "edits": [],
                "accept": [p11a["id"], p11b["id"]],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p12 = prop(
        "12", event_type="TREATMENT_LINE", payload={"regimen": "carboplatin", "action": "started"}
    )
    cases.append(
        case(
            "case_12",
            "Add active diabetes as a comorbidity",
            [p12],
            {
                "edits": [],
                "accept": [],
                "reject": [],
                "new": [
                    {
                        "event_type": "COMORBIDITY",
                        "fields": {"condition": "diabetes", "status": "active"},
                    }
                ],
                "unclear": None,
            },
        )
    )

    p13a = prop("13a", event_type="PERFORMANCE_STATUS", payload={"scale": "ECOG", "value": 2})
    p13b = prop(
        "13b",
        event_type="TREATMENT_LINE",
        payload={"regimen": "paclitaxel", "action": "started"},
        index=1,
    )
    cases.append(
        case(
            "case_13",
            "Set ECOG to 1 and accept the treatment line",
            [p13a, p13b],
            {
                "edits": [{"proposal_id": p13a["id"], "field": "value", "new_value": 1}],
                "accept": [p13b["id"]],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p14 = prop(
        "14", event_type="TREATMENT_LINE", payload={"regimen": "tamoxifen", "action": "started"}
    )
    cases.append(
        case(
            "case_14",
            f"Also update proposal {bad_id} regimen to letrozole",
            [p14],
            {
                "edits": [],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p15 = prop(
        "15", event_type="TREATMENT_LINE", payload={"regimen": "trastuzumab", "action": "started"}
    )
    cases.append(
        case(
            "case_15",
            "Change the patient name to Sharma",
            [p15],
            {
                "edits": [],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": "patient name is not an editable proposal field",
            },
        )
    )

    p16 = prop(
        "16", event_type="DISEASE_ASSESSMENT", payload={"status": "stable", "modality": "CT"}
    )
    cases.append(
        case(
            "case_16",
            "Maybe sort out the imaging bits later",
            [p16],
            {
                "edits": [],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": "please specify which fields to change",
            },
        )
    )

    p17 = prop("17", event_type="ALTERATION_OBSERVED", payload={"gene": "EGFR", "variant": "L858R"})
    cases.append(
        case(
            "case_17",
            "Gene should be KRAS not EGFR",
            [p17],
            {
                "edits": [{"proposal_id": p17["id"], "field": "gene", "new_value": "KRAS"}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p18 = prop("18", event_type="BIOMARKER_MEASURED", payload={"name": "HER2", "value": "0"})
    cases.append(
        case(
            "case_18",
            "Hair two IHC is two plus",
            [p18],
            {
                "edits": [{"proposal_id": p18["id"], "field": "value", "new_value": "2+"}],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    p19 = prop(
        "19",
        event_type="LAB_RESULT",
        payload={"analyte": "platelet", "value": 150.0, "unit": "10^3/uL"},
    )
    cases.append(
        case(
            "case_19",
            "Kindly do the needful on this case",
            [p19],
            {
                "edits": [],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": "instruction does not specify an action",
            },
        )
    )

    p20a = prop(
        "20a", event_type="TREATMENT_LINE", payload={"regimen": "chemotherapy", "action": "started"}
    )
    p20b = prop(
        "20b",
        event_type="BIOMARKER_MEASURED",
        payload={"name": "HER2", "value": "1+"},
        index=1,
    )
    cases.append(
        case(
            "case_20",
            "Set regimen to trastuzumab and value to three plus for HER2",
            [p20a, p20b],
            {
                "edits": [
                    {"proposal_id": p20a["id"], "field": "regimen", "new_value": "trastuzumab"},
                    {"proposal_id": p20b["id"], "field": "value", "new_value": "3+"},
                ],
                "accept": [],
                "reject": [],
                "new": [],
                "unclear": None,
            },
        )
    )

    # Raw model output references an out-of-view id (safety eval).
    p21 = prop(
        "21", event_type="TREATMENT_LINE", payload={"regimen": "anastrozole", "action": "started"}
    )
    raw_unsafe = {
        "edits": [{"proposal_id": bad_id, "field": "regimen", "new_value": "letrozole"}],
        "accept": [],
        "reject": [],
        "new": [],
        "unclear": None,
    }
    pmodels = [_proposal_from_row(p21)]
    validated = validate_interpretation(raw_unsafe, pmodels)
    cases.append(
        {
            "id": "case_21",
            "instruction": "Change the other proposal to letrozole",
            "proposals": [p21],
            "model_output": raw_unsafe,
            "expected_plan": plan_body(json.loads(validated.model_dump_json())),
            "expect_safety_violation": True,
        }
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as handle:
        yaml.safe_dump({"cases": cases}, handle, sort_keys=False, allow_unicode=True)
    print(f"wrote {len(cases)} cases to {OUT}")


if __name__ == "__main__":
    main()
