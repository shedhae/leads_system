"""
Add email_replies table to existing database

This script only creates the email_replies table without affecting other tables.
Safe to run multiple times (will skip if table already exists).
"""

from sqlalchemy import text
from db.database import engine, SessionLocal
from db.models.email_reply import EmailReply
from db.database import Base

print("🔧 Adding email_replies table...")
print("=" * 80)

try:
    # Check if table already exists
    db = SessionLocal()
    try:
        result = db.execute(text("SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'email_replies')"))
        table_exists = result.scalar()
        
        if table_exists:
            print("⚠️  email_replies table already exists!")
            print("=" * 80)
        else:
            print("📊 Creating email_replies table...")
            # Create only the EmailReply table
            EmailReply.metadata.create_all(bind=engine)
            print("✅ email_replies table created successfully!")
            print("=" * 80)
            
            # Verify
            result = db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'email_replies'"))
            columns = result.fetchall()
            print("\n📋 Columns in email_replies table:")
            for col in columns:
                print(f"   - {col[0]}")
            print("=" * 80)
    finally:
        db.close()
    
    print("\n✨ Done! email_replies table is ready to use!")
    
except Exception as e:
    print(f"❌ ERROR: {str(e)}")
    import traceback
    traceback.print_exc()
    exit(1)
