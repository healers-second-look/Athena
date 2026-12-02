"""Typed assumption predicates over case (and, later, evidence) state.

Every `Finding` records the assumptions it depends on as structured
predicates, not prose. When state changes, re-evaluate; any that now
return False → the finding is superseded, with a machine-generated reason.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from secondlook.case.evidence_state import EvidenceSnapshot
from secondlook.case.state import CaseState
from secondlook.case.values import as_number


class Assumption(Protocol):
    def holds(self, case: CaseState, evidence: EvidenceSnapshot) -> bool: ...

    def describe(self) -> str: ...

    def evidence_keys(self) -> frozenset[tuple[str, str]]:
        """`(gene, variant)` or `(gene, drug)` pairs this assumption is sensitive to.

        Used to index findings for the reverse lookup in `evidence_diff.py`,
        so a new evidence item triggers re-evaluation of only the findings
        that could possibly be affected — not a scan of every active finding.

        An assumption with nothing evidence-side to key on (e.g. a pure
        case-state predicate about biomarkers or disease status) returns
        `frozenset()` — this is expected, not a bug. It means the assumption
        is only ever re-evaluated via the patient-side `compute_diff()` path,
        never via `compute_affected_findings()`.
        """
        ...

    def triggering_event(self, case: CaseState) -> str:
        """The event_id on `case` that best explains this assumption now
        failing (empty string if none applies, e.g. the assumption hasn't
        actually broken or there's genuinely no attributable event).

        Each assumption type owns this because only it knows which part of
        CaseState it inspects — diff.py should not need to know about every
        concrete Assumption implementation to attribute a supersession to
        an event.
        """
        ...


@dataclass(frozen=True)
class NoAlterationIn:
    gene: str

    def holds(self, case: CaseState, evidence: EvidenceSnapshot) -> bool:
        return not any(a.gene == self.gene for a in case.alterations)

    def describe(self) -> str:
        return f"no known alteration in {self.gene}"

    def evidence_keys(self) -> frozenset[tuple[str, str]]:
        # Wildcard convention: the empty string in the *variant* slot means
        # "any variant in this gene". `FindingsByEvidenceKey.lookup(gene, v)`
        # must therefore also return findings indexed under `(gene, "")`, so
        # a new evidence item for EGFR T790M re-evaluates a finding that
        # assumed no alteration in EGFR at all.
        return frozenset({(self.gene, "")})

    def triggering_event(self, case: CaseState) -> str:
        matching = [a.event_id for a in case.alterations if a.gene == self.gene]
        return matching[-1] if matching else ""


@dataclass(frozen=True)
class BiomarkerBelow:
    name: str
    threshold: float

    def holds(self, case: CaseState, evidence: EvidenceSnapshot) -> bool:
        reading = case.biomarkers.get(self.name)
        if reading is None:
            return True
        value = as_number(reading.value)
        # A non-numeric reading cannot break a numeric threshold assumption.
        return value is None or value < self.threshold

    def describe(self) -> str:
        return f"{self.name} below {self.threshold}"

    def evidence_keys(self) -> frozenset[tuple[str, str]]:
        # Pure case-state predicate: nothing evidence-side to key on. A new
        # paper about this biomarker does not, by itself, break the
        # assumption — only a new BIOMARKER_MEASURED event on the case does,
        # via `compute_diff()`.
        return frozenset()

    def triggering_event(self, case: CaseState) -> str:
        reading = case.biomarkers.get(self.name)
        return reading.event_id if reading is not None else ""


@dataclass(frozen=True)
class DrugNotYetTried:
    drug: str

    def holds(self, case: CaseState, evidence: EvidenceSnapshot) -> bool:
        tried = {t.regimen.lower() for t in case.treatments}
        return self.drug.lower() not in tried

    def describe(self) -> str:
        return f"{self.drug} not previously administered"

    def evidence_keys(self) -> frozenset[tuple[str, str]]:
        # Wildcard convention: the empty string in the *gene* slot means
        # "no specific gene" (this assumption is about a drug, not a
        # variant). `FindingsByEvidenceKey.lookup(gene, drug)` must therefore
        # also return findings indexed under `("", drug)`, so a new evidence
        # item about osimertinib — regardless of which gene it is filed
        # under — re-evaluates a finding that assumed osimertinib was naive.
        return frozenset({("", self.drug)})

    def triggering_event(self, case: CaseState) -> str:
        target = self.drug.lower()
        matching = [t.event_id for t in case.treatments if t.regimen.lower() == target]
        return matching[-1] if matching else ""


@dataclass(frozen=True)
class DiseaseNotProgressing:
    def holds(self, case: CaseState, evidence: EvidenceSnapshot) -> bool:
        # `CaseState.latest_assessment` (Subsystem C) is the status string
        # itself, not the DiseaseAssessment object -- see the comment on
        # `triggering_event` below for where the underlying event is found.
        status = case.latest_assessment
        if status is None:
            return True
        return status != "progression"

    def describe(self) -> str:
        return "disease not recorded as progressing"

    def evidence_keys(self) -> frozenset[tuple[str, str]]:
        # Pure case-state predicate: nothing evidence-side to key on. Only a
        # DISEASE_ASSESSMENT event on the case can break this, via
        # `compute_diff()`.
        return frozenset()

    def triggering_event(self, case: CaseState) -> str:
        # `latest_assessment` only exposes the status string (Subsystem C's
        # CaseState). The full DiseaseAssessment record -- and its event_id
        # -- is the last entry of `case.assessments`, which is kept in
        # occurred_at order by `fold_events`.
        return case.assessments[-1].event_id if case.assessments else ""


class AssumptionDeserializeError(ValueError):
    """Payload is not a reconstructable Assumption -- never silently drop it."""


class UnknownAssumptionTypeError(AssumptionDeserializeError):
    """The type tag is not one of the four registered Assumption classes."""


ASSUMPTION_TYPES: dict[str, type] = {
    "NoAlterationIn": NoAlterationIn,
    "BiomarkerBelow": BiomarkerBelow,
    "DrugNotYetTried": DrugNotYetTried,
    "DiseaseNotProgressing": DiseaseNotProgressing,
}


def assumption_to_dict(assumption: Assumption) -> dict:
    """Serialize one Assumption. Inverse of `assumption_from_dict`."""
    tag = type(assumption).__name__
    if tag not in ASSUMPTION_TYPES:
        raise UnknownAssumptionTypeError(f"cannot serialize unregistered assumption type {tag!r}")
    payload: dict = {"type": tag}
    if isinstance(assumption, NoAlterationIn):
        payload["gene"] = assumption.gene
    elif isinstance(assumption, BiomarkerBelow):
        payload["name"] = assumption.name
        payload["threshold"] = assumption.threshold
    elif isinstance(assumption, DrugNotYetTried):
        payload["drug"] = assumption.drug
    return payload


def assumption_from_dict(payload: dict) -> Assumption:
    """Reconstruct an Assumption. Raises rather than dropping or coercing.

    A finding whose assumption cannot be rebuilt has unknown supersession
    behaviour; treating that as "no assumptions" would hide a supersession.
    """
    if not isinstance(payload, dict) or "type" not in payload:
        raise AssumptionDeserializeError(
            f"assumption payload must be a dict with a 'type' key, got {payload!r}"
        )
    tag = payload["type"]
    cls = ASSUMPTION_TYPES.get(tag)
    if cls is None:
        raise UnknownAssumptionTypeError(
            f"unrecognized assumption type {tag!r}; " f"known types: {sorted(ASSUMPTION_TYPES)}"
        )
    fields = {k: v for k, v in payload.items() if k != "type"}
    try:
        return cls(**fields)
    except TypeError as exc:
        raise AssumptionDeserializeError(f"malformed payload for {tag}: {payload!r}") from exc


@dataclass(frozen=True)
class Finding:
    """A cited finding answering a question, with typed assumptions.

    `case_id` is stored on the finding so `compute_affected_findings` can
    group superseded findings by case without a parallel lookup map (keeps
    that function inside its documented four-parameter signature).

    `case_state` is the patient snapshot used when re-evaluating on the
    evidence-change path. This function is pure and has no store to load
    from; callers pass the current folded state here. Patient-side
    `compute_diff` ignores this field and uses its `current` argument.
    """

    id: str
    case_id: str
    assumptions: tuple[Assumption, ...] = ()
    case_state: CaseState | None = None

    def collected_evidence_keys(self) -> frozenset[tuple[str, str]]:
        keys: set[tuple[str, str]] = set()
        for assumption in self.assumptions:
            keys.update(assumption.evidence_keys())
        return frozenset(keys)
