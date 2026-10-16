import pytest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
import pymupdf as fitz
from app.ai.classifier import MasterLegalAnalysisResult, CalibratedConfidence, CalibratedPartyProfile
from app.ai.rag.hybrid_retriever import HybridRetriever

@pytest.fixture(autouse=True)
def mock_classifier():
    mock_result = MasterLegalAnalysisResult(
        primary_domain="General Legal Matter",
        primary_domain_display="General Legal Matter",
        subcategory="Evidence",
        subcategory_display="Evidence",
        secondary_domains=[],
        confidence=CalibratedConfidence(
            classification_confidence=0.9,
            statutory_applicability_confidence=0.9,
            forum_confidence=0.9,
            remedy_confidence=0.9,
            overall_score=0.9,
            confidence_level_display="HIGH"
        ),
        urgency="LOW",
        short_legal_reasoning="Evidence case.",
        parties=CalibratedPartyProfile(
            claimant_name="User",
            claimant_role="Claimant",
            opposite_party_name="Party",
            opposite_party_role="Respondent",
            legal_relationship="None",
            nature_of_transaction="None",
            who_provided_goods_or_services="None",
            who_owes_money_or_duty="None",
            alleged_conduct="None",
            alleged_harm_or_breach="None",
            relief_sought="None",
        ),
        primary_legal_issue="Evidence",
        secondary_legal_issues=[],
        stated_facts=["Evidence"],
        documented_facts=[],
        established_facts=[],
        factual_uncertainties_requiring_verification=[],
        primary_laws=[],
        secondary_and_alternative_laws=[],
        procedural_and_limitation_laws=[],
        potential_forum="Court",
        forum_rationale="Jurisdiction",
        jurisdictional_requirements="None",
        jurisdiction_verification_notes="None",
        material_follow_up_questions=[],
        essential_evidence=[],
        supporting_evidence=[],
        digital_evidence=[],
        documents_to_preserve=[],
        possible_remedies=[],
        immediate_preservation_step="Preserve evidence.",
        communication_or_notice_step="Send notice.",
        statutory_authority_or_court_step="File petition.",
        time_sensitive_actions="Act within limitation.",
        escalation_path="High Court.",
        legal_notice=None
    )
    with patch("app.services.case_service.analyze_and_classify_legal_matter", return_value=mock_result):
        yield

@pytest.fixture
def auth_headers(client: TestClient):
    client.post(
        "/api/v1/auth/register",
        json={"email": "evuser@example.com", "password": "pwd"}
    )
    res = client.post("/api/v1/auth/login", json={"email": "evuser@example.com", "password": "pwd"})
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

@pytest.fixture
def test_case_id(client: TestClient, auth_headers: dict):
    res = client.post("/api/v1/cases", headers=auth_headers, json={"initial_issue": "Ev Case"})
    return res.json()["id"]

def test_upload_evidence(client: TestClient, auth_headers: dict, test_case_id: str, tmp_path):
    # Create a real, valid PDF file using fitz with sufficient text (>15 words)
    file_path = tmp_path / "test_evidence.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 72), "This is an official legal receipt and invoice confirming purchase of goods on 12th January 2026 for fifty thousand rupees.")
    doc.save(str(file_path))
    doc.close()
    
    with open(file_path, "rb") as f:
        response = client.post(
            f"/api/v1/cases/{test_case_id}/evidence",
            headers=auth_headers,
            files={"file": ("test_evidence.pdf", f, "application/pdf")}
        )
        
    assert response.status_code == 201
    data = response.json()
    assert data["file_name"] == "test_evidence.pdf"
    assert data["mime_type"] == "application/pdf"
    assert "extracted_text" in data
    assert data["processing_status"] == "PROCESSED"
    assert "chunks_json" in data


def test_case_evidence_retrieval_cites_source_page(monkeypatch):
    hit = SimpleNamespace(
        chunk_id="evidence:doc:3",
        payload={"page_number": 7, "chunk_index": 3, "file_name": "order.pdf"},
        chunk_text="Relevant order text",
        score=0.9,
    )
    monkeypatch.setattr("app.ai.rag.embedder.get_embedding", lambda _query: [0.1])
    monkeypatch.setattr(
        "app.ai.rag.qdrant_store.get_qdrant_store",
        lambda: SimpleNamespace(
            search_case_evidence=lambda **kwargs: [hit]
        ),
    )

    result = HybridRetriever().retrieve_case_evidence(
        "What does the order say?", case_id="case-1", user_id="user-1"
    )

    assert result[0].section_number == "7"
    assert result[0].section_title == "order.pdf"


def test_requested_missing_ocr_language_falls_back_to_english(monkeypatch):
    from app.services import document_processor

    monkeypatch.setattr(document_processor, "HAS_TESSERACT", True)
    monkeypatch.setattr(document_processor, "pytesseract", SimpleNamespace(
        get_languages=lambda config="": ["eng", "osd"],
    ), raising=False)
    monkeypatch.setenv("TESSERACT_LANG", "hin+eng")
    document_processor._ocr_languages.cache_clear()
    try:
        assert document_processor._ocr_languages() == "eng"
    finally:
        document_processor._ocr_languages.cache_clear()
