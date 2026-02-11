import requests
import json

BASE_URL = "http://localhost:8000"

def test_flow():
    # 1. Register
    print("Registering...")
    try:
        res = requests.post(f"{BASE_URL}/api/auth/register", json={"username": "testuser2@example.com", "password": "password123"})
        if res.status_code == 400 and "already registered" in res.text:
            print("User already registered, logging in...")
            res = requests.post(f"{BASE_URL}/api/auth/login", json={"username": "testuser2@example.com", "password": "password123"})
        
        if res.status_code != 200:
            print(f"Auth failed: {res.status_code} {res.text}")
            return

        data = res.json()
        token = data['access_token']
        print(f"Got token: {token[:10]}...")
        
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Test Chat (Ask)
        print("Testing Chat...")
        chat_req = {"query": "Hello, how are you?", "history": []}
        res = requests.post(f"{BASE_URL}/api/chat/ask", json=chat_req, headers=headers)
        print(f"Chat Response: {res.status_code}")
        if res.status_code == 200:
            print(res.json())
        else:
            print(res.text)

        # 3. Test Upload (dummy text file)
        print("Testing Upload...")
        files = {'file': ('test.txt', 'This is a test document content.', 'text/plain')}
        res = requests.post(f"{BASE_URL}/api/docs/upload", files=files, headers=headers)
        print(f"Upload Response: {res.status_code}")
        if res.status_code == 200:
            print(res.json())
        else:
            print(res.text)

    except Exception as e:
        print(f"Exception: {e}")

if __name__ == "__main__":
    test_flow()
