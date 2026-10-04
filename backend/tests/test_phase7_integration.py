from types import SimpleNamespace

from app.ai.rag.pipeline import Citation
from app.core.security import hash_password
from app.models.ai_chat import AISession, ChatMessageModel
from app.models.case import Case
from app.models.user import User
from app.services.case_service import _persist_ai_turn


def test_canonical_rag_turn_persists_ai_session(db_session):
    user = User(
        id="phase7-session-user",
        email="phase7-session@example.com",
        username="phase7-session",
        full_name="Phase 7 Session",
        password_hash=hash_password("session-password"),
    )
    db_session.add(user)
    db_session.flush()
    case = Case(
        id="phase7-session-case",
        user_id=user.id,
        title="Session case",
        description="Evidence-grounded case",
        status="ACTIVE",
    )
    db_session.add(case)
    db_session.flush()

    result = SimpleNamespace(
        answer="The retrieved provision addresses the question.",
        citations=[Citation("BNSS", "173", "FIR", "snippet", "", "bnss:173")],
        retrieval_results=[{"chunk_id": "bnss:173", "section_number": "173"}],
        grounding_status="grounded",
        citation_validation={"valid": True},
        grounding_warnings=[],
    )
    _persist_ai_turn(db_session, case, "How do I register an FIR?", result)
    db_session.commit()

    session = db_session.query(AISession).filter(AISession.case_id == case.id).one()
    messages = db_session.query(ChatMessageModel).filter(ChatMessageModel.session_id == session.id).all()
    assert [message.sender for message in messages] == ["user", "assistant"]
    assert messages[1].verified_citations["citations"][0]["section"] == "173"
    assert messages[1].retrieved_sources["grounding_status"] == "grounded"
