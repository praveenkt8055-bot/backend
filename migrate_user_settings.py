from sqlmodel import create_engine, text
from app.core.config import settings
import os

db_path = os.path.join(os.getcwd(), "data", "sql_app.db")
sqlite_url = f"sqlite:///{db_path}"
engine = create_engine(sqlite_url)

def migrate():
    with engine.connect() as conn:
        print("Checking for 'is_dark_mode' column in 'user' table...")
        try:
            conn.execute(text("SELECT is_dark_mode FROM user LIMIT 1"))
            print("'is_dark_mode' column already exists.")
        except Exception:
            print("Adding 'is_dark_mode' column...")
            conn.execute(text("ALTER TABLE user ADD COLUMN is_dark_mode BOOLEAN DEFAULT 0"))
            conn.commit()
            print("Added 'is_dark_mode' column.")

        print("Checking for 'receive_notifications' column in 'user' table...")
        try:
            conn.execute(text("SELECT receive_notifications FROM user LIMIT 1"))
            print("'receive_notifications' column already exists.")
        except Exception:
            print("Adding 'receive_notifications' column...")
            conn.execute(text("ALTER TABLE user ADD COLUMN receive_notifications BOOLEAN DEFAULT 1"))
            conn.commit()
            print("Added 'receive_notifications' column.")

if __name__ == "__main__":
    migrate()
