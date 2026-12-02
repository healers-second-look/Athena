"""LLM extraction from de-identified document text."""

from __future__ import annotations

from dataclasses import dataclass, field

from secondlook.ingest._draft_build import events_to_drafts
from secondlook.ingest._model_parse import call_extraction_model
from secondlook.ingest.deid import DeidentifiedText
from secondlook.ingest.drafts import ProposalDraft
from secondlook.llm.base import ChatModel
from secondlook.llm.routing import get_model_for_task
from secondlook.llm.trace import span
from secondlook.llm.types import ModelResponse, Usage

GENERATOR_VERSION = "ingest.llm_text/1"
TEXT_EXTRACTOR = "llm_text"
_DEFAULT_CHUNK_CHARS = 12_000


@dataclass
class ExtractionResult:
    drafts: tuple[ProposalDraft, ...]
    dropped: dict[str, int] = field(default_factory=dict)
    usage: Usage | None = None
    cost_usd: float | None = None


def _chunks_for_text(
    text: DeidentifiedText,
    *,
    max_chars: int,
) -> list[tuple[str, tuple[tuple[int, int, int], ...]]]:
    body = str(text)
    if len(body) <= max_chars:
        return [(body, text.page_offsets)]

    chunks: list[tuple[str, tuple[tuple[int, int, int], ...]]] = []
    if text.page_offsets:
        for page_num, start, end in text.page_offsets:
            slice_text = body[start:end]
            if not slice_text:
                continue
            if len(slice_text) <= max_chars:
                chunks.append((slice_text, ((page_num, 0, len(slice_text)),)))
                continue
            cursor = 0
            while cursor < len(slice_text):
                piece = slice_text[cursor : cursor + max_chars]
                chunks.append((piece, ((page_num, cursor, cursor + len(piece)),)))
                cursor += max_chars
        return chunks

    cursor = 0
    while cursor < len(body):
        piece = body[cursor : cursor + max_chars]
        chunks.append((piece, ()))
        cursor += max_chars
    return chunks


def _accumulate_cost(cost: float | None, response: ModelResponse) -> float | None:
    if response.cost_usd is None:
        return cost
    if cost is None:
        return response.cost_usd
    return cost + response.cost_usd


def _sum_usage(current: Usage | None, addition: Usage) -> Usage:
    if current is None:
        return Usage(
            input_tokens=addition.input_tokens,
            output_tokens=addition.output_tokens,
        )
    return Usage(
        input_tokens=current.input_tokens + addition.input_tokens,
        output_tokens=current.output_tokens + addition.output_tokens,
    )


def extract_from_text(
    text: DeidentifiedText,
    document_type: str,
    *,
    model: ChatModel | None = None,
    generator_version: str = GENERATOR_VERSION,
    max_chunk_chars: int = _DEFAULT_CHUNK_CHARS,
) -> ExtractionResult:
    """Extract clinical events from de-identified text with quote verification."""
    if not isinstance(text, DeidentifiedText):
        raise TypeError("text must be DeidentifiedText from deidentify()")

    resolved = model or get_model_for_task("intake_extraction")
    dropped: dict[str, int] = {}
    all_drafts: list[ProposalDraft] = []
    usage: Usage | None = None
    cost: float | None = None

    prompt_name = f"ingest.extract.{document_type}"
    with span("ingest", "extract_text", document_type=document_type) as ingest_span:
        for chunk_text, chunk_offsets in _chunks_for_text(text, max_chars=max_chunk_chars):
            events, fail_reason, responses = call_extraction_model(
                resolved,
                prompt_name=prompt_name,
                user_body=chunk_text,
            )
            for resp in responses:
                usage = _sum_usage(usage, resp.usage)
                cost = _accumulate_cost(cost, resp)
            if events is None:
                dropped[fail_reason] = dropped.get(fail_reason, 0) + 1
                continue
            drafts = events_to_drafts(
                events,
                source_text=chunk_text,
                page_offsets=chunk_offsets or text.page_offsets,
                tolerant_quotes=False,
                extractor=TEXT_EXTRACTOR,
                generator_version=generator_version,
                dropped=dropped,
            )
            all_drafts.extend(drafts)

        if ingest_span is not None:
            ingest_span.attributes["drafts"] = len(all_drafts)
            ingest_span.attributes["dropped"] = sum(dropped.values())
            verified = sum(
                1
                for d in all_drafts
                for span_d in d.evidence_spans.values()
                if span_d.get("verified")
            )
            ingest_span.attributes["verified_fields"] = verified

    return ExtractionResult(
        drafts=tuple(all_drafts),
        dropped=dropped,
        usage=usage,
        cost_usd=cost,
    )


__all__ = [
    "ExtractionResult",
    "GENERATOR_VERSION",
    "TEXT_EXTRACTOR",
    "extract_from_text",
]
