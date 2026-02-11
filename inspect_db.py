from sqlmodel import Session, select, create_engine
from app.models.models import User, Document, ChatSession, Note
from app.core.config import settings
import os

# Force the path to be absolute based on where we think it is
# We are running this from backend/ directory usually
db_path = os.path.join(os.getcwd(), "data", "sql_app.db")
print(f"Checking DB at: {db_path}")

if not os.path.exists(db_path):
    print("ERROR: DB file not found at expected path!")
else:
    print(f"DB file found. Size: {os.path.getsize(db_path)} bytes")

sqlite_url = f"sqlite:///{db_path}"
engine = create_engine(sqlite_url)

with Session(engine) as session:
    users = session.exec(select(User)).all()
    print(f"\n--- Users ({len(users)}) ---")
    for u in users:
        print(f"ID: {u.id}, Email: {u.email}, Name: {u.full_name}")

    docs = session.exec(select(Document)).all()
    print(f"\n--- Documents ({len(docs)}) ---")
    for d in docs:
        print(f"ID: {d.id}, Title: {d.title}, Owner: {d.owner_id}")

    chats = session.exec(select(ChatSession)).all()
    print(f"\n--- Chat Sessions ({len(chats)}) ---")
    for c in chats:
        print(f"ID: {c.id}, Title: {c.title}, Owner: {c.owner_id}")
        
    notes = session.exec(select(Note)).all()
    print(f"\n--- Notes ({len(notes)}) ---")
    for n in notes:
        print(f"ID: {n.id}, Title: {n.title}, Owner: {n.owner_id}")
