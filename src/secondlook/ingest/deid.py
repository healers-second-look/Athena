"""Local, deterministic de-identification for RawDocument text."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from secondlook.ingest.convert.types import RawDocument

DEID_VERSION: Final = "deid-1"
_SENTINEL: object = object()
# Test-only: skip pattern categories so residual check can be exercised.
_TEST_PATTERN_SKIP: set[str] = set()

REPLACEMENTS: dict[str, str] = {
    "NAME": "[NAME]",
    "ID": "[ID]",
    "DOB": "[DOB]",
    "PHONE": "[PHONE]",
    "EMAIL": "[EMAIL]",
    "ADDRESS": "[ADDRESS]",
    "AADHAAR": "[AADHAAR]",
    "PAN": "[PAN]",
    "CLINICIAN": "[CLINICIAN]",
    "URL": "[URL]",
    "KNOWN": "[KNOWN]",
}

Category = str


@dataclass(frozen=True)
class Redaction:
    start: int
    end: int
    category: Category


@dataclass(frozen=True)
class OffsetMapping:
    """Maps a span in de-identified text to the original document span."""

    deid_start: int
    deid_end: int
    orig_start: int
    orig_end: int
    page_number: int | None
    word_indices: tuple[int, ...]


class DeidentifiedText(str):
    """De-identified document body; only constructible via deidentify()."""

    deid_version: str
    page_offsets: tuple[tuple[int, int, int], ...]

    def __new__(
        cls,
        value: str,
        *,
        deid_version: str,
        page_offsets: tuple[tuple[int, int, int], ...],
        _sentinel: object,
    ) -> DeidentifiedText:
        if _sentinel is not _SENTINEL:
            raise TypeError("DeidentifiedText cannot be constructed directly; call deidentify()")
        obj = str.__new__(cls, value)
        obj.deid_version = deid_version
        obj.page_offsets = page_offsets
        return obj


@dataclass(frozen=True)
class DeidResult:
    text: DeidentifiedText
    redactions: tuple[Redaction, ...]
    counts: dict[str, int]
    blocked: bool
    block_reasons: tuple[str, ...]
    age_years: int | None
    offset_map: tuple[OffsetMapping, ...]


# A bare "Name" label only counts at the start of a line or after a column gap
# (2+ spaces, a tab or a pipe): "Test Name:", "Drug name:" are clinical labels.
_LABEL_PATTERN = re.compile(
    r"(?im)("
    r"\bpatient'?s?\s*name|(?:^|(?<=\s\s)|(?<=\t)|(?<=\|))[ \t]*name|\buhid|\bmrn|"
    r"\bip\s*no\.?|\bop\s*no\.?|\breg(?:istration)?\.?\s*no\.?|"
    r"\blab\s*no\.?|\baccession\s*no\.?|\bsample\s*id|\bdob|\bdate\s*of\s*birth|"
    r"\bage\s*/\s*(?:sex|gender)|"
    r"\baddress|\bmobile(?:\s*no\.?)?|\bphone(?:\s*no\.?)?|\bcontact\s*no\.?|"
    r"\breferred\s*by|\bref\.?\s*(?:by|dr\.?)|\bconsultant"
    r")\s*[:#\-]\s*",
)

# Shapes of the value that follows each kind of label. A label only claims a
# value of its own shape, so "Test: Hb  Result: 11.2 g/dL" on the same line
# is never swallowed as part of a name or an ID.
# A name token never swallows the next field's label: OCR often joins table
# columns with a single space ("Kavya Raghunathan Age/Sex: 52/F").
_LABEL_WORDS = (
    r"(?:Age|Sex|Gender|UHID|MRN|DOB|Date|Mobile|Phone|Ph|Address|Ref|Referred|"
    r"Consultant|IP|OP|Reg|Lab|Sample|Accession|Specimen|Ward|Bed)\b"
)
_NAME_TOKEN = r"(?!" + _LABEL_WORDS + r")(?:[A-Z][A-Za-z'\-]*\.?|[A-Z]\.)"
_NAME_VALUE = re.compile(
    r"(?:(?:Mr|Mrs|Ms|Smt|Shri|Sri|Kumari|Kum|Master|Baby|MR|MRS|SMT|SHRI)\.?[ \t]+)?"
    + _NAME_TOKEN
    + r"(?: "
    + _NAME_TOKEN
    + r"){0,4}"
)
_ID_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9/\-.]*")
_DATE_VALUE = re.compile(
    r"\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}|\d{4}[\-/.]\d{1,2}[\-/.]\d{1,2}"
    r"|\d{1,2}[ \-][A-Za-z]{3,9}[ \-,]+\d{2,4}"
)
_PHONE_VALUE = re.compile(r"\+?[\d][\d \-]{6,16}\d")
_ADDRESS_CONTINUATION_LINES = 3

_EMAIL = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_URL = re.compile(
    r"https?://[^\s<>\"']+",
    re.I,
)
_AADHAAR = re.compile(r"\b(?:\d{4}[\s\-]?\d{4}[\s\-]?\d{4}|\d{12})\b")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_MOBILE = re.compile(r"(?:\+91[\s\-]?)?[6-9]\d{9}\b")
_LANDLINE = re.compile(r"\b0\d{2,4}[\s\-]?\d{6,8}\b")
_DOB = re.compile(
    r"\b(?:\d{1,2}[\-/]\d{1,2}[\-/]\d{2,4}|\d{4}[\-/]\d{1,2}[\-/]\d{1,2})\b",
)
_PIN = re.compile(r"\b\d{6}\b")
# Hospital-style record numbers (UHID/MRN/IP/lab numbers) even when the label
# next to them is missing or garbled by OCR: 1-4 capitals, optional separator,
# 5-10 digits. Public identifiers that look the same are excluded: trial ids
# (NCT), RefSeq/Ensembl/ClinVar/COSMIC/dbSNP accessions.
_RECORD_ID = re.compile(
    r"\b(?!NCT|NM|NP|NC|NG|NR|XM|XP|ENS|RCV|VCV|SCV|COSM|COSV|RS|GCST|PMC|PMID|DOI)"
    r"[A-Z]{1,4}[\-/]?\d{5,10}\b"
)
# "Dr"/"DR" is matched case-insensitively, the name tokens are not: a name
# must be capitalised, so "Dr. to review" redacts nothing. [ \t] (never \s)
# keeps a match from running onto the next line.
_DR = re.compile(
    r"\b[Dd][Rr]\.?[ \t]+((?:[A-Z][a-zA-Z'\-]*\.?|[A-Z]\.)(?: (?:[A-Z][a-zA-Z'\-]*\.?"
    r"|[A-Z]\.)){0,3})"
)
# Honorific + capitalised name anywhere in the text (Indian honorifics
# included). Upper-case "MS" is left out: in reports it is far more often a
# clinical abbreviation than a title.
_TITLE_NAME = re.compile(
    r"\b(?:Mr|Mrs|Ms|Smt|Shri|Sri|Kumari|Kum|Master|Baby|MR|MRS|SMT|SHRI|MASTER|BABY)\.?[ \t]+"
    r"((?:[A-Z][a-zA-Z'\-]*\.?|[A-Z]\.)(?: (?:[A-Z][a-zA-Z'\-]*\.?|[A-Z]\.)){0,3})"
)
_AGE_SEX = re.compile(
    r"(?i)age\s*/\s*(?:sex|gender)\s*[:#\-]?\s*(\d{1,3})\s*/\s*([MFmf]|male|female)\b",
)


def deidentify(
    doc: RawDocument,
    *,
    known_identifiers: Sequence[str] = (),
    reference_date: date | None = None,
) -> DeidResult:
    """Remove patient identifiers from document text; may block if residual PHI remains."""
    original = doc.text
    spans: list[tuple[int, int, Category]] = []
    age_years: int | None = None

    spans.extend(_known_identifier_spans(original, known_identifiers))
    age_state: dict[str, int | None] = {"age": None}
    spans.extend(_labelled_field_spans(original, reference_date, age_state))
    if age_state["age"] is not None:
        age_years = age_state["age"]

    spans.extend(_pattern_spans(original, skip_categories=_TEST_PATTERN_SKIP))
    spans.extend(_header_name_spans(original))

    merged = _merge_spans(spans)
    deid_text, redactions, offset_map, page_offsets = _apply_redactions(original, merged, doc)
    counts = _count_categories(redactions)

    blocked, reasons = _residual_check(str(deid_text), known_identifiers)
    deid = DeidentifiedText(
        deid_text,
        deid_version=DEID_VERSION,
        page_offsets=page_offsets,
        _sentinel=_SENTINEL,
    )
    return DeidResult(
        text=deid,
        redactions=redactions,
        counts=counts,
        blocked=blocked,
        block_reasons=reasons,
        age_years=age_years,
        offset_map=offset_map,
    )


def _norm_known(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _known_identifier_spans(text: str, known: Sequence[str]) -> list[tuple[int, int, Category]]:
    spans: list[tuple[int, int, Category]] = []
    lowered = text.lower()
    for raw in known:
        base = _norm_known(raw)
        if len(base) < 2:
            continue
        start = 0
        while True:
            idx = lowered.find(base, start)
            if idx < 0:
                break
            spans.append((idx, idx + len(base), "KNOWN"))
            start = idx + 1
        for token in base.split():
            if len(token) < 3:
                continue
            start = 0
            while True:
                idx = lowered.find(token, start)
                if idx < 0:
                    break
                spans.append((idx, idx + len(token), "KNOWN"))
                start = idx + 1
    return spans


def _label_category(label: str) -> Category:
    key = re.sub(r"\s+", " ", label.lower().strip())
    if re.search(r"age\s*/\s*(?:sex|gender)", key):
        return "AGE_SEX"
    if key in {"dob", "date of birth"}:
        return "DOB"
    if key in {"address"}:
        return "ADDRESS"
    if key.startswith(("mobile", "phone", "contact")):
        return "PHONE"
    if key.startswith(("referred", "ref", "consultant")):
        return "CLINICIAN"
    if key.endswith("name"):
        return "NAME"
    return "ID"


def _value_end_same_line(text: str, value_start: int, line_end: int) -> int:
    rest = text[value_start:line_end]
    next_label = _LABEL_PATTERN.search(rest)
    if next_label and next_label.start() > 0:
        return value_start + next_label.start()
    end = line_end
    while end > value_start and text[end - 1].isspace():
        end -= 1
    return end


def _parse_dob_age(dob_str: str, ref: date | None) -> int | None:
    parts = re.split(r"[\-/]", dob_str.strip())
    if len(parts) != 3:
        return None
    try:
        if len(parts[2]) == 4 and int(parts[2]) > 1000:
            y, mth, d = int(parts[2]), int(parts[1]), int(parts[0])
            if parts[0].isdigit() and int(parts[0]) > 31:
                y, mth, d = int(parts[0]), int(parts[1]), int(parts[2])
        elif len(parts[2]) <= 2:
            d, mth, y = int(parts[0]), int(parts[1]), int(parts[2])
            y += 2000 if y < 50 else 1900
        else:
            return None
        born = date(y, mth, d)
    except ValueError:
        return None
    ref_d = ref or date.today()
    years = ref_d.year - born.year - ((ref_d.month, ref_d.day) < (born.month, born.day))
    return years if 0 <= years <= 120 else None


def _labelled_field_spans(
    text: str,
    reference_date: date | None,
    age_holder: dict,
) -> list[tuple[int, int, Category]]:
    spans: list[tuple[int, int, Category]] = []
    for match in _AGE_SEX.finditer(text):
        try:
            age_holder["age"] = int(match.group(1))
        except ValueError:
            pass

    for match in _LABEL_PATTERN.finditer(text):
        label = match.group(1)
        cat = _label_category(label)
        line_end = text.find("\n", match.end())
        if line_end < 0:
            line_end = len(text)
        val_start = match.end()
        if cat == "AGE_SEX":
            continue
        val_end = _shaped_value_end(text, val_start, line_end, cat)
        if val_end <= val_start:
            continue
        if cat == "DOB":
            age = _parse_dob_age(text[val_start:val_end], reference_date)
            if age is not None and age_holder.get("age") is None:
                age_holder["age"] = age
        spans.append((val_start, val_end, cat))
    return spans


def _shaped_value_end(text: str, val_start: int, line_end: int, cat: Category) -> int:
    """End of the value a label of `cat` claims, or val_start when none fits."""
    if cat in {"NAME", "CLINICIAN"}:
        rx = _NAME_VALUE
        if cat == "CLINICIAN":
            dr = re.compile(r"[Dd][Rr]\.?[ \t]+")
            m_dr = dr.match(text, val_start, line_end)
            start = m_dr.end() if m_dr else val_start
            m = rx.match(text, start, line_end)
            return m.end() if m else val_start
        m = rx.match(text, val_start, line_end)
        return m.end() if m else val_start
    if cat == "DOB":
        m = _DATE_VALUE.match(text, val_start, line_end)
        return m.end() if m else val_start
    if cat == "PHONE":
        m = _PHONE_VALUE.match(text, val_start, line_end)
        return m.end() if m else val_start
    if cat == "ADDRESS":
        return _address_end(text, val_start, line_end)
    m = _ID_VALUE.match(text, val_start, line_end)
    return m.end() if m else val_start


def _address_end(text: str, val_start: int, line_end: int) -> int:
    """An address runs to the end of its line, plus up to a few continuation
    lines, stopping at a blank line or a line holding another label."""
    end = _value_end_same_line(text, val_start, line_end)
    pos = line_end
    for _ in range(_ADDRESS_CONTINUATION_LINES):
        if pos >= len(text):
            break
        nxt_end = text.find("\n", pos + 1)
        if nxt_end < 0:
            nxt_end = len(text)
        line = text[pos + 1 : nxt_end]
        if not line.strip() or _LABEL_PATTERN.search(line) or ":" in line:
            break
        if not _looks_like_address_line(line):
            break
        end = nxt_end
        while end > pos + 1 and text[end - 1].isspace():
            end -= 1
        pos = nxt_end
    return end


_ADDRESS_HINT = re.compile(
    r"(?i)\b(road|rd|street|st|nagar|colony|layout|lane|sector|block|flat|house|apartment|"
    r"apts?|village|post|district|dist|taluk|tehsil|city|state|india|pin)\b|\b\d{6}\b"
)


def _looks_like_address_line(line: str) -> bool:
    """A continuation line is treated as address only if it is short and has an
    address hint (street words, a PIN code) or is a short run of capitalised
    place-name words."""
    stripped = line.strip()
    if len(stripped) > 80:
        return False
    if _ADDRESS_HINT.search(stripped):
        return True
    words = re.findall(r"[A-Za-z]+", stripped)
    return 0 < len(words) <= 4 and all(w[0].isupper() for w in words)


def _in_address_block(text: str, start: int) -> bool:
    window_start = max(0, start - 120)
    snippet = text[window_start:start].lower()
    return "address" in snippet or "addr" in snippet


def _pattern_spans(
    text: str, *, skip_categories: set[str] | None = None
) -> list[tuple[int, int, Category]]:
    spans: list[tuple[int, int, Category]] = []
    skip = skip_categories or set()

    def add(rx: re.Pattern[str], cat: Category, predicate=None) -> None:
        if cat in skip:
            return
        for m in rx.finditer(text):
            if predicate and not predicate(m):
                continue
            spans.append((m.start(), m.end(), cat))

    add(_EMAIL, "EMAIL")
    add(
        _URL,
        "URL",
        lambda m: bool(re.search(r"\d", m.group(0))),
    )
    add(_AADHAAR, "AADHAAR")
    add(_PAN, "PAN")
    add(_RECORD_ID, "ID")
    add(_MOBILE, "PHONE")
    add(_LANDLINE, "PHONE")
    add(_DOB, "DOB", lambda m: _looks_like_dob_context(text, m.start()))
    add(
        _PIN,
        "ADDRESS",
        lambda m: _in_address_block(text, m.start()),
    )
    for m in _DR.finditer(text):
        spans.append((m.start(1), m.end(1), "CLINICIAN"))
    return spans


def _looks_like_dob_context(text: str, start: int) -> bool:
    window = text[max(0, start - 40) : start].lower()
    if "dob" in window or "birth" in window:
        return True
    return bool(re.search(r"age\s*/\s*(?:sex|gender)", window))


def _header_name_spans(text: str) -> list[tuple[int, int, Category]]:
    """Names introduced by an honorific (Mr./Smt./Shri/Baby ...), anywhere."""
    return [(m.start(1), m.end(1), "NAME") for m in _TITLE_NAME.finditer(text)]


def _merge_spans(spans: list[tuple[int, int, Category]]) -> list[tuple[int, int, Category]]:
    if not spans:
        return []
    spans.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    merged: list[tuple[int, int, Category]] = []
    cur_start, cur_end, cur_cat = spans[0]
    for start, end, cat in spans[1:]:
        if start <= cur_end:
            if (end - start) > (cur_end - cur_start):
                cur_start, cur_end, cur_cat = start, max(cur_end, end), cat
            else:
                cur_end = max(cur_end, end)
        else:
            merged.append((cur_start, cur_end, cur_cat))
            cur_start, cur_end, cur_cat = start, end, cat
    merged.append((cur_start, cur_end, cur_cat))
    return merged


def _page_for_span(
    doc: RawDocument, orig_start: int, orig_end: int
) -> tuple[int | None, tuple[int, ...]]:
    for page in doc.pages:
        if page.start <= orig_start < page.end:
            local_start = orig_start - page.start
            local_end = orig_end - page.start
            word_idxs = tuple(
                i for i, w in enumerate(page.words) if w.start < local_end and w.end > local_start
            )
            return page.number, word_idxs
    return None, ()


def _apply_redactions(
    original: str,
    spans: list[tuple[int, int, Category]],
    doc: RawDocument,
) -> tuple[str, tuple[Redaction, ...], tuple[OffsetMapping, ...], tuple[tuple[int, int, int], ...]]:
    redactions = tuple(Redaction(s, e, c) for s, e, c in spans)
    parts: list[str] = []
    offset_map: list[OffsetMapping] = []
    deid_cursor = 0
    orig_cursor = 0

    def map_orig_pos(pos: int) -> int:
        """Map an original index to de-identified index (pos at span boundary)."""
        d = 0
        o = 0
        for start, end, cat in sorted(spans, key=lambda t: t[0]):
            if pos <= start:
                return d + (pos - o)
            if o < start:
                d += start - o
                o = start
            repl_len = len(REPLACEMENTS.get(cat, "[ID]"))
            if pos <= end:
                return d
            d += repl_len
            o = end
        return d + (pos - o)

    for start, end, cat in sorted(spans, key=lambda t: t[0]):
        if end <= orig_cursor:
            continue
        if start < orig_cursor:
            start = orig_cursor
        if start > orig_cursor:
            parts.append(original[orig_cursor:start])
            deid_cursor += start - orig_cursor
        repl = REPLACEMENTS.get(cat, "[ID]")
        parts.append(repl)
        pg, word_idxs = _page_for_span(doc, start, end)
        offset_map.append(
            OffsetMapping(
                deid_start=deid_cursor,
                deid_end=deid_cursor + len(repl),
                orig_start=start,
                orig_end=end,
                page_number=pg,
                word_indices=word_idxs,
            )
        )
        deid_cursor += len(repl)
        orig_cursor = max(orig_cursor, end)

    parts.append(original[orig_cursor:])
    deid_text = "".join(parts)

    page_offsets = tuple(
        (page.number, map_orig_pos(page.start), map_orig_pos(page.end)) for page in doc.pages
    )
    return deid_text, redactions, tuple(offset_map), page_offsets


def _count_categories(redactions: tuple[Redaction, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in redactions:
        counts[r.category] = counts.get(r.category, 0) + 1
    return counts


def _residual_check(deid_text: str, known: Sequence[str]) -> tuple[bool, tuple[str, ...]]:
    reasons: list[str] = []
    checks: list[tuple[re.Pattern[str], str]] = [
        (_EMAIL, "EMAIL"),
        (_AADHAAR, "AADHAAR"),
        (_PAN, "PAN"),
        (_MOBILE, "PHONE"),
        (_LANDLINE, "PHONE"),
    ]
    for rx, name in checks:
        if rx.search(deid_text):
            reasons.append(f"residual_{name.lower()}")
    lowered = deid_text.lower()
    for raw in known:
        base = _norm_known(raw)
        if base and base in lowered:
            reasons.append("residual_known")
            break
    return bool(reasons), tuple(reasons)


def residual_patterns_only(text: str) -> list[str]:
    """Test hook: return residual category names without applying main rules."""
    blocked, reasons = _residual_check(text, ())
    _ = blocked
    return list(reasons)
