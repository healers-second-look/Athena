"""Small curated alias table; extend from HGNC alias/previous-symbol data.

Ambiguous aliases (e.g. ER) are deliberately excluded.
"""

from __future__ import annotations

import re

GENE_ALIASES: dict[str, str] = {
    "HER2": "ERBB2",
    "NEU": "ERBB2",
    "HER-2": "ERBB2",
    "HER1": "EGFR",
    "ERBB1": "EGFR",
}

_AA_1_TO_3: dict[str, str] = {
    "A": "Ala",
    "R": "Arg",
    "N": "Asn",
    "D": "Asp",
    "C": "Cys",
    "Q": "Gln",
    "E": "Glu",
    "G": "Gly",
    "H": "His",
    "I": "Ile",
    "L": "Leu",
    "K": "Lys",
    "M": "Met",
    "F": "Phe",
    "P": "Pro",
    "S": "Ser",
    "T": "Thr",
    "W": "Trp",
    "Y": "Tyr",
    "V": "Val",
}

_AA_3_TO_1: dict[str, str] = {name.upper(): code for code, name in _AA_1_TO_3.items()}

_SHORT_VARIANT = re.compile(r"^(?:p\.)?([A-Z])(\d{1,4})([A-Z*X])$")
_LONG_VARIANT = re.compile(
    r"^(?:p\.)?(?:\()?(?P<ref>[A-Za-z]{3})(?P<pos>\d{1,4})(?P<alt>[A-Za-z]{3}|Ter|\*)" r"(?:\))?$",
    re.IGNORECASE,
)
_FUSION_OR_COMPLEX = re.compile(r"[-]|fs\b|del\b|ins\b", re.IGNORECASE)
_NAMED_ONLY = re.compile(r"^(amplification|fusion|overexpression|deletion|insertion)$", re.I)


def normalize_gene(symbol: str) -> str:
    """Strip, uppercase, map alias → canonical; unknown symbols returned uppercased."""
    cleaned = symbol.strip().upper()
    return GENE_ALIASES.get(cleaned, cleaned)


def normalize_disease(name: str) -> str:
    """Collapse whitespace, strip, lowercase; synonym mapping comes later."""
    return " ".join(name.split()).lower()


def _is_stop(letter_or_code: str) -> bool:
    token = letter_or_code.upper()
    return letter_or_code in {"*", "X"} or token == "TER"


def _canonical_three(letter: str) -> str:
    if _is_stop(letter):
        return "Ter"
    three = _AA_1_TO_3.get(letter.upper())
    if three is None:
        raise ValueError(f"unknown amino acid: {letter}")
    return three


def _letter_from_three(code: str) -> str:
    if _is_stop(code):
        return "*"
    one = _AA_3_TO_1.get(code.upper())
    if one is None:
        raise ValueError(f"unknown amino acid: {code}")
    return one


def _forms_from_letters(ref: str, pos: str, alt: str) -> tuple[str, str, str]:
    ref_u = ref.upper()
    if _is_stop(alt):
        alt_u = "*"
        alt_three = "Ter"
    else:
        alt_u = alt.upper()
        alt_three = _canonical_three(alt_u)
    ref_three = _canonical_three(ref_u)
    short = f"{ref_u}{pos}{alt_u}"
    short_p = f"p.{ref_u}{pos}{alt_u}"
    long_p = f"p.{ref_three}{pos}{alt_three}"
    return short, short_p, long_p


def protein_variant_forms(text: str) -> tuple[str, ...]:
    """Return de-duplicated short/long HGVS protein forms for a parseable missense/nonsense."""
    raw = text.strip()
    if not raw:
        return (raw,)
    if _FUSION_OR_COMPLEX.search(raw):
        return (raw,)
    if _NAMED_ONLY.match(raw):
        return (raw,)

    long_match = _LONG_VARIANT.match(raw)
    if long_match:
        ref = long_match.group("ref")
        pos = long_match.group("pos")
        alt = long_match.group("alt")
        try:
            ref_one = _letter_from_three(ref)
            alt_one = "*" if _is_stop(alt) else _letter_from_three(alt)
            return _forms_from_letters(ref_one, pos, alt_one)
        except ValueError:
            return (raw,)

    short_match = _SHORT_VARIANT.match(raw)
    if short_match:
        ref, pos, alt = short_match.group(1), short_match.group(2), short_match.group(3)
        try:
            return _forms_from_letters(ref, pos, alt)
        except ValueError:
            return (raw,)

    return (raw,)


__all__ = [
    "GENE_ALIASES",
    "normalize_disease",
    "normalize_gene",
    "protein_variant_forms",
]
