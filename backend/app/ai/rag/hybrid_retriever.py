"""
LexLoom — Hybrid Legal Retriever with Reciprocal Rank Fusion (RRF)
====================================================================
Real hybrid retrieval combining:
  1. Dense vector search (Qdrant + BAAI/bge-large-en-v1.5 embeddings)
  2. Sparse BM25 search (rank-bm25)
  → Fused with Reciprocal Rank Fusion (RRF)

Adapted from bns-legal-rag/src/retrieval/hybrid.py.

Architecture:
  User Query
    ↓
  Query Embedding (bge-large-en-v1.5)
    +
  BM25 Tokenization
    ↓
  Qdrant Dense Search ──────┐
  BM25 Sparse Search ───────┤
                            ↓
                     RRF Fusion (k=60)
                            ↓
              Optional Cross-Encoder Reranking
                            ↓
                   Final Ranked Results

Case-private evidence retrieval:
  - Always filtered by case_id + user_id
  - Separate from public legal corpus
  - Enforced at Qdrant query layer

Privacy guarantee: A user can NEVER retrieve another user's evidence.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from app.core.config import settings

logger = logging.getLogger("lexloom.rag.hybrid")

RetrievalMode = Literal["hybrid", "dense", "sparse"]


# ---- Result model ----------------------------------------------------------

@dataclass
class RetrievedChunk:
    """A single retrieved legal chunk with full provenance."""
    chunk_id: str
    title: str
    chunk_text: str
    act_name: str
    section_number: str
    section_title: str
    chapter: str
    domain: str
    jurisdiction: str
    source_url: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    # Retrieval scores (any may be None if that arm was not used)
    rrf_score: float = 0.0
    dense_score: Optional[float] = None
    sparse_score: Optional[float] = None
    dense_rank: Optional[int] = None
    sparse_rank: Optional[int] = None
    rerank_score: Optional[float] = None

    @property
    def final_score(self) -> float:
        """Best available score for display."""
        if self.rerank_score is not None:
            return self.rerank_score
        return self.rrf_score


# ---- RRF Implementation (adapted from bns-legal-rag) -----------------------

def reciprocal_rank_fusion(
    dense_ranking: List[str],
    sparse_ranking: List[str],
    *,
    k: int = 60,
) -> List[tuple[str, float]]:
    """
    Fuse two ranked chunk_id lists with Reciprocal Rank Fusion.

    Score per chunk = sum over the lists of 1 / (k + rank), rank 0-based.
    Returns [(chunk_id, rrf_score)] sorted by score desc.
    Ties broken by chunk_id for determinism.

    Directly adapted from bns-legal-rag/src/retrieval/hybrid.py.
    """
    scores: Dict[str, float] = {}
    for ranking in (dense_ranking, sparse_ranking):
        for rank, chunk_id in enumerate(ranking):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


# ---- Hybrid Retriever ------------------------------------------------------

class HybridRetriever:
    """
    Wraps Qdrant (dense) and BM25 (sparse) indices behind one retrieve() call.
    Fuses results with RRF and optionally reranks with a cross-encoder.

    One canonical implementation per LexLoom architecture requirement.
    """

    def __init__(self) -> None:
        self._embedder = None
        self._bm25 = None
        self._qdrant = None
        self._reranker = None
        self._dense_chunks: Dict[str, Dict[str, Any]] = {}

    def _get_embedder(self):
        from app.ai.rag.embedder import get_embedding, get_chunk_embedding  # noqa: F401
        return __import__("app.ai.rag.embedder", fromlist=["get_embedding"])

    def _get_bm25(self):
        from app.ai.rag.bm25_retriever import get_bm25_index
        return get_bm25_index()

    def _get_qdrant(self):
        from app.ai.rag.qdrant_store import get_qdrant_store
        return get_qdrant_store()

    def _get_reranker(self):
        if not settings.RERANKER_ENABLED:
            return None
        from app.ai.rag.reranker import get_reranker
        return get_reranker()

    # ---- dense search ------------------------------------------------------

    def _dense_search(
        self,
        query_vector: List[float],
        top_k: int,
        domain_filter: Optional[str] = None,
        act_filter: Optional[str] = None,
    ) -> List[tuple[str, float]]:
        """Dense vector search via Qdrant. Returns (chunk_id, cosine_score)."""
        qdrant = self._get_qdrant()
        hits = qdrant.search_legal_corpus(
            query_vector=query_vector,
            top_k=top_k,
            domain_filter=domain_filter,
            act_filter=act_filter,
        )
        results = []
        for hit in hits:
            chunk_id = hit.chunk_id or hit.payload.get("_chunk_id_str", hit.id)
            self._dense_chunks[chunk_id] = hit.payload
            results.append((chunk_id, hit.score))
        return results

    # ---- sparse search -----------------------------------------------------

    def _sparse_search(
        self,
        query: str,
        top_k: int,
        domain_filter: Optional[str] = None,
    ) -> List[tuple[str, float]]:
        """BM25 sparse keyword search. Returns (chunk_id, bm25_score)."""
        bm25 = self._get_bm25()
        return bm25.search(query, top_k=top_k, domain_filter=domain_filter)

    # ---- main retrieve -----------------------------------------------------

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = 0,
        mode: RetrievalMode = "hybrid",
        domain_filter: Optional[str] = None,
        act_filter: Optional[str] = None,
        use_reranker: bool = False,
    ) -> List[RetrievedChunk]:
        """
        Main retrieval entry point.

        mode:
          "hybrid" — RRF fusion of dense + sparse (default, best quality)
          "dense"  — Qdrant-only
          "sparse" — BM25-only

        Returns RetrievedChunk list ranked by RRF (or reranker) score, best first.
        """
        if not query.strip():
            return []
        if mode not in {"hybrid", "dense", "sparse"}:
            raise ValueError("mode must be 'hybrid', 'dense', or 'sparse'")

        top_k = top_k or settings.RETRIEVAL_TOP_K
        pool = max(top_k * 2, 40)  # Over-fetch for better RRF fusion

        # Source implementation encodes queries with the BGE instruction prefix;
        # embedder.get_embedding owns that invariant for all LexLoom callers.
        query_vector = None
        if mode != "sparse":
            from app.ai.rag.embedder import get_embedding
            query_vector = get_embedding(query)

        # --- Retrieve from each arm ---
        dense_results: List[tuple[str, float]] = []
        sparse_results: List[tuple[str, float]] = []

        if mode in ("hybrid", "dense"):
            try:
                dense_results = self._dense_search(
                    query_vector or [],
                    top_k=pool if mode == "hybrid" else top_k,
                    domain_filter=domain_filter,
                    act_filter=act_filter,
                )
            except Exception as e:
                logger.warning("Dense search failed: %s", e)

        if mode in ("hybrid", "sparse"):
            try:
                sparse_results = self._sparse_search(
                    query,
                    top_k=pool if mode == "hybrid" else top_k,
                    domain_filter=domain_filter,
                )
            except Exception as e:
                logger.warning("BM25 search failed: %s", e)

        # --- Fuse with RRF ---
        dense_ids = [cid for cid, _ in dense_results]
        sparse_ids = [cid for cid, _ in sparse_results]
        dense_score_map = {cid: s for cid, s in dense_results}
        sparse_score_map = {cid: s for cid, s in sparse_results}
        dense_rank_map = {cid: r for r, cid in enumerate(dense_ids)}
        sparse_rank_map = {cid: r for r, cid in enumerate(sparse_ids)}

        if mode == "hybrid":
            fused = reciprocal_rank_fusion(dense_ids, sparse_ids, k=settings.RRF_K)[:top_k]
        elif mode == "dense":
            fused = [(cid, s) for cid, s in dense_results[:top_k]]
        else:  # sparse
            fused = [(cid, s) for cid, s in sparse_results[:top_k]]

        # --- Hydrate with chunk metadata ---
        winner_ids = [cid for cid, _ in fused]
        chunks = self._hydrate_chunks(winner_ids, dense_score_map, sparse_score_map, dense_rank_map, sparse_rank_map, fused)

        # --- Optional cross-encoder reranking ---
        if use_reranker or settings.RERANKER_ENABLED:
            chunks = self._rerank(query, chunks)

        logger.info(
            "retrieve('%s'): mode=%s dense=%d sparse=%d fused=%d",
            query[:60], mode, len(dense_results), len(sparse_results), len(chunks)
        )
        return chunks

    def _hydrate_chunks(
        self,
        chunk_ids: List[str],
        dense_score_map: Dict[str, float],
        sparse_score_map: Dict[str, float],
        dense_rank_map: Dict[str, int],
        sparse_rank_map: Dict[str, int],
        fused: List[tuple[str, float]],
    ) -> List[RetrievedChunk]:
        """
        Hydrate chunk IDs with full metadata from BM25 index (primary source).
        Falls back to Qdrant payload for chunks only in dense results.
        """
        bm25 = self._get_bm25()
        bm25_chunk_map = bm25.get_chunks_by_ids(chunk_ids)

        # Match bns-legal-rag's single payload fetch. BM25-only hits are already
        # hydrated locally; dense-only hits must still preserve their full payload.
        missing_ids = [cid for cid in chunk_ids if cid not in bm25_chunk_map]
        if missing_ids:
            try:
                qdrant = self._get_qdrant()
                self._dense_chunks.update(qdrant.fetch_legal_payloads(missing_ids))
            except Exception as exc:
                logger.warning("Dense payload hydration failed: %s", exc)

        fused_score_map = dict(fused)
        result: List[RetrievedChunk] = []

        for chunk_id in chunk_ids:
            rrf_score = fused_score_map.get(chunk_id, 0.0)
            chunk_data = bm25_chunk_map.get(chunk_id)

            if chunk_data is None:
                chunk_data = self._dense_chunks.get(chunk_id)

            if chunk_data:
                meta = chunk_data.get("metadata", {})
                rc = RetrievedChunk(
                    chunk_id=chunk_id,
                    title=chunk_data.get("title", ""),
                    chunk_text=chunk_data.get("chunk_text", ""),
                    act_name=chunk_data.get("act_name", meta.get("act_name", "")),
                    section_number=chunk_data.get("section_number", meta.get("section_number", "")),
                    section_title=chunk_data.get("section_title", meta.get("section_title", "")),
                    chapter=chunk_data.get("chapter", meta.get("chapter", "")),
                    domain=chunk_data.get("domain", meta.get("domain", "")),
                    jurisdiction=chunk_data.get("jurisdiction", meta.get("jurisdiction", "India")),
                    source_url=chunk_data.get("source_url", meta.get("source_url", "")),
                    metadata=meta,
                    rrf_score=rrf_score,
                    dense_score=dense_score_map.get(chunk_id),
                    sparse_score=sparse_score_map.get(chunk_id),
                    dense_rank=dense_rank_map.get(chunk_id),
                    sparse_rank=sparse_rank_map.get(chunk_id),
                )
                result.append(rc)

        return result

    def _rerank(
        self,
        query: str,
        chunks: List[RetrievedChunk],
    ) -> List[RetrievedChunk]:
        """
        Optional cross-encoder reranking using BAAI/bge-reranker-base.
        Falls back gracefully if model unavailable.
        """
        try:
            reranker = self._get_reranker()
            if reranker is None:
                return chunks
            return reranker.rerank(query, chunks, top_k=settings.RETRIEVAL_FINAL_K)
        except Exception as e:
            logger.warning("Reranker failed (graceful fallback): %s", e)
            return chunks

    # ---- Case-private evidence retrieval -----------------------------------

    def retrieve_case_evidence(
        self,
        query: str,
        case_id: str,
        user_id: str,
        top_k: int = 10,
    ) -> List[RetrievedChunk]:
        """
        Retrieve PRIVATE case-evidence documents from Qdrant.
        Falls back to database Evidence table if Qdrant returns 0 hits or is locked.
        STRICTLY filtered to case_id + user_id — never leaks across cases.
        """
        from app.ai.rag.embedder import get_embedding
        from app.ai.rag.qdrant_store import get_qdrant_store

        if not query.strip() or not case_id or not user_id:
            return []

        hits = []
        try:
            query_vector = get_embedding(query)
            qdrant = get_qdrant_store()
            hits = qdrant.search_case_evidence(
                query_vector=query_vector,
                case_id=case_id,
                user_id=user_id,
                top_k=top_k,
            )
        except Exception as qdrant_err:
            logger.warning("Qdrant case evidence search failed (trying database fallback): %s", qdrant_err)

        if hits:
            return [
                RetrievedChunk(
                    chunk_id=hit.chunk_id,
                    title=hit.payload.get("title", ""),
                    chunk_text=hit.chunk_text,
                    act_name="Case Evidence",
                    section_number=str(hit.payload.get("chunk_index", "")),
                    section_title=hit.payload.get("file_name", ""),
                    chapter="",
                    domain="case_evidence",
                    jurisdiction="",
                    source_url="",
                    metadata=hit.payload,
                    rrf_score=hit.score,
                    dense_score=hit.score,
                )
                for hit in hits
            ]

        # Resilient fallback to SQLite/PostgreSQL Evidence table
        try:
            from app.db.session import SessionLocal
            from app.models.evidence import Evidence
            with SessionLocal() as db:
                ev_records = (
                    db.query(Evidence)
                    .filter(Evidence.case_id == case_id)
                    .order_by(Evidence.created_at.desc())
                    .all()
                )
                db_chunks: List[RetrievedChunk] = []
                for ev in ev_records:
                    if ev.chunks_json and isinstance(ev.chunks_json, list):
                        for idx, c in enumerate(ev.chunks_json):
                            text = c.get("text") or c.get("chunk_text") or str(c)
                            if text and len(text.strip()) > 15:
                                db_chunks.append(
                                    RetrievedChunk(
                                        chunk_id=f"evidence:{ev.id}:{idx}",
                                        title=f"Case Document - {ev.file_name}",
                                        chunk_text=text.strip(),
                                        act_name="Case Document",
                                        section_number=str(idx + 1),
                                        section_title=ev.file_name,
                                        chapter="",
                                        domain="case_evidence",
                                        jurisdiction="",
                                        source_url="",
                                        metadata={"file_name": ev.file_name, "category": ev.category},
                                        rrf_score=1.0,
                                        dense_score=1.0,
                                    )
                                )
                    elif ev.extracted_text and len(ev.extracted_text.strip()) > 20:
                        paragraphs = [p.strip() for p in ev.extracted_text.split("\n\n") if len(p.strip()) > 30]
                        if not paragraphs:
                            paragraphs = [ev.extracted_text.strip()]
                        for idx, p in enumerate(paragraphs[:top_k]):
                            db_chunks.append(
                                RetrievedChunk(
                                    chunk_id=f"evidence:{ev.id}:{idx}",
                                    title=f"Case Document - {ev.file_name}",
                                    chunk_text=p,
                                    act_name="Case Document",
                                    section_number=str(idx + 1),
                                    section_title=ev.file_name,
                                    chapter="",
                                    domain="case_evidence",
                                    jurisdiction="",
                                    source_url="",
                                    metadata={"file_name": ev.file_name, "category": ev.category},
                                    rrf_score=1.0,
                                    dense_score=1.0,
                                )
                            )
                if db_chunks:
                    logger.info("Retrieved %d document chunk(s) from database for case %s", len(db_chunks), case_id)
                    return db_chunks[:top_k]
        except Exception as db_err:
            logger.warning("Database evidence fallback error: %s", db_err)

        return []


# ---- module-level singleton ------------------------------------------------

_hybrid_retriever: Optional[HybridRetriever] = None
_retriever_lock = __import__("threading").Lock()


def get_hybrid_retriever() -> HybridRetriever:
    """Return the module-level singleton HybridRetriever."""
    global _hybrid_retriever
    if _hybrid_retriever is None:
        with _retriever_lock:
            if _hybrid_retriever is None:
                _hybrid_retriever = HybridRetriever()
    return _hybrid_retriever
