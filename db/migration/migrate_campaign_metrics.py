"""
Migration runner for campaign_metrics table

Run this script to create the campaign_metrics table in your PostgreSQL database.
"""

import psycopg2
from psycopg2 import sql
import sys
import getpass
import os

def run_campaign_metrics_migration(password: str = None):
    """
    Execute campaign_metrics SQL migration using psycopg2.
    
    Args:
        password: PostgreSQL password (prompts if not provided)
    
    Returns:
        bool: True if successful, False otherwise
    """
    
    if password is None:
        password = getpass.getpass("Enter PostgreSQL password for 'admin' user: ")
    
    # Get migration file path
    migration_file = os.path.join(os.path.dirname(__file__), "migration_campaign_metrics.sql")
    
    # Read migration file
    try:
        with open(migration_file, 'r', encoding='utf-8') as f:
            migration_sql = f.read()
    except FileNotFoundError:
        print(f"❌ Migration file not found: {migration_file}")
        return False
    
    # Connect to database (try port 5433 for Docker, then 5432)
    try:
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
                print(f"✅ Connected to PostgreSQL (port {port})")
                break
            except psycopg2.OperationalError:
                if port == 5432:
                    raise
                continue
        
        if not conn:
            raise Exception("Could not connect to database")
        
        cursor = conn.cursor()
        
        print(f"\n📝 Running migration: migration_campaign_metrics.sql\n")
        print(f"{'─'*60}")
        
        # Execute migration
        cursor.execute(migration_sql)
        conn.commit()
        
        print(f"✅ Migration completed successfully!\n")
        print(f"{'─'*60}\n")
        
        # Verify table creation and show columns
        cursor.execute("""
            SELECT column_name, data_type, is_nullable, column_default
            FROM information_schema.columns 
            WHERE table_name = 'campaign_metrics' 
            ORDER BY ordinal_position
        """)
        
        columns = cursor.fetchall()
        if columns:
            print(f"📊 Campaign Metrics table columns:")
            print(f"{'─'*60}")
            print(f"{'Column Name':<25} {'Data Type':<15} {'Nullable':<10}")
            print(f"{'─'*60}")
            for col_name, col_type, is_nullable, col_default in columns:
                nullable = "YES" if is_nullable else "NO"
                print(f"  {col_name:<23} {col_type:<13} {nullable:<8}")
            print(f"{'─'*60}\n")
        
        cursor.close()
        conn.close()
        
        print(f"✅ Table 'campaign_metrics' is ready to use!")
        return True
        
    except psycopg2.OperationalError as e:
        print(f"❌ Database connection error: {e}")
        print(f"\nTroubleshooting:")
        print(f"  1. Is PostgreSQL running? (check Services)")
        print(f"  2. Is database 'leads_db' created?")
        print(f"  3. Is user 'admin' correct?")
        print(f"  4. Check the database credentials")
        print(f"  5. Default ports: 5433 (Docker) or 5432 (local)")
        return False
        
    except psycopg2.ProgrammingError as e:
        print(f"❌ SQL execution error: {e}")
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False


if __name__ == "__main__":
    print(f"\n{'='*60}")
    print(f"Campaign Metrics Table Migration")
    print(f"{'='*60}\n")
    
    success = run_campaign_metrics_migration()
    
    sys.exit(0 if success else 1)
