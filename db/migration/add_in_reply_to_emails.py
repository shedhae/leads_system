"""
add_in_reply_to_emails.py — Add in_reply_to_message_id column to emails table.

This column stores the SMTP Message-ID of the email being replied to,
enabling full conversation thread reconstruction across outbound emails and inbound replies.
"""

import getpass
import sys
import psycopg2


def add_in_reply_to_column(password: str | None = None) -> bool:
    if password is None:
        password = getpass.getpass("Enter PostgreSQL password for 'admin' user: ")

    alter_sql = """
    ALTER TABLE emails
        ADD COLUMN IF NOT EXISTS in_reply_to_message_id VARCHAR(255);

    CREATE INDEX IF NOT EXISTS idx_emails_in_reply_to ON emails(in_reply_to_message_id);
    """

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

        with conn:
            with conn.cursor() as cursor:
                cursor.execute(alter_sql)

        print("Migration completed: in_reply_to_message_id added to emails.")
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
    ok = add_in_reply_to_column()
    sys.exit(0 if ok else 1)
