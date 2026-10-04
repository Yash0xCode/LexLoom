"""
Timeline routes: create, list, update, delete case events.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user
from app.models.user import User
from app.models.case import Case
from app.models.timeline import TimelineEvent
from app.schemas.timeline import TimelineEventCreate, TimelineEventUpdate, TimelineEventOut

router = APIRouter(prefix="/cases/{case_id}/timeline", tags=["Case Timeline"])


def _verify_case_ownership(db: Session, case_id: str, user_id: str) -> Case:
    case = db.query(Case).filter(Case.id == case_id, Case.user_id == user_id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    return case


@router.get("", response_model=list[TimelineEventOut])
def list_timeline_events(
    case_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List chronological timeline events for a case workspace."""
    _verify_case_ownership(db, case_id, user.id)
    events = (
        db.query(TimelineEvent)
        .filter(TimelineEvent.case_id == case_id)
        .order_by(TimelineEvent.event_date.asc(), TimelineEvent.created_at.asc())
        .all()
    )
    return events


@router.post("", response_model=TimelineEventOut, status_code=status.HTTP_201_CREATED)
def create_timeline_event(
    case_id: str,
    payload: TimelineEventCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create a new timeline event for a case workspace."""
    _verify_case_ownership(db, case_id, user.id)
    event = TimelineEvent(
        case_id=case_id,
        event_date=payload.event_date,
        title=payload.title,
        description=payload.description,
        evidence_id=payload.evidence_id,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.patch("/{event_id}", response_model=TimelineEventOut)
def update_timeline_event(
    case_id: str,
    event_id: str,
    payload: TimelineEventUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update a timeline event."""
    _verify_case_ownership(db, case_id, user.id)
    event = (
        db.query(TimelineEvent)
        .filter(TimelineEvent.id == event_id, TimelineEvent.case_id == case_id)
        .first()
    )
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timeline event not found")

    if payload.event_date is not None:
        event.event_date = payload.event_date
    if payload.title is not None:
        event.title = payload.title
    if payload.description is not None:
        event.description = payload.description
    if payload.evidence_id is not None:
        event.evidence_id = payload.evidence_id

    db.commit()
    db.refresh(event)
    return event


@router.delete("/{event_id}", status_code=status.HTTP_200_OK)
def delete_timeline_event(
    case_id: str,
    event_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Delete a timeline event."""
    _verify_case_ownership(db, case_id, user.id)
    event = (
        db.query(TimelineEvent)
        .filter(TimelineEvent.id == event_id, TimelineEvent.case_id == case_id)
        .first()
    )
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timeline event not found")

    db.delete(event)
    db.commit()
    return {"message": "Timeline event deleted successfully"}
