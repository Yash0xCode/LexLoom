"""Pydantic schemas for evidence and document processing."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ExtractedEntities(BaseModel):
    """Structured entities pulled from document text."""
    dates: list[str] = []
    amounts: list[str] = []
    parties: list[str] = []
    key_statements: list[str] = []


class EvidenceResponse(BaseModel):
    """Returned after a successful evidence upload / query."""
    id: str
    case_id: str
    file_name: str
    file_path: str
    file_size: int = 0
    mime_type: str
    category: str = "evidence"
    processing_status: str = "UPLOADED"
    extracted_text: str | None = None
    page_count: int | None = 1
    checksum: str | None = None
    chunks_json: list | None = None
    metadata_json: dict | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
