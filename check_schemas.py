"""
Diagnostic script - Check if user schemas exist in PostgreSQL Railway database
"""
import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    print("❌ DATABASE_URL not found")
    exit(1)

engine = create_engine(DATABASE_URL)

print("="*60)
print("DATABASE SCHEMA DIAGNOSTIC")
print("="*60)

with engine.connect() as conn:
    # 1. List all schemas
    print("\n1. ALL SCHEMAS IN DATABASE:")
    result = conn.execute(text("""
        SELECT schema_name 
        FROM information_schema.schemata 
        WHERE schema_name NOT LIKE 'pg_%' 
        AND schema_name != 'information_schema'
        ORDER BY schema_name
    """))
    schemas = result.fetchall()
    for row in schemas:
        print(f"   - {row[0]}")
    
    # 2. List tables in public schema
    print("\n2. TABLES IN PUBLIC SCHEMA:")
    result = conn.execute(text("""
        SELECT tablename 
        FROM pg_tables 
        WHERE schemaname = 'public'
        ORDER BY tablename
    """))
    tables = result.fetchall()
    for row in tables:
        print(f"   - {row[0]}")
    
    # 3. Count users
    print("\n3. USERS IN DATABASE:")
    try:
        result = conn.execute(text("SELECT id, email FROM public.user ORDER BY id"))
        users = result.fetchall()
        print(f"   Total users: {len(users)}")
        for user_id, email in users:
            print(f"   - ID: {user_id}, Email: {email}")
            
            # Check if schema exists for this user
            schema_name = f"user_{user_id}"
            result_schema = conn.execute(text(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = :schema"
            ), {"schema": schema_name})
            
            if result_schema.fetchone():
                print(f"     ✅ Schema '{schema_name}' EXISTS")
                
                # Count tables in user schema
                result_tables = conn.execute(text(f"""
                    SELECT tablename 
                    FROM pg_tables 
                    WHERE schemaname = :schema
                """), {"schema": schema_name})
                user_tables = result_tables.fetchall()
                print(f"     ✅ Tables: {[t[0] for t in user_tables]}")
            else:
                print(f"     ❌ Schema '{schema_name}' MISSING!")
    except Exception as e:
        print(f"   ❌ Error checking users: {e}")

print("\n" + "="*60)
print("DIAGNOSTIC COMPLETE")
print("="*60)
