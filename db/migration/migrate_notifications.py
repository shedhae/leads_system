"""
Migration: create the `notifications` table.

Run with:
    python db/migration/migrate_notifications.py
"""

import os
import sys
import psycopg2
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://admin:admin123@localhost:5433/leads_db"
)


def _parse_url(url: str):
    url = url.replace("postgresql://", "").replace("postgres://", "")
    user_pass, rest = url.split("@", 1)
    user, password = user_pass.split(":", 1)
    host_port, dbname = rest.split("/", 1)
    if ":" in host_port:
        host, port = host_port.rsplit(":", 1)
        port = int(port)
    else:
        host, port = host_port, 5432
    return dict(host=host, port=port, user=user, password=password, dbname=dbname)


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS notifications (
    id                   SERIAL        PRIMARY KEY,
    kind                 VARCHAR(40)   NOT NULL,
    title                VARCHAR(200)  NOT NULL,
    message              TEXT          NOT NULL,
    related_campaign_id  VARCHAR(40),
    related_contact_id   INTEGER,
    is_read              BOOLEAN       NOT NULL DEFAULT FALSE,
    created_at           TIMESTAMP     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_notifications_kind                ON notifications (kind);
CREATE INDEX IF NOT EXISTS ix_notifications_is_read             ON notifications (is_read);
CREATE INDEX IF NOT EXISTS ix_notifications_created_at          ON notifications (created_at);
CREATE INDEX IF NOT EXISTS ix_notifications_related_campaign_id ON notifications (related_campaign_id);
CREATE INDEX IF NOT EXISTS ix_notifications_related_contact_id  ON notifications (related_contact_id);
"""


def run() -> bool:
    params = _parse_url(DATABASE_URL)
    print("\n" + "=" * 55)
    print("  Notifications Table Migration")
    print("=" * 55 + "\n")

    try:
        conn = psycopg2.connect(**params)
        conn.autocommit = False
        cur = conn.cursor()

        print("Running CREATE TABLE IF NOT EXISTS notifications …")
        cur.execute(CREATE_TABLE_SQL)
        conn.commit()
        print("Migration applied successfully.\n")

        cur.execute(
            "SELECT column_name, data_type, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_name = 'notifications' "
            "ORDER BY ordinal_position;"
        )
        rows = cur.fetchall()
        print(f"{'Column':<25} {'Type':<20} {'Nullable'}")
        print("-" * 55)
        for col, dtype, nullable in rows:
            print(f"  {col:<23} {dtype:<18} {nullable}")
        print("\nTable 'notifications' is ready.")

        cur.close()
        conn.close()
        return True

    except psycopg2.OperationalError as e:
        print(f"Connection error: {e}")
        return False
    except Exception as e:
        print(f"Error: {e}")
        return False


if __name__ == "__main__":
    ok = run()
    sys.exit(0 if ok else 1)
