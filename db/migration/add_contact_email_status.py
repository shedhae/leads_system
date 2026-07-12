"""
add_contact_email_status.py

Adds the `email_confidence` column to the contacts table. It stores the email
reliability confidence (0-100) produced by verification (Abstract API or the
SMTP fallback). NULL means not yet verified. Reliability bands:

    90-100 -> highly reliable
    70-89  -> probably valid
    40-69  -> uncertain
    <40    -> avoid sending

Used by the contact-details reliability badge in the frontend.

Plain INTEGER column, so a single idempotent ADD COLUMN is enough.
Run once after pulling this change:

    python -m db.migration.add_contact_email_status
"""

import getpass
import sys
import psycopg2


_ALTER_SQL = (
    "ALTER TABLE contacts "
    "ADD COLUMN IF NOT EXISTS email_confidence INTEGER;"
)


def add_contact_email_status(password: str | None = None) -> bool:
    if password is None:
        password = getpass.getpass("Enter PostgreSQL password for 'admin' user: ")

    try:
        for port in (5433, 5432):
            try:
                conn = psycopg2.connect(
                    host="localhost",
                    port=port,
                    database="leads_db",
                    user="admin",
                    password=password,
                )
                print(f"Connected to PostgreSQL (port {port})")
                break
            except Exception:
                if port == 5432:
                    raise
                continue

        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute(_ALTER_SQL)
        conn.close()

        print("Migration completed: contacts.email_confidence added.")
        return True

    except psycopg2.OperationalError as exc:
        print(f"Database connection error: {exc}")
        return False
    except psycopg2.ProgrammingError as exc:
        print(f"SQL execution error: {exc}")
        return False
    except Exception as exc:
        print(f"Unexpected error: {exc}")
        return False


if __name__ == "__main__":
    ok = add_contact_email_status()
    sys.exit(0 if ok else 1)
