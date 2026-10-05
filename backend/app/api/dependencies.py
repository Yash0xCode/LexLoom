from typing import Generator
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models.user import User
from app.core.config import settings


# ---------------------------------------------------------------------------
# Database session
# ---------------------------------------------------------------------------
def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session and ensure it is closed after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Current authenticated user
# ---------------------------------------------------------------------------
def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """
    Validate a supplied JWT. Keep the demo account only for unauthenticated local
    development requests; an invalid supplied token must never fall through to it.
    """
    user: User | None = None
    auth_header = request.headers.get("Authorization") or request.headers.get("authorization")

    if auth_header:
        if not auth_header.startswith("Bearer "):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token")
        token = auth_header.split(" ", 1)[1].strip()
        try:
            payload = decode_access_token(token)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token") from exc
        user_id = payload.get("sub") if payload else None
        user = db.query(User).filter(User.id == user_id).first() if user_id else None
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token")
        return user

    if not settings.DEBUG:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    if user is None:
        # Fallback to default demo citizen user
        demo_id = "demo-citizen-user-id"
        user = db.query(User).filter(User.id == demo_id).first()
        if user is None:
            from app.core.security import hash_password
            user = User(
                id=demo_id,
                email="citizen@lexloom.in",
                username="lexloom_citizen",
                full_name="LexLoom Citizen",
                password_hash=hash_password("demo12345"),
                role="user",
            )
            db.add(user)
            db.commit()
            db.refresh(user)

    return user


def require_authenticated_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Strict JWT dependency for APIs that must not use the demo-user fallback."""
    auth_header = request.headers.get("Authorization") or request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    try:
        payload = decode_access_token(token)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token") from exc

    user_id = payload.get("sub") if payload else None
    user = db.query(User).filter(User.id == user_id).first() if user_id else None
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token")
    return user
