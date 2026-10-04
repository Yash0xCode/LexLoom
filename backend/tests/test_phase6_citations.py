from app.ai.rag.citation_validator import validate_legal_answer
from app.ai.rag.hybrid_retriever import RetrievedChunk
from app.ai.rag.pipeline import Citation


def source(act: str = "Bharatiya Nagarik Suraksha Sanhita", section: str = "173", text: str = "The officer in charge shall register information relating to a cognizable offence."):
    return RetrievedChunk(
        chunk_id=f"{act}:{section}",
        title=f"{act} Section {section}",
        chunk_text=text,
        act_name=act,
        section_number=section,
        section_title="Information in cognizable cases",
        chapter="",
        domain="criminal_procedure",
        jurisdiction="India",
        source_url="https://indiacode.nic.in",
    )


def citation(act: str = "BNSS", section: str = "173", chunk_id: str = ""):
    return Citation(
        act=act,
        section_number=section,
        section_title="Information in cognizable cases",
        relevance_snippet="The officer in charge shall register information relating to a cognizable offence.",
        chunk_id=chunk_id,
    )


def test_valid_bnss_citation_passes():
    result = validate_legal_answer("Police must register the information under BNSS 173.", [citation()], [source()])
    assert result.valid is True
    assert result.supported is True


def test_wrong_section_fails():
    result = validate_legal_answer("This is governed by BNSS 174.", [citation(section="174")], [source()])
    assert result.valid is False
    assert "source_not_retrieved_or_metadata_mismatch" in result.warnings


def test_missing_source_fails():
    result = validate_legal_answer("This is governed by BNSS 200.", [citation(section="200")], [source()])
    assert result.valid is False


def test_wrong_act_fails():
    result = validate_legal_answer("This is governed by IPC 173.", [citation(act="IPC")], [source()])
    assert result.valid is False


def test_fabricated_section_fails():
    result = validate_legal_answer("See BNSS 9999.", [citation(section="9999")], [source()])
    assert result.valid is False


def test_existing_citation_with_unsupported_claim_is_not_grounded():
    result = validate_legal_answer(
        "BNSS 173 permits bail in every case.",
        [citation()],
        [source()],
    )
    assert result.valid is True
    assert result.supported is False
    assert result.grounding_status == "needs_repair"


def test_multiple_citations_are_partial_when_one_is_invalid():
    result = validate_legal_answer(
        "BNSS 173 and BNSS 174 apply.",
        [citation(), citation(section="174")],
        [source()],
    )
    assert result.valid is False
    assert any(not item.valid for item in result.items)


def test_empty_citations_fail():
    result = validate_legal_answer("Police must register the information.", [], [source()])
    assert result.valid is False
    assert "no_citations" in result.warnings
