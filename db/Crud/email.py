"""
Email CRUD Operations

Database operations using SQLAlchemy ORM models and Pydantic schemas.
"""

from datetime import datetime, timedelta
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from db.models.email import Email as EmailModel, EmailStatus
from db.schemas.email import Email, EmailCreate, EmailUpdate, EmailStatusUpdate, EmailWithMetrics
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_email(
    sequence_id: int,
    subject: str,
    body: str,
    message_id: Optional[str] = None,
    delay_days: int = 0,
    scheduled_at: Optional[datetime] = None,
    attempts: int = 0,
    max_attempts: int = 3,
    last_attempt_at: Optional[datetime] = None,
    is_processing: bool = False,
    status: str = "pending",
    db: Optional[Session] = None,
) -> Email:
    """
    Create a new email.
    
    Args:
        sequence_id: Sequence ID (foreign key)
        subject: Email subject line
        body: Email body content
        message_id: SMTP Message-ID header for reply tracking
        delay_days: Days to delay before sending (default: 0)
        scheduled_at: When email is scheduled to be sent
        attempts: Number of send attempts made
        max_attempts: Maximum number of send attempts allowed
        last_attempt_at: Timestamp of last send attempt
        is_processing: Whether a worker is sending this email
        status: Email status (default: "pending")
        db: Database session (auto-created if not provided)
    
    Returns:
        Email object
    
    Raises:
        ValueError: If status is invalid
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        # Validate status
        valid_statuses = [s.value for s in EmailStatus]
        if status not in valid_statuses:
            raise ValueError(f"Invalid status: {status}. Must be one of {valid_statuses}")
        
        db_email = EmailModel(
            sequence_id=sequence_id,
            subject=subject,
            body=body,
            message_id=message_id,
            delay_days=delay_days,
            scheduled_at=scheduled_at,
            attempts=attempts,
            max_attempts=max_attempts,
            last_attempt_at=last_attempt_at,
            is_processing=is_processing,
            status=status,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        
        db.add(db_email)
        db.commit()
        db.refresh(db_email)
        
        return _db_to_schema(db_email)
    
    except IntegrityError as e:
        db.rollback()
        if "sequence_id" in str(e):
            raise ValueError(f"Sequence {sequence_id} not found")
        raise
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_email(email_id: int, db: Optional[Session] = None) -> Optional[Email]:
    """
    Retrieve an email by ID.
    
    Args:
        email_id: Email ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Email object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return None
        
        return _db_to_schema(email_db)
    
    finally:
        if should_close:
            db.close()


def list_emails(
    sequence_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Email]:
    """
    List emails with optional filtering.
    
    Args:
        sequence_id: Filter by sequence ID
        status: Filter by status
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Email objects
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(EmailModel)
        
        if sequence_id:
            query = query.filter(EmailModel.sequence_id == sequence_id)
        
        if status:
            query = query.filter(EmailModel.status == status)
        
        emails_db = query.offset(offset).limit(limit).order_by(EmailModel.created_at.desc()).all()
        
        return [_db_to_schema(email) for email in emails_db]
    
    finally:
        if should_close:
            db.close()


def list_emails_by_sequence(
    sequence_id: int,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Email]:
    """
    List all emails for a specific sequence.
    
    Args:
        sequence_id: Sequence ID
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Email objects
    """
    return list_emails(sequence_id=sequence_id, limit=limit, offset=offset, db=db)


def list_emails_by_status(
    status: str,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Email]:
    """
    List emails by status.
    
    Args:
        status: Status to filter by
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Email objects
    """
    return list_emails(status=status, limit=limit, offset=offset, db=db)


def list_pending_emails(
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Email]:
    """
    List all pending emails ready to send.
    
    Args:
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Email objects with status='pending'
    """
    return list_emails(status=EmailStatus.PENDING.value, limit=limit, offset=offset, db=db)


def list_opened_emails(
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Email]:
    """
    List all emails that have been opened.
    
    Args:
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Email objects with opened_at set
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        emails_db = db.query(EmailModel).filter(
            EmailModel.opened_at.isnot(None)
        ).offset(offset).limit(limit).order_by(EmailModel.opened_at.desc()).all()
        
        return [_db_to_schema(email) for email in emails_db]
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

