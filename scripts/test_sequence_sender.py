"""
Create a fake contact/sequence/emails and start the sequence.

Usage:
  python scripts/test_sequence_sender.py --email you@example.com
"""

from __future__ import annotations

import argparse
from datetime import datetime

from db.Crud.campaign import create_campaign
from db.Crud.company import create_company, get_company_by_domain
from db.Crud.contact import create_contact, get_contact_by_email
from db.Crud.sequence import create_sequence
from db.Crud.email import create_email
from services.sequence_sender_service import start_sequence


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test sequence sender with fake data")
    parser.add_argument("--email", required=True, help="Your email to receive test messages")
    parser.add_argument("--company", default="TestCo", help="Fake company name")
    parser.add_argument("--domain", default="testco.example", help="Fake company domain")
    parser.add_argument("--contact-name", default="Test Contact", help="Fake contact name")
    parser.add_argument("--contact-title", default="VP Engineering", help="Fake contact title")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    # Company
    company = get_company_by_domain(args.domain)
    if not company:
        company = create_company(
            name=args.company,
            domain=args.domain,
            country="Testland",
            industry="Software",
        )

    # Contact
    contact = get_contact_by_email(args.email)
    if not contact:
        contact = create_contact(
            id_company=company.id_company,
            name=args.contact_name,
            title=args.contact_title,
            company_name=company.name,
            mail_address=args.email,
            status="pending",
        )

    # Campaign
    campaign = create_campaign(
        industries=["Software"],
        countries=["Testland"],
        keywords=["test"],
        company_sizes=[],
        service="Test outreach service",
        description="Test campaign for sequence sender",
    )

    # Sequence (draft)
    sequence = create_sequence(
        contact_id=contact.id_contact,
        campaign_id=campaign.id,
        status="draft",
    )

    # Emails
    now = datetime.utcnow()
    create_email(
        sequence_id=sequence.id,
        subject="[Test] Email 1",
        body="Hello! This is a test email #1.",
        delay_days=0,
        scheduled_at=now,
        status="pending",
    )
    create_email(
        sequence_id=sequence.id,
        subject="[Test] Email 2",
        body="Hello! This is a test email #2.",
        delay_days=1,
        scheduled_at=now,
        status="pending",
    )
    create_email(
        sequence_id=sequence.id,
        subject="[Test] Email 3",
        body="Hello! This is a test email #3.",
        delay_days=2,
        scheduled_at=now,
        status="pending",
    )

    # Start sequence (schedules Celery tasks)
    result = start_sequence(sequence.id)
    print("Start sequence result:", result)
    print("Sequence ID:", sequence.id)


if __name__ == "__main__":
    main()
