"""
Database Initialization Script

This script creates all tables in the PostgreSQL database.
Run this once to initialize the database schema.

Usage:
    python db/init_db.py
"""

from sqlalchemy import text
from db.database import Base, engine, SessionLocal

# Import all models to register them with Base
from db import models  # noqa: F401

print("🔧 Initializing database...")
print("=" * 80)

# Create all tables
try:
    print("📊 Creating tables based on SQLAlchemy models...")
    Base.metadata.create_all(bind=engine)
    print("✅ All tables created successfully!")
    print("=" * 80)
    
    # Test connection
    db = SessionLocal()
    try:
        print("\n🧪 Testing database connection...")
        # Try a simple query
        result = db.execute(text("SELECT 1"))
        print("✅ Database connection successful!")
        print("=" * 80)
    finally:
        db.close()
    
    print("\n📋 Tables created:")
    print("\n✨ Database initialization complete!")
    print("\nYou can now use the application!")
    
except Exception as e:
    print(f"❌ ERROR: {str(e)}")
    print("\nTroubleshooting:")
    print("1. Check DATABASE_URL in config.config")
    print("2. Verify PostgreSQL is running")
    print("3. Verify credentials are correct")
    import traceback
    traceback.print_exc()
    exit(1)
