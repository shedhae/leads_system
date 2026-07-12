"""
Migration: add `awaiting_approval` and `rejected` values to the Postgres
`emailstatus` enum type so the LLM06 human-in-the-loop reply flow can persist
response emails without raising `DataError: invalid input value for enum`.

The Python `EmailStatus` enum (db/models/email.py) was extended with these
two values, but Postgres enum types must be altered explicitly — they don't
sync automatically with SQLAlchemy `Enum(...)` declarations.

`ALTER TYPE ... ADD VALUE IF NOT EXISTS` is idempotent (Postgres 9.6+), so
this script is safe to run repeatedly.

Run with:
    python db/migration/add_reply_approval_email_statuses.py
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


# SQLAlchemy's default enum type name for the EmailStatus column. Both lower-
# and capitalised variants are tried because the actual name depends on which
# version of SQLAlchemy/Alembic originally created the table.
ENUM_NAME_CANDIDATES = ("emailstatus", "email_status", "EmailStatus")
# Postgres labels are stored UPPERCASE (matching the Python enum member NAME),
# because the default SQLAlchemy Enum binding uses the member name, not the
# value. The lowercase variants are also added for forward compatibility in
# case any code paths assign status via the lowercase string value.
NEW_VALUES = ("AWAITING_APPROVAL", "REJECTED", "awaiting_approval", "rejected")


def _detect_enum_name(cur) -> str | None:
    """Return the first enum type that exists in the current DB, or None."""
    for name in ENUM_NAME_CANDIDATES:
        cur.execute(
            "SELECT 1 FROM pg_type WHERE typname = %s AND typtype = 'e';",
            (name,),
        )
        if cur.fetchone():
            return name
    return None


def run() -> bool:
    params = _parse_url(DATABASE_URL)
    print("\n" + "=" * 60)
    print("  EmailStatus enum: add awaiting_approval + rejected")
    print("=" * 60 + "\n")

    try:
        conn = psycopg2.connect(**params)
        # ALTER TYPE ... ADD VALUE cannot run inside a transaction block in
        # older Postgres releases — use autocommit to side-step the issue.
        conn.autocommit = True
        cur = conn.cursor()

        enum_name = _detect_enum_name(cur)
        if not enum_name:
            print(
                "No EmailStatus enum found. Tried: "
                + ", ".join(ENUM_NAME_CANDIDATES)
            )
            print("If your column uses VARCHAR (not enum), no migration is needed.")
            cur.close()
            conn.close()
            return True

        print(f"Found enum type: {enum_name}")

        for value in NEW_VALUES:
            sql = f"ALTER TYPE {enum_name} ADD VALUE IF NOT EXISTS '{value}';"
            print(f"  → {sql}")
            cur.execute(sql)

        cur.execute(
            "SELECT enumlabel FROM pg_enum "
            "WHERE enumtypid = (SELECT oid FROM pg_type WHERE typname = %s) "
            "ORDER BY enumsortorder;",
            (enum_name,),
        )
        labels = [row[0] for row in cur.fetchall()]
        print("\nCurrent values:")
        for lbl in labels:
            marker = " (new)" if lbl in NEW_VALUES else ""
            print(f"  - {lbl}{marker}")

        missing = [v for v in NEW_VALUES if v not in labels]
        if missing:
            print(f"\nMissing after migration: {missing}")
            cur.close()
            conn.close()
            return False

        print("\nMigration complete.")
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
