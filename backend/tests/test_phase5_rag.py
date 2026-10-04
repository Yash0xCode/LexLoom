from app.ai.rag.bm25_retriever import BM25Index
from app.ai.rag.hybrid_retriever import reciprocal_rank_fusion
from app.ai.rag.ood_gate import is_legal_query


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
    assert is_legal_query("police refused to register my FIR") is True