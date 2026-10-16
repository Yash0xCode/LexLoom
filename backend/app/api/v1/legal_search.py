"""
LexLoom — Legal Search API Endpoint
======================================
Provides /api/v1/legal-search for hybrid BM25 + Qdrant + RRF legal retrieval
with Ollama-grounded generation.

Endpoints:
  POST /api/v1/legal-search               — full RAG pipeline (search + generate)
  GET  /api/v1/legal-search/retrieve      — retrieval only (no generation)
  POST /api/v1/legal-search/suggest       — query expansion / sub-query suggestions
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_authenticated_user
from app.models.user import User

logger = logging.getLogger("lexloom.api.legal_search")

router = APIRouter(prefix="/legal-search", tags=["Legal Search"])


# Frontend categories are broader than the corpus's stored legal domains. Avoid
# treating a UI slug as an exact corpus taxonomy (for example, "cyber" would
# hide RBI banking-fraud passages tagged "consumer_protection").
_UI_TOPIC_DOMAIN_FILTERS = {
    "traffic": None,
    "consumer": "consumer_protection",
    "cyber": None,
    "tenant": None,
    "rights": None,
    "workplace": None,
}


def _resolve_domain_filter(domain_filter: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not domain_filter:
        return None, None
    topic = domain_filter.strip().casefold()
    if topic not in _UI_TOPIC_DOMAIN_FILTERS:
        return domain_filter, None

    resolved = _UI_TOPIC_DOMAIN_FILTERS[topic]
    if resolved:
        return resolved, None
    return None, (
        f"Topic '{topic}' does not map to one corpus domain; retrieval searched all "
        "currently indexed legal sources to avoid hiding relevant provisions."
    )


# ---- Request / Response Schemas -------------------------------------------

class LegalSearchRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=2000, description="Legal query text")
    case_id: Optional[str] = Field(None, description="Optionally scope retrieval to a specific case")
    domain_filter: Optional[str] = Field(None, description="Filter by legal domain (e.g. criminal_law)")
    mode: Literal["hybrid", "dense", "sparse"] = Field("hybrid", description="Retrieval mode")
    top_k: int = Field(8, ge=1, le=30, description="Number of chunks to return")
    include_case_evidence: bool = Field(False, description="Include case-private documents in retrieval")
    generate_answer: bool = Field(True, description="Generate a grounded LLM answer (slower)")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "Can police arrest me without a warrant for cheating case?",
                "mode": "hybrid",
                "top_k": 8,
                "generate_answer": True,
            }
        }


class CitationOut(BaseModel):
    act: str
    section_number: str
    section_title: str
    relevance_snippet: str
    source_url: str
    valid: bool = True
    supported: bool = True
    confidence: float = 1.0
    issues: List[str] = []


class RetrievedChunkOut(BaseModel):
    chunk_id: str
    title: str
    act_name: str
    section_number: str
    section_title: str
    snippet: str
    rrf_score: float
    dense_score: Optional[float] = None
    sparse_score: Optional[float] = None


class LegalSearchResponse(BaseModel):
    query: str
    answer: str
    citations: List[CitationOut]
    sources: List[RetrievedChunkOut]
    confidence: Literal["high", "medium", "low"]
    in_corpus: bool
    ood: bool
    query_rewritten: bool
    rewritten_query: str
    retrieval_mode: str
    latency_ms: int
    disclaimer: str
    grounding_status: str = "needs_repair"
    citation_validation: Dict[str, Any] = {}
    grounding_warnings: List[str] = []


class RetrieveOnlyResponse(BaseModel):
    query: str
    sources: List[RetrievedChunkOut]
    total: int
    latency_ms: int


class SuggestResponse(BaseModel):
    query: str
    normalized_query: str
    sub_queries: List[str]


# ---- Endpoints ---------------------------------------------------------------

@router.post(
    "/",
    response_model=LegalSearchResponse,
    summary="Full legal RAG search (retrieval + generation)",
)
def legal_search(
    req: LegalSearchRequest,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
):
    """
    Execute the full LexLoom Legal RAG pipeline:

    1. OOD domain gate (fast heuristic + retrieval distance check)
    2. Query normalization (IPC→BNS / CrPC→BNSS mapping)
    3. Intent expansion (legal sub-query generation)
    4. Hybrid retrieval: BM25 (sparse) + Qdrant (dense) fused via RRF
    5. Optional: case-private evidence retrieval (strictly isolated by case_id + user_id)
    6. Optional cross-encoder reranking (if RERANKER_ENABLED=true)
    7. Grounded answer generation (Ollama → cloud LLM → static fallback)
    8. Citation extraction from retrieved provisions
    """
    # Validate case access if case_id provided
    if req.case_id:
        from app.models.case import Case
        case = db.query(Case).filter(
            Case.id == req.case_id,
            Case.user_id == current_user.id
        ).first()
        if not case:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    domain_filter, topic_warning = _resolve_domain_filter(req.domain_filter)

    # Retrieval-only requests must not enter the RAG graph: doing so would still
    # run Ollama generation before the answer was overwritten below.
    if not req.generate_answer:
        started = time.monotonic()
        try:
            from app.ai.rag.hybrid_retriever import get_hybrid_retriever
            from app.ai.rag.pipeline import _extract_citations

            retriever = get_hybrid_retriever()
            chunks = retriever.retrieve(
                req.query,
                top_k=req.top_k,
                mode=req.mode,
                domain_filter=domain_filter,
            )
            if req.include_case_evidence and req.case_id:
                chunks = list(chunks) + retriever.retrieve_case_evidence(
                    req.query,
                    case_id=req.case_id,
                    user_id=str(current_user.id),
                    top_k=5,
                )
            chunks = chunks[:req.top_k]
        except Exception as e:
            logger.error("Retrieval-only legal search failed: %s", e, exc_info=True)
            raise HTTPException(status_code=503, detail=f"Legal retrieval service error: {e}")

        retrieval_results = [
            {
                "chunk_id": c.chunk_id,
                "title": c.title,
                "act_name": c.act_name,
                "section_number": c.section_number,
                "section_title": c.section_title,
                "snippet": c.chunk_text[:300],
                "rrf_score": c.rrf_score,
                "dense_score": c.dense_score,
                "sparse_score": c.sparse_score,
            }
            for c in chunks
        ]
        citations = [
            CitationOut(
                act=c.act,
                section_number=c.section_number,
                section_title=c.section_title,
                relevance_snippet=c.relevance_snippet,
                source_url=c.source_url,
            )
            for c in _extract_citations(chunks)
        ]
        return LegalSearchResponse(
            query=req.query,
            answer=_format_retrieval_only_answer(retrieval_results),
            citations=citations,
            sources=[RetrievedChunkOut(**item) for item in retrieval_results],
            confidence="low" if not chunks else "medium" if len(chunks) < 3 else "high",
            in_corpus=bool(chunks),
            ood=not chunks,
            query_rewritten=False,
            rewritten_query="",
            retrieval_mode=req.mode,
            latency_ms=int((time.monotonic() - started) * 1000),
            disclaimer=(
                "This is statutory information for educational purposes, not legal advice. "
                "Consult a qualified lawyer for your specific situation."
            ),
            grounding_status="needs_repair",
            grounding_warnings=[topic_warning] if topic_warning else [],
        )

    try:
        from app.ai.rag.pipeline import run_rag_pipeline
        result = run_rag_pipeline(
            query=req.query,
            mode=req.mode,
            case_id=req.case_id,
            user_id=str(current_user.id) if req.case_id else None,
            domain_filter=domain_filter,
            top_k=req.top_k,
            include_case_evidence=req.include_case_evidence,
        )
    except Exception as e:
        logger.error("RAG pipeline error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Legal search service error: {str(e)}",
        )

    answer = result.answer

    # Serialize citations
    citations = [
        CitationOut(
            act=c.act,
            section_number=c.section_number,
            section_title=c.section_title,
            relevance_snippet=c.relevance_snippet,
            source_url=c.source_url,
            **next(
                (
                    {
                        "valid": item.get("valid", False),
                        "supported": item.get("supported", False),
                        "confidence": item.get("confidence", 0.0),
                        "issues": item.get("issues", []),
                    }
                    for item in result.citation_validation.get("items", [])
                    if item.get("citation", "").lower() == f"{c.act} {c.section_number}".lower()
                ),
                {"valid": True, "supported": True, "confidence": 1.0, "issues": []},
            ),
        )
        for c in result.citations
    ]

    # Serialize retrieval results
    sources = [
        RetrievedChunkOut(
            chunk_id=r.get("chunk_id", ""),
            title=r.get("title", ""),
            act_name=r.get("act_name", ""),
            section_number=r.get("section_number", ""),
            section_title=r.get("section_title", ""),
            snippet=r.get("snippet", ""),
            rrf_score=r.get("rrf_score", 0.0),
            dense_score=r.get("dense_score"),
            sparse_score=r.get("sparse_score"),
        )
        for r in result.retrieval_results
    ]

    return LegalSearchResponse(
        query=result.query,
        answer=answer,
        citations=citations,
        sources=sources,
        confidence=result.confidence,
        in_corpus=result.in_corpus,
        ood=result.ood,
        query_rewritten=result.query_rewritten,
        rewritten_query=result.rewritten_query,
        retrieval_mode=result.retrieval_mode,
        latency_ms=result.latency_ms,
        disclaimer=result.disclaimer,
        grounding_status=result.grounding_status,
        citation_validation=result.citation_validation,
        grounding_warnings=(
            [*result.grounding_warnings, topic_warning]
            if topic_warning
            else result.grounding_warnings
        ),
    )


@router.get(
    "/retrieve",
    response_model=RetrieveOnlyResponse,
    summary="Retrieve legal provisions only (no LLM generation)",
)
def retrieve_only(
    q: str = Query(..., min_length=3, max_length=1000, description="Legal query"),
    mode: Literal["hybrid", "dense", "sparse"] = Query("hybrid"),
    top_k: int = Query(8, ge=1, le=30),
    domain: Optional[str] = Query(None, description="Legal domain filter"),
    current_user: User = Depends(require_authenticated_user),
):
    """
    Fast retrieval endpoint — no LLM generation.
    Returns ranked legal provisions from the corpus.
    """
    start = time.monotonic()
    domain, _topic_warning = _resolve_domain_filter(domain)

    sources = []
    try:
        from app.ai.rag.hybrid_retriever import get_hybrid_retriever
        from app.ai.rag.bm25_retriever import get_bm25_index

        bm25 = get_bm25_index()
        if bm25.ready:
            retriever = get_hybrid_retriever()
            chunks = retriever.retrieve(q, top_k=top_k, mode=mode, domain_filter=domain)
            sources = [
                RetrievedChunkOut(
                    chunk_id=c.chunk_id,
                    title=c.title,
                    act_name=c.act_name,
                    section_number=c.section_number,
                    section_title=c.section_title,
                    snippet=c.chunk_text[:300],
                    rrf_score=c.rrf_score,
                    dense_score=c.dense_score,
                    sparse_score=c.sparse_score,
                )
                for c in chunks
            ]
        else:
            logger.warning("BM25 index not ready — retrieval returned empty. Run ingestion script first.")
    except Exception as e:
        logger.error("Retrieval error: %s", e)
        raise HTTPException(status_code=500, detail=f"Retrieval failed: {e}")

    latency_ms = int((time.monotonic() - start) * 1000)
    return RetrieveOnlyResponse(
        query=q, sources=sources, total=len(sources), latency_ms=latency_ms
    )


@router.post(
    "/suggest",
    response_model=SuggestResponse,
    summary="Suggest expanded sub-queries for a legal question",
)
def suggest_queries(
    req: LegalSearchRequest,
    current_user: User = Depends(require_authenticated_user),
):
    """
    Normalize and expand a legal query into multiple targeted sub-queries.
    Useful for the frontend search UI to show query suggestions.
    """
    from app.ai.rag.query_rewriter import normalize_legal_references, expand_legal_intent

    normalized = normalize_legal_references(req.query)
    sub_queries = expand_legal_intent(normalized)

    return SuggestResponse(
        query=req.query,
        normalized_query=normalized,
        sub_queries=sub_queries,
    )


# ---- Helpers ----------------------------------------------------------------

def _format_retrieval_only_answer(retrieval_results: List[Dict[str, Any]]) -> str:
    """Format retrieval results into a simple structured answer without LLM."""
    if not retrieval_results:
        return (
            "No relevant legal provisions were found in the current corpus for your query. "
            "Please try rephrasing your question or consult a qualified lawyer."
        )

    lines = ["**Relevant Indian Legal Provisions Found:**\n"]
    for i, r in enumerate(retrieval_results[:6], 1):
        act = r.get("act_name", "")
        section = r.get("section_number", "")
        title = r.get("section_title", "")
        snippet = r.get("snippet", "")
        if act and section:
            lines.append(f"**{i}. {act} — Section {section}: {title}**")
            if snippet:
                lines.append(f"   {snippet}")
            lines.append("")

    lines.append(
        "\n*Note: This shows retrieved legal provisions only. "
        "Enable answer generation for a grounded AI interpretation. "
        "Consult a qualified lawyer for legal advice specific to your situation.*"
    )
    return "\n".join(lines)
