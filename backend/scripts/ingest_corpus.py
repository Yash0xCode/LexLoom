#!/usr/bin/env python3
"""
LexLoom Legal Corpus Ingestion Script
=======================================
Builds the BM25 index and Qdrant vector index from the legal corpus JSON files.

Corpus pipeline:
  data/corpus/*.json
    ↓ parse + chunk
    ↓ generate chunk_ids
    ↓ embed (BAAI/bge-large-en-v1.5 via SentenceTransformers)
    ↓ BM25 index (rank-bm25 → data/bm25/legal_index.pkl)
    ↓ Qdrant upsert (lexloom_legal_statutes collection)
    ↓ manifest (data/bm25/manifest.json)

Usage:
    cd backend
    python scripts/ingest_corpus.py                # full rebuild
    python scripts/ingest_corpus.py --corpus-dir data/corpus
    python scripts/ingest_corpus.py --skip-qdrant  # BM25 only (no Qdrant server needed)
    python scripts/ingest_corpus.py --dry-run      # parse + count only, no indexing

Requirements:
    pip install sentence-transformers rank-bm25 qdrant-client
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
import time
import uuid
from pathlib import Path

# Add backend root to PYTHONPATH
_SCRIPT_DIR = Path(__file__).resolve().parent
_BACKEND_ROOT = _SCRIPT_DIR.parent
sys.path.insert(0, str(_BACKEND_ROOT))

# Windows workaround
os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("lexloom.ingest")


# ---------------------------------------------------------------------------
# Chunk parsing (from JSON corpus files, via existing chunker)
# ---------------------------------------------------------------------------

def load_source_index_chunks(source_index: Path, include_case_law: bool = False) -> list[dict]:
    """Adapt Legal-RAG's read-only SQLite corpus into LexLoom chunk payloads."""
    chunks: list[dict] = []
    with sqlite3.connect(f"file:{source_index}?mode=ro", uri=True) as connection:
        query = """
            SELECT chunk_id, doc_id, doc_title, doc_type, section_marker,
                   paragraph_index, text, jurisdiction, source_url,
                   source_note, source_task, outcome
            FROM chunks
        """
        if not include_case_law:
            query += " WHERE doc_type IN ('statute', 'constitution')"
        query += " ORDER BY row_id"
        rows = connection.execute(query)
        for row in rows:
            (
                source_chunk_id,
                doc_id,
                doc_title,
                doc_type,
                section_marker,
                paragraph_index,
                text,
                jurisdiction,
                source_url,
                source_note,
                source_task,
                outcome,
            ) = row
            chunks.append(
                {
                    "chunk_id": f"source:{source_chunk_id}",
                    "title": doc_title,
                    "chunk_text": text,
                    "act_name": doc_title or doc_type or "Indian Legal Source",
                    "short_name": doc_type or "source",
                    "section_number": section_marker or str(paragraph_index),
                    "section_title": section_marker or doc_title,
                    "chapter": "",
                    "domain": "case_law" if doc_type == "case" else "statutory_law",
                    "jurisdiction": jurisdiction or "India",
                    "source_url": source_url or "",
                    "metadata": {
                        "source": "Legal-RAG",
                        "source_chunk_id": source_chunk_id,
                        "doc_id": doc_id,
                        "doc_type": doc_type,
                        "paragraph_index": paragraph_index,
                        "source_note": source_note or "",
                        "source_task": source_task or "",
                        "outcome": outcome,
                    },
                }
            )
    logger.info("Loaded %d source chunks from %s", len(chunks), source_index)
    return chunks


def load_corpus_chunks(corpus_dir: Path, source_index: Path | None = None) -> list[dict]:
    """
    Load all JSON corpus files and produce flat list of chunk dicts.
    Each chunk dict contains:
      chunk_id, title, chunk_text, act_name, short_name, section_number,
      section_title, chapter, domain, jurisdiction, source_url, metadata
    """
    from app.ai.rag.chunker import chunk_legal_source_file

    corpus_dir = Path(corpus_dir)
    json_files = sorted(corpus_dir.glob("*.json"))
    if not json_files:
        logger.error("No JSON corpus files found in: %s", corpus_dir)
        sys.exit(1)

    all_chunks = []
    for jf in json_files:
        logger.info("Loading corpus: %s", jf.name)
        try:
            legal_chunks = chunk_legal_source_file(jf)
            for lc in legal_chunks:
                chunk_id = f"{lc.short_name.replace(' ', '_').lower()}:{lc.section_number}"
                chunk_dict = {
                    "chunk_id": chunk_id,
                    "title": lc.title,
                    "chunk_text": lc.chunk_text,
                    "act_name": lc.act_name,
                    "short_name": lc.short_name,
                    "section_number": lc.section_number,
                    "section_title": lc.section_title,
                    "chapter": lc.chapter,
                    "domain": lc.domain,
                    "jurisdiction": lc.jurisdiction,
                    "source_url": lc.source_url or "",
                    "metadata": lc.to_metadata_dict(),
                }
                all_chunks.append(chunk_dict)
            logger.info("  → %d chunks from %s", len(legal_chunks), jf.name)
        except Exception as e:
            logger.error("Failed to load %s: %s", jf.name, e)
            continue

    logger.info("Total corpus: %d chunks from %d files", len(all_chunks), len(json_files))
    return all_chunks


