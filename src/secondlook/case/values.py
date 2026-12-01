"""Helpers for biomarker values, which may be numbers ("30", 30.0, "30%") or
categories ("Positive", "3+", "MSI-H")."""

from __future__ import annotations

import re
from typing import Any

_NUMERIC = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*%?\s*$")


def as_number(value: Any) -> float | None:
    """The value as a float when it is numeric (including "30%"), else None.
    Threshold logic must skip non-numeric readings rather than compare them."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = _NUMERIC.match(value)
        if m:
            return float(m.group(1))
    return None
