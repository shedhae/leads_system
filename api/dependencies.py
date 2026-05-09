"""
FastAPI shared dependencies — injected via Depends().
"""

from sqlalchemy.orm import Session
from db.database import SessionLocal


def get_db():
    """Yield a database session, close it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
