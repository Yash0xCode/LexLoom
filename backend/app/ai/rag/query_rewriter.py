"""
LexLoom — Query Rewriter & Intent Expander
============================================
Query analysis and rewriting to improve retrieval quality.
Adapted from bns-legal-rag/src/agent/nodes/rewriter.py and intent_expander.py.

Strategies:
  1. Legal terminology normalization (IPC → BNS section mapping)
  2. HyDE-style hypothetical document expansion for dense retrieval
  3. Sub-query decomposition for complex multi-part questions
  4. OOD-triggered rephrasing (when initial retrieval fails)
"""

from __future__ import annotations

import logging
import re
import asyncio
from typing import List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger("lexloom.rag.query_rewriter")


class RewrittenQuery(BaseModel):
    """Structured rewrite output adapted from bns-legal-rag's rewriter node."""

    query: str = Field(description="A single focused query for the next retrieval pass")


# ---- Old law → New law mappings -----------------------------------------

_IPC_TO_BNS = {
    "302": "BNS 103",  # Murder
    "307": "BNS 109",  # Attempt to murder
    "376": "BNS 63",   # Rape
    "420": "BNS 318",  # Cheating
    "406": "BNS 316",  # Criminal breach of trust
    "498a": "BNS 85",  # Cruelty to wife
    "506": "BNS 351",  # Criminal intimidation
    "304b": "BNS 80",  # Dowry death
    "379": "BNS 303",  # Theft
    "392": "BNS 309",  # Robbery
}

_CRPC_TO_BNSS = {
    "154": "BNSS 173",  # FIR
    "41a": "BNSS 35",   # Notice of appearance
    "156": "BNSS 175",  # Investigation
    "167": "BNSS 187",  # Custody
    "438": "BNSS 482",  # Anticipatory bail
    "439": "BNSS 483",  # Regular bail
    "482": "BNSS 528",  # Inherent powers
    "125": "BNSS 144",  # Maintenance
}

_SECTION_LOOKUP = {**_IPC_TO_BNS, **_CRPC_TO_BNSS}


def normalize_legal_references(query: str) -> str:
    """
    Replace old law references (IPC/CrPC) with new law equivalents (BNS/BNSS).
    Preserves the original query structure.
    """
    normalized = query

    # Pattern: IPC section numbers (e.g., "IPC 302", "section 302 IPC", "sec 420")
    ipc_pattern = re.compile(
        r'\b(?:section|sec\.?|s\.)?\s*(\d{2,3}[a-zA-Z]?)\s*(?:of\s+)?(?:ipc|indian penal code)\b',
        re.IGNORECASE
    )
    for match in ipc_pattern.finditer(query):
        sec_num = match.group(1).lower().replace(" ", "")
        if sec_num in _IPC_TO_BNS:
            replacement = _IPC_TO_BNS[sec_num]
            normalized = normalized.replace(match.group(0), f"{replacement} (formerly IPC {sec_num})", 1)
            logger.debug("IPC → BNS: %s → %s", sec_num, replacement)

    # Pattern: CrPC section numbers
    crpc_pattern = re.compile(
        r'\b(?:section|sec\.?|s\.)?\s*(\d{2,3}[a-zA-Z]?)\s*(?:of\s+)?(?:crpc|criminal procedure code)\b',
        re.IGNORECASE
    )
    for match in crpc_pattern.finditer(query):
        sec_num = match.group(1).lower().replace(" ", "")
        if sec_num in _CRPC_TO_BNSS:
            replacement = _CRPC_TO_BNSS[sec_num]
            normalized = normalized.replace(match.group(0), f"{replacement} (formerly CrPC {sec_num})", 1)

    # Replace "IEA" with "BSA" (Bharatiya Sakshya Adhiniyam replaces IEA)
    normalized = re.sub(r'\bIEA\b|\bIndian Evidence Act\b', 'BSA (Bharatiya Sakshya Adhiniyam)', normalized, flags=re.IGNORECASE)

    return normalized


