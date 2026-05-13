"""
User CRUD Operations

Thin data-access layer. Auth logic (hashing, token creation) lives in
services/auth_service.py — this module only touches the DB.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from db.models.user import User


def get_user_by_email(email: str, db: Session) -> Optional[User]:
    return db.query(User).filter(User.email == email.lower()).first()


def get_user_by_id(user_id: int, db: Session) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()


def create_user(
    email: str,
    hashed_password: str,
    role: str = "admin",
    db: Session = None,
) -> User:
    user = User(
        email=email.lower(),
        hashed_password=hashed_password,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def count_users(db: Session) -> int:
    return db.query(User).count()