def update_email(
    email_id: int,
    update_data: EmailUpdate,
    db: Optional[Session] = None,
) -> Optional[Email]:
    """
    Update an email.
    
    Args:
        email_id: Email ID
        update_data: Update schema with new values
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Email object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return None
        
        # Validate status if provided
        if update_data.status:
            valid_statuses = [s.value for s in EmailStatus]
            if update_data.status not in valid_statuses:
                raise ValueError(f"Invalid status: {update_data.status}. Must be one of {valid_statuses}")
        
        # Update only provided fields
        update_dict = update_data.model_dump(exclude_unset=True)
        update_dict['updated_at'] = datetime.utcnow()
        
        for key, value in update_dict.items():
            setattr(email_db, key, value)
        
        db.commit()
        db.refresh(email_db)
        
        return _db_to_schema(email_db)
    
    finally:
        if should_close:
            db.close()


def mark_email_as_delivered(
    email_id: int,
    db: Optional[Session] = None,
) -> Optional[Email]:
    """
    Mark an email as delivered.
    
    Args:
        email_id: Email ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Email object or None if not found
    """
    return update_email(
        email_id,
        EmailUpdate(
            status=EmailStatus.DELIVERED.value
        ),
        db
    )


def mark_email_as_opened(
    email_id: int,
    opened_at: Optional[datetime] = None,
    db: Optional[Session] = None,
) -> Optional[Email]:
    """
    Mark an email as opened.
    
    Args:
        email_id: Email ID
        opened_at: Timestamp of opening (default: now)
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Email object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return None
        
        email_db.status = EmailStatus.OPENED.value
        email_db.opened_at = opened_at or datetime.utcnow()
        email_db.updated_at = datetime.utcnow()
        
        db.commit()
        db.refresh(email_db)
        
        return _db_to_schema(email_db)
    
    finally:
        if should_close:
            db.close()


def mark_email_as_clicked(
    email_id: int,
    clicked_at: Optional[datetime] = None,
    db: Optional[Session] = None,
) -> Optional[Email]:
    """
    Mark an email as clicked.
    
    Args:
        email_id: Email ID
        clicked_at: Timestamp of click (default: now)
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Email object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return None
        
        email_db.status = EmailStatus.CLICKED.value
        email_db.clicked_at = clicked_at or datetime.utcnow()
        email_db.updated_at = datetime.utcnow()
        
        db.commit()
        db.refresh(email_db)
        
        return _db_to_schema(email_db)
    
    finally:
        if should_close:
            db.close()


def mark_email_as_replied(
    email_id: int,
    replied_at: Optional[datetime] = None,
    db: Optional[Session] = None,
) -> Optional[Email]:
    """
    Mark an email as replied.
    
    Args:
        email_id: Email ID
        replied_at: Timestamp of reply (default: now)
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Email object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return None
        
        email_db.status = EmailStatus.REPLIED.value
        email_db.replied_at = replied_at or datetime.utcnow()
        email_db.updated_at = datetime.utcnow()
        
        db.commit()
        db.refresh(email_db)
        
        return _db_to_schema(email_db)
    
    finally:
        if should_close:
            db.close()


def mark_email_as_failed(
    email_id: int,
    db: Optional[Session] = None,
) -> Optional[Email]:
    """
    Mark an email as failed.
    
    Args:
        email_id: Email ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Email object or None if not found
    """
    return update_email(
        email_id,
        EmailUpdate(
            status=EmailStatus.FAILED.value
        ),
        db
    )


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════════════════════════════