# ---------------------------------------------------------------------------
# BM25 index building
# ---------------------------------------------------------------------------

def build_bm25(chunks: list[dict]) -> None:
    """Build and save the BM25 index from chunk dicts."""
    from app.ai.rag.bm25_retriever import get_bm25_index

    logger.info("Building BM25 index for %d chunks ...", len(chunks))
    start = time.perf_counter()
    index = get_bm25_index()
    index.build_index(chunks)
    elapsed = time.perf_counter() - start
    logger.info("BM25 index built in %.1fs → %d chunks indexed", elapsed, index.chunk_count())


# ---------------------------------------------------------------------------
# Embedding generation
# ---------------------------------------------------------------------------

def embed_chunks(chunks: list[dict], batch_size: int = 32) -> list[list[float]]:
    """Generate embeddings for all chunks using the configured embedding model."""
    from app.ai.rag.embedder import get_chunk_embeddings_batch

    texts = [c["chunk_text"] for c in chunks]
    logger.info("Generating embeddings for %d chunks (batch_size=%d) ...", len(texts), batch_size)
    start = time.perf_counter()

    all_vectors = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i: i + batch_size]
        vecs = get_chunk_embeddings_batch(batch)
        all_vectors.extend(vecs)
        pct = min(100, int((i + len(batch)) / len(texts) * 100))
        logger.info("  Embedded %d/%d chunks (%d%%)", i + len(batch), len(texts), pct)

    elapsed = time.perf_counter() - start
    logger.info(
        "Embeddings complete: %d vectors, dim=%d, %.1fs (%.0f chunks/s)",
        len(all_vectors),
        len(all_vectors[0]) if all_vectors else 0,
        elapsed,
        len(all_vectors) / max(elapsed, 0.001),
    )
    return all_vectors


# ---------------------------------------------------------------------------
# Qdrant upsert
# ---------------------------------------------------------------------------

