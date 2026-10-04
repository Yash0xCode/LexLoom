"""Structured legal response models adapted from bns-legal-rag schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LegalCitation(BaseModel):
    """A citation that must be traceable to a retrieved LexLoom chunk."""

    act: str = Field(description="Act name or code")
    section_number: str = Field(description="Printed section identifier")
    section_title: str = ""
    quote: str = ""


class LegalAdvice(BaseModel):
    """Structured answer envelope used by the graph before API serialization."""

    query: str
    answer: str
    citations: list[LegalCitation] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "medium"
    in_corpus: bool = True
    disclaimer: str = (
        "This is statutory information, not legal advice. Consult a qualified lawyer."
    )
