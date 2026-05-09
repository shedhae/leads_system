"""
Migration runner for campaign_insights table

Run this script to create the campaign_insights table in your PostgreSQL database.

    python db/migration/migrate_campaign_insights.py
"""

import getpass
import os
import sys

import psycopg2


def run_campaign_insights_migration(password: str = None) -> bool:
    """
    Execute campaign_insights SQL migration using psycopg2.

    Returns True on success, False on any error.
    """
    if password is None:
        password = getpass.getpass("Enter PostgreSQL password for 'admin' user: ")

    migration_file = os.path.join(os.path.dirname(__file__), "migration_campaign_insights.sql")

    try:
        with open(migration_file, "r", encoding="utf-8") as f:
            migration_sql = f.read()
    except FileNotFoundError:
        print(f"Migration file not found: {migration_file}")
        return False

    # Try Docker port first (5433), then local (5432)
    conn = None
    for port in [5433, 5432]:
        try:
            conn = psycopg2.connect(
                host="localhost",
                port=port,
                database="leads_db",
                user="admin",
                password=password,
            )
            print(f"Connected to PostgreSQL on port {port}")
            break
        except psycopg2.OperationalError:
            if port == 5432:
                raise
            continue

    if not conn:
        print("Could not connect to the database.")
        return False

    try:
        cursor = conn.cursor()

        print("\nRunning migration: migration_campaign_insights.sql\n" + "-" * 60)
        cursor.execute(migration_sql)
        conn.commit()
        print("Migration completed successfully.\n" + "-" * 60)

        # Verify table was created and show its columns
        cursor.execute("""
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_name = 'campaign_insights'
            ORDER BY ordinal_position
        """)
        columns = cursor.fetchall()

        if columns:
            print("\ncampaign_insights columns:")
            print(f"  {'Column':<25} {'Type':<20} {'Nullable'}")
            print("  " + "-" * 55)
            for col_name, col_type, is_nullable in columns:
                print(f"  {col_name:<25} {col_type:<20} {is_nullable}")

        # Verify indexes were created
        cursor.execute("""
            SELECT indexname
            FROM pg_indexes
            WHERE tablename = 'campaign_insights'
            ORDER BY indexname
        """)
        indexes = [row[0] for row in cursor.fetchall()]
        if indexes:
            print("\nIndexes created:")
            for idx in indexes:
                print(f"  - {idx}")

        print("\nTable 'campaign_insights' is ready.")
        cursor.close()
        return True

    except psycopg2.ProgrammingError as e:
        print(f"SQL error: {e}")
        conn.rollback()
        return False

    except Exception as e:
        print(f"Unexpected error: {e}")
        conn.rollback()
        return False

    finally:
        conn.close()


if __name__ == "__main__":
    print("=" * 60)
    print("Campaign Insights Table Migration")
    print("=" * 60)

    success = run_campaign_insights_migration()
    sys.exit(0 if success else 1)
