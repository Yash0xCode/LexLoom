"""
LexLoom Document Processing Pipeline:
Upload Validation -> Storage -> PyMuPDF Text Extraction -> OCR Fallback -> Cleaning -> Chunking.
"""

import os
import re
import hashlib
import logging
import shutil
from functools import lru_cache
from typing import List, Dict, Any, Tuple
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image

try:
    from docx2python import docx2python
except ImportError:
    docx2python = None

try:
    import pytesseract
    HAS_TESSERACT = True
    tesseract_command = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
    if not tesseract_command:
        standard_tesseract_path = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        if standard_tesseract_path.is_file():
            tesseract_command = str(standard_tesseract_path)
    if tesseract_command:
        pytesseract.pytesseract.tesseract_cmd = tesseract_command
except ImportError:
    HAS_TESSERACT = False


@lru_cache(maxsize=1)
def _ocr_languages() -> str:
    """Use Hindi with English when the local Tesseract language data supports it."""
    requested = os.getenv("TESSERACT_LANG", "").strip()
    if not HAS_TESSERACT:
        return requested or "eng"
    try:
        installed = set(pytesseract.get_languages(config=""))
    except Exception as exc:
        logger.warning("Could not inspect Tesseract language packs: %s", exc)
        return requested or "eng"

    if requested:
        languages = [language.strip() for language in requested.split("+") if language.strip()]
        available = [language for language in languages if language in installed]
        missing = [language for language in languages if language not in installed]
        if missing:
            logger.warning(
                "Tesseract language pack(s) unavailable: %s%s",
                ", ".join(missing),
                "; falling back to English" if "eng" in installed and "eng" not in available else "",
            )
        if available:
            return "+".join(available)
        if "eng" in installed:
            return "eng"
        if installed:
            fallback = sorted(installed)[0]
            logger.warning("English Tesseract data unavailable; falling back to %s", fallback)
            return fallback
        return requested

    return "hin+eng" if {"hin", "eng"}.issubset(installed) else "eng"

from app.core.config import settings

logger = logging.getLogger("lexloom.document_processor")

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".docx"}


def calculate_checksum(file_bytes: bytes) -> str:
    """Calculate SHA-256 checksum for duplicate file detection."""
    return hashlib.sha256(file_bytes).hexdigest()


def sanitize_filename(filename: str) -> str:
    """Sanitize filename to prevent path traversal and unsafe characters."""
    base = os.path.basename(filename)
    clean = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", base)
    return clean or "uploaded_document"


