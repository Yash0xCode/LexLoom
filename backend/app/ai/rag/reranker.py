"""
LexLoom — Cross-Encoder Reranker
==================================
Optional cross-encoder reranking using BAAI/bge-reranker-base.
Adapted from bns-legal-rag/src/retrieval/rerank.py.

Re-scores (query, chunk) pairs for more precise relevance ranking.
Used to cut ~20 RRF-fused candidates down to the ~8 the generator reasons over.

Enabled only when RERANKER_ENABLED=true in settings.
Falls back gracefully if model/GPU unavailable.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from typing import List, Optional

logger = logging.getLogger("lexloom.rag.reranker")


class CrossEncoderReranker:
    """
    BAAI/bge-reranker-base cross-encoder scoring (query, chunk) pairs.
    Adapted from bns-legal-rag/src/retrieval/rerank.py.
    """

    def __init__(self, model: str = "BAAI/bge-reranker-base") -> None:
        self._model_name = model
        self._model = None
        self._lock = threading.Lock()
        self._load_failed = False

    def _get_model(self):
        if self._model is not None:
            return self._model
        if self._load_failed:
            return None
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import CrossEncoder
                logger.info("Loading cross-encoder reranker: %s ...", self._model_name)
                self._model = CrossEncoder(self._model_name)
                logger.info("Cross-encoder reranker loaded.")
                return self._model
            except Exception as e:
                logger.warning("Cross-encoder load failed: %s. Reranking disabled.", e)
                self._load_failed = True
                return None

    def rerank(
        self,
        query: str,
        candidates: list,
        *,
        top_k: int = 8,
    ) -> list:
        """
        Re-score candidates by cross-encoder relevance, return top_k.

        Adapted from bns-legal-rag/src/retrieval/rerank.py.
        Scores against the heading + section text (not BGE summary), since
        the summary is a retrieval aid, not the authoritative text.
        Falls back to returning original candidates on failure.
        """
        if not candidates:
            return []

        model = self._get_model()
        if model is None:
            return candidates[:top_k]

        try:
            pairs = [(query, f"{c.section_title}. {c.chunk_text}") for c in candidates]
            scores = model.predict(pairs, show_progress_bar=False)

            # Preserve source immutability: reranking creates scored copies rather
            # than mutating the retrieval pool shared by graph branches.
            scored = [
                replace(c, rerank_score=float(score))
                for c, score in zip(candidates, scores, strict=True)
            ]

            scored.sort(key=lambda c: c.rerank_score, reverse=True)
            logger.debug("Reranker rescored %d → top %d", len(candidates), top_k)
            return scored[:top_k]
        except Exception as e:
            logger.warning("Reranker predict failed: %s. Returning original order.", e)
            return candidates[:top_k]


# ---- singleton ---------------------------------------------------------------

_reranker: Optional[CrossEncoderReranker] = None
_reranker_lock = threading.Lock()


def get_reranker() -> Optional[CrossEncoderReranker]:
    """Return singleton reranker, or None if RERANKER_ENABLED is False."""
    from app.core.config import settings
    if not settings.RERANKER_ENABLED:
        return None

    global _reranker
    if _reranker is None:
        with _reranker_lock:
            if _reranker is None:
                _reranker = CrossEncoderReranker(model=settings.RERANKER_MODEL)
    return _reranker
