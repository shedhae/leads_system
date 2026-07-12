"""
Contact CRUD Operations

Database operations using SQLAlchemy ORM models and Pydantic schemas.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from db.models.contact import Contact as ContactModel, ContactStatus
from db.schemas.contact import Contact, ContactCreate, ContactUpdate, ContactWithCompany
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_contact(
    id_company: int,
    name: str,
    title: str,
    company_name: str,
    mail_address: Optional[str] = None,
    linkedin_url: Optional[str] = None,
    status: str = "pending",
    email_confidence: Optional[int] = None,
    db: Optional[Session] = None,
) -> Contact:
    """
    Create a new contact.
    
    Args:
        id_company: Company ID (foreign key)
        name: Contact full name
        title: Job title/position
        mail_address: Email address (must be unique)
        company_name: Company name
        linkedin_url: Optional LinkedIn profile URL
        status: Contact status (pending, contacted, replied, interested,
            not_interested, meeting_booked, converted)
        db: Database session (auto-created if not provided)
    
    Returns:
        Contact object
    
    Raises:
        ValueError: If email or LinkedIn URL already exists
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        # Validate status
        valid_statuses = {s.value for s in ContactStatus}
        if status not in valid_statuses:
            raise ValueError(
                f"Invalid status: {status}. Must be one of: {', '.join(sorted(valid_statuses))}"
            )
        
        db_contact = ContactModel(
            id_company=id_company,
            name=name,
            title=title,
            mail_address=mail_address,
            company_name=company_name,
            linkedin_url=linkedin_url,
            email_confidence=email_confidence,
            status=status,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        
        db.add(db_contact)
        db.commit()
        db.refresh(db_contact)
        
        return _db_to_schema(db_contact)
    
    except IntegrityError as e:
        db.rollback()
        if "mail_address" in str(e):
            raise ValueError(f"Contact with email '{mail_address}' already exists")
        if "linkedin_url" in str(e):
            raise ValueError(f"Contact with this LinkedIn URL already exists")
        raise
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_contact(contact_id: int, db: Optional[Session] = None) -> Optional[Contact]:
    """
    Retrieve a contact by ID.
    
    Args:
        contact_id: Contact ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Contact object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        contact_db = db.query(ContactModel).filter(
            ContactModel.id_contact == contact_id
        ).first()
        
        if not contact_db:
            return None
        
        return _db_to_schema(contact_db)
    
    finally:
        if should_close:
            db.close()


def get_contact_by_email(mail_address: str, db: Optional[Session] = None) -> Optional[Contact]:
    """
    Retrieve a contact by email address.
    
    Args:
        mail_address: Email address
        db: Database session (auto-created if not provided)
    
    Returns:
        Contact object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        contact_db = db.query(ContactModel).filter(
            ContactModel.mail_address == mail_address
        ).first()
        
        if not contact_db:
            return None
        
        return _db_to_schema(contact_db)
    
    finally:
        if should_close:
            db.close()


def list_contacts(
    company_id: Optional[int] = None,
    status: Optional[str] = None,
    title: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Contact]:
    """
    List contacts with optional filtering.
    
    Args:
        company_id: Filter by company ID
        status: Filter by status (pending, contacted, replied, interested,
            not_interested, meeting_booked, converted)
        title: Filter by job title
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Contact objects
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(ContactModel)
        
        if company_id:
            query = query.filter(ContactModel.id_company == company_id)
        
        if status:
            query = query.filter(ContactModel.status == status)
        
        if title:
            query = query.filter(ContactModel.title.ilike(f"%{title}%"))
        
        contacts_db = query.offset(offset).limit(limit).all()
        
        return [_db_to_schema(contact) for contact in contacts_db]
    
    finally:
        if should_close:
            db.close()


def list_contacts_by_company(
    company_id: int,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Contact]:
    """
    List all contacts for a specific company.
    
    Args:
        company_id: Company ID
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Contact objects
    """
    return list_contacts(company_id=company_id, limit=limit, offset=offset, db=db)


def list_contacts_by_status(
    status: str,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Contact]:
    """
    List contacts by status.
    
    Args:
        status: Status to filter by (pending, contacted, replied, interested,
            not_interested, meeting_booked, converted)
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Contact objects
    """
    return list_contacts(status=status, limit=limit, offset=offset, db=db)


# ═══════════════════════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

def update_contact(
    contact_id: int,
    update_data: ContactUpdate,
    db: Optional[Session] = None,
) -> Optional[Contact]:
    """
    Update a contact.
    
    Args:
        contact_id: Contact ID
        update_data: Update schema with new values
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Contact object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        contact_db = db.query(ContactModel).filter(
            ContactModel.id_contact == contact_id
        ).first()
        
        if not contact_db:
            return None
        
        # Validate status if provided
        if update_data.status:
            valid_statuses = {s.value for s in ContactStatus}
            if update_data.status not in valid_statuses:
                raise ValueError(
                    f"Invalid status: {update_data.status}. Must be one of: {', '.join(sorted(valid_statuses))}"
                )
        
        # Update only provided fields
        update_dict = update_data.model_dump(exclude_unset=True)
        update_dict['updated_at'] = datetime.utcnow()
        
        for key, value in update_dict.items():
            setattr(contact_db, key, value)
        
        db.commit()
        db.refresh(contact_db)
        
        return _db_to_schema(contact_db)
    
    except IntegrityError as e:
        db.rollback()
        if "mail_address" in str(e):
            raise ValueError(f"Email already exists")
        if "linkedin_url" in str(e):
            raise ValueError(f"LinkedIn URL already exists")
        raise
    
    finally:
        if should_close:
            db.close()


def mark_contact_as_contacted(
    contact_id: int,
    db: Optional[Session] = None,
) -> Optional[Contact]:
    """
    Mark a contact as contacted.
    
    Args:
        contact_id: Contact ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Contact object or None if not found
    """
    return update_contact(
        contact_id,
        ContactUpdate(status=ContactStatus.CONTACTED.value),
        db
    )


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════════════════════════════

def delete_contact(contact_id: int, db: Optional[Session] = None) -> bool:
    """
    Delete a contact and all of its dependent rows (sequences → emails →
    email_replies).

    The dependent rows are removed explicitly in child-first order rather than
    relying on database-level ON DELETE CASCADE: the models declare cascade, but
    SQLAlchemy only emits that in the DDL at table-creation time, so a table
    created before the cascade was added will not actually cascade and the
    DELETE would raise a ForeignKeyViolation. Deleting the children here makes
    the operation reliable regardless of the live constraint definition.

    Args:
        contact_id: Contact ID
        db: Database session (auto-created if not provided)

    Returns:
        True if deleted, False if not found
    """
    # Imported here to avoid circular imports at module load time.
    from db.models.sequence import Sequence as SequenceModel
    from db.models.email import Email as EmailModel
    from db.models.email_reply import EmailReply as EmailReplyModel

    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        contact_db = db.query(ContactModel).filter(
            ContactModel.id_contact == contact_id
        ).first()

        if not contact_db:
            return False

        seq_ids = [
            s.id for s in db.query(SequenceModel.id)
            .filter(SequenceModel.contact_id == contact_id)
            .all()
        ]

        if seq_ids:
            email_ids = [
                e.id for e in db.query(EmailModel.id)
                .filter(EmailModel.sequence_id.in_(seq_ids))
                .all()
            ]
            reply_filter = EmailReplyModel.sequence_id.in_(seq_ids)
            if email_ids:
                reply_filter = reply_filter | EmailReplyModel.email_id.in_(email_ids)
            db.query(EmailReplyModel).filter(reply_filter).delete(synchronize_session=False)
            db.query(EmailModel).filter(
                EmailModel.sequence_id.in_(seq_ids)
            ).delete(synchronize_session=False)
            db.query(SequenceModel).filter(
                SequenceModel.contact_id == contact_id
            ).delete(synchronize_session=False)

        db.delete(contact_db)
        db.commit()

        return True

    except Exception:
        db.rollback()
        raise

    finally:
        if should_close:
            db.close()


def delete_contacts_by_company(company_id: int, db: Optional[Session] = None) -> int:
    """
    Delete all contacts for a company.
    
    Args:
        company_id: Company ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Number of contacts deleted
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        count = db.query(ContactModel).filter(
            ContactModel.id_company == company_id
        ).delete()
        
        db.commit()
        
        return count
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# BULK OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def bulk_create_contacts(
    contacts_data: List[dict],
    db: Optional[Session] = None,
) -> tuple[List[Contact], List[str]]:
    """
    Create multiple contacts in bulk.
    
    Args:
        contacts_data: List of contact dictionaries
        db: Database session (auto-created if not provided)
    
    Returns:
        Tuple of (successfully created contacts, list of errors)
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    created = []
    errors = []
    
    try:
        for i, contact_data in enumerate(contacts_data):
            try:
                contact = create_contact(db=db, **contact_data)
                created.append(contact)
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
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def _db_to_schema(contact_db: ContactModel) -> Contact:
    """Convert SQLAlchemy model to Pydantic schema"""
    return Contact(
        id_contact=contact_db.id_contact,
        id_company=contact_db.id_company,
        name=contact_db.name,
        title=contact_db.title,
        mail_address=contact_db.mail_address,
        company_name=contact_db.company_name,
        linkedin_url=contact_db.linkedin_url,
        email_confidence=contact_db.email_confidence,
        status=contact_db.status.value if isinstance(contact_db.status, ContactStatus) else contact_db.status,
        created_at=contact_db.created_at,
        updated_at=contact_db.updated_at,
    )


def _db_to_schema_with_company(contact_db: ContactModel, company_db=None) -> ContactWithCompany:
    """Convert SQLAlchemy model to Pydantic schema with company info"""
    company_domain = None
    company_industry = None
    company_country = None
    
    if company_db:
        company_domain = company_db.domain
        company_industry = company_db.industry
        company_country = company_db.country
    
    return ContactWithCompany(
        id_contact=contact_db.id_contact,
        id_company=contact_db.id_company,
        name=contact_db.name,
        title=contact_db.title,
        mail_address=contact_db.mail_address,
        company_name=contact_db.company_name,
        linkedin_url=contact_db.linkedin_url,
        email_confidence=contact_db.email_confidence,
        status=contact_db.status.value if isinstance(contact_db.status, ContactStatus) else contact_db.status,
        created_at=contact_db.created_at,
        updated_at=contact_db.updated_at,
        company_domain=company_domain,
        company_industry=company_industry,
        company_country=company_country,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# COUNT OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def count_contacts(
    company_id: Optional[int] = None,
    status: Optional[str] = None,
    db: Optional[Session] = None,
) -> int:
    """
    Count contacts with optional filtering.
    
    Args:
        company_id: Filter by company ID
        status: Filter by status
        db: Database session (auto-created if not provided)
    
    Returns:
        Number of contacts matching criteria
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(ContactModel)
        
        if company_id:
            query = query.filter(ContactModel.id_company == company_id)
        
        if status:
            query = query.filter(ContactModel.status == status)
        
        return query.count()
    
    finally:
        if should_close:
            db.close()
