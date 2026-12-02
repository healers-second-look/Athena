"""VCF 4.x parser — SnpEff ANN, VEP CSQ, or INFO GENE annotations (stdlib only)."""

from __future__ import annotations

import gzip
import io
import re
from pathlib import Path
from typing import TextIO

from secondlook.ingest.drafts import (
    GENERATOR_VERSION,
    STRUCTURED_EXTRACTOR,
    ParseReport,
    check_input_limits,
    try_add_draft,
)
from secondlook.tier1.normalize import normalize_gene, protein_variant_forms

_PASS_FILTERS = frozenset({".", "PASS", ""})


def _open_vcf(path: Path | None, data: bytes | None) -> tuple[TextIO, int]:
    if path is not None:
        raw = path.read_bytes()
        size = len(raw)
        if path.suffix == ".gz" or raw[:2] == b"\x1f\x8b":
            text_io = io.TextIOWrapper(gzip.open(io.BytesIO(raw), mode="rb"), encoding="utf-8")
        else:
            text_io = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
        return text_io, size
    if data is None:
        raise ValueError("path or data required")
    size = len(data)
    if data[:2] == b"\x1f\x8b":
        text_io = io.TextIOWrapper(gzip.open(io.BytesIO(data), mode="rb"), encoding="utf-8")
    else:
        text_io = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")
    return text_io, size


def _variant_type(ref: str, alt: str) -> str:
    if len(ref) == len(alt) == 1:
        return "SNV"
    if len(ref) != len(alt):
        return "indel"
    if len(ref) > 1:
        return "MNV"
    return "SNV"


def _parse_csq_description(header_line: str) -> list[str]:
    match = re.search(r'Description="([^"]+)"', header_line)
    if not match:
        return []
    desc = match.group(1)
    # Format: "Consequence:...|SYMBOL|...|HGVSp|..."
    if "|" not in desc:
        return []
    parts = desc.split("|")
    return [p.strip() for p in parts]


def _pick_protein_variant(text: str) -> str | None:
    if not text or text in {".", "-"}:
        return None
    forms = protein_variant_forms(text)
    if len(forms) >= 3:
        return forms[2]
    if len(forms) >= 2:
        return forms[1]
    return forms[0] if forms else None


def _parse_ann_gene_protein(info: str) -> tuple[str | None, str | None]:
    for token in info.split(";"):
        if not token.startswith("ANN="):
            continue
        ann_val = token[4:]
        # First transcript annotation after allele split
        for entry in ann_val.split(","):
            fields = entry.split("|")
            if len(fields) < 4:
                continue
            gene = fields[3].strip() if len(fields) > 3 else ""
            protein = None
            if len(fields) > 10 and fields[10] not in {".", ""}:
                protein = _pick_protein_variant(fields[10])
            if protein is None:
                for field in fields:
                    if field.startswith("p.") or re.match(r"^[A-Z]\d+[A-Z*]", field):
                        protein = _pick_protein_variant(field)
                        if protein:
                            break
            if gene and gene not in {".", ""}:
                return gene, protein
    return None, None


def _parse_csq_gene_protein(info: str, csq_fields: list[str]) -> tuple[str | None, str | None]:
    sym_idx = csq_fields.index("SYMBOL") if "SYMBOL" in csq_fields else 4
    hgvsp_idx = None
    for name in ("HGVSp", "Protein_position", "Amino_acids"):
        if name in csq_fields:
            hgvsp_idx = csq_fields.index(name)
            break
    for token in info.split(";"):
        if not token.startswith("CSQ="):
            continue
        csq_val = token[4:]
        for entry in csq_val.split(","):
            fields = entry.split("|")
            if len(fields) <= sym_idx:
                continue
            gene = fields[sym_idx].strip()
            protein = None
            if hgvsp_idx is not None and len(fields) > hgvsp_idx:
                protein = _pick_protein_variant(fields[hgvsp_idx])
            if gene and gene not in {".", ""}:
                return gene, protein
    return None, None


def _parse_info_gene(info: str) -> str | None:
    for token in info.split(";"):
        if token.startswith("GENE="):
            gene = token[5:].split(",")[0].strip()
            if gene and gene != ".":
                return gene
    return None