def upsert_to_qdrant(chunks: list[dict], embeddings: list[list[float]]) -> int:
    """Upsert chunks + embeddings into Qdrant legal corpus collection."""
    from app.ai.rag.qdrant_store import get_qdrant_store
    from app.core.config import settings

    qdrant = get_qdrant_store()
    if not qdrant.is_available():
        logger.warning(
            "Qdrant is not available at %s. Skipping vector upsert.",
            settings.QDRANT_URL or f"localhost:{settings.QDRANT_PORT}"
        )
        return 0

    logger.info("Upserting %d chunks into Qdrant collection '%s' ...", len(chunks), settings.QDRANT_LEGAL_COLLECTION)
    start = time.perf_counter()
    count = qdrant.upsert_chunks(
        collection_name=settings.QDRANT_LEGAL_COLLECTION,
        chunks=chunks,
        embeddings=embeddings,
    )
    elapsed = time.perf_counter() - start
    logger.info("Qdrant upsert: %d points in %.1fs", count, elapsed)
    return count


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def write_manifest(
    corpus_dir: Path,
    chunks: list[dict],
    bm25_built: bool,
    qdrant_count: int,
    elapsed_total: float,
) -> None:
    """Write a JSON manifest of the ingestion run."""
    from app.core.config import settings

    manifest_path = Path(settings.BM25_INDEX_PATH).parent / "manifest.json"
    manifest = {
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "corpus_dir": str(corpus_dir),
        "n_chunks": len(chunks),
        "n_acts": len({c["act_name"] for c in chunks}),
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_dimensions": settings.EMBEDDING_DIMENSIONS,
        "bm25_built": bm25_built,
        "qdrant_upserted": qdrant_count,
        "qdrant_collection": settings.QDRANT_LEGAL_COLLECTION,
        "elapsed_seconds": round(elapsed_total, 1),
        "acts_summary": {
            act: sum(1 for c in chunks if c["act_name"] == act)
            for act in sorted({c["act_name"] for c in chunks})
        },
        "domains_summary": {
            dom: sum(1 for c in chunks if c["domain"] == dom)
            for dom in sorted({c["domain"] for c in chunks})
        },
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    logger.info("Manifest written → %s", manifest_path)
    print("\n" + json.dumps(manifest, indent=2))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest LexLoom legal corpus into BM25 and Qdrant indices."
    )
    parser.add_argument(
        "--corpus-dir",
        default="data/corpus",
        help="Path to corpus JSON directory (default: data/corpus)",
    )
    parser.add_argument(
        "--source-index",
        default="",
        help="Read Legal-RAG's persisted chunks.sqlite source index instead of demo JSON files",
    )
    parser.add_argument(
        "--include-case-law",
        action="store_true",
        help="Include all source case-law chunks; default keeps statutory/constitution records only",
    )
    parser.add_argument(
        "--skip-qdrant",
        action="store_true",
        help="Build BM25 index only (skip Qdrant upsert)",
    )
    parser.add_argument(
        "--skip-bm25",
        action="store_true",
        help="Upsert to Qdrant only (skip BM25 build)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and count chunks only — no indexing",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=32,
        help="Embedding batch size (default: 32)",
    )
    args = parser.parse_args()

    # Resolve corpus dir relative to backend root
    corpus_dir = Path(args.corpus_dir)
    if not corpus_dir.is_absolute():
        corpus_dir = _BACKEND_ROOT / corpus_dir

    logger.info("=" * 60)
    logger.info("LexLoom Legal Corpus Ingestion")
    logger.info("Corpus: %s", corpus_dir)
    logger.info("=" * 60)

    start_total = time.perf_counter()

    # 1. Load and parse corpus
    source_index = Path(args.source_index) if args.source_index else None
    if source_index and not source_index.is_absolute():
        source_index = _BACKEND_ROOT / source_index
    if source_index and not source_index.exists():
        logger.error("Source index does not exist: %s", source_index)
        sys.exit(1)

    chunks = load_corpus_chunks(corpus_dir)
    if source_index:
        source_chunks = load_source_index_chunks(source_index, include_case_law=args.include_case_law)
        chunks = source_chunks + chunks
        logger.info("Combined source and LexLoom corpus: %d chunks", len(chunks))
    if not chunks:
        logger.error("No chunks loaded. Aborting.")
        sys.exit(1)

    if args.dry_run:
        logger.info("DRY RUN: %d chunks parsed. No indexing performed.", len(chunks))
        for c in chunks[:5]:
            logger.info("  Sample: %s / %s: %s", c["act_name"], c["section_number"], c["section_title"])
        sys.exit(0)

    bm25_built = False
    qdrant_count = 0

    # 2. Build BM25 index
    if not args.skip_bm25:
        build_bm25(chunks)
        bm25_built = True

    # 3. Generate embeddings (needed for Qdrant)
    embeddings = []
    if not args.skip_qdrant:
        embeddings = embed_chunks(chunks, batch_size=args.batch_size)

    # 4. Upsert to Qdrant
    if not args.skip_qdrant and embeddings:
        qdrant_count = upsert_to_qdrant(chunks, embeddings)

    elapsed = time.perf_counter() - start_total
    logger.info("=" * 60)
    logger.info("Ingestion complete in %.1fs", elapsed)
    logger.info("  BM25: %s (%d chunks)", "built" if bm25_built else "skipped", len(chunks))
    logger.info("  Qdrant: %d points upserted", qdrant_count)
    logger.info("=" * 60)

    # 5. Write manifest
    write_manifest(corpus_dir, chunks, bm25_built, qdrant_count, elapsed)

    # Quick smoke test
    logger.info("\nRunning quick BM25 smoke test ...")
    try:
        from app.ai.rag.bm25_retriever import get_bm25_index
        idx = get_bm25_index()
        results = idx.search("FIR registration police complaint", top_k=3)
        if results:
            logger.info("BM25 smoke test PASSED: top result = chunk_id=%s score=%.4f", results[0][0], results[0][1])
        else:
            logger.warning("BM25 smoke test: no results returned (may be empty corpus)")
    except Exception as e:
        logger.error("BM25 smoke test failed: %s", e)


if __name__ == "__main__":
    main()
