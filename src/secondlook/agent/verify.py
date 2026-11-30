"""Deterministic claim verification against tool-returned source ids."""

from __future__ import annotations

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
