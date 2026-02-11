from sqlmodel import Session, select, create_engine
from app.models.models import User
from app.core.config import settings

# Setup DB connection
sqlite_url = f"sqlite:///{settings.SQLITE_DB_PATH}"
engine = create_engine(sqlite_url)

def check_user_profile():
    with Session(engine) as session:
        # Get the first user (assuming user_1 based on filenames)
        statement = select(User).where(User.id == 1)
        user = session.exec(statement).first()
        
        if user:
            print(f"User ID: {user.id}")
            print(f"Email: {user.email}")
            print(f"Picture Field: {user.picture}")
            
            # Check if it's a static path
            if user.picture and user.picture.startswith("/static"):
                import requests
                url = f"http://127.0.0.1:8000{user.picture}"
                try:
                    r = requests.head(url)
                    print(f"URL Check [{url}]: {r.status_code}")
                except Exception as e:
                    print(f"URL Check Status: Failed to connect ({e})")
        else:
            print("User ID 1 not found.")

if __name__ == "__main__":
    check_user_profile()
