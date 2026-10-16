import asyncio
from types import SimpleNamespace

import pytest

from app.ai.rag.bm25_retriever import BM25Index
from app.ai.rag.hybrid_retriever import reciprocal_rank_fusion
from app.ai.rag.ood_gate import is_legal_query
from app.ai.rag.embedder import _has_configured_dimension
from app.ai.llm.client import LLMClient, OllamaModelUnavailableError
from app.ai.classifier import _ground_classification_in_context
from app.ai.rag import pipeline


def test_bm25_returns_relevant_legal_chunk(tmp_path):
    index = BM25Index()
    index._index_path = tmp_path / "legal_index.pkl"
    index.build_index([
        {
            "chunk_id": "bnss:173",
            "chunk_text": "Police shall register information relating to a cognizable offence.",
            "metadata": {"domain": "criminal_procedure"},
        },
        {
            "chunk_id": "bsa:63",
            "chunk_text": "Electronic records and their admissibility in evidence.",
            "metadata": {"domain": "evidence_law"},
        },
        {
            "chunk_id": "bns:303",
            "chunk_text": "Theft and dishonest taking of movable property.",
            "metadata": {"domain": "criminal_law"},
        },
    ])

    results = index.search("police register cognizable offence", top_k=1)

    assert results[0][0] == "bnss:173"
    assert results[0][1] > 0


def test_rrf_promotes_results_present_in_both_arms():
    fused = reciprocal_rank_fusion(["dense-only", "shared"], ["shared", "sparse-only"])

    assert fused[0][0] == "shared"
    assert fused[0][1] > fused[1][1]


def test_ood_gate_rejects_obvious_non_legal_query():
    assert is_legal_query("what is the weather today") is False
    assert is_legal_query("How do I bake sourdough bread at high altitude?") is False
    assert is_legal_query("police refused to register my FIR") is True
    assert is_legal_query("what are my rights after a sports injury") is True
    assert is_legal_query("help me understand this situation") is True
    assert is_legal_query("   ") is False


def test_embedding_dimensions_must_match_the_qdrant_index(monkeypatch):
    monkeypatch.setattr("app.ai.rag.embedder.settings.EMBEDDING_DIMENSIONS", 3)

    assert _has_configured_dimension([0.1, 0.2, 0.3], "test") is True
    assert _has_configured_dimension([0.1, 0.2], "test") is False


def test_legacy_gemini_provider_name_maps_to_google():
    assert LLMClient(provider="gemini").provider == "google"


def test_missing_ollama_model_error_includes_install_command(monkeypatch):
    import urllib.error
    from io import BytesIO

    error = urllib.error.HTTPError(
        "http://localhost:11434/api/chat",
        404,
        "Not Found",
        {},
        BytesIO(b'{"error":"model \'missing-model:latest\' not found, try pulling it first"}'),
    )

    def fail_request(*_args, **_kwargs):
        raise error

    monkeypatch.setattr("urllib.request.urlopen", fail_request)
    client = LLMClient(
        primary_model="missing-model:latest",
        fallback_model="",
        provider="ollama",
        max_retries=1,
    )

    with pytest.raises(OllamaModelUnavailableError, match="ollama pull missing-model:latest"):
        asyncio.run(client.complete([{"role": "user", "content": "test"}]))


def test_classifier_does_not_hide_ollama_outage_as_success(monkeypatch):
    from app.ai import classifier

    class FailedClient:
        provider = "ollama"

        async def complete_structured(self, **_kwargs):
            raise OllamaModelUnavailableError(
                "Ollama model 'qwen2.5:3b' is not installed; run ollama pull qwen2.5:3b"
            )

    monkeypatch.setattr(classifier, "LLMClient", FailedClient)
    with pytest.raises(OllamaModelUnavailableError, match="ollama pull qwen2.5:3b"):
        classifier.analyze_and_classify_legal_matter("My bank account was debited by UPI fraud")


def test_classifier_suppresses_unverified_laws_without_retrieval_context():
    result = SimpleNamespace(
        primary_laws=[SimpleNamespace(statute_name="Unverified Act", section_number="1")],
        secondary_and_alternative_laws=[SimpleNamespace(statute_name="Unverified Act", section_number="2")],
        procedural_and_limitation_laws=[SimpleNamespace(statute_name="Unverified Act", section_number="3")],
        legal_notice="unverified",
        short_legal_reasoning="Unverified law applies.",
        possible_remedies=["unverified"],
        time_sensitive_actions="File within a made-up deadline.",
        confidence=SimpleNamespace(
            statutory_applicability_confidence=0.95,
            overall_score=0.95,
            confidence_level_display="HIGH",
        ),
    )

    grounded = _ground_classification_in_context(result, "")

    assert grounded.primary_laws == []
    assert grounded.legal_notice is None
    assert grounded.confidence.statutory_applicability_confidence == 0.0
    assert grounded.confidence.confidence_level_display == "LOW (Source verification required)"


def test_classifier_keeps_only_law_sections_found_in_retrieved_passages():
    supported = SimpleNamespace(statute_name="Consumer Protection Act, 2019", section_number="2(11)")
    unsupported = SimpleNamespace(statute_name="Information Technology Act, 2000", section_number="66C")
    result = SimpleNamespace(
        primary_laws=[supported, unsupported],
        secondary_and_alternative_laws=[],
        procedural_and_limitation_laws=[],
        legal_notice="draft",
        short_legal_reasoning="The cited provisions apply.",
        possible_remedies=["Seek relief"],
        time_sensitive_actions="Check filing time.",
        confidence=SimpleNamespace(
            statutory_applicability_confidence=0.9,
            overall_score=0.9,
            confidence_level_display="HIGH",
        ),
    )

    grounded = _ground_classification_in_context(
        result,
        "[Consumer Protection Act Section 2(11): Deficiency in service]\n"
        "A service may have a deficiency within the meaning of this provision.",
    )

    assert grounded.primary_laws == [supported]
    assert grounded.legal_notice is None
    assert grounded.confidence.confidence_level_display == "LOW (Source verification required)"


def test_pipeline_skips_generation_when_retrieval_has_no_sources(monkeypatch):
    class EmptyRetriever:
        def retrieve(self, *_args, **_kwargs):
            return []

    monkeypatch.setattr("app.ai.rag.pipeline.get_langgraph_pipeline", lambda: None)
    monkeypatch.setattr("app.ai.rag.hybrid_retriever.get_hybrid_retriever", lambda: EmptyRetriever())
    monkeypatch.setattr("app.ai.rag.query_rewriter.rewrite_for_retrieval", lambda query, **_kwargs: query)
    monkeypatch.setattr(
        "app.ai.rag.pipeline._generate_with_ollama",
        lambda *_args: pytest.fail("Ollama must not generate without retrieved sources"),
    )
    monkeypatch.setattr(
        "app.ai.rag.pipeline._generate_with_cloud_llm",
        lambda *_args: pytest.fail("Cloud model must not generate without retrieved sources"),
    )

    result = pipeline.run_rag_pipeline("What legal options are available for this dispute?", mode="sparse")

    assert result.confidence == "low"
    assert result.citations == []
    assert result.grounding_status == "needs_repair"
    assert "could not find a relevant" in result.answer
