"""Evidence & Document ORM model — stores uploaded case files, metadata, OCR text, and semantic chunks."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import String, Text, DateTime, BigInteger, Integer, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    mime_type: Mapped[str] = mapped_column(String(100), default="application/pdf")
    category: Mapped[str] = mapped_column(String(50), default="evidence")  # "evidence" | "petition" | "order" | "notice"
    processing_status: Mapped[str] = mapped_column(String(50), default="UPLOADED")  # "UPLOADED" | "PROCESSING" | "PROCESSED" | "FAILED"
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, default=1)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    chunks_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    case = relationship("Case", back_populates="evidence")
