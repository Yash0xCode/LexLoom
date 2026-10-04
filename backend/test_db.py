"""
Test script to verify database creation, models, and FastAPI router initialization.
Set DISABLE_SQLALCHEMY_CEXT=1 to bypass Windows Application Control DLL blocks.
"""

import os
os.environ["DISABLE_SQLALCHEMY_CEXT"] = "1"

from app.db.init_db import init_db
from app.db.session import engine, SessionLocal
from app.models.user import User
from app.models.case import Case
from app.models.timeline import TimelineEvent
from app.models.note import Note
from app.models.ai_chat import AISession, ChatMessageModel
from app.api.v1.router import router


def main():
    print("Initializing LexLoom Database...")
    init_db()
    print("Database tables created successfully!")

    db = SessionLocal()
    try:
        user_count = db.query(User).count()
        case_count = db.query(Case).count()
        print(f"Current User Count: {user_count}")
        print(f"Current Case Count: {case_count}")
        print(f"Registered API Routes Count: {len(router.routes)}")
        print("LexLoom Backend Verification Passed!")
    finally:
        db.close()


if __name__ == "__main__":
    main()
