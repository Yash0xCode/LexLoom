"""Canonical deterministic citation and claim-grounding validator.

Adapted from bns-legal-rag/src/agent/nodes/citation_validator.py. LexLoom
extends the source membership check with structured validation records, source
metadata matching, prose-section detection, and conservative claim grounding.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

_SECTION_RE = re.compile(r"\d+[A-Za-z]?")
_EXPLICIT_SECTION_RE = re.compile(
    r"\b(BNS|BNSS|BSA|IPC|CrPC|IEA)\s+(?:Sections?\s+)?"
    r"(\d+[A-Za-z]?(?:\(\d+\))?(?:\s*(?:,|and|or|/|&)\s*\d+[A-Za-z]?(?:\(\d+\))?)*)",
    re.IGNORECASE,
)
_PROSE_SECTION_RE = re.compile(r"\bSections?\s+(\d+[A-Za-z]?(?:\(\d+\))?)", re.IGNORECASE)
_CLAIM_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_LEGAL_CLAIM_RE = re.compile(
    r"\b(section|article|act|offence|offense|arrest|bail|punishment|liable|prohibited|"
    r"cognizable|evidence|court|police|shall|must|right|penalty)\b",
    re.IGNORECASE,
)

_ACT_ALIASES = {
    "BNS": "BHARATIYA NYAYA SANHITA",
    "BNSS": "BHARATIYA NAGARIK SURAKSHA SANHITA",
    "BSA": "BHARATIYA SAKSHYA ADHINIYAM",
    "IPC": "INDIAN PENAL CODE",
    "CRPC": "CODE OF CRIMINAL PROCEDURE",
    "IEA": "INDIAN EVIDENCE ACT",
}


@dataclass(frozen=True)
class CitationValidationItem:
    valid: bool
    citation: str
    source_id: str = ""
    source_type: str = ""
    act_name: str = ""
    section: str = ""
    reason: str = ""
    confidence: float = 0.0
    supported: bool = False
    issues: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ClaimGrounding:
    claim: str
    citation_keys: list[str]
    grounded: bool
    confidence: float
    reason: str


@dataclass(frozen=True)
class CitationValidationSummary:
    valid: bool
    supported: bool
    grounding_status: str
    items: list[CitationValidationItem]
    claims: list[ClaimGrounding]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "supported": self.supported,
            "grounding_status": self.grounding_status,
            "items": [asdict(item) for item in self.items],
            "claims": [asdict(claim) for claim in self.claims],
            "warnings": self.warnings,
        }


def normalize_section(section: str) -> str:
    match = _SECTION_RE.match((section or "").strip())
    return match.group(0) if match else (section or "").strip().upper()


def normalize_act(act: str) -> str:
    value = re.sub(r"[^A-Z0-9 ]+", " ", (act or "").upper()).strip()
    return _ACT_ALIASES.get(value, value)


def _source_key(act: str, section: str) -> tuple[str, str]:
    return normalize_act(act), normalize_section(section)


def _citation_value(citation: Any, name: str, fallback: str = "") -> str:
    return str(getattr(citation, name, citation.get(name, fallback) if isinstance(citation, dict) else fallback) or "").strip()


def _source_value(source: Any, name: str, fallback: str = "") -> str:
    return str(getattr(source, name, source.get(name, fallback) if isinstance(source, dict) else fallback) or "").strip()


def _citation_text(citation: Any) -> str:
    act = _citation_value(citation, "act")
    section = _citation_value(citation, "section_number", _citation_value(citation, "section_id"))
    return f"{act} {section}".strip()


def _extract_prose_sections(answer: str) -> list[tuple[str | None, str]]:
    explicit: list[tuple[str | None, str]] = []
    for match in _EXPLICIT_SECTION_RE.finditer(answer or ""):
        for section in re.findall(r"\d+[A-Za-z]?(?:\(\d+\))?", match.group(2)):
            explicit.append((match.group(1), section))
    without_explicit = _EXPLICIT_SECTION_RE.sub("", answer or "")
    return [*explicit, *[(None, m.group(1)) for m in _PROSE_SECTION_RE.finditer(without_explicit)]]


def _token_overlap(left: str, right: str) -> float:
    left_tokens = set(re.findall(r"[a-zA-Z]{4,}", left.lower()))
    right_tokens = set(re.findall(r"[a-zA-Z]{4,}", right.lower()))
    if not left_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens)


def validate_legal_answer(answer: str, citations: Iterable[Any], retrieved: Iterable[Any]) -> CitationValidationSummary:
    """Validate structured citations and ground legal claims against retrieved records."""
    sources = list(retrieved)
    source_by_key: dict[tuple[str, str], list[Any]] = {}
    for source in sources:
        key = _source_key(_source_value(source, "act_name", _source_value(source, "act")), _source_value(source, "section_number", _source_value(source, "section_id")))
        source_by_key.setdefault(key, []).append(source)

    citation_list = list(citations)
    items: list[CitationValidationItem] = []
    structured_keys: set[tuple[str, str]] = set()
    for citation in citation_list:
        act = _citation_value(citation, "act")
        section = _citation_value(citation, "section_number", _citation_value(citation, "section_id"))
        key = _source_key(act, section)
        structured_keys.add(key)
        candidates = source_by_key.get(key, [])
        chunk_id = _citation_value(citation, "chunk_id", _citation_value(citation, "source_id"))
        if chunk_id:
            candidates = [source for source in candidates if _source_value(source, "chunk_id") == chunk_id]
        issues: list[str] = []
        if not act or not section:
            issues.append("missing_act_or_section")
        if not candidates:
            issues.append("source_not_retrieved_or_metadata_mismatch")
        source = candidates[0] if candidates else None
        quote = _citation_value(citation, "quote", _citation_value(citation, "relevance_snippet"))
        source_text = _source_value(source, "chunk_text", _source_value(source, "text")) if source else ""
        if quote and source_text and _token_overlap(quote, source_text) < 0.25:
            issues.append("citation_quote_not_found_in_source")
        items.append(
            CitationValidationItem(
                valid=not issues,
                citation=_citation_text(citation),
                source_id=_source_value(source, "chunk_id") if source else chunk_id,
                source_type=_source_value(source, "metadata").split(".")[0] if source else "",
                act_name=_source_value(source, "act_name", act) if source else act,
                section=_source_value(source, "section_number", section) if source else section,
                reason="validated_against_retrieved_source" if not issues else ";".join(issues),
                confidence=1.0 if not issues else 0.0,
                supported=not issues,
                issues=issues,
            )
        )

    for act, section in _extract_prose_sections(answer):
        key = _source_key(act or "", section)
        if act and key not in structured_keys:
            items.append(CitationValidationItem(False, f"{act} {section}", section=section, reason="prose_citation_not_structured", issues=["prose_citation_not_structured"]))
        elif not act and normalize_section(section) not in {key_section for _, key_section in structured_keys}:
            items.append(CitationValidationItem(False, f"SECTION {section}", section=section, reason="prose_section_not_supported", issues=["prose_section_not_supported"]))

    claims: list[ClaimGrounding] = []
    for claim in _CLAIM_SPLIT_RE.split((answer or "").strip()):
        claim = claim.strip()
        if not claim or not _LEGAL_CLAIM_RE.search(claim) or claim.lower().startswith(("this is statutory", "consult a qualified")):
            continue
        claim_keys = [item.citation for item in items if item.valid]
        supporting_sources = [source for source in sources if _source_key(_source_value(source, "act_name"), _source_value(source, "section_number")) in structured_keys]
        overlap = max((_token_overlap(claim, _source_value(source, "chunk_text", _source_value(source, "text"))) for source in supporting_sources), default=0.0)
        grounded = bool(claim_keys) and overlap >= 0.12
        claims.append(ClaimGrounding(claim, claim_keys, grounded, round(overlap, 3), "source_text_overlap" if grounded else "no_retrieved_text_support"))

    warnings = [item.reason for item in items if not item.valid]
    if not citation_list:
        warnings.append("no_citations")
    unsupported = [claim for claim in claims if not claim.grounded]
    valid = bool(citation_list) and bool(items) and all(item.valid for item in items)
    supported = valid and not unsupported
    return CitationValidationSummary(valid, supported, "grounded" if supported else "needs_repair", items, claims, list(dict.fromkeys(warnings)))
