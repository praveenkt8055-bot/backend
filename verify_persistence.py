import sys
import os
from dotenv import load_dotenv

# Add current dir to path to find 'app'
sys.path.append(os.getcwd())

# Load .env explicitly
load_dotenv()

from sqlalchemy import create_engine, text

def verify():
    database_url = os.getenv("DATABASE_URL")
    
    if not database_url:
        print("❌ DATABASE_URL is not set in environment or .env file!")
        # Try to find .env manually if not found
        if os.path.exists(".env"):
            print("Found .env file but dotenv might not have loaded it.")
        else:
            print("No .env file found in current directory.")
        return

    # Fix Railway postgres:// URL if needed
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    safe_url = database_url.split('@')[-1] if '@' in database_url else "..."
    print(f"Connecting to: ...{safe_url}") 
    
    try:
        engine = create_engine(database_url)
        
        with engine.connect() as conn:
            # 1. List Users
            print("\n--- USERS ---")
            try:
                result = conn.execute(text("SELECT id, email FROM public.user"))
                users = result.fetchall()
                for u in users:
                    print(f"User: {u.id} - {u.email}")
            except Exception as e:
                print(f"❌ Failed to list users (is the public schema set up?): {e}")
                return
                
            if not users:
                print("No users found.")
                return

            # Pick a user (e.g. the last one, likely the test user)
            target_user = users[-1]
            user_id = target_user.id
            print(f"\n--- Verifying Schema for User {user_id} ({target_user.email}) ---")

            # 2. Check Schema
            schema_name = f"user_{user_id}"
            exists = conn.execute(text(f"SELECT 1 FROM information_schema.schemata WHERE schema_name = '{schema_name}'")).fetchone()
            if not exists:
                 print(f"❌ Schema {schema_name} DOES NOT EXIST!")
                 return
            else:
                 print(f"✅ Schema {schema_name} exists.")

            # 3. SET search_path
            print(f"Running: SET search_path TO \"{schema_name}\", public")
            conn.execute(text(f'SET search_path TO "{schema_name}", public'))

            # 4. Check Tables
            print("\n--- DOCUMENTS ---")
            try:
                docs = conn.execute(text("SELECT id, title, owner_id FROM document")).fetchall()
                if not docs:
                    print("⚠️ No documents found.")
                for d in docs:
                    status = "✅" if d.owner_id == user_id else "❌ OWNER MISMATCH"
                    print(f"{status} Doc ID: {d.id}, Owner: {d.owner_id}, Title: {d.title}")
            except Exception as e:
                print(f"❌ Error querying documents: {e}")

            print("\n--- CHAT SESSIONS ---")
            try:
                chats = conn.execute(text("SELECT id, title, owner_id FROM chatsession")).fetchall()
                if not chats:
                    print("⚠️ No chat sessions found.")
                for c in chats:
                    status = "✅" if c.owner_id == user_id else "❌ OWNER MISMATCH"
                    print(f"{status} Chat ID: {c.id}, Owner: {c.owner_id}, Title: {c.title}")
            except Exception as e:
                 print(f"❌ Error querying chatsession: {e}")
                 
            print("\n--- CHAT MESSAGES (Sample) ---")
            try:
                msgs = conn.execute(text("SELECT id, session_id, role, content FROM chatmessage LIMIT 5")).fetchall()
                if not msgs:
                     print("⚠️ No messages found.")
                for m in msgs:
                    print(f"Msg ID: {m.id}, Session: {m.session_id}, Role: {m.role}")
            except Exception as e:
                print(f"❌ Error querying messages: {e}")

    except Exception as e:
        print(f"❌ Connection Failed: {e}")

if __name__ == "__main__":
    verify()
