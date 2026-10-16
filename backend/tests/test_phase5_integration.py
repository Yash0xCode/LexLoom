import pytest
from types import SimpleNamespace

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


def test_generate_answer_false_skips_rag_generation(client, db_session, monkeypatch):
    user = User(
        id="retrieval-only-user",
        email="retrieval-only@example.com",
        username="retrieval-only",
        full_name="Retrieval Only",
        password_hash=hash_password("integration-password"),
    )
    db_session.add(user)
    db_session.commit()
    token = create_access_token({"sub": user.id})
    monkeypatch.setattr(
        "app.ai.rag.pipeline.run_rag_pipeline",
        lambda **kwargs: pytest.fail("Retrieval-only request invoked answer generation"),
    )

    response = client.post(
        "/api/v1/legal-search/",
        json={
            "query": "What is the procedure for registering an FIR?",
            "mode": "sparse",
            "generate_answer": False,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sources"][0]["section_number"] == "173"
    assert "Suraksha Sanhita" in body["citations"][0]["act"]


def test_frontend_topic_slug_does_not_hide_relevant_sources(client, db_session, monkeypatch):
    user = User(
        id="topic-filter-user",
        email="topic-filter@example.com",
        username="topic-filter",
        full_name="Topic Filter",
        password_hash=hash_password("integration-password"),
    )
    db_session.add(user)
    db_session.commit()
    token = create_access_token({"sub": user.id})
    observed = {}

    class Retriever:
        def retrieve(self, query, *, top_k, mode, domain_filter):
            observed["domain_filter"] = domain_filter
            return [SimpleNamespace(
                chunk_id="rbi-para-6",
                title="RBI Zero Liability Circular 2017 - Para 6",
                chunk_text="The RBI circular states customer liability rules for unauthorized electronic banking transactions.",
                act_name="RBI Regulations on Unauthorized Electronic Banking Transactions",
                section_number="Para 6",
                section_title="Zero Liability of Customer",
                rrf_score=0.03,
                dense_score=0.72,
                sparse_score=12.5,
                source_url="",
                metadata={},
            )]

    monkeypatch.setattr("app.ai.rag.hybrid_retriever.get_hybrid_retriever", lambda: Retriever())
    response = client.post(
        "/api/v1/legal-search/",
        json={
            "query": "Unauthorized UPI transfer. Relevant topic: traffic. State: maharashtra",
            "domain_filter": "traffic",
            "mode": "sparse",
            "generate_answer": False,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200, response.text
    assert observed["domain_filter"] is None
    body = response.json()
    assert body["sources"][0]["act_name"].startswith("RBI Regulations")
    assert "searched all currently indexed" in body["grounding_warnings"][0]


def test_init_db_adds_document_columns_to_legacy_evidence_table(monkeypatch, tmp_path):
    from sqlalchemy import create_engine, inspect
    from app.db import init_db as db_init

    legacy_engine = create_engine(f"sqlite:///{tmp_path / 'legacy-evidence.db'}")
    with legacy_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE evidence (id VARCHAR(36) PRIMARY KEY, case_id VARCHAR(36) NOT NULL, "
            "file_name VARCHAR(255) NOT NULL, mime_type VARCHAR(100), file_path VARCHAR(500), "
            "extracted_text TEXT, metadata_json JSON, created_at TIMESTAMP)"
        )
    monkeypatch.setattr(db_init, "engine", legacy_engine)

    db_init.init_db()

    columns = {column["name"] for column in inspect(legacy_engine).get_columns("evidence")}
    assert {
        "file_size", "category", "processing_status", "page_count", "checksum", "chunks_json"
    }.issubset(columns)
    legacy_engine.dispose()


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
