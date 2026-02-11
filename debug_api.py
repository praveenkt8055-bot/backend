import jwt
import requests
import datetime

# Configuration matching backend
SECRET_KEY = "change-me-to-secure-secret-key-123"
ALGORITHM = "HS256"
API_URL = "http://127.0.0.1:8000/api/auth/me"

def forge_token(user_id=1, email="avatim715@gmail.com"):
    expire = datetime.datetime.utcnow() + datetime.timedelta(minutes=60)
    to_encode = {
        "sub": str(user_id),
        "email": email,
        "exp": expire,
        "aud": "mynotebook-479416", # Fallback audience if needed, but backend checks verify_token first.
        # Wait, get_current_user logic:
        # 1. verify_token(token) -> checks Firebase/Google
        # 2. Fallback decode? 
        # Let's look at auth.py again. It tries verify_token. If fails, it does fallback decode.
        # Fallback decode just needs 'email' and 'aud' maybe?
    }
    # Actually, the backend auth logic uses verify_token which calls Google.
    # UNLESS fallback is triggered.
    # Fallback checks if aud matches FIREBASE_PROJECT_ID.
    to_encode["aud"] = "mynotebook-479416"
    
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def test_api():
    # Note: The backend expects Firebase tokens primarily. 
    # But for our local user (which we registered manually or via JIT), 
    # we might need to simulate a token that passes the fallback check.
    # However, verify_token calls internet.
    # Let's see if we can trick the fallback.
    
    token = forge_token()
    print(f"Forged Token: {token[:20]}...")
    
    headers = {"Authorization": f"Bearer {token}"}
    try:
        response = requests.get(API_URL, headers=headers)
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.text}")
    except Exception as e:
        print(f"Request failed: {e}")

if __name__ == "__main__":
    test_api()
