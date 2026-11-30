"""Small in-memory graph stub for retrieval offline tests."""

from __future__ import annotations


class FakeResult:
    def __init__(self, rows: list[list]):
        self.result_set = rows


class FakeGraph:
    """Return scripted rows when a distinctive Cypher substring matches."""

    def __init__(
        self,
        *,
        rows_by_substring: dict[str, list[list]] | None = None,
        fail_on_substring: dict[str, BaseException] | None = None,
    ):
        self.rows_by_substring = rows_by_substring or {}
        self.fail_on_substring = fail_on_substring or {}
        self.calls: list[tuple[str, dict]] = []

    def query(self, cypher: str, params: dict | None = None):
        self.calls.append((cypher, params or {}))
        for substr, exc in self.fail_on_substring.items():
            if substr in cypher:
                raise exc
        for substr, rows in self.rows_by_substring.items():
            if substr in cypher:
                return FakeResult(rows)
        return FakeResult([])
