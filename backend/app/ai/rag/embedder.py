"""
LexLoom — Embedding Engine
==========================
Provides real sentence-transformer embeddings using BAAI/bge-large-en-v1.5 (1024 dims).

Priority chain:
  1. SentenceTransformers (local, primary — free, high quality)
  2. Ollama embed endpoint (local LLM embeddings)
  3. OpenAI Embeddings API (if OPENAI_API_KEY provided)
    4. Explicit failure when no real embedding provider is available

Singleton pattern: model is loaded once and cached for the process lifetime.
"""

from __future__ import annotations

import logging
import math
import threading
from typing import List, Optional

from app.core.config import settings

logger = logging.getLogger("lexloom.rag.embedder")

# ---- thread-safe singleton --------------------------------------------------

_MODEL = None
_MODEL_LOCK = threading.Lock()
_MODEL_LOAD_FAILED = False  # If True, skip further attempts


def _get_sentence_transformer():
    """Load BAAI/bge-large-en-v1.5 once and reuse across calls."""
    global _MODEL, _MODEL_LOAD_FAILED

    if _MODEL is not None:
        return _MODEL

    if _MODEL_LOAD_FAILED:
        return None

    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL
        try:
            from sentence_transformers import SentenceTransformer
            logger.info("Loading embedding model: %s ...", settings.EMBEDDING_MODEL)
            model = SentenceTransformer(
                settings.EMBEDDING_MODEL,
                device=settings.EMBEDDING_DEVICE,
            )
            _MODEL = model
            logger.info("Embedding model loaded. Dimensions: %d", settings.EMBEDDING_DIMENSIONS)
            return _MODEL
        except Exception as e:
            logger.warning(
                "SentenceTransformer load failed (%s). Will try Ollama/OpenAI fallback.", e
            )
            _MODEL_LOAD_FAILED = True
            return None


# ---- normalisation helper ---------------------------------------------------

def _l2_normalize(vector: List[float]) -> List[float]:
    """L2 normalize a float vector."""
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


def _has_configured_dimension(vector: List[float], provider: str) -> bool:
    """Prevent querying a Qdrant collection with a different embedding space."""
    if len(vector) == settings.EMBEDDING_DIMENSIONS:
        return True
    logger.warning(
        "Skipping %s embedding with %d dimensions; configured Qdrant collection expects %d",
        provider,
        len(vector),
        settings.EMBEDDING_DIMENSIONS,
    )
    return False


# ---- Ollama embed -----------------------------------------------------------