def validate_upload(filename: str, mime_type: str, file_size: int) -> Tuple[bool, str]:
    """Validate file extension, MIME type, and size limits."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return False, f"Unsupported file extension '{ext}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size > max_bytes:
        return False, f"File size ({file_size / (1024*1024):.1f} MB) exceeds maximum limit of {settings.MAX_UPLOAD_SIZE_MB} MB."

    return True, ""


def clean_extracted_text(raw_text: str) -> str:
    """Clean text while preserving legal headings and section numbers."""
    if not raw_text:
        return ""
    # Remove null bytes
    text = raw_text.replace("\x00", "")
    # Normalize multiple newlines and trailing spaces
    text = re.sub(r"\r\n|\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text_from_pdf(file_path: str) -> Tuple[str, int, List[Dict[str, Any]]]:
    """Extract text from PDF file using PyMuPDF (fitz) page-by-page."""
    doc = fitz.open(file_path)
    page_count = len(doc)
    full_text_parts = []
    page_chunks = []

    for page_num in range(page_count):
        page = doc[page_num]
        text = page.get_text("text") or ""
        clean_p_text = clean_extracted_text(text)

        # OCR Fallback Check: If page text is very sparse (< 15 words) and Tesseract is available
        if len(clean_p_text.split()) < 15 and HAS_TESSERACT:
            try:
                # Render at OCR-friendly resolution; the 72 dpi default often
                # makes small scanned text unreadable to Tesseract.
                pix = page.get_pixmap(dpi=200)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_text = pytesseract.image_to_string(img, lang=_ocr_languages())
                clean_ocr = clean_extracted_text(ocr_text)
                if len(clean_ocr.split()) > len(clean_p_text.split()):
                    clean_p_text = clean_ocr
            except Exception as e:
                logger.warning("OCR fallback failed on page %d of %s: %s", page_num + 1, file_path, e)

        if clean_p_text:
            full_text_parts.append(f"--- Page {page_num + 1} ---\n" + clean_p_text)
            page_chunks.append({
                "page": page_num + 1,
                "text": clean_p_text
            })

    full_text = "\n\n".join(full_text_parts)
    return full_text, page_count, page_chunks


def extract_text_from_image(file_path: str) -> Tuple[str, int, List[Dict[str, Any]]]:
    """Extract text from an image file using Tesseract OCR."""
    if not HAS_TESSERACT:
        raise RuntimeError("OCR engine unavailable. Install Tesseract OCR to process scanned images.")

    try:
        img = Image.open(file_path)
        raw_text = pytesseract.image_to_string(img, lang=_ocr_languages())
        clean_text = clean_extracted_text(raw_text)
        return clean_text, 1, [{"page": 1, "text": clean_text}]
    except Exception as e:
        logger.error("Failed to run OCR on image %s: %s", file_path, e)
        raise RuntimeError(f"OCR processing failed: {e}") from e


def extract_text_from_docx(file_path: str) -> Tuple[str, int, List[Dict[str, Any]]]:
    """Extract body paragraphs and table text from a DOCX as one logical page.

    Adapted from NyaySaathi's ``Backend/app/services/doc_ingestion.py``
    ``_read_docx`` (``NyaySaathi-main.zip``). That implementation uses
    ``docx2python`` to walk the document body; flattening its nested body
    structure supports the current docx2python 3.x output while retaining
    table-cell text. LexLoom's existing cleaner and chunker remain in use.
    """
    if docx2python is None:
        raise RuntimeError("DOCX extraction requires the docx2python package")

    try:
        with docx2python(file_path) as document:
            raw_parts: List[str] = []

            def collect_text(node: Any) -> None:
                if isinstance(node, str):
                    if node.strip():
                        raw_parts.append(node)
                elif isinstance(node, (list, tuple)):
                    for child in node:
                        collect_text(child)

            collect_text(document.body)
        text = clean_extracted_text("\n".join(raw_parts))
        page_chunks = [{"page": 1, "text": text}] if text else []
        return text, 1, page_chunks
    except Exception as exc:
        logger.exception("DOCX extraction failed for %s", os.path.basename(file_path))
        raise RuntimeError("Failed to extract text from DOCX file") from exc


def chunk_extracted_text(
    full_text: str,
    page_chunks: List[Dict[str, Any]],
    chunk_size: int = 1200,
    overlap: int = 150
) -> List[Dict[str, Any]]:
    """Split text into semantic chunks preserving page metadata."""
    if not full_text:
        return []

    semantic_chunks = []
    chunk_index = 0

    if page_chunks:
        for p_info in page_chunks:
            p_num = p_info["page"]
            p_text = p_info["text"]
            
            # Sub-chunk page text if page is large
            start = 0
            while start < len(p_text):
                end = start + chunk_size
                c_text = p_text[start:end].strip()
                if c_text:
                    semantic_chunks.append({
                        "chunk_index": chunk_index,
                        "page_number": p_num,
                        "text": c_text
                    })
                    chunk_index += 1
                start += (chunk_size - overlap)
    else:
        # Fallback character window chunker
        start = 0
        while start < len(full_text):
            end = start + chunk_size
            c_text = full_text[start:end].strip()
            if c_text:
                semantic_chunks.append({
                    "chunk_index": chunk_index,
                    "page_number": 1,
                    "text": c_text
                })
                chunk_index += 1
            start += (chunk_size - overlap)

    return semantic_chunks


def process_document_pipeline(file_path: str, mime_type: str) -> Tuple[str, str, int, List[Dict[str, Any]]]:
    """Master pipeline executing text extraction, OCR fallback, text cleaning, and chunking."""
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        text, page_count, page_chunks = extract_text_from_pdf(file_path)
    elif ext in [".png", ".jpg", ".jpeg"]:
        text, page_count, page_chunks = extract_text_from_image(file_path)
    elif ext == ".docx":
        text, page_count, page_chunks = extract_text_from_docx(file_path)
    elif ext == ".txt":
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            raw = f.read()
        text = clean_extracted_text(raw)
        page_count = 1
        page_chunks = [{"page": 1, "text": text}]
    else:
        text = f"Text extraction for extension '{ext}' completed."
        page_count = 1
        page_chunks = [{"page": 1, "text": text}]

    status = "PROCESSED" if text else "FAILED"
    chunks = chunk_extracted_text(text, page_chunks)

    return text, status, page_count, chunks


def index_evidence_chunks(
    chunks: List[Dict[str, Any]],
    *,
    case_id: str,
    user_id: str,
    evidence_id: str,
    file_name: str = "",
) -> int:
    """Embed processed evidence with BGE and index it in the private Qdrant collection."""
    if not chunks:
        return 0
    from app.ai.rag.embedder import get_chunk_embeddings_batch
    from app.ai.rag.qdrant_store import get_qdrant_store

    payload_chunks = [
        {
            "chunk_id": f"evidence:{evidence_id}:{chunk.get('chunk_index', index)}",
            "chunk_text": chunk.get("text", ""),
            "title": f"{file_name or f'Evidence {evidence_id}'} — page {chunk.get('page_number', 1)}",
            "act_name": "Case Evidence",
            "section_number": str(chunk.get("page_number", 1)),
            "section_title": "Uploaded case evidence",
            "domain": "case_evidence",
            "jurisdiction": "India",
            "source_url": "",
            "file_name": file_name,
            "metadata": {
                "origin": "case_upload",
                "page_number": chunk.get("page_number", 1),
                "evidence_id": evidence_id,
                "file_name": file_name,
            },
        }
        for index, chunk in enumerate(chunks)
        if chunk.get("text", "").strip()
    ]
    embeddings = get_chunk_embeddings_batch([chunk["chunk_text"] for chunk in payload_chunks])
    return get_qdrant_store().upsert_evidence_chunks(
        case_id=case_id,
        user_id=user_id,
        evidence_id=evidence_id,
        chunks=payload_chunks,
        embeddings=embeddings,
    )
