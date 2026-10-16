"""
LexLoom Central Application Configuration.
Includes all RAG, Qdrant, Ollama, and embedding settings for Phase 5.
"""

import os
from pydantic_settings import BaseSettings
from pydantic import ConfigDict
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    """Central configuration for the LexLoom backend."""

    # --- Application ---
    APP_NAME: str = "LexLoom API"
    APP_VERSION: str = "0.5.0"
    DEBUG: bool = os.getenv("DEBUG", "true").lower() == "true"

    # --- Database ---
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./lexloom.db")

    # --- Security & JWT ---
    JWT_SECRET: str = os.getenv("JWT_SECRET", "change-me-in-production-lexloom-secret-key-32bytes")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_MINUTES: int = 60 * 24  # 24 hours

    # --- LLM (Cloud Providers - Optional) ---
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "ollama")  # ollama | openai | google | anthropic
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")  # OpenAI/Google/Anthropic key (optional)
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

    # --- Ollama Local LLM ---
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_PRIMARY_MODEL: str = os.getenv("OLLAMA_PRIMARY_MODEL", "qwen2.5:3b")
    OLLAMA_FALLBACK_MODEL: str = os.getenv("OLLAMA_FALLBACK_MODEL", "qwen2.5:7b-instruct")
    OLLAMA_TIMEOUT_SECONDS: int = int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180"))
    RAG_STARTUP_WARMUP: bool = os.getenv("RAG_STARTUP_WARMUP", "false").lower() == "true"
    # Backward compat
    OLLAMA_DEFAULT_MODEL: str = os.getenv("OLLAMA_DEFAULT_MODEL", "qwen2.5:3b")

    # --- Qdrant Vector Storage ---
    QDRANT_HOST: str = os.getenv("QDRANT_HOST", "localhost")
    QDRANT_PORT: int = int(os.getenv("QDRANT_PORT", "6333"))
    QDRANT_URL: str = os.getenv("QDRANT_URL", "")  # Full URL: http://host:6333 (overrides HOST+PORT)
    QDRANT_API_KEY: str = os.getenv("QDRANT_API_KEY", "")  # For Qdrant Cloud
    QDRANT_LOCAL_PATH: str = os.getenv("QDRANT_LOCAL_PATH", "data/qdrant")  # Local disk mode fallback
    QDRANT_LEGAL_COLLECTION: str = "lexloom_legal_statutes"
    QDRANT_EVIDENCE_COLLECTION: str = "lexloom_case_evidence"

    # --- Embeddings ---
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-en-v1.5")
    EMBEDDING_DIMENSIONS: int = int(os.getenv("EMBEDDING_DIMENSIONS", "1024"))  # bge-large-en-v1.5 = 1024
    EMBEDDING_BATCH_SIZE: int = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
    EMBEDDING_DEVICE: str = os.getenv("EMBEDDING_DEVICE", "cpu")  # cpu | cuda
    BGE_QUERY_INSTRUCTION: str = "Represent this sentence for searching relevant passages: "

    # --- BM25 ---
    BM25_INDEX_PATH: str = os.getenv("BM25_INDEX_PATH", "data/bm25/legal_index.pkl")
    BM25_K1: float = float(os.getenv("BM25_K1", "1.5"))
    BM25_B: float = float(os.getenv("BM25_B", "0.75"))

    # --- Hybrid Retrieval ---
    RRF_K: int = int(os.getenv("RRF_K", "60"))
    RETRIEVAL_TOP_K: int = int(os.getenv("RETRIEVAL_TOP_K", "20"))  # candidates before reranking
    RETRIEVAL_FINAL_K: int = int(os.getenv("RETRIEVAL_FINAL_K", "8"))  # after reranking
    RERANKER_MODEL: str = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-base")
    RERANKER_ENABLED: bool = os.getenv("RERANKER_ENABLED", "false").lower() == "true"  # Off by default (CPU intensive)
    OOD_DISTANCE_THRESHOLD: float = float(os.getenv("OOD_DISTANCE_THRESHOLD", "0.75"))

    # --- Legal Corpus ---
    LEGAL_CORPUS_DIR: str = os.getenv("LEGAL_CORPUS_DIR", "data/corpus")

    # --- File Storage & Uploads ---
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "storage/uploads")
    MAX_UPLOAD_SIZE_MB: int = 25

    # --- CORS ---
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")

    model_config = ConfigDict(env_file=".env", extra="ignore")


settings = Settings()


def get_settings() -> Settings:
    return settings
