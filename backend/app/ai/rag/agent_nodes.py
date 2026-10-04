"""Source-shaped LangGraph control nodes adapted from bns-legal-rag.

The source uses instructor-backed structured outputs. LexLoom keeps the same
Pydantic decision boundaries but routes calls through its canonical LLMClient.
When Ollama is unavailable, scope and intent use the existing deterministic
LexLoom guards rather than inventing an answer.
"""

from __future__ import annotations

import asyncio
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.ai.rag.ood_gate import is_legal_query
from app.ai.rag.query_rewriter import expand_legal_intent


class RouteDecision(BaseModel):
    route: Literal["legal", "out_of_scope", "needs_clarification"] = Field(
        description="legal | out_of_scope | needs_clarification"
    )


class SubQueries(BaseModel):
    sub_queries: list[str] = Field(
        description="One to five focused retrieval queries for the legal question"
    )


class FaithfulnessDecision(BaseModel):
    faithful: bool
    unsupported_claims: list[str] = Field(default_factory=list)


def _structured_call(prompt: str, response_model: type[BaseModel], step: str):
    from app.ai.llm.client import LLMClient
    from app.ai.llm.ollama_client import get_ollama_client

    if not get_ollama_client().is_available():
        return None
    try:
        result = asyncio.run(
            LLMClient().complete_structured(
                messages=[{"role": "user", "content": prompt}],
                response_model=response_model,
                step=step,
            )
        )
        return result["parsed"]
    except Exception:
        return None


def classify_query(query: str):
    """Adapt bns-legal-rag's structured router with LexLoom scope fallback."""
    decision = _structured_call(
        "Classify this Indian legal assistant query as JSON route legal, "
        "out_of_scope, or needs_clarification. Legal includes criminal, civil, "
        "consumer, tenancy, employment, evidence, and procedure.\nQuery: " + query,
        RouteDecision,
        "rag_router",
    )
    if decision is not None:
        return decision.route
    return "legal" if is_legal_query(query) else "out_of_scope"


def expand_query_intent(query: str) -> list[str]:
    """Adapt the source intent-expander; retain deterministic local expansion offline."""
    decision = _structured_call(
        "Return JSON with key sub_queries containing 1-5 focused retrieval queries "
        "for this Indian legal question. Preserve exact act/section references.\nQuery: " + query,
        SubQueries,
        "rag_intent_expansion",
    )
    if decision is not None:
        values = []
        seen = set()
        for value in decision.sub_queries:
            value = value.strip()
            if value and value.lower() not in seen:
                seen.add(value.lower())
                values.append(value)
        if values:
            return values[:5]
    return expand_legal_intent(query)


def check_faithfulness(query: str, answer: str, context: str) -> Optional[FaithfulnessDecision]:
    """Adapt the source checker node using structured shared-LLM output."""
    return _structured_call(
        "Check whether the answer is fully supported by the supplied legal context. "
        "Return JSON with faithful boolean and unsupported_claims list.\n"
        f"Question: {query}\nAnswer: {answer}\nContext:\n{context[:10000]}",
        FaithfulnessDecision,
        "rag_faithfulness_check",
    )
