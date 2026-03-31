from datetime import datetime
from typing import Generator, List

import uuid
from sqlalchemy import create_engine, Column, String, Integer, DateTime, Boolean, ForeignKey, Text
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.orm.session import Session

from config.config import settings
from models.lead import Lead
from models.message import Message

# SQLAlchemy setup
engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# --- ORM Table Definitions ---

class LeadDB(Base):
    __tablename__ = "leads"

    id = Column(String, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, nullable=False, unique=True, index=True)
    company_name = Column(String, nullable=False)
    lead_source = Column(String, default="WEB")

    job_title = Column(String, nullable=True)
    industry = Column(String, nullable=True)
    company_size = Column(String, nullable=True)
    country = Column(String, nullable=True)
    company_website = Column(String, nullable=True)
    linkedin_url = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    description = Column(String, nullable=True)
    recent_news = Column(String, nullable=True)
    buying_signal = Column(String, nullable=True)

    score = Column(Integer, default=0)
    segment = Column(String, default="COLD")
    status = Column(String, default="collected")

    source_url = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class MessageDB(Base):
    __tablename__ = "messages"

    id = Column(String, primary_key=True, index=True)
    lead_id = Column(String, ForeignKey("leads.id"), nullable=False)
    subject = Column(String, default="")
    body = Column(String, default="")

    quality_score = Column(Integer, default=0)
    personalization_score = Column(Integer, default=0)
    spam_score = Column(Integer, default=0)
    angle = Column(String, nullable=True)
    rag_used = Column(Boolean, default=False)
    regeneration_count = Column(Integer, default=0)

    approved = Column(Boolean, default=False)
    approved_by = Column(String, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    edited_by_human = Column(Boolean, default=False)

    sent_at = Column(DateTime, nullable=True)
    opened_at = Column(DateTime, nullable=True)
    clicked_at = Column(DateTime, nullable=True)
    replied_at = Column(DateTime, nullable=True)

    sequence_step = Column(Integer, default=0)
    sequence_stopped = Column(Boolean, default=False)

    status = Column(String, default="draft")
    created_at = Column(DateTime, default=datetime.now)


class CompanyDB(Base):
    __tablename__ = "companies"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    website = Column(String, nullable=True)
    linkedin_url = Column(String, nullable=True)
    facebook_url = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    industry = Column(String, nullable=True)
    country = Column(String, nullable=True)
    size = Column(String, nullable=True)
    recent_news = Column(Text, nullable=True)
    buying_signals = Column(Text, nullable=True)
    source_url = Column(String, nullable=True)
    raw_tavily_data = Column(Text, nullable=True)
    status = Column(String, default="collected")
    score = Column(Integer, default=0)
    segment = Column(String, default="COLD")
    campaign_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now)


class PersonDB(Base):
    __tablename__ = "persons"

    id = Column(String, primary_key=True)
    company_id = Column(String, nullable=True)
    full_name = Column(String, nullable=True)
    email = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    job_title = Column(String, nullable=True)
    linkedin_url = Column(String, nullable=True)
    facebook_url = Column(String, nullable=True)
    instagram_url = Column(String, nullable=True)
    linkedin_summary = Column(Text, nullable=True)
    facebook_summary = Column(Text, nullable=True)
    personal_interests = Column(Text, nullable=True)
    recent_posts = Column(Text, nullable=True)
    buying_signals = Column(Text, nullable=True)
    status = Column(String, default="collected")
    created_at = Column(DateTime, default=datetime.now)

# --- Database Utility Functions ---

def init_db():
    """Creates all database tables."""
    Base.metadata.create_all(bind=engine)
    print("✅ Database tables created")

# --- Lead Functions ---

def save_lead(lead: Lead) -> LeadDB:
    db = SessionLocal()
    try:
        lead_db = LeadDB(**lead.model_dump())
        db.add(lead_db)
        db.commit()
        db.refresh(lead_db)
        return lead_db
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def get_lead(lead_id: str) -> Lead | None:
    db = SessionLocal()
    try:
        lead_db = db.query(LeadDB)\
                    .filter(LeadDB.id == lead_id)\
                    .first()
        if lead_db:
            return Lead.model_validate(lead_db)
        return None
    finally:
        db.close()

def get_leads_by_status(status: str) -> List[Lead]:
    db = SessionLocal()
    try:
        leads_db = db.query(LeadDB)\
                     .filter(LeadDB.status == status)\
                     .all()
        return [Lead.model_validate(l) for l in leads_db]
    finally:
        db.close()