def expand_legal_intent(query: str) -> List[str]:
    """
    Expand a legal query into multiple targeted sub-queries for better retrieval.
    Returns a list of queries (original + expanded variants).
    """
    queries = [query]
    q_lower = query.lower()

    # FIR-related expansion
    if "fir" in q_lower or "first information report" in q_lower:
        queries.append("FIR registration Section 173 BNSS complaint procedure")
        queries.append("police refusal to register FIR Lalita Kumari Supreme Court")

    # Bail-related expansion
    if "bail" in q_lower:
        if "anticipatory" in q_lower:
            queries.append("anticipatory bail Section 482 BNSS conditions")
        else:
            queries.append("bail application Section 483 BNSS bailable non-bailable offense")

    # Arrest-related expansion
    if "arrest" in q_lower:
        queries.append("arrest without warrant Section 35 BNSS police powers D.K. Basu guidelines")
        queries.append("rights upon arrest Article 22 Constitution legal counsel")

    # Consumer rights
    if any(k in q_lower for k in ["consumer", "refund", "defective", "product"]):
        queries.append("consumer protection act 2019 defective goods refund ecommerce rules")

    # Cyber fraud & Banking unauthorized debits
    if any(k in q_lower for k in ["cyber", "online fraud", "upi fraud", "bank fraud", "otp", "debited", "unauthorized", "unauthorised", "banking", "liability", "transferred"]):
        queries.append("RBI zero liability circular unauthorized electronic banking transactions shadow credit 10 days")
        queries.append("Reserve Bank Integrated Ombudsman Scheme 2021 complaint cms portal")
        queries.append("Section 43A 66C 66D IT Act 2000 identity theft deficiency in banking service")

    # Domestic violence
    if any(k in q_lower for k in ["domestic violence", "498a", "cruelty wife", "dowry", "husband cruelty"]):
        queries.append("domestic violence Protection of Women from Domestic Violence Act 2005")
        queries.append("cruelty to wife BNS Section 85 dowry prohibition")

    # Criminal threats, intimidation & harassment
    if any(k in q_lower for k in ["threat", "threaten", "harass", "intimidation", "abuse", "danger", "scared", "blackmail"]):
        queries.append("criminal intimidation Section 351 BNS injury to person property or reputation")
        queries.append("cognizable offence police FIR Section 173 BNSS complaint procedure")
        queries.append("electronic evidence audio video recording Section 61 63 BSA")

    # Legal notice & Demand notice drafting
    if any(k in q_lower for k in ["notice", "demand notice", "legal notice", "draft a notice", "draft notice", "draft demand"]):
        queries.append("Model Tenancy Act Section 21 legal notice for recovery of rental security deposit")
        queries.append("Transfer of Property Act Section 108 demand notice 15 days deadline")

    # Tenancy, landlord & rental security deposit
    if any(k in q_lower for k in ["landlord", "tenant", "tenancy", "rent", "deposit", "lease", "eviction", "paint", "wear and tear", "painting"]):
        queries.append("Transfer of Property Act Section 108(m) reasonable wear and tear exception security deposit")
        queries.append("Model Tenancy Act Section 13 security deposit refund Section 15 landlord maintenance painting")
        queries.append("Consumer Protection Act 2019 deficiency in service refund of rental security deposit")

    # Essential services & utilities (electricity, water, eviction)
    if any(k in q_lower for k in ["electricity", "water", "utility", "power", "meter", "cut off", "disconnect", "lockout", "evict"]):
        queries.append("Model Tenancy Act Section 20 withholding essential supply or services electricity water prohibited")
        queries.append("Maharashtra Rent Control Act Section 29 Delhi Rent Control Act Section 45 cutting essential services")
        queries.append("Article 21 Constitution fundamental right to electricity water Specific Relief Act Section 6")

    # Deduplication while preserving order
    seen = set()
    unique = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            unique.append(q)

    return unique[:4]  # Cap at 4 sub-queries


