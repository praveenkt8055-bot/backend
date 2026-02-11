import sys
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Add current dir to path to find 'app'
sys.path.append(os.getcwd())
load_dotenv()

def verify_write():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        print("❌ DATABASE_URL missing")
        return

    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    print(f"Connecting to DB...") 
    
    try:
        engine = create_engine(database_url)
        with engine.connect() as conn:
            # 1. Identify User
            result = conn.execute(text("SELECT id, email FROM public.user ORDER BY id DESC LIMIT 1"))
            user = result.fetchone()
            if not user:
                print("❌ No users found in public.user")
                return
            
            user_id = user.id
            email = user.email
            schema_name = f"user_{user_id}"
            print(f"Testing for User ID: {user_id} ({email}) | Schema: {schema_name}")

            # 2. Set Path
            conn.execute(text(f'SET search_path TO "{schema_name}", public'))
            conn.commit()

            # 3. TEST WRITE: Insert Dummy Document
            print("Attempting INSERT into document table...")
            try:
                insert_query = text("""
                    INSERT INTO document (title, filename, file_type, content, owner_id, status) 
                    VALUES (:title, :fname, 'test', 'debug_content', :uid, 'completed')
                    RETURNING id
                """)
                result = conn.execute(insert_query, {
                    "title": "DEBUG_TEST_DOC",
                    "fname": "debug.txt",
                    "uid": user_id
                })
                doc_id = result.scalar()
                conn.commit()
                print(f"✅ INSERT SUCCESS! Document ID: {doc_id}")
            except Exception as e:
                print(f"❌ INSERT FAILED: {e}")
                return

            # 4. TEST READ: Verify it exists
            print("Attempting READ verification...")
            doc = conn.execute(text(f"SELECT id, title, owner_id FROM document WHERE id = {doc_id}")).fetchone()
            if doc:
                print(f"✅ READ SUCCESS! Found doc: {doc.title}, Owner: {doc.owner_id}")
            else:
                print("❌ READ FAILED! Inserted document NOT found immediately after commit.")

            # 5. TEST DELETE: Cleanup
            print("Attempting DELETE cleanup...")
            conn.execute(text(f"DELETE FROM document WHERE id = {doc_id}"))
            conn.commit()
            print("✅ DELETE SUCCESS!")

    except Exception as e:
        print(f"❌ Critical Error: {e}")

if __name__ == "__main__":
    verify_write()
