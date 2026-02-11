from sqlmodel import create_engine, text
from app.core.config import settings
import os

db_path = os.path.join(os.getcwd(), "data", "sql_app.db")
sqlite_url = f"sqlite:///{db_path}"
engine = create_engine(sqlite_url)

def migrate():
    with engine.connect() as conn:
        print("Checking for 'status' column in 'document' table...")
        try:
            conn.execute(text("SELECT status FROM document LIMIT 1"))
            print("'status' column already exists.")
        except Exception:
            print("Adding 'status' column...")
            conn.execute(text("ALTER TABLE document ADD COLUMN status VARCHAR DEFAULT 'completed'"))
            conn.commit()
            print("Added 'status' column.")

        print("Checking for 'error_message' column in 'document' table...")
        try:
            conn.execute(text("SELECT error_message FROM document LIMIT 1"))
            print("'error_message' column already exists.")
        except Exception:
            print("Adding 'error_message' column...")
            conn.execute(text("ALTER TABLE document ADD COLUMN error_message VARCHAR"))
            conn.commit()
            print("Added 'error_message' column.")

if __name__ == "__main__":
    migrate()
