"""
Sequence CRUD Operations

Database operations using SQLAlchemy ORM models and Pydantic schemas.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy.orm import Session

from db.models.sequence import Sequence as SequenceModel, SequenceStatus
from db.schemas.sequence import Sequence, SequenceCreate, SequenceUpdate, SequenceStatus as SequenceStatusSchema, SequenceWithEmails
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_sequence(
    contact_id: int,
    campaign_id: str,
    quality_score: Optional[int] = None,
    status: str = "draft",
    db: Optional[Session] = None,
) -> Sequence:
    """
    Create a new sequence.
    
    Args:
        contact_id: Contact ID (foreign key)
        campaign_id: Campaign ID
        quality_score: Optional quality score (0-100)
        status: Sequence status (default: "draft")
        db: Database session (auto-created if not provided)
    
    Returns:
        Sequence object
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        if status not in SequenceStatusSchema.VALID_STATUSES:
            raise ValueError(
                "Invalid status: {value}. Must be one of: {allowed}".format(
                    value=status,
                    allowed=", ".join(SequenceStatusSchema.VALID_STATUSES),
                )
            )
        db_sequence = SequenceModel(
            contact_id=contact_id,
            campaign_id=campaign_id,
            quality_score=quality_score,
            status=status,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        
        db.add(db_sequence)
        db.commit()
        db.refresh(db_sequence)
        
        return _db_to_schema(db_sequence)
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_sequence(sequence_id: int, db: Optional[Session] = None) -> Optional[Sequence]:
    """
    Retrieve a sequence by ID.
    
    Args:
        sequence_id: Sequence ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Sequence object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        sequence_db = db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id
        ).first()
        
        if not sequence_db:
            return None
        
        return _db_to_schema(sequence_db)
    
    finally:
        if should_close:
            db.close()


def list_sequences(
    contact_id: Optional[int] = None,
    campaign_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Sequence]:
    """
    List sequences with optional filtering.
    
    Args:
        contact_id: Filter by contact ID
        campaign_id: Filter by campaign ID
        status: Filter by status
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Sequence objects
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(SequenceModel)
        
        if contact_id:
            query = query.filter(SequenceModel.contact_id == contact_id)
        
        if campaign_id:
            query = query.filter(SequenceModel.campaign_id == campaign_id)
        
        if status:
            query = query.filter(SequenceModel.status == status)
        
        sequences_db = query.offset(offset).limit(limit).order_by(
            SequenceModel.created_at.desc()
        ).all()
        
        return [_db_to_schema(seq) for seq in sequences_db]
    
    finally:
        if should_close:
            db.close()


def list_sequences_by_contact(
    contact_id: int,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Sequence]:
    """
    List all sequences for a contact.
    
    Args:
        contact_id: Contact ID
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Sequence objects
    """
    return list_sequences(contact_id=contact_id, limit=limit, offset=offset, db=db)


def list_sequences_by_campaign(
    campaign_id: str,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Sequence]:
    """
    List all sequences for a campaign.
    
    Args:
        campaign_id: Campaign ID
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Sequence objects
    """
    return list_sequences(campaign_id=campaign_id, limit=limit, offset=offset, db=db)


def list_sequences_by_status(
    status: str,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Sequence]:
    """
    List sequences by status.
    
    Args:
        status: Status to filter by
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Sequence objects
    """
    return list_sequences(status=status, limit=limit, offset=offset, db=db)


# ═══════════════════════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

def update_sequence(
    sequence_id: int,
    update_data: SequenceUpdate,
    db: Optional[Session] = None,
) -> Optional[Sequence]:
    """
    Update a sequence.
    
    Args:
        sequence_id: Sequence ID
        update_data: Update schema with new values
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Sequence object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        sequence_db = db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id
        ).first()
        
        if not sequence_db:
            return None
        
        # Update only provided fields
        update_dict = update_data.model_dump(exclude_unset=True)
        if "status" in update_dict:
            status_value = update_dict["status"]
            if status_value not in SequenceStatusSchema.VALID_STATUSES:
                raise ValueError(
                    "Invalid status: {value}. Must be one of: {allowed}".format(
                        value=status_value,
                        allowed=", ".join(SequenceStatusSchema.VALID_STATUSES),
                    )
                )
        update_dict['updated_at'] = datetime.utcnow()
        
        for key, value in update_dict.items():
            setattr(sequence_db, key, value)
        
        db.commit()
        db.refresh(sequence_db)
        
        return _db_to_schema(sequence_db)
    
    finally:
        if should_close:
            db.close()


def start_sequence(
    sequence_id: int,
    db: Optional[Session] = None,
) -> Optional[Sequence]:
    """
    Mark a sequence as started and schedule emails.
    
    Args:
        sequence_id: Sequence ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Sequence object or None if not found
    """
    return update_sequence(
        sequence_id,
        SequenceUpdate(status="active"),
        db
    )


def complete_sequence(
    sequence_id: int,
    db: Optional[Session] = None,
) -> Optional[Sequence]:
    """
    Mark a sequence as completed.
    
    Args:
        sequence_id: Sequence ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Sequence object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        sequence_db = db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id
        ).first()
        
        if not sequence_db:
            return None
        
        sequence_db.status = "completed"
        sequence_db.completed_at = datetime.utcnow()
        sequence_db.updated_at = datetime.utcnow()
        
        db.commit()
        db.refresh(sequence_db)
        
        return _db_to_schema(sequence_db)
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════════════════════════════

