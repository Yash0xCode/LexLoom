"""
Aggregate all v1 sub-routers into a single router mounted at /api/v1.
"""

from fastapi import APIRouter

from app.api.v1 import auth, cases, dashboard, evidence, plans, documents, notifications, timeline, notes, questions
from app.api.v1.legal_search import router as legal_search_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth.router)
router.include_router(dashboard.router)
router.include_router(cases.router)
router.include_router(timeline.router)
router.include_router(notes.router)
router.include_router(evidence.router)
router.include_router(plans.router)
router.include_router(documents.router)
router.include_router(notifications.router)
router.include_router(questions.router)
router.include_router(legal_search_router)
