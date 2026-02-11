"""
SCHEMA FIX SCRIPT - Recreate all user schemas with correct table structure

This will:
1. Drop all existing user_* schemas (WARNING: deletes all user data)
2. Recreate schemas with correct table definitions
3. Trigger schema recreation on next login

ONLY run this if you're okay losing existing test data!
"""
import os
import sys
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    print("❌ DATABASE_URL not found")
    exit(1)

print("="*70)
print("⚠️  WARNING: This will DELETE ALL USER DATA in user schemas!")
print("="*70)
print("\nAuto-proceeding with schema reset...\n")

engine = create_engine(DATABASE_URL)

try:
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        
        # 1. Find all user schemas
        print("\n1. Finding user schemas...")
        result = conn.execute(text("""
            SELECT schema_name 
            FROM information_schema.schemata 
            WHERE schema_name LIKE 'user_%'
            ORDER BY schema_name
        """))
        
        schemas = [row[0] for row in result.fetchall()]
        print(f"   Found {len(schemas)} user schemas: {schemas}")
        
        # 2. Drop each schema
        for schema_name in schemas:
            print(f"\n2. Dropping schema: {schema_name}")
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
            print(f"   ✅ Dropped {schema_name}")
        
        print("\n" + "="*70)
        print("✅ ALL USER SCHEMAS DROPPED")
        print("="*70)
        print("\n📝 Next steps:")
        print("1. Users will need to log in again")
        print("2. Schema will auto-recreate with correct table structure")
        print("3. Users can start uploading documents fresh")
        
except Exception as e:
    print(f"\n❌ Error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
