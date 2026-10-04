"""
Evidence & Document Pipeline Routes: Upload, validate, extract, OCR, chunk, list, delete.
"""

import os
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user
from app.core.config import settings
from app.models.user import User
from app.models.case import Case
from app.models.evidence import Evidence
from app.schemas.evidence import EvidenceResponse
from app.services.document_processor import (
    validate_upload,
    sanitize_filename,
    calculate_checksum,
    process_document_pipeline,
    index_evidence_chunks,
)

router = APIRouter(tags=["Evidence"])


def _verify_case_ownership(db: Session, case_id: str, user_id: str) -> Case:
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user_id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    return case


@router.post(
    "/cases/{case_id}/evidence",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_evidence(
    case_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Upload a PDF, image, or text evidence file, validate, run extraction/OCR, chunk, and store."""
    _verify_case_ownership(db, case_id, user.id)

    # 1. Read file contents
    contents = await file.read()
    file_size = len(contents)
    safe_name = sanitize_filename(file.filename)

    # 2. File Validation
    is_valid, err_msg = validate_upload(safe_name, file.content_type, file_size)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=err_msg,
        )

    # 3. Checksum & Duplicate Check
    checksum = calculate_checksum(contents)
    existing = (
        db.query(Evidence)
        .filter(Evidence.case_id == case_id, Evidence.checksum == checksum)
        .first()
    )
    if existing:
        return existing

    # 4. Save file to disk
    case_dir = os.path.join(settings.UPLOAD_DIR, "cases", case_id)
    os.makedirs(case_dir, exist_ok=True)
    file_path = os.path.join(case_dir, safe_name)

    with open(file_path, "wb") as f:
        f.write(contents)

    # 5. Execute Document Processing Pipeline (PyMuPDF / OCR / Chunking)
    extracted_text, proc_status, page_count, chunks = process_document_pipeline(
        file_path, file.content_type
    )

    # 6. Save Evidence record in database
    evidence = Evidence(
        case_id=case_id,
        file_name=safe_name,
        file_path=file_path,
        file_size=file_size,
        mime_type=file.content_type,
        category="evidence",
        processing_status=proc_status,
        extracted_text=extracted_text,
        page_count=page_count,
        checksum=checksum,
        chunks_json=chunks,
    )
    db.add(evidence)
    db.commit()
    db.refresh(evidence)

    try:
        indexed = index_evidence_chunks(
            chunks,
            case_id=case_id,
            user_id=str(user.id),
            evidence_id=str(evidence.id),
        )
        evidence.metadata_json = {
            "rag_index_status": "indexed",
            "rag_indexed_chunks": indexed,
        }
        db.commit()
        db.refresh(evidence)
    except Exception as exc:
        logger = __import__("logging").getLogger("lexloom.evidence")
        logger.exception("Evidence RAG indexing failed for %s: %s", evidence.id, exc)
        evidence.metadata_json = {
            "rag_index_status": "failed",
            "rag_index_error": "Embedding or vector indexing unavailable",
        }
        db.commit()

    return evidence


@router.get("/cases/{case_id}/evidence", response_model=list[EvidenceResponse])
def list_evidence(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List evidence files attached to a case workspace."""
    _verify_case_ownership(db, case_id, user.id)
    evidence_list = (
        db.query(Evidence)
        .filter(Evidence.case_id == case_id)
        .order_by(Evidence.created_at.desc())
        .all()
    )
    return evidence_list


@router.get("/cases/{case_id}/evidence/{evidence_id}", response_model=EvidenceResponse)
def get_evidence(
    case_id: str,
    evidence_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get single evidence details and extracted text preview."""
    _verify_case_ownership(db, case_id, user.id)
    evidence = (
        db.query(Evidence)
        .filter(Evidence.id == evidence_id, Evidence.case_id == case_id)
        .first()
    )
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence document not found")
    return evidence


@router.delete("/cases/{case_id}/evidence/{evidence_id}", status_code=status.HTTP_200_OK)
def delete_evidence(
    case_id: str,
    evidence_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Delete an evidence document and remove file from disk."""
    _verify_case_ownership(db, case_id, user.id)
    evidence = (
        db.query(Evidence)
        .filter(Evidence.id == evidence_id, Evidence.case_id == case_id)
        .first()
    )
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence document not found")

    # Remove file from disk
    if os.path.exists(evidence.file_path):
        try:
            os.remove(evidence.file_path)
        except Exception:
            pass

    try:
        from app.ai.rag.qdrant_store import get_qdrant_store
        get_qdrant_store().delete_evidence_chunks(str(evidence.id))
    except Exception:
        pass

    db.delete(evidence)
    db.commit()
    return {"message": "Evidence document deleted successfully"}
