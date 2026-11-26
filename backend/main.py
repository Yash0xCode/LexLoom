"""
LexLoom — FastAPI Application Entry Point.
AI-Powered Legal Rights Assistant for Indian Citizens.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.api.v1.router import router as v1_router
from app.db.init_db import init_db

logger = logging.getLogger("lexloom")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown events."""
    # --- Startup ---
    try:
        init_db()
    except Exception as e:
        logger.warning("Database init notice: %s", e)

    # Eagerly load BM25 index (if built) for faster first request
    try:
        from app.ai.rag.bm25_retriever import get_bm25_index
        bm25 = get_bm25_index()
        if bm25.ready:
            logger.info("BM25 index loaded at startup: %d chunks", bm25.chunk_count())
        else:
            logger.info("BM25 index not yet built — run scripts/ingest_corpus.py to build it")
    except Exception as e:
        logger.warning("BM25 startup load failed: %s", e)

    yield
    # --- Shutdown ---


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI-powered legal rights assistant for Indian citizens — Case Workspace & Grounded Citation Engine",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Global Exception Handler (Ensures CORS headers are ALWAYS returned)
# ---------------------------------------------------------------------------
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled Exception at %s: %s", request.url, exc, exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": f"Server processing error: {str(exc)}"},
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "*",
            "Access-Control-Allow-Headers": "*",
        },
    )

# ---------------------------------------------------------------------------
# Middleware (CORS configuration)
# ---------------------------------------------------------------------------
origins = [origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()]
if not origins:
    origins = ["http://localhost:3000", "http://127.0.0.1:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(v1_router)

# ---------------------------------------------------------------------------
# Health check — comprehensive dependency status
# ---------------------------------------------------------------------------
@app.get("/health", tags=["Health"])
def health_check():
    """
    Comprehensive health check reporting status of all system dependencies.
    Returns 200 with detailed dependency status map.
    """
    health: dict = {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "dependencies": {},
    }

    # 1. Qdrant
    try:
        from app.ai.rag.qdrant_store import get_qdrant_store
        qdrant = get_qdrant_store()
        q_ok = qdrant.is_available()
        legal_info = qdrant.collection_info(settings.QDRANT_LEGAL_COLLECTION)
        health["dependencies"]["qdrant"] = {
            "status": "ok" if q_ok else "unavailable",
            "legal_collection_points": legal_info["points_count"] if legal_info else 0,
        }
    except Exception as e:
        health["dependencies"]["qdrant"] = {"status": "error", "detail": str(e)}

    # 2. Ollama
    try:
        from app.ai.llm.ollama_client import get_ollama_client
        ollama = get_ollama_client()
        o_ok = ollama.is_available()
        models = ollama.list_models() if o_ok else []
        health["dependencies"]["ollama"] = {
            "status": "ok" if o_ok else "unavailable",
            "models": models,
            "primary_model_ready": ollama.is_model_available(settings.OLLAMA_PRIMARY_MODEL) if o_ok else False,
        }
    except Exception as e:
        health["dependencies"]["ollama"] = {"status": "error", "detail": str(e)}

    # 3. BM25 index
    try:
        from app.ai.rag.bm25_retriever import get_bm25_index
        bm25 = get_bm25_index()
        health["dependencies"]["bm25_index"] = {
            "status": "ok" if bm25.ready else "not_built",
            "chunk_count": bm25.chunk_count(),
            "index_path": settings.BM25_INDEX_PATH,
        }
    except Exception as e:
        health["dependencies"]["bm25_index"] = {"status": "error", "detail": str(e)}

    # 4. Embedding model
    try:
        from app.ai.rag.embedder import is_embedding_model_ready, _get_sentence_transformer
        st_model = _get_sentence_transformer()
        health["dependencies"]["embedder"] = {
            "status": "ok" if st_model is not None else "unavailable",
            "model": settings.EMBEDDING_MODEL,
            "dimensions": settings.EMBEDDING_DIMENSIONS,
        }
    except Exception as e:
        health["dependencies"]["embedder"] = {"status": "error", "detail": str(e)}

    # 5. Database
    try:
        from app.db.session import SessionLocal
        with SessionLocal() as sess:
            sess.execute(__import__("sqlalchemy").text("SELECT 1"))
        health["dependencies"]["database"] = {"status": "ok", "url": settings.DATABASE_URL[:30] + "..."}
    except Exception as e:
        health["dependencies"]["database"] = {"status": "error", "detail": str(e)}

    # Overall status: degraded if any dependency is error/unavailable
    all_ok = all(
        v.get("status") == "ok"
        for v in health["dependencies"].values()
    )
    health["status"] = "ok" if all_ok else "degraded"

    return health
