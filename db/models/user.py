"""
User SQLAlchemy Model

Single-admin authentication. The role field exists for future extensibility
(e.g. read-only viewers) but the system currently expects exactly one 'admin'.
Passwords are NEVER stored in plain text — only the bcrypt hash is persisted.
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime
from db.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)

    # Unique login identifier — lowercased before storage
    email = Column(String(255), unique=True, nullable=False, index=True)

    # bcrypt hash — never the plain-text password
    hashed_password = Column(String(255), nullable=False)

    # 'admin' by default; reserved for future roles (viewer, editor, …)
    role = Column(String(20), nullable=False, default="admin")

    # Soft-disable without deleting the account
    is_active = Column(Boolean, nullable=False, default=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}', role='{self.role}')>"
