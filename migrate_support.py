from sqlmodel import create_engine, text
import os

db_path = os.path.join(os.getcwd(), "data", "sql_app.db")
sqlite_url = f"sqlite:///{db_path}"
engine = create_engine(sqlite_url)

def migrate():
    with engine.connect() as conn:
        print("Checking for 'supportticket' table...")
        try:
            conn.execute(text("SELECT * FROM supportticket LIMIT 1"))
            print("'supportticket' table already exists.")
        except Exception:
            print("Creating 'supportticket' table...")
            conn.execute(text("""
                CREATE TABLE supportticket (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    message VARCHAR NOT NULL,
                    created_at FLOAT NOT NULL,
                    status VARCHAR NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES user(id)
                )
            """))
            conn.commit()
            print("Created 'supportticket' table.")

if __name__ == "__main__":
    migrate()
