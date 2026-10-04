"""
LexLoom — BM25 Legal Corpus Retriever
========================================
Real BM25 retrieval using rank-bm25 with persistent pickling.
Adapted from bns-legal-rag hybrid.py and Legal-RAG build_index.py.

BM25 implementation:
  - Uses rank_bm25.BM25Okapi for IDF + term-frequency scoring
  - Tokenizer: lowercase + punctuation stripping + stop word removal
  - Corpus: legal statute text chunks
  - Persistent pickle index at LEXLOOM_DATA/bm25/legal_index.pkl
  - Thread-safe singleton with lazy loading
  - Supports incremental rebuild
"""

from __future__ import annotations

import logging
import os
import pickle
import re
import string
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger("lexloom.rag.bm25")

# ---- constants ----------------------------------------------------------

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


# ---- data models --------------------------------------------------------

@dataclass
class BM25SearchResult:
    """A single BM25 search result."""
    chunk_id: str
    score: float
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


# ---- tokenizer ----------------------------------------------------------

def tokenize(text: str) -> List[str]:
    """Tokenize identically at index and query time, as in bns-legal-rag."""
    return _TOKEN_RE.findall(text.lower()) if text else []


# ---- BM25 index singleton -----------------------------------------------

class BM25Index:
    """
    BM25 corpus index backed by rank_bm25.BM25Okapi.

    Thread-safe singleton. Loaded lazily from disk on first use.
    Call build_index() to create/rebuild from a list of chunk dicts.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bm25 = None  # BM25Okapi instance
        self._chunk_ids: List[str] = []
        self._chunks: List[Dict[str, Any]] = []  # Full chunk metadata
        self._loaded = False
        self._index_path = Path(settings.BM25_INDEX_PATH)

    @property
    def ready(self) -> bool:
        return self._bm25 is not None and bool(self._chunk_ids)

    def _load_from_disk(self) -> bool:
        """Try to load a pre-built BM25 index from disk."""
        if not self._index_path.exists():
            logger.info("No BM25 index at %s — will build after ingestion.", self._index_path)
            return False
        try:
            with self._index_path.open("rb") as f:
                saved = pickle.load(f)
            self._bm25 = saved["bm25"]
            self._chunk_ids = saved["chunk_ids"]
            self._chunks = saved.get("chunks", [])
            logger.info(
                "BM25 index loaded: %d chunks from %s",
                len(self._chunk_ids), self._index_path
            )
            return True
        except Exception as e:
            logger.error("BM25 index load failed: %s", e)
            return False

    def ensure_loaded(self) -> None:
        """Load BM25 index if not already loaded. Thread-safe."""
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            self._loaded = True
            self._load_from_disk()

    def build_index(self, chunks: List[Dict[str, Any]]) -> None:
        """
        (Re)build the BM25 index from a list of chunk dicts.
        Each chunk dict must have: chunk_id, chunk_text, and metadata fields.
        Saves index to disk for reuse.
        """
        try:
            from rank_bm25 import BM25Okapi
        except ImportError:
            raise ImportError(
                "rank-bm25 is required. Install with: pip install rank-bm25"
            )

        if not chunks:
            logger.warning("build_index called with empty chunks — BM25 not built.")
            return

        logger.info("Building BM25 index for %d chunks ...", len(chunks))
        tokenized_corpus = [tokenize(c.get("chunk_text", "")) for c in chunks]
        bm25 = BM25Okapi(
            tokenized_corpus,
            k1=settings.BM25_K1,
            b=settings.BM25_B,
        )

        chunk_ids = [c["chunk_id"] for c in chunks]

        with self._lock:
            self._bm25 = bm25
            self._chunk_ids = chunk_ids
            self._chunks = chunks
            self._loaded = True

        # Persist to disk
        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        with self._index_path.open("wb") as f:
            pickle.dump(
                {
                    "bm25": bm25,
                    "chunk_ids": chunk_ids,
                    "chunks": chunks,
                },
                f,
                protocol=pickle.HIGHEST_PROTOCOL,
            )
        logger.info("BM25 index saved → %s (%d chunks)", self._index_path, len(chunks))

    def search(
        self,
        query: str,
        top_k: int = 20,
        domain_filter: Optional[str] = None,
    ) -> List[tuple[str, float]]:
        """
        BM25 retrieval.

        Returns list of (chunk_id, bm25_score) tuples, sorted by score desc.
        Optionally filtered by legal domain.
        """
        self.ensure_loaded()
        if not self.ready:
            logger.warning("BM25 index not ready — returning empty results.")
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        try:
            scores = self._bm25.get_scores(query_tokens)
        except Exception as e:
            logger.error("BM25 get_scores failed: %s", e)
            return []

        # Pair chunk_ids with scores
        paired = list(zip(self._chunk_ids, scores))

        # Optional domain filter
        if domain_filter and self._chunks:
            chunk_domain_map = {
                c.get("chunk_id", ""): c.get("metadata", {}).get("domain", "")
                for c in self._chunks
            }
            paired = [
                (cid, s) for cid, s in paired
                if domain_filter.lower() in chunk_domain_map.get(cid, "").lower()
            ]

        # Sort by score descending
        paired.sort(key=lambda x: x[1], reverse=True)
        # Preserve the source index behavior: a valid ranked row is still
        # returned when a tiny corpus produces zero IDF for every query term.
        return [(cid, float(s)) for cid, s in paired[:top_k]]

    def get_chunk(self, chunk_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve full chunk metadata by chunk_id."""
        self.ensure_loaded()
        for c in self._chunks:
            if c.get("chunk_id") == chunk_id:
                return c
        return None

    def get_chunks_by_ids(self, chunk_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Fetch multiple chunks by chunk_id. Returns {chunk_id: chunk_dict}."""
        self.ensure_loaded()
        chunk_map = {c.get("chunk_id", ""): c for c in self._chunks}
        return {cid: chunk_map[cid] for cid in chunk_ids if cid in chunk_map}

    def chunk_count(self) -> int:
        """Number of indexed chunks."""
        return len(self._chunk_ids)

    def search_full(
        self,
        query: str,
        top_k: int = 20,
        domain_filter: Optional[str] = None,
    ) -> List[BM25SearchResult]:
        """
        BM25 search returning full BM25SearchResult objects with metadata.
        """
        scored_ids = self.search(query, top_k=top_k, domain_filter=domain_filter)
        results = []
        for chunk_id, score in scored_ids:
            chunk = self.get_chunk(chunk_id)
            if chunk is None:
                continue
            meta = chunk.get("metadata", {})
            results.append(BM25SearchResult(
                chunk_id=chunk_id,
                score=score,
                title=chunk.get("title", ""),
                chunk_text=chunk.get("chunk_text", ""),
                act_name=chunk.get("act_name", meta.get("act_name", "")),
                section_number=chunk.get("section_number", meta.get("section_number", "")),
                section_title=chunk.get("section_title", meta.get("section_title", "")),
                chapter=chunk.get("chapter", meta.get("chapter", "")),
                domain=chunk.get("domain", meta.get("domain", "")),
                jurisdiction=chunk.get("jurisdiction", meta.get("jurisdiction", "India")),
                source_url=chunk.get("source_url", meta.get("source_url", "")),
                metadata=meta,
            ))
        return results


# ---- module-level singleton -----------------------------------------------

_bm25_index: Optional[BM25Index] = None
_bm25_lock = threading.Lock()


def get_bm25_index() -> BM25Index:
    """Return the module-level singleton BM25Index (lazy-loaded from disk)."""
    global _bm25_index
    if _bm25_index is None:
        with _bm25_lock:
            if _bm25_index is None:
                _bm25_index = BM25Index()
                _bm25_index.ensure_loaded()
    return _bm25_index