def delete_email(email_id: int, db: Optional[Session] = None) -> bool:
    """
    Delete an email.
    
    Args:
        email_id: Email ID
        db: Database session (auto-created if not provided)
    
    Returns:
        True if deleted, False if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return False
        
        db.delete(email_db)
        db.commit()
        
        return True
    
    finally:
        if should_close:
            db.close()


def delete_emails_by_sequence(sequence_id: int, db: Optional[Session] = None) -> int:
    """
    Delete all emails for a sequence.
    
    Args:
        sequence_id: Sequence ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Number of emails deleted
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        count = db.query(EmailModel).filter(
            EmailModel.sequence_id == sequence_id
        ).delete()
        
        db.commit()
        
        return count
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# BULK OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def bulk_create_emails(
    emails_data: List[dict],
    db: Optional[Session] = None,
) -> tuple[List[Email], List[str]]:
    """
    Create multiple emails in bulk.
    
    Args:
        emails_data: List of email dictionaries
        db: Database session (auto-created if not provided)
    
    Returns:
        Tuple of (successfully created emails, list of errors)
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    created = []
    errors = []
    
    try:
        for i, email_data in enumerate(emails_data):
            try:
                email = create_email(db=db, **email_data)
                created.append(email)
            except Exception as e:
                errors.append(f"Row {i+1}: {str(e)}")
        
        db.commit()
        return created, errors
    
    except Exception as e:
        db.rollback()
        raise
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# METRICS & ANALYTICS
# ═══════════════════════════════════════════════════════════════════════════════

def get_email_with_metrics(
    email_id: int,
    db: Optional[Session] = None,
) -> Optional[EmailWithMetrics]:
    """
    Get an email with engagement metrics.
    
    Args:
        email_id: Email ID
        db: Database session (auto-created if not provided)
    
    Returns:
        EmailWithMetrics object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        email_db = db.query(EmailModel).filter(
            EmailModel.id == email_id
        ).first()
        
        if not email_db:
            return None
        
        # Calculate metrics
        is_delivered = email_db.delivered_at is not None
        is_opened = email_db.opened_at is not None
        is_clicked = email_db.clicked_at is not None
        is_replied = email_db.replied_at is not None
        is_failed = email_db.status == EmailStatus.FAILED.value
        
        days_since_sent = None
        if email_db.sent_at:
            days_since_sent = (datetime.utcnow() - email_db.sent_at).days
        
        schema = _db_to_schema(email_db)
        
        return EmailWithMetrics(
            **schema.model_dump(),
            is_delivered=is_delivered,
            is_opened=is_opened,
            is_clicked=is_clicked,
            is_replied=is_replied,
            is_failed=is_failed,
            days_since_sent=days_since_sent
        )
    
    finally:
        if should_close:
            db.close()


def get_sequence_engagement_stats(
    sequence_id: int,
    db: Optional[Session] = None,
) -> dict:
    """
    Get engagement statistics for a sequence.
    
    Args:
        sequence_id: Sequence ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Dictionary with engagement metrics
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        emails = db.query(EmailModel).filter(
            EmailModel.sequence_id == sequence_id
        ).all()
        
        total = len(emails)
        delivered = sum(1 for e in emails if e.delivered_at)
        opened = sum(1 for e in emails if e.opened_at)
        clicked = sum(1 for e in emails if e.clicked_at)
        replied = sum(1 for e in emails if e.replied_at)
        failed = sum(1 for e in emails if e.status == EmailStatus.FAILED.value)
        pending = sum(1 for e in emails if e.status == EmailStatus.PENDING.value)
        
        return {
            "total_emails": total,
            "delivered": delivered,
            "opened": opened,
            "clicked": clicked,
            "replied": replied,
            "failed": failed,
            "pending": pending,
            "delivery_rate": (delivered / total * 100) if total > 0 else 0,
            "open_rate": (opened / delivered * 100) if delivered > 0 else 0,
            "click_rate": (clicked / opened * 100) if opened > 0 else 0,
            "reply_rate": (replied / delivered * 100) if delivered > 0 else 0,
        }
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# COUNT OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def count_emails(
    sequence_id: Optional[int] = None,
    status: Optional[str] = None,
    db: Optional[Session] = None,
) -> int:
    """
    Count emails with optional filtering.
    
    Args:
        sequence_id: Filter by sequence ID
        status: Filter by status
        db: Database session (auto-created if not provided)
    
    Returns:
        Number of emails matching criteria
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(EmailModel)
        
        if sequence_id:
            query = query.filter(EmailModel.sequence_id == sequence_id)
        
        if status:
            query = query.filter(EmailModel.status == status)
        
        return query.count()
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def _db_to_schema(email_db: EmailModel) -> Email:
    """Convert SQLAlchemy model to Pydantic schema"""
    return Email(
        id=email_db.id,
        sequence_id=email_db.sequence_id,
        subject=email_db.subject,
        body=email_db.body,
        status=email_db.status.value if isinstance(email_db.status, EmailStatus) else email_db.status,
        delay_days=email_db.delay_days,
        scheduled_at=email_db.scheduled_at,
        created_at=email_db.created_at,
        updated_at=email_db.updated_at,
        sent_at=email_db.sent_at,
        delivered_at=email_db.delivered_at,
        opened_at=email_db.opened_at,
        clicked_at=email_db.clicked_at,
        replied_at=email_db.replied_at,
        attempts=email_db.attempts,
        max_attempts=email_db.max_attempts,
        last_attempt_at=email_db.last_attempt_at,
        is_processing=email_db.is_processing,
    )