def _get_embedding_via_ollama(text: str) -> Optional[List[float]]:
    """Try Ollama embed endpoint (POST /api/embeddings)."""
    try:
        import urllib.request, json as _json
        payload = _json.dumps({"model": settings.OLLAMA_PRIMARY_MODEL, "prompt": text}).encode()
        req = urllib.request.Request(
            f"{settings.OLLAMA_BASE_URL}/api/embeddings",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = _json.loads(resp.read())
            embedding = data.get("embedding")
            if embedding and isinstance(embedding, list):
                return _l2_normalize([float(x) for x in embedding])
    except Exception as e:
        logger.debug("Ollama embedding failed: %s", e)
    return None


# ---- OpenAI embed -----------------------------------------------------------

def _get_embedding_via_openai(text: str) -> Optional[List[float]]:
    """Try OpenAI embeddings API if key provided."""
    api_key = settings.LLM_API_KEY or settings.OPENAI_API_KEY
    if not api_key or api_key.startswith("sk-..."):
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        response = client.embeddings.create(
            model="text-embedding-3-small",
            input=text,
        )
        vec = response.data[0].embedding
        return _l2_normalize([float(x) for x in vec])
    except Exception as e:
        logger.warning("OpenAI embedding failed: %s", e)
    return None


# ---- Public API ------------------------------------------------------------

def get_embedding(text: str) -> List[float]:
    """
    Generate a normalized embedding vector for query or chunk text.

    Uses BAAI/bge-large-en-v1.5 (1024 dims) via SentenceTransformers.
    Falls back to Ollama → OpenAI, then raises if no real provider is available.
    """
    # Prepend BGE query instruction for query-side encoding
    encode_text = settings.BGE_QUERY_INSTRUCTION + text if text else text

    # 1. SentenceTransformers (primary)
    model = _get_sentence_transformer()
    if model is not None:
        try:
            vec = model.encode(
                encode_text,
                normalize_embeddings=True,
                show_progress_bar=False,
                batch_size=1,
            )
            result = [float(x) for x in vec]
            if _has_configured_dimension(result, "SentenceTransformers"):
                return result
        except Exception as e:
            logger.warning("SentenceTransformer encode failed: %s", e)

    # 2. Ollama embed (fallback)
    vec = _get_embedding_via_ollama(text)
    if vec and _has_configured_dimension(vec, "Ollama"):
        return vec

    # 3. OpenAI (fallback)
    vec = _get_embedding_via_openai(text)
    if vec and _has_configured_dimension(vec, "OpenAI"):
        return vec

    raise RuntimeError(
        "No real embedding provider is available. Configure SentenceTransformers, "
        "Ollama embeddings, or OPENAI_API_KEY before using dense retrieval."
    )


def get_embeddings_batch(texts: List[str]) -> List[List[float]]:
    """
    Generate embedding vectors for a batch of texts.
    Uses batched SentenceTransformers encoding for efficiency.
    Falls back to per-text encoding.
    """
    if not texts:
        return []

    # Prepend BGE instruction for document-side encoding
    encode_texts = [settings.BGE_QUERY_INSTRUCTION + t for t in texts]

    model = _get_sentence_transformer()
    if model is not None:
        try:
            vecs = model.encode(
                encode_texts,
                normalize_embeddings=True,
                show_progress_bar=len(texts) > 20,
                batch_size=settings.EMBEDDING_BATCH_SIZE,
            )
            result = [[float(x) for x in v] for v in vecs]
            if all(_has_configured_dimension(vector, "SentenceTransformers") for vector in result):
                return result
        except Exception as e:
            logger.warning("Batch SentenceTransformer encode failed: %s. Falling back.", e)

    # Fall back to per-text
    return [get_embedding(t) for t in texts]


def get_chunk_embedding(text: str) -> List[float]:
    """
    Encode a document chunk (passage/corpus side).
    Uses the raw text without a query instruction prefix.
    """
    model = _get_sentence_transformer()
    if model is not None:
        try:
            vec = model.encode(
                text,  # No BGE instruction for passage-side
                normalize_embeddings=True,
                show_progress_bar=False,
                batch_size=1,
            )
            result = [float(x) for x in vec]
            if _has_configured_dimension(result, "SentenceTransformers"):
                return result
        except Exception as e:
            logger.warning("Chunk encode failed: %s", e)

    # Fallback
    return get_embedding(text)


def get_chunk_embeddings_batch(texts: List[str]) -> List[List[float]]:
    """Batch encode document chunks (passage/corpus side without query instruction)."""
    if not texts:
        return []
    model = _get_sentence_transformer()
    if model is not None:
        try:
            vecs = model.encode(
                texts,
                normalize_embeddings=True,
                show_progress_bar=len(texts) > 20,
                batch_size=settings.EMBEDDING_BATCH_SIZE,
            )
            return [[float(x) for x in v] for v in vecs]
        except Exception as e:
            logger.warning("Batch chunk encode failed: %s. Falling back.", e)
    return [get_chunk_embedding(t) for t in texts]


def is_embedding_model_ready() -> bool:
    """Return True if a real embedding model (SentenceTransformers or Ollama) is available."""
    if _get_sentence_transformer() is not None:
        return True
    vec = _get_embedding_via_ollama("test")
    return vec is not None


def get_embedding_model_status() -> str:
    """Report cached model state without triggering model loading or downloads."""
    if _MODEL is not None:
        return "ok"
    if _MODEL_LOAD_FAILED:
        return "unavailable"
    return "not_loaded"
