"""
run_migration.py — Execute SQL migration using Python + psycopg2
"""

import psycopg2
from psycopg2 import sql
import sys
import getpass

def run_migration(migration_file: str, password: str = None):
    """
    Execute SQL migration file using psycopg2.
    
    Args:
        migration_file: path to .sql file
        password: PostgreSQL password (prompts if not provided)
    """
    
    if password is None:
        password = getpass.getpass("Enter PostgreSQL password for 'postgres' user: ")
    
    # Read migration file
    try:
        with open(migration_file, 'r') as f:
            migration_sql = f.read()
    except FileNotFoundError:
        print(f"❌ Migration file not found: {migration_file}")
        return False
    
    # Connect to database (try port 5433 for Docker, then 5432)
    try:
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
            except:
                if port == 5432:
                    raise
                continue
        cursor = conn.cursor()
        
        print(f"📝 Running migration: {migration_file}\n")
        
        # Execute migration
        cursor.execute(migration_sql)
        conn.commit()
        
        print(f"✅ Migration completed successfully!")
        
        # Show columns verification if script includes it
        cursor.execute("""
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_name = 'companies' 
            ORDER BY ordinal_position
        """)
        
        print(f"\n📊 Companies table columns:")
        print(f"{'─'*50}")
        for col_name, col_type in cursor.fetchall():
            print(f"  {col_name:<40} {col_type}")
        print(f"{'─'*50}\n")
        
        cursor.close()
        conn.close()
        return True
        
    except psycopg2.OperationalError as e:
        print(f"❌ Database connection error: {e}")
        print(f"\nTroubleshooting:")
        print(f"  1. Is PostgreSQL running? (check Services)")
        print(f"  2. Is database 'lead_engagement_system' created?")
        print(f"  3. Is user 'postgres' correct?")
        print(f"  4. Update password in this script if needed")
        return False
        
    except psycopg2.ProgrammingError as e:
        print(f"❌ SQL execution error: {e}")
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False


if __name__ == "__main__":
    # Run migration
    success = run_migration("db/migration1.sql")
    sys.exit(0 if success else 1)
