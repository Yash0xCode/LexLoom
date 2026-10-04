from app.ai.rag.qdrant_store import get_qdrant_store
from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.models.user import User


def test_legal_search_requires_authentication(client):
    response = client.post(
        "/api/v1/legal-search/",
        json={"query": "What is the procedure for registering an FIR?", "generate_answer": False},
    )

    assert response.status_code == 401


def test_authenticated_retrieval_returns_real_sources(client, db_session):
    user = User(
        id="phase5-integration-user",
        email="phase5-integration@example.com",
        username="phase5-integration",
        full_name="Phase 5 Integration",
        password_hash=hash_password("integration-password"),
    )
    db_session.add(user)
    db_session.commit()
    token = create_access_token({"sub": user.id})

    response = client.get(
        "/api/v1/legal-search/retrieve",
        params={"q": "What is the procedure for registering an FIR?", "mode": "hybrid", "top_k": 3},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] > 0
    assert any(
        source["section_number"] in {"173", "175"}
        and "Nagarik" in source["act_name"]
        for source in body["sources"]
    ), body


def test_case_evidence_isolation():
    store = get_qdrant_store()
    vector = [0.0] * settings.EMBEDDING_DIMENSIONS
    vector[0] = 1.0
    chunks_a = [{"chunk_id": "phase5-case-a", "chunk_text": "private case A"}]
    chunks_b = [{"chunk_id": "phase5-case-b", "chunk_text": "private case B"}]

    store.upsert_evidence_chunks("phase5-case-a", "phase5-user-a", "phase5-evidence-a", chunks_a, [vector])
    store.upsert_evidence_chunks("phase5-case-b", "phase5-user-b", "phase5-evidence-b", chunks_b, [vector])

    hits_a = store.search_case_evidence(vector, "phase5-case-a", "phase5-user-a", top_k=10)
    hits_b = store.search_case_evidence(vector, "phase5-case-b", "phase5-user-b", top_k=10)
    cross_case = store.search_case_evidence(vector, "phase5-case-a", "phase5-user-b", top_k=10)

    assert {hit.chunk_id for hit in hits_a} == {"phase5-case-a"}
    assert {hit.chunk_id for hit in hits_b} == {"phase5-case-b"}
    assert cross_case == []

    store.delete_evidence_chunks("phase5-evidence-a")
    store.delete_evidence_chunks("phase5-evidence-b")