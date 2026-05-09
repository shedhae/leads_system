"""
Contacts API Router

Endpoints:
  POST   /contacts              create a new contact for a company
  PATCH  /contacts/{id}         update contact fields (name, title, mail_address, linkedin_url)
  DELETE /contacts/{id}         delete contact — cascades to sequence + emails via FK
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.Crud.contact import create_contact, update_contact, delete_contact
from db.models.contact import Contact as ContactModel
from db.schemas.contact import Contact, ContactUpdate

router = APIRouter()


class ContactCreateRequest(BaseModel):
    id_company:   int
    company_name: str
    name:         str
    title:        str
    mail_address: Optional[str] = None
    linkedin_url: Optional[str] = None


class ContactPatchRequest(BaseModel):
    name:         Optional[str] = None
    title:        Optional[str] = None
    mail_address: Optional[str] = None
    linkedin_url: Optional[str] = None


@router.post("", response_model=Contact, summary="Create a new contact")
def create_contact_endpoint(
    body: ContactCreateRequest,
    db: Session = Depends(get_db),
):
    try:
        return create_contact(
            id_company=body.id_company,
            name=body.name,
            title=body.title,
            company_name=body.company_name,
            mail_address=body.mail_address,
            linkedin_url=body.linkedin_url,
            db=db,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{contact_id}", response_model=Contact, summary="Update a contact")
def update_contact_endpoint(
    contact_id: int,
    body: ContactPatchRequest,
    db: Session = Depends(get_db),
):
    contact_db = db.query(ContactModel).filter(ContactModel.id_contact == contact_id).first()
    if not contact_db:
        raise HTTPException(status_code=404, detail="Contact not found")

    try:
        update_payload = ContactUpdate(**body.model_dump(exclude_unset=True))
        updated = update_contact(contact_id, update_payload, db=db)
        if not updated:
            raise HTTPException(status_code=404, detail="Contact not found")
        return updated
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{contact_id}", summary="Delete a contact (cascades to sequence + emails)")
def delete_contact_endpoint(
    contact_id: int,
    db: Session = Depends(get_db),
):
    deleted = delete_contact(contact_id, db=db)
    if not deleted:
        raise HTTPException(status_code=404, detail="Contact not found")
    return {"deleted": True}