def update_lead(lead_id: str, data: dict):
    db = SessionLocal()
    try:
        lead_db = db.query(LeadDB)\
                    .filter(LeadDB.id == lead_id)\
                    .first()
        if lead_db:
            data["updated_at"] = datetime.now()
            for key, value in data.items():
                setattr(lead_db, key, value)
            db.commit()
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

# --- Message Functions ---

def save_message(message: Message):
    db = SessionLocal()
    try:
        msg_db = MessageDB(**message.model_dump())
        db.add(msg_db)
        db.commit()
        db.refresh(msg_db)
        return msg_db
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def get_messages_by_lead(lead_id: str) -> List[Message]:
    db = SessionLocal()
    try:
        msgs = db.query(MessageDB)\
                 .filter(MessageDB.lead_id == lead_id)\
                 .all()
        return [Message.model_validate(m) for m in msgs]
    finally:
        db.close()

def save_company(company_data: dict) -> str:
    db = SessionLocal()
    try:
        if "id" not in company_data:
            company_data["id"] = str(uuid.uuid4())
        company_db = CompanyDB(**company_data)
        db.add(company_db)
        db.commit()
        return company_data["id"]
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def get_company(company_id: str) -> dict | None:
    db = SessionLocal()
    try:
        company = db.query(CompanyDB)\
                    .filter(CompanyDB.id == company_id)\
                    .first()
        if company:
            return {
                c.name: getattr(company, c.name)
                for c in CompanyDB.__table__.columns
            }
        return None
    finally:
        db.close()

def get_companies_by_status(status: str) -> list[dict]:
    db = SessionLocal()
    try:
        companies = db.query(CompanyDB)\
                      .filter(CompanyDB.status == status)\
                      .all()
        return [
            {
                c.name: getattr(company, c.name)
                for c in CompanyDB.__table__.columns
            }
            for company in companies
        ]
    finally:
        db.close()

def update_company(company_id: str, data: dict):
    db = SessionLocal()
    try:
        company = db.query(CompanyDB)\
                    .filter(CompanyDB.id == company_id)\
                    .first()
        if company:
            data["updated_at"] = datetime.now()
            for key, value in data.items():
                setattr(company, key, value)
            db.commit()
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def save_person(person_data: dict) -> str:
    db = SessionLocal()
    try:
        if "id" not in person_data:
            person_data["id"] = str(uuid.uuid4())
        person_db = PersonDB(**person_data)
        db.add(person_db)
        db.commit()
        return person_data["id"]
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def get_persons_by_company(company_id: str) -> list[dict]:
    db = SessionLocal()
    try:
        persons = db.query(PersonDB)\
                    .filter(PersonDB.company_id == company_id)\
                    .all()
        return [
            {
                c.name: getattr(person, c.name)
                for c in PersonDB.__table__.columns
            }
            for person in persons
        ]
    finally:
        db.close()

def update_person(person_id: str, data: dict):
    db = SessionLocal()
    try:
        person = db.query(PersonDB)\
                   .filter(PersonDB.id == person_id)\
                   .first()
        if person:
            for key, value in data.items():
                setattr(person, key, value)
            db.commit()
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def save_event(event_data: dict):
    db = SessionLocal()
    try:
        if "id" not in event_data:
            event_data["id"] = str(uuid.uuid4())
        if "timestamp" not in event_data:
            event_data["timestamp"] = datetime.now()
        event_db = EventDB(**event_data)
        db.add(event_db)
        db.commit()
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def blacklist_email(email: str):
    db = SessionLocal()
    try:
        lead = db.query(LeadDB)\
                 .filter(LeadDB.email == email)\
                 .first()
        if lead:
            lead.status = "unsubscribed"
            db.commit()
    finally:
        db.close()

# --- Main Execution ---

if __name__ == "__main__":
    init_db()
    print("✅ All tables ready !")

    # Test company save
    test_id = save_company({
        "name"    : "TestCorp",
        "website" : "https://testcorp.com",
        "status"  : "collected"
    })
    print(f"✅ Company saved : {test_id}")

    # Test person save
    save_person({
        "company_id" : test_id,
        "full_name"  : "John Doe",
        "job_title"  : "CEO",
        "status"     : "collected"
    })
    print("✅ Person saved !")
