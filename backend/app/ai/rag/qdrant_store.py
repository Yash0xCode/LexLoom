"""
LexLoom — Qdrant Vector Store Manager
========================================
Full Qdrant integration for dense vector retrieval.

Adapted from bns-legal-rag HybridRetriever Qdrant operations.

Supports:
  - Local path mode (no server needed — uses qdrant-client local storage)
  - Remote server mode (QDRANT_URL)
  - Qdrant Cloud mode (QDRANT_URL + QDRANT_API_KEY)
  - Collection creation with BGE-large-en-v1.5 dimensions (1024)
  - Batch upsert with payload (act, section, chunk metadata)
  - Dense vector similarity search with payload filtering
  - Case-evidence private collection isolation
  - Health check and collection stats
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger("lexloom.rag.qdrant_store")

_POINT_NAMESPACE = uuid.UUID("1b6f0c4e-1e2a-4c3d-9f5a-2d7e6b8c9a01")


def point_id_for(chunk_id: str) -> str:
    """Stable UUID5 point ID adapted from bns-legal-rag index.py."""
    return str(uuid.uuid5(_POINT_NAMESPACE, chunk_id))


# ---- result models ---------------------------------------------------------

@dataclass
class QdrantSearchResult:
    """A single Qdrant search result with payload and score."""
    id: str
    score: float
    payload: Dict[str, Any]

    @property
    def chunk_id(self) -> str:
        return self.payload.get("chunk_id", self.id)

    @property
    def chunk_text(self) -> str:
        return self.payload.get("chunk_text", self.payload.get("text", ""))

    @property
    def act_name(self) -> str:
        return self.payload.get("act_name", self.payload.get("act", ""))

    @property
    def section_number(self) -> str:
        return self.payload.get("section_number", self.payload.get("section_id", ""))

    @property
    def section_title(self) -> str:
        return self.payload.get("section_title", self.payload.get("heading", ""))


# ---- Qdrant store ----------------------------------------------------------

class QdrantStore:
    """
    Thread-safe Qdrant vector store manager.
    Manages both the legal corpus collection and case-evidence collection.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._client = None
        self._connected = False

    def _get_client(self):
        """Lazy-init Qdrant client (thread-safe)."""
        if self._client is not None:
            return self._client
        with self._lock:
            if self._client is not None:
                return self._client
            try:
                from qdrant_client import QdrantClient
                qdrant_url = settings.QDRANT_URL
                if qdrant_url:
                    # Remote or Qdrant Cloud
                    kwargs: Dict[str, Any] = {"url": qdrant_url}
                    if settings.QDRANT_API_KEY:
                        kwargs["api_key"] = settings.QDRANT_API_KEY
                    client = QdrantClient(**kwargs)
                    logger.info("Qdrant client → %s", qdrant_url)
                else:
                    # Local path mode (no server needed)
                    import os
                    local_path = os.path.abspath(settings.QDRANT_LOCAL_PATH)
                    os.makedirs(local_path, exist_ok=True)
                    client = QdrantClient(path=local_path)
                    logger.info("Qdrant client → local:%s", local_path)
                self._client = client
                self._connected = True
                return self._client
            except ImportError:
                raise ImportError(
                    "qdrant-client is required. Install with: pip install qdrant-client"
                )
            except Exception as e:
                logger.error("Qdrant connection failed: %s", e)
                raise

    def is_available(self) -> bool:
        """Return True if Qdrant is reachable."""
        try:
            client = self._get_client()
            client.get_collections()
            return True
        except Exception as e:
            logger.debug("Qdrant health check failed: %s", e)
            return False

    def ensure_collection(
        self,
        collection_name: str,
        vector_size: int = 0,
    ) -> bool:
        """
        Create the collection if it does not already exist.
        Returns True if collection is ready (existing or newly created).
        """
        from qdrant_client import models as qmodels

        size = vector_size or settings.EMBEDDING_DIMENSIONS
        try:
            client = self._get_client()
            existing = [c.name for c in client.get_collections().collections]
            if collection_name not in existing:
                client.create_collection(
                    collection_name=collection_name,
                    vectors_config=qmodels.VectorParams(
                        size=size,
                        distance=qmodels.Distance.COSINE,
                    ),
                )
                logger.info("Created Qdrant collection: %s (dim=%d)", collection_name, size)
            return True
        except Exception as e:
            logger.error("ensure_collection(%s) failed: %s", collection_name, e)
            return False

    def upsert_chunks(
        self,
        collection_name: str,
        chunks: List[Dict[str, Any]],
        embeddings: List[List[float]],
    ) -> int:
        """
        Upsert a batch of chunks with embeddings into Qdrant.

        Each chunk dict should have: chunk_id (used as point ID) and all payload fields.
        Returns number of successfully upserted points.
        """
        from qdrant_client import models as qmodels
        if not chunks or not embeddings or len(chunks) != len(embeddings):
            logger.error("upsert_chunks: chunks/embeddings mismatch or empty")
            return 0

        self.ensure_collection(collection_name, len(embeddings[0]))

        points = []
        for chunk, vec in zip(chunks, embeddings):
            chunk_id = chunk.get("chunk_id", "")
            if not chunk_id:
                continue
            points.append(
                qmodels.PointStruct(
                    id=point_id_for(chunk_id),
                    vector=vec,
                    payload={**chunk, "_chunk_id_str": chunk_id},
                )
            )

        if not points:
            return 0

        try:
            client = self._get_client()
            # Batch upsert in groups of 100
            batch_size = 100
            total = 0
            for i in range(0, len(points), batch_size):
                batch = points[i: i + batch_size]
                client.upsert(collection_name=collection_name, points=batch)
                total += len(batch)
            logger.info("Upserted %d chunks into collection '%s'", total, collection_name)
            return total
        except Exception as e:
            logger.error("Qdrant upsert failed: %s", e)
            return 0

    def search(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 20,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[QdrantSearchResult]:
        """
        Dense vector similarity search.

        filters: optional dict of exact payload key-value filters.
          e.g. {"case_id": "abc123"} for private evidence isolation.
        Returns list of QdrantSearchResult sorted by score desc.
        """
        from qdrant_client import models as qmodels

        query_filter = None
        if filters:
            conditions = []
            for key, value in filters.items():
                conditions.append(
                    qmodels.FieldCondition(
                        key=key, match=qmodels.MatchValue(value=value)
                    )
                )
            query_filter = qmodels.Filter(must=conditions)

        try:
            client = self._get_client()
            if hasattr(client, "query_points"):
                response = client.query_points(
                    collection_name=collection_name,
                    query=query_vector,
                    limit=top_k,
                    query_filter=query_filter,
                    with_payload=True,
                )
                hits = response.points
            else:
                hits = client.search(
                    collection_name=collection_name,
                    query_vector=query_vector,
                    limit=top_k,
                    query_filter=query_filter,
                    with_payload=True,
                )
            return [
                QdrantSearchResult(
                    id=str(hit.id),
                    score=hit.score,
                    payload=hit.payload or {},
                )
                for hit in hits
            ]
        except Exception as e:
            logger.error("Qdrant search failed in '%s': %s", collection_name, e)
            return []

    def delete_by_filter(
        self,
        collection_name: str,
        filters: Dict[str, Any],
    ) -> bool:
        """Delete all points matching the given payload filter."""
        from qdrant_client import models as qmodels

        conditions = [
            qmodels.FieldCondition(key=k, match=qmodels.MatchValue(value=v))
            for k, v in filters.items()
        ]
        query_filter = qmodels.Filter(must=conditions)
        try:
            client = self._get_client()
            client.delete(
                collection_name=collection_name,
                points_selector=qmodels.FilterSelector(filter=query_filter),
            )
            return True
        except Exception as e:
            logger.error("Qdrant delete_by_filter failed: %s", e)
            return False

    def collection_info(self, collection_name: str) -> Optional[Dict[str, Any]]:
        """Return collection info dict or None if collection doesn't exist."""
        try:
            client = self._get_client()
            info = client.get_collection(collection_name=collection_name)
            return {
                "name": collection_name,
                "vectors_count": getattr(info, "vectors_count", None)
                or getattr(info, "indexed_vectors_count", 0),
                "points_count": getattr(info, "points_count", 0),
                "status": str(info.status),
            }
        except Exception as e:
            logger.debug("collection_info(%s): %s", collection_name, e)
            return None

    # ---- Legal corpus helpers -----------------------------------------------

    def search_legal_corpus(
        self,
        query_vector: List[float],
        top_k: int = 20,
        domain_filter: Optional[str] = None,
        act_filter: Optional[str] = None,
    ) -> List[QdrantSearchResult]:
        """Search the public legal statutes collection."""
        filters: Dict[str, Any] = {}
        if domain_filter:
            filters["domain"] = domain_filter
        if act_filter:
            filters["act_name"] = act_filter
        return self.search(
            settings.QDRANT_LEGAL_COLLECTION,
            query_vector,
            top_k=top_k,
            filters=filters if filters else None,
        )

    def fetch_legal_payloads(self, chunk_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Fetch winner payloads in one scroll, matching the source retriever."""
        if not chunk_ids:
            return {}
        from qdrant_client import models as qmodels

        try:
            client = self._get_client()
            hits, _ = client.scroll(
                collection_name=settings.QDRANT_LEGAL_COLLECTION,
                scroll_filter=qmodels.Filter(
                    must=[
                        qmodels.FieldCondition(
                            key="_chunk_id_str",
                            match=qmodels.MatchAny(any=chunk_ids),
                        )
                    ]
                ),
                limit=len(chunk_ids),
                with_payload=True,
            )
            return {
                (hit.payload or {}).get("_chunk_id_str", ""): hit.payload or {}
                for hit in hits
                if (hit.payload or {}).get("_chunk_id_str")
            }
        except Exception as exc:
            logger.warning("Legal payload fetch failed: %s", exc)
            return {}

    def search_case_evidence(
        self,
        query_vector: List[float],
        case_id: str,
        user_id: str,
        top_k: int = 10,
    ) -> List[QdrantSearchResult]:
        """
        Search PRIVATE case evidence — strictly filtered to case_id + user_id.
        A user must NEVER retrieve another case/user's evidence.
        """
        return self.search(
            settings.QDRANT_EVIDENCE_COLLECTION,
            query_vector,
            top_k=top_k,
            filters={"case_id": case_id, "user_id": user_id},
        )

    def upsert_evidence_chunks(
        self,
        case_id: str,
        user_id: str,
        evidence_id: str,
        chunks: List[Dict[str, Any]],
        embeddings: List[List[float]],
    ) -> int:
        """
        Upsert case-evidence chunks into the private evidence collection.
        Automatically adds case_id, user_id isolation fields.
        """
        tagged_chunks = [
            {
                **chunk,
                "case_id": case_id,
                "user_id": user_id,
                "evidence_id": evidence_id,
            }
            for chunk in chunks
        ]
        self.ensure_collection(settings.QDRANT_EVIDENCE_COLLECTION)
        return self.upsert_chunks(
            settings.QDRANT_EVIDENCE_COLLECTION, tagged_chunks, embeddings
        )

    def delete_evidence_chunks(self, evidence_id: str) -> bool:
        """Delete all vector chunks for a specific evidence document."""
        return self.delete_by_filter(
            settings.QDRANT_EVIDENCE_COLLECTION,
            {"evidence_id": evidence_id},
        )


# ---- module-level singleton ------------------------------------------------

_qdrant_store: Optional[QdrantStore] = None
_qdrant_lock = threading.Lock()


def get_qdrant_store() -> QdrantStore:
    """Return the module-level singleton QdrantStore."""
    global _qdrant_store
    if _qdrant_store is None:
        with _qdrant_lock:
            if _qdrant_store is None:
                _qdrant_store = QdrantStore()
    return _qdrant_store