def rewrite_for_retrieval(
    query: str,
    reason: str = "low_relevance",
    invalid_citations: Optional[List[str]] = None,
    use_ollama: bool = True,
) -> str:
    """
    Rewrite a query to improve retrieval on next attempt.
    Adapted from bns-legal-rag/src/agent/nodes/rewriter.py.

    reason: why we're rewriting ("low_relevance" | "invalid_citation" | "unfaithful_answer")
    Falls back to rule-based rewriting if Ollama unavailable.
    """
    normalized = normalize_legal_references(query)

    # Prefer the shared structured LLM abstraction used by LexLoom. This preserves
    # the source workflow's schema-constrained rewrite rather than free-form text.
    rewritten = _rewrite_via_shared_llm(normalized, reason, invalid_citations)
    if rewritten and rewritten.strip() and rewritten != normalized:
        return rewritten

    # Ollama direct call remains a provider-local fallback for offline setups.
    if use_ollama:
        rewritten = _rewrite_via_ollama(normalized, reason, invalid_citations)
        if rewritten and rewritten.strip() and rewritten != normalized:
            logger.info("Query rewritten via Ollama [%s]: '%s' → '%s'", reason, query[:60], rewritten[:60])
            return rewritten

    # Rule-based fallback rewriting
    return _rule_based_rewrite(normalized, reason, invalid_citations)


def _rewrite_via_shared_llm(
    query: str,
    reason: str,
    invalid_citations: Optional[List[str]],
) -> Optional[str]:
    """Use LLMClient JSON mode to implement the source structured rewriter."""
    try:
        from app.ai.llm.client import LLMClient

        prompt = (
            "You are an Indian legal retrieval query rewriter. Return JSON with one key, "
            "query. Rewrite the input into one focused query for BNS, BNSS, or BSA retrieval. "
            f"Reason: {reason}. Invalid citations: {', '.join(invalid_citations or []) or '(none)'}.\n"
            f"Input: {query}"
        )
        result = asyncio.run(
            LLMClient().complete_structured(
                messages=[{"role": "user", "content": prompt}],
                response_model=RewrittenQuery,
                step="query_rewrite",
            )
        )
        rewritten = result["parsed"].query.strip()
        return rewritten if 5 < len(rewritten) < 300 else None
    except Exception as exc:
        logger.debug("Shared structured query rewrite unavailable: %s", exc)
        return None


def _rewrite_via_ollama(
    query: str,
    reason: str,
    invalid_citations: Optional[List[str]],
) -> Optional[str]:
    """Try Ollama to rewrite the query for better retrieval."""
    try:
        from app.ai.llm.ollama_client import get_ollama_client
        client = get_ollama_client()
        if not client.is_available():
            return None

        invalid_str = ", ".join(invalid_citations or []) or "none"
        system = (
            "You are a legal search query rewriter for Indian law. "
            "Rewrite the query to better retrieve relevant legal sections from BNS, BNSS, BSA. "
            "Output ONLY the rewritten query, nothing else."
        )
        prompt = (
            f"Original query: {query}\n"
            f"Reason for rewriting: {reason}\n"
            f"Invalid/hallucinated citations to avoid: {invalid_str}\n\n"
            f"Rewritten query (one sentence, specific to Indian law):"
        )
        resp = client.generate(prompt, system=system, temperature=0.0, max_tokens=150)
        rewritten = resp.get("content", "").strip()
        # Sanity check: must be non-empty and not too long
        if 5 < len(rewritten) < 300:
            return rewritten
    except Exception as e:
        logger.debug("Ollama query rewrite failed: %s", e)
    return None


def _rule_based_rewrite(
    query: str,
    reason: str,
    invalid_citations: Optional[List[str]],
) -> str:
    """Rule-based query rewriting fallback."""
    if reason == "invalid_citation" and invalid_citations:
        # Remove the hallucinated citations from the query and add a correction hint
        rewritten = query
        for cite in invalid_citations:
            rewritten = rewritten.replace(cite, "")
        return f"{rewritten.strip()} relevant Indian legal provisions"

    if reason == "low_relevance":
        # Add BNS/BNSS/BSA context
        return f"{query} Indian law BNS BNSS BSA legal provision"

    return query