def delete_sequence(sequence_id: int, db: Optional[Session] = None) -> bool:
    """
    Delete a sequence (cascades to emails).
    
    Args:
        sequence_id: Sequence ID
        db: Database session (auto-created if not provided)
    
    Returns:
        True if deleted, False if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        sequence_db = db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id
        ).first()
        
        if not sequence_db:
            return False
        
        db.delete(sequence_db)
        db.commit()
        
        return True
    
    finally:
        if should_close:
            db.close()


def delete_sequences_by_contact(contact_id: int, db: Optional[Session] = None) -> int:
    """
    Delete all sequences for a contact.
    
    Args:
        contact_id: Contact ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Number of sequences deleted
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        count = db.query(SequenceModel).filter(
            SequenceModel.contact_id == contact_id
        ).delete()
        
        db.commit()
        
        return count
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def _db_to_schema(sequence_db: SequenceModel) -> Sequence:
    """Convert SQLAlchemy model to Pydantic schema"""
    return Sequence(
        id=sequence_db.id,
        contact_id=sequence_db.contact_id,
        campaign_id=sequence_db.campaign_id,
        status=sequence_db.status,
        quality_score=sequence_db.quality_score,
        created_at=sequence_db.created_at,
        updated_at=sequence_db.updated_at,
        started_at=sequence_db.started_at,
        completed_at=sequence_db.completed_at,
    )


def _db_to_schema_with_emails(sequence_db: SequenceModel) -> SequenceWithEmails:
    """Convert SQLAlchemy model to Pydantic schema with emails"""
    emails_list = [
        {
            "id": email.id,
            "subject": email.subject,
            "status": email.status,
            "delay_days": email.delay_days,
            "opened_at": email.opened_at,
            "clicked_at": email.clicked_at
        }
        for email in sequence_db.emails
    ]
    
    schema = _db_to_schema(sequence_db)
    
    return SequenceWithEmails(
        **schema.model_dump(),
        email_count=len(emails_list),
        emails=emails_list
    )


# ═══════════════════════════════════════════════════════════════════════════════
# COUNT OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def count_sequences(
    contact_id: Optional[int] = None,
    campaign_id: Optional[str] = None,
    status: Optional[str] = None,
    db: Optional[Session] = None,
) -> int:
    """
    Count sequences with optional filtering.
    
    Args:
        contact_id: Filter by contact ID
        campaign_id: Filter by campaign ID
        status: Filter by status
        db: Database session (auto-created if not provided)
    
    Returns:
        Number of sequences matching criteria
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(SequenceModel)
        
        if contact_id:
            query = query.filter(SequenceModel.contact_id == contact_id)
        
        if campaign_id:
            query = query.filter(SequenceModel.campaign_id == campaign_id)
        
        if status:
            query = query.filter(SequenceModel.status == status)
        
        return query.count()
    
    finally:
        if should_close:
            db.close()
