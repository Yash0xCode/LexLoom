import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch
from app.ai.classifier import MasterLegalAnalysisResult, CalibratedConfidence, CalibratedPartyProfile

@pytest.fixture(autouse=True)
def mock_classifier():
    mock_result = MasterLegalAnalysisResult(
        primary_domain="Consumer Protection",
        primary_domain_display="Consumer Protection",
        subcategory="E-Commerce & Defective Goods",
        subcategory_display="E-Commerce & Defective Goods",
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
        short_legal_reasoning="Defective product complaint under Consumer Protection Act 2019.",
        parties=CalibratedPartyProfile(
            claimant_name="User",
            claimant_role="Consumer",
            opposite_party_name="Seller",
            opposite_party_role="Manufacturer/Seller",
            legal_relationship="Buyer-Seller",
            nature_of_transaction="Purchase",
            who_provided_goods_or_services="Seller",
            who_owes_money_or_duty="Seller",
            alleged_conduct="Sold defective product",
            alleged_harm_or_breach="Financial and property loss",
            relief_sought="Replacement or refund",
        ),
        primary_legal_issue="Defective Product",
        secondary_legal_issues=[],
        stated_facts=["Defective product"],
        documented_facts=[],
        established_facts=[],
        factual_uncertainties_requiring_verification=[],
        primary_laws=[],
        secondary_and_alternative_laws=[],
        procedural_and_limitation_laws=[],
        potential_forum="District Consumer Disputes Redressal Commission",
        forum_rationale="Territorial jurisdiction where purchase took place",
        jurisdictional_requirements="Proof of purchase",
        jurisdiction_verification_notes="Verified",
        material_follow_up_questions=[],
        essential_evidence=["Invoice"],
        supporting_evidence=[],
        digital_evidence=[],
        documents_to_preserve=["Original bill"],
        possible_remedies=["Refund", "Replacement"],
        immediate_preservation_step="Preserve purchase invoice and warranty card.",
        communication_or_notice_step="Send legal notice to seller within 15 days.",
        statutory_authority_or_court_step="Approach District Consumer Forum.",
        time_sensitive_actions="File complaint within 2 years from date of cause of action.",
        escalation_path="State Consumer Commission.",
        legal_notice=None
    )
    with patch("app.services.case_service.analyze_and_classify_legal_matter", return_value=mock_result):
        yield

@pytest.fixture
def auth_headers(client: TestClient):
    client.post(
        "/api/v1/auth/register",
        json={"email": "caseuser@example.com", "password": "pwd"}
    )
    res = client.post("/api/v1/auth/login", json={"email": "caseuser@example.com", "password": "pwd"})
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

def test_create_case(client: TestClient, auth_headers: dict):
    response = client.post(
        "/api/v1/cases",
        headers=auth_headers,
        json={"initial_issue": "I bought a defective product."}
    )
    assert response.status_code == 201
    data = response.json()
    assert data["issue"] == "Defective Product"
    assert "id" in data
    assert data["status"] in ("new", "ACTIVE")


def test_ollama_failure_is_reported_without_creating_case(
    client: TestClient, auth_headers: dict, monkeypatch
):
    from app.ai.llm.client import OllamaModelUnavailableError
    from app.services import case_service

    monkeypatch.setattr(case_service, "_get_rag_context", lambda **_kwargs: ("", []))

    def fail_classification(**_kwargs):
        raise OllamaModelUnavailableError(
            "Ollama model 'qwen2.5:3b' is not installed; run ollama pull qwen2.5:3b"
        )

    monkeypatch.setattr(case_service, "analyze_and_classify_legal_matter", fail_classification)
    response = client.post(
        "/api/v1/cases",
        headers=auth_headers,
        json={"initial_issue": "My bank account was debited by UPI fraud."},
    )

    assert response.status_code == 503
    assert "ollama pull qwen2.5:3b" in response.json()["detail"]
    assert client.get("/api/v1/cases", headers=auth_headers).json() == []

def test_list_cases(client: TestClient, auth_headers: dict):
    # Create two cases
    client.post("/api/v1/cases", headers=auth_headers, json={"initial_issue": "Case 1"})
    client.post("/api/v1/cases", headers=auth_headers, json={"initial_issue": "Case 2"})
    
    response = client.get("/api/v1/cases", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 2
    assert "id" in data[0]

def test_get_case(client: TestClient, auth_headers: dict):
    create_res = client.post("/api/v1/cases", headers=auth_headers, json={"initial_issue": "Get me"})
    case_id = create_res.json()["id"]
    
    response = client.get(f"/api/v1/cases/{case_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["id"] == case_id

def test_case_chat(client: TestClient, auth_headers: dict):
    create_res = client.post("/api/v1/cases", headers=auth_headers, json={"initial_issue": "Chat case"})
    case_id = create_res.json()["id"]
    
    response = client.post(
        f"/api/v1/cases/{case_id}/chat",
        headers=auth_headers,
        json={"message": "What should I do next?"}
    )
    assert response.status_code == 200
    data = response.json()
    assert "response" in data
    assert "sources" in data
