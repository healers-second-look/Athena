"""Map agent evidence items to chat citation dicts."""

from __future__ import annotations

import re
from typing import Any


def agent_sources_to_chat(
    source_items: dict[str, dict[str, Any]],
    cited_ids: tuple[str, ...] | None = None,
) -> list[dict]:
    """Build chat-style source dicts for cited evidence (citation_index 1..n)."""
    order = list(cited_ids) if cited_ids else sorted(source_items.keys())
    seen: set[str] = set()
    unique: list[str] = []
    for sid in order:
        key = sid.strip()
        if key and key not in seen and key in source_items:
            seen.add(key)
            unique.append(key)
    for sid in sorted(source_items):
        if sid not in seen:
            seen.add(sid)
            unique.append(sid)

    out: list[dict] = []
    for index, sid in enumerate(unique, start=1):
        item = source_items.get(sid, {})
        url = str(item.get("citation_url") or "")
        pmid_match = re.search(r"pubmed/(\d+)", url)
        if pmid_match:
            pmid = pmid_match.group(1)
        elif sid.startswith("pmid:"):
            pmid = sid.split(":", 1)[1]
        elif sid.startswith("civic:"):
            pmid = sid.split(":", 1)[1]
        else:
            pmid = str(index)
        title = str(item.get("title") or item.get("gene") or sid)
        summary = str(item.get("summary") or item.get("text") or "No summary available.")
        out.append(
            {
                "id": sid,
                "source_id": sid,
                "citation_index": index,
                "title": title,
                "summary": summary,
                "evidence_level": item.get("level") or item.get("evidence_level"),
                "pmid": pmid,
                "citation_url": url or "http://civicdb.org",
                "gene": item.get("gene"),
                "variant": item.get("variant"),
                "drug": item.get("drug"),
                "disease": item.get("disease"),
            }
        )
    return out
