"""
Auth API Router

Endpoints:
  POST /auth/register   Create the first (admin) user — closed after that
  POST /auth/login      Exchange credentials for a JWT  (rate-limited)
  POST /auth/logout     Revoke the current token (Redis blacklist)
  GET  /auth/me         Return the authenticated user's profile
  GET  /auth/setup-status  Public: is first-run setup still needed?

Security notes:
- /register is locked to 1 user (single-admin system).
- /login is rate-limited per IP (5/min) → brute-force protection.
- Login error messages are deliberately vague → prevents email enumeration.
- All security-relevant events are written to logs/audit.log.
- Passwords and full token values are NEVER logged.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from api.dependencies import get_current_user, get_db
from db.Crud.user import count_users, create_user, get_user_by_email
from db.schemas.user import Token, UserCreate, UserLogin, UserResponse
from services.audit_log import audit, mask_email
from services.auth_service import create_access_token, hash_password, verify_password
from services.rate_limit import LOGIN_LIMIT, REGISTER_LIMIT, limiter
from services.security import revoke_token

logger = logging.getLogger(__name__)
router = APIRouter()


# ── Register (first-run only) ──────────────────────────────────────────────

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register the admin user (first-run only)",
)
@limiter.limit(REGISTER_LIMIT)  # public endpoint — env-tunable, default 3/min
def register(request: Request, body: UserCreate, db: Session = Depends(get_db)):
    ip = get_remote_address(request)

    if count_users(db) > 0:
        audit("registration_blocked", ip=ip, reason="setup_already_done",
              email=mask_email(body.email))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is closed. Only one admin account is allowed.",
        )

    if get_user_by_email(body.email, db):
        audit("registration_blocked", ip=ip, reason="duplicate_email",
              email=mask_email(body.email))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered.",
        )

    user = create_user(
        email=body.email,
        hashed_password=hash_password(body.password),
        role=body.role,
        db=db,
    )
    logger.info("Admin account created: id=%d", user.id)
    audit("registration_success", ip=ip, user_id=user.id,
          email=mask_email(user.email))
    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content=jsonable_encoder(UserResponse.model_validate(user)),
    )


# ── Login (rate-limited) ───────────────────────────────────────────────────

@router.post(
    "/login",
    response_model=Token,
    summary="Login and obtain a JWT",
)
@limiter.limit(LOGIN_LIMIT)  # brute-force protection — env-tunable, default 5/min
def login(request: Request, body: UserLogin, db: Session = Depends(get_db)):
    ip = get_remote_address(request)
    user = get_user_by_email(body.email, db)

    if not user or not verify_password(body.password, user.hashed_password):
        audit("login_failed", ip=ip, email=mask_email(body.email),
              reason="bad_credentials")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        audit("login_failed", ip=ip, email=mask_email(body.email),
              user_id=user.id, reason="account_disabled")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled. Contact your administrator.",
        )

    token = create_access_token(
        data={"sub": str(user.id), "email": user.email, "role": user.role}
    )

    audit("login_success", ip=ip, user_id=user.id, email=mask_email(user.email))

    token_response = Token(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=jsonable_encoder(token_response),
    )


# ── Logout — revoke current token ──────────────────────────────────────────

@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Revoke the current token (server-side blacklist)",
)
def logout(request: Request, current_user=Depends(get_current_user)):
    """
    Add the current JWT to the Redis blacklist so any further use is rejected.
    The blacklist entry auto-expires when the JWT would have expired anyway.
    """
    jti = getattr(request.state, "jti", None)
    exp = getattr(request.state, "exp", None)
    # exp from PyJWT is already a unix timestamp
    exp_unix = int(exp) if exp else int(datetime.now(timezone.utc).timestamp())

    ok = revoke_token(jti, exp_unix) if jti else False
    audit("logout", user_id=current_user.id, jti=jti, revoked=ok)
    return {"ok": True, "revoked": ok}


# ── Setup status (public) ──────────────────────────────────────────────────

@router.get(
    "/setup-status",
    summary="Check if first-run setup is required (no auth needed)",
)
def setup_status(db: Session = Depends(get_db)):
    return {"setup_required": count_users(db) == 0}


# ── Me ─────────────────────────────────────────────────────────────────────

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Return the current authenticated user",
)
def get_me(current_user=Depends(get_current_user)):
    return current_user
