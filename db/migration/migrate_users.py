"""
Migration: create the `users` table for JWT authentication.

Run with:
    python db/migration/migrate_users.py
"""

import os
import sys
import psycopg2
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://admin:admin123@localhost:5433/leads_db")

# Parse DATABASE_URL manually (no extra deps required)
# Expected format: postgresql://user:password@host:port/dbname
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
CREATE TABLE IF NOT EXISTS users (
    id               SERIAL        PRIMARY KEY,
    email            VARCHAR(255)  NOT NULL UNIQUE,
    hashed_password  VARCHAR(255)  NOT NULL,
    role             VARCHAR(20)   NOT NULL DEFAULT 'admin',
    is_active        BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMP     NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMP     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_users_id    ON users (id);
CREATE INDEX IF NOT EXISTS ix_users_email ON users (email);
"""

VERIFY_SQL = """
SELECT column_name, data_type, is_nullable
FROM   information_schema.columns
WHERE  table_name = 'users'
ORDER  BY ordinal_position;
"""


def run():
    params = _parse_url(DATABASE_URL)
    print(f"\n{'='*55}")
    print(f"  Users Table Migration")
    print(f"{'='*55}\n")

    try:
        conn = psycopg2.connect(**params)
        conn.autocommit = False
        cur = conn.cursor()

        print("Running CREATE TABLE IF NOT EXISTS users …")
        cur.execute(CREATE_TABLE_SQL)
        conn.commit()
        print("Migration applied successfully.\n")

        # Verify
        cur.execute(VERIFY_SQL)
        rows = cur.fetchall()
        print(f"{'Column':<25} {'Type':<20} {'Nullable'}")
        print("-" * 55)
        for col, dtype, nullable in rows:
            print(f"  {col:<23} {dtype:<18} {nullable}")
        print()
        print("Table 'users' is ready.")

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
