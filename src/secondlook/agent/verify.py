"""Deterministic claim verification against tool-returned source ids."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from secondlook.agent.contract import Claim


@dataclass(frozen=True)
class DroppedClaim:
    claim: Claim
    reason: str


def _claim_key(claim: Claim) -> tuple[str, tuple[str, ...]]:
    return (claim.text, claim.source_ids)


def verify_claims(
    claims: tuple[Claim, ...],
    allowed_source_ids: set[str],
) -> tuple[tuple[Claim, ...], tuple[DroppedClaim, ...]]:
    """Keep claims only when every cited id is in allowed_source_ids."""
    kept: list[Claim] = []
    dropped: list[DroppedClaim] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()

    for claim in claims:
        key = _claim_key(claim)
        if key in seen:
            continue
        seen.add(key)

        if not claim.text.strip():
            dropped.append(DroppedClaim(claim=claim, reason="empty_text"))
            continue
        if not claim.source_ids:
            dropped.append(DroppedClaim(claim=claim, reason="uncited"))
            continue
        normalized_ids = tuple(sid.strip() for sid in claim.source_ids)
        unknown = [sid for sid in normalized_ids if sid not in allowed_source_ids]
        if unknown:
            dropped.append(
                DroppedClaim(
                    claim=claim,
                    reason=f"cites_unknown_source: {', '.join(unknown)}",
                )
            )
            continue
        kept.append(Claim(text=claim.text.strip(), source_ids=normalized_ids))

    return tuple(kept), tuple(dropped)


# Drug-like words (INN stems). A claim naming one that no source mentions at all is
# unsupported, even when the claim cites a real source id.
_DRUG_STEMS = (
    "mab",
    "nib",
    "lisib",
    "ciclib",
    "parib",
    "limus",
    "tinib",
    "rafenib",
    "platin",
    "taxel",
    "rubicin",
    "stat",
    "vir",
    "mustine",
    "tecan",
)
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9\-]{3,}")
_ENTITY_FIELDS = ("gene", "variant", "drug")


def _source_text(item: dict) -> str:
    try:
        return json.dumps(item, sort_keys=True, default=str).lower()
    except (TypeError, ValueError):
        return str(item).lower()


def _has_word(text: str, term: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def _entity_terms(source_items: dict[str, dict]) -> set[str]:
    terms: set[str] = set()
    for item in source_items.values():
        for field in _ENTITY_FIELDS:
            value = item.get(field)
            if not isinstance(value, str):
                continue
            for part in re.split(r"[+,/;]|\band\b", value.lower()):
                part = part.strip()
                if len(part) < 4:
                    continue
                # Generic variant labels ("Mutation", "Amplification") are not specific enough.
                if field == "variant" and not any(ch.isdigit() for ch in part):
                    continue
                terms.add(part)
    return terms


def check_claim_support(
    claims: tuple[Claim, ...],
    source_items: dict[str, dict],
    context: str = "",
) -> tuple[tuple[Claim, ...], tuple[DroppedClaim, ...]]:
    """Drop claims that name a drug, gene or variant the cited sources do not mention.

    Deterministic and conservative: it catches a claim that borrows a real citation for
    a drug the source never names (e.g. "sirolimus" citing an alpelisib study). It does
    not prove the sentence is true, only that its named entities appear in what it cites.
    Words the doctor's own question already contains (a prior drug, say) are not held
    against the claim; ``context`` carries that text.
    """
    context = context.lower()
    terms = _entity_terms(source_items)
    corpus = " ".join(_source_text(item) for item in source_items.values())
    kept: list[Claim] = []
    dropped: list[DroppedClaim] = []
    for claim in claims:
        if not any(sid in source_items for sid in claim.source_ids):
            kept.append(claim)  # nothing tool-returned to compare against
            continue
        text = claim.text.lower()
        cited = " ".join(_source_text(source_items.get(sid, {})) for sid in claim.source_ids)
        missing = sorted(
            t
            for t in terms
            if _has_word(text, t) and not _has_word(cited, t) and not _has_word(context, t)
        )
        for word in _WORD.findall(text):
            if (
                word.endswith(_DRUG_STEMS)
                and not _has_word(corpus, word)
                and not _has_word(context, word)
                and word not in missing
            ):
                missing.append(word)
        if missing:
            dropped.append(
                DroppedClaim(
                    claim=claim, reason=f"unsupported_by_cited_source: {', '.join(missing)}"
                )
            )
        else:
            kept.append(claim)
    return tuple(kept), tuple(dropped)