def _parse_vaf(format_col: str, sample_cols: list[str]) -> float | None:
    """VAF from FORMAT; uses allele fraction fields only (not sample column names)."""
    if not format_col or not sample_cols:
        return None
    fmt_keys = format_col.split(":")
    if "AF" in fmt_keys:
        af_idx = fmt_keys.index("AF")
        first_sample = sample_cols[0]
        parts = first_sample.split(":")
        if len(parts) > af_idx:
            try:
                val = float(parts[af_idx])
                if 0 <= val <= 1:
                    return val
            except ValueError:
                pass
    if "AD" in fmt_keys:
        ad_idx = fmt_keys.index("AD")
        first_sample = sample_cols[0]
        parts = first_sample.split(":")
        if len(parts) > ad_idx:
            ad = parts[ad_idx]
            if "," in ad:
                ref_s, alt_s = ad.split(",", 1)
                try:
                    ref_c, alt_c = int(ref_s), int(alt_s)
                    total = ref_c + alt_c
                    if total > 0:
                        return alt_c / total
                except ValueError:
                    pass
    return None


def parse_vcf(
    *,
    path: Path | None = None,
    data: bytes | None = None,
) -> ParseReport:
    """Parse a VCF file into `ALTERATION_OBSERVED` proposal drafts."""
    stream, size = _open_vcf(path, data)
    drafts: list = []
    skipped: dict[str, int] = {}
    warnings: list[str] = []

    lines = stream.readlines()
    record_count = sum(1 for ln in lines if ln and not ln.startswith("#"))
    limit_err = check_input_limits(b" " * size, record_count=record_count)
    if limit_err:
        warnings.append(limit_err)
        return ParseReport(drafts=(), skipped=skipped, warnings=tuple(warnings))

    csq_fields: list[str] = []
    sample_names: tuple[str, ...] = ()
    row_num = 0

    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("##"):
            if "ID=CSQ" in line:
                csq_fields = _parse_csq_description(line)
            continue
        if line.startswith("#CHROM"):
            headers = line.lstrip("#").split("\t")
            if len(headers) > 9:
                sample_names = tuple(headers[9:])
            continue
        if not line:
            continue
        row_num += 1
        cols = line.split("\t")
        if len(cols) < 8:
            _increment_skip(skipped, "malformed_row")
            continue
        filt = cols[6]
        if filt not in _PASS_FILTERS and "PASS" not in filt.split(";"):
            _increment_skip(skipped, "filtered_record")
            continue
        ref, alt = cols[3], cols[4].split(",")[0]
        info = cols[7]
        fmt_col = cols[8] if len(cols) > 8 else ""
        sample_vals = cols[9:] if len(cols) > 9 else []

        gene, protein = _parse_ann_gene_protein(info)
        if not gene and csq_fields:
            gene, protein = _parse_csq_gene_protein(info, csq_fields)
        if not gene:
            gene = _parse_info_gene(info)
        if not gene:
            _increment_skip(skipped, "no_gene")
            continue
        if not protein:
            _increment_skip(skipped, "no_protein_annotation")
            continue

        variant_type = _variant_type(ref, alt)
        payload: dict = {
            "gene": normalize_gene(gene),
            "variant": protein,
            "variant_type": variant_type,
            "assay": "NGS (VCF)",
        }
        vaf = _parse_vaf(fmt_col, sample_vals)
        field_confidences = {
            "gene": 1.0,
            "variant": 1.0,
            "variant_type": 1.0,
            "assay": 1.0,
        }
        evidence: dict[str, dict] = {
            "gene": {"ref": f"row:{row_num}", "verified": True},
            "variant": {"ref": f"row:{row_num}", "verified": True},
        }
        if vaf is not None:
            payload["vaf"] = vaf
            field_confidences["vaf"] = 1.0
            evidence["vaf"] = {"ref": f"row:{row_num}", "verified": True}

        try_add_draft(
            drafts,
            skipped,
            event_type="ALTERATION_OBSERVED",
            payload=payload,
            field_confidences=field_confidences,
            evidence_spans=evidence,
            extractor=STRUCTURED_EXTRACTOR,
            generator_version=GENERATOR_VERSION,
        )

        # Sample header names must never appear in output (values are numeric/genotype only).
        for name in sample_names:
            if name in str(payload) or name in str(evidence):
                warnings.append("sample_name_leak_detected")

    return ParseReport(drafts=tuple(drafts), skipped=skipped, warnings=tuple(warnings))


def _increment_skip(skipped: dict[str, int], reason: str) -> None:
    skipped[reason] = skipped.get(reason, 0) + 1


__all__ = ["parse_vcf"]
