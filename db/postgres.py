from datetime import datetime
from typing import Generator, List

import uuid
from sqlalchemy import create_engine, Column, String, Integer, DateTime, Boolean, ForeignKey, Text, Float
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.orm.session import Session

from config.config import settings
from models.lead import Lead
from models.message import Message

# SQLAlchemy setup
engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


