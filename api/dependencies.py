"""
FastAPI shared dependencies — injected via Depends().

get_db          → yields a SQLAlchemy session, always closed after the request
get_current_user → validates the Bearer token and returns the active User ORM object
                   - rejects tokens whose JTI has been revoked (logout)
                   - sets request.state.user_id so the rate limiter can key on user
                   raises HTTP 401 on missing/invalid/expired/revoked token
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from db.database import SessionLocal
from db.Crud.user import get_user_by_id
from services.auth_service import decode_access_token
from services.security import is_token_revoked

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_db():
    """Yield a database session and guarantee it is closed after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    """
    Validate the Bearer token and return the corresponding active User.

    Raises HTTP 401 when:
    - The Authorization header is missing (OAuth2PasswordBearer handles this)
    - The token signature is invalid or expired
    - The token has been revoked (logout)
    - The user referenced by the token no longer exists or is inactive
    """
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials. Please log in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exc

    # Blacklist check (logout)
    if is_token_revoked(payload.get("jti")):
        raise credentials_exc

    user_id: str | None = payload.get("sub")
    if user_id is None:
        raise credentials_exc

    user = get_user_by_id(int(user_id), db)
    if user is None or not user.is_active:
        raise credentials_exc

    # Expose to slowapi key_func and audit log
    request.state.user_id = str(user.id)
    request.state.jti = payload.get("jti")
    request.state.exp = payload.get("exp")

    return user
