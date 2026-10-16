"""
Case routes: create, list, get, update, status, archive, classify, chat, messages.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user
from app.models.user import User
from app.models.case import Case
from app.models.ai_chat import AISession, ChatMessageModel
from app.schemas.case import (
    CaseCreate, CaseResponse, CaseUpdate, CaseStatusUpdate,
    ChatMessage, ChatResponse, MessageResponse, ChatSessionResponse, VALID_STATUSES,
)
from app.services.case_service import classify_and_create_case, handle_chat_stream

router = APIRouter(prefix="/cases", tags=["Cases"])


# ── CRUD ─────────────────────────────────────────────────────────────────────

@router.post("/", response_model=CaseResponse, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create a new case from a natural-language issue description."""
    try:
        case = classify_and_create_case(db, user.id, payload.initial_issue, location=payload.location)

        # Auto-generate notification
        try:
            from app.api.v1.notifications import create_notification
            create_notification(
                db, user.id,
                title="New Case Created",
                message=f"Your case '{case.title or case.domain or 'Legal Matter'}' has been created and is being analyzed.",
                notif_type="success",
            )
        except Exception:
            pass  # Non-critical

        return case
    except Exception as e:
        from app.ai.llm.client import OllamaModelUnavailableError
        if isinstance(e, OllamaModelUnavailableError):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e),
            ) from e
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Case creation failed: {str(e)}")


@router.get("/", response_model=list[CaseResponse])
def list_cases(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List all cases belonging to the authenticated user."""
    cases = (
        db.query(Case)
        .filter(Case.user_id == user.id, Case.status != "ARCHIVED")
        .order_by(Case.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return cases


@router.get("/{case_id}", response_model=CaseResponse)
def get_case(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get a single case by ID (must belong to the authenticated user)."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    return case


@router.patch("/{case_id}", response_model=CaseResponse)
def update_case(
    case_id: str,
    payload: CaseUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update case fields (title, description, location)."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    if payload.title is not None:
        case.title = payload.title
    if payload.description is not None:
        case.description = payload.description
    if payload.location is not None:
        case.location = payload.location

    db.commit()
    db.refresh(case)
    return case


@router.patch("/{case_id}/status", response_model=CaseResponse)
def update_case_status(
    case_id: str,
    payload: CaseStatusUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Change the status of a case."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    if payload.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid status. Valid values: {VALID_STATUSES}",
        )

    case.status = payload.status
    db.commit()
    db.refresh(case)
    return case


@router.delete("/{case_id}", status_code=status.HTTP_200_OK)
def archive_case(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Soft-archive a case by setting its status to ARCHIVED."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    case.status = "ARCHIVED"
    db.commit()
    return {"detail": "Case archived successfully"}


# ── Classify ─────────────────────────────────────────────────────────────────

@router.post("/{case_id}/classify", response_model=CaseResponse)
def classify_case(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Re-classify an existing case using the AI classifier."""
    from app.ai.classifier import analyze_and_classify_legal_matter

    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    text = case.description or case.summary or case.issue or ""
    if not text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Case has no description to classify",
        )

    try:
        analysis = analyze_and_classify_legal_matter(text)
    except Exception as e:
        from app.ai.llm.client import OllamaModelUnavailableError
        if isinstance(e, OllamaModelUnavailableError):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e),
            ) from e
        raise
    case.domain = analysis.primary_domain
    case.issue = analysis.primary_legal_issue
    case.subcategory = analysis.subcategory
    case.urgency = analysis.urgency
    case.title = analysis.primary_domain_display
    case.status = "ACTIVE"

    db.commit()
    db.refresh(case)
    return case


# ── Chat ─────────────────────────────────────────────────────────────────────

@router.post("/{case_id}/chat", response_model=ChatResponse)
def chat(
    case_id: str,
    payload: ChatMessage,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Send a message in the context of a case and receive AI legal navigator guidance."""
    from app.services.case_service import handle_chat
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    return handle_chat(db, case, payload.message)


@router.post("/{case_id}/chat/stream")
def chat_stream(
    case_id: str,
    payload: ChatMessage,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Send a message in the context of a case and stream an AI response via SSE."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    return StreamingResponse(
        handle_chat_stream(db, case, payload.message),
        media_type="text/event-stream"
    )


@router.get("/{case_id}/messages", response_model=list[MessageResponse])
def get_messages(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retrieve the full conversation history for a case."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    session = (
        db.query(AISession)
        .filter(AISession.case_id == case_id, AISession.user_id == user.id)
        .order_by(AISession.created_at.desc(), AISession.id.desc())
        .first()
    )
    if not session:
        return []

    messages = (
        db.query(ChatMessageModel)
        .filter(ChatMessageModel.session_id == session.id)
        .order_by(ChatMessageModel.created_at.asc())
        .all()
    )

    return [
        MessageResponse(
            id=m.id,
            role=m.sender,
            content=m.message_text,
            timestamp=m.created_at,
            citations=(m.verified_citations or {}).get("citations", []) if m.sender == "assistant" else [],
        )
        for m in messages
    ]


@router.post("/{case_id}/chat/session", response_model=ChatSessionResponse)
def open_chat_session(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Open the one existing chat session associated with this case, creating it if needed."""
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user.id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    session = (
        db.query(AISession)
        .filter(AISession.case_id == case_id, AISession.user_id == user.id)
        .order_by(AISession.created_at.desc())
        .first()
    )
    if not session:
        session = AISession(user_id=user.id, case_id=case.id, title=case.title or "Legal Case Chat")
        db.add(session)
        db.commit()
        db.refresh(session)
    return session
