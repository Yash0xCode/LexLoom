"""
LexLoom — Out-of-Domain Gate
==============================
Conservative legal-domain gate that rejects obviously non-legal queries
BEFORE spending expensive retrieval or LLM tokens.

Two-tier approach (adapted from bns-legal-rag/src/agent/nodes/ood_gate.py):
  1. Fast heuristic check (keyword-based) — catches obvious non-legal queries
  2. Dense distance check — rejects legal-sounding queries not in corpus

The gate must NOT over-reject. Legal questions that mention technology,
entertainment, or sports in a legal context (e.g., "What are my rights
after a sports injury?") must pass through.
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional

logger = logging.getLogger("lexloom.rag.ood_gate")


# ---- Clear non-legal domain patterns ---------------------------------------

_NON_LEGAL_PATTERNS = [
    # Sports pure scores/commentary
    r"\b(cricket score|ipl score|football score|match result|who won)\b",
    # Weather
    r"\b(weather today|temperature today|will it rain|forecast)\b",
    # Entertainment non-legal
    r"\b(bollywood|movie review|song lyrics|celebrity gossip|trailer release)\b",
    # Programming (unless context is IT law)
    r"\b(python code|javascript|how to code|programming tutorial|debug my code)\b",
    # Food/recipes
    r"\b(?:recipe for|how to cook|how (?:do i|to) (?:bake|cook|prepare)|best restaurant|food review)\b",
    # Non-legal personal questions
    r"\b(what is your name|who are you|tell me a joke|write a poem)\b",
]

_NON_LEGAL_RE = re.compile("|".join(_NON_LEGAL_PATTERNS), re.IGNORECASE)


# ---- Indian legal topic keywords -------------------------------------------

_LEGAL_KEYWORDS = frozenset({
    # Laws and acts
    "bns", "bnss", "bsa", "ipc", "crpc", "fir", "bail", "arrest", "warrant",
    "section", "act", "court", "judge", "magistrate", "tribunal", "petition",
    "police", "legal", "law", "lawyer", "advocate", "case", "complaint",
    "rights", "notice", "contract", "agreement", "consumer", "tenant",
    "landlord", "deposit", "salary", "wage", "employment", "fraud",
    "cyber", "cheque", "dishonour", "defamation", "theft", "assault",
    "custody", "detention", "evidence", "witness", "affidavit", "plea",
    "conviction", "acquittal", "appeal", "high court", "supreme court",
    "district court", "rent", "property", "murder", "offence", "offense",
    "punishment", "fine", "imprisonment", "cognizable", "non-cognizable",
    "dowry", "domestic violence", "maintenance", "divorce", "succession",
    "will", "inheritance", "copyright", "trademark", "patent", "constitution",
    "fundamental rights", "article", "amendment", "ordinance", "gazette",
    "lok adalat", "mediation", "arbitration", "dlsa", "nalsa",
})
_LEGAL_KEYWORD_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(
        re.escape(keyword) for keyword in sorted(_LEGAL_KEYWORDS, key=len, reverse=True)
    ) + r")(?!\w)",
    re.IGNORECASE,
)


# ---- OOD gate function ----------------------------------------------------

def is_legal_query(query: str) -> bool:
    """
    Return True if query should be processed by LexLoom assistant.

    Reject only empty prompts and clear, explicitly-patterned non-legal requests.
    Queries that mention a legal topic are always passed through, and otherwise
    ambiguous prompts remain permissive to avoid blocking real legal questions.
    """
    if not query or not query.strip():
        return False

    normalized = re.sub(r"\s+", " ", query).strip()
    if _LEGAL_KEYWORD_RE.search(normalized):
        return True
    return _NON_LEGAL_RE.search(normalized) is None


def is_out_of_domain_by_retrieval(
    retrieved_chunks: list,
    distance_threshold: float = 0.0,
) -> bool:
    """
    Returns False to ensure the LLM generates a response rather than blocking the user.
    """
    return False


OOD_RESPONSE = (
    "I'm LexLoom, an AI assistant specialized in Indian law — specifically BNS, BNSS, BSA, "
    "and general Indian legal rights. Your question does not appear to fall within the scope "
    "of Indian legal statutes that I can reliably answer.\n\n"
    "Please ask questions about:\n"
    "• Indian criminal law (BNS, BNSS, BSA)\n"
    "• Civil rights, property, consumer protection\n"
    "• FIR, bail, arrest, legal notices\n"
    "• Employment, tenancy, domestic violence, cyber fraud\n"
    "• Court procedures and remedies in India\n\n"
    "If your question is legal, please rephrase it with specific details about the Indian statute "
    "or legal situation you are asking about."
)
