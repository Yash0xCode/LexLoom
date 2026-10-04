"""Timeline Pydantic v2 Schemas."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class TimelineEventBase(BaseModel):
    event_date: str
    title: str
    description: str | None = None
    evidence_id: str | None = None


class TimelineEventCreate(TimelineEventBase):
    pass


class TimelineEventUpdate(BaseModel):
    event_date: str | None = None
    title: str | None = None
    description: str | None = None
    evidence_id: str | None = None


class TimelineEventOut(TimelineEventBase):
    id: str
    case_id: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
