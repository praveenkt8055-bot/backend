import requests
import sys
import os
import time
from datetime import datetime

# Configuration
BASE_URL = "http://127.0.0.1:8000/api"
TIMESTAMP = int(time.time())
EMAIL = f"verify_{TIMESTAMP}@example.com"
PASSWORD = "testpassword123"
NAME = "Verification User"

def print_step(step_name):
    print(f"\n{'='*50}")
    print(f"TESTING: {step_name}")
    print(f"{'='*50}")

def run_verification():
    session = requests.Session()
    
    # 1. Register & Login
    print_step("Authentication (Register & Login)")
    try:
        # Register
        reg_payload = {"email": EMAIL, "password": PASSWORD, "name": NAME}
        reg_res = session.post(f"{BASE_URL}/auth/register", json=reg_payload)
        
        # If user already exists (unlikely given timestamp), try login
        if reg_res.status_code != 200 and reg_res.status_code != 201:
            print(f"Registration note: {reg_res.text}")
        
        # Login
        login_payload = {"username": EMAIL, "password": PASSWORD} # OAuth2PasswordRequestForm usually expects 'username'
        login_res = session.post(f"{BASE_URL}/auth/token", data=login_payload)
        
        if login_res.status_code != 200:
            print(f"❌ Login Failed: {login_res.text}")
            return False
            
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        session.headers.update(headers)
        print("✅ Login Successful")
        
    except Exception as e:
        print(f"❌ Auth Exception: {e}")
        return False

    # 2. Test Document Upload
    print_step("Document Upload & Persistence")
    try:
        # Create a dummy file
        files = {'file': ('test_doc.txt', b'This is a test document content for verification.', 'text/plain')}
        upload_res = session.post(f"{BASE_URL}/docs/upload", files=files)
        
        if upload_res.status_code != 200:
            print(f"❌ Upload Failed: {upload_res.text}")
            return False
        
        # Verify it appears in list
        list_res = session.get(f"{BASE_URL}/docs/list")
        docs = list_res.json()
        
        found = any(d['filename'] == 'test_doc.txt' for d in docs)
        if found:
            print(f"✅ Document 'test_doc.txt' found in list. Total docs: {len(docs)}")
        else:
            print(f"❌ Document NOT found in list. Response: {docs}")
            return False
            
    except Exception as e:
        print(f"❌ Upload Exception: {e}")
        return False

    # 3. Test Chat History
    print_step("Chat Session & History Persistence")
    try:
        # Ask a question to start a session
        # Note: Depending on backend, this might need a 'session_id' or creates one.
        # Based on previous review, /chat/ask creates a session if not provided.
        chat_payload = {
            "query": "What is in the test document?",
            "model": "auto",
            "history": []
        }
        chat_res = session.post(f"{BASE_URL}/chat/ask", json=chat_payload)
        
        if chat_res.status_code != 200:
            print(f"❌ Chat Request Failed: {chat_res.text}")
            return False
            
        chat_data = chat_res.json()
        session_id = chat_data.get('session_id')
        print(f"   Created Chat Session ID: {session_id}")
        
        # Verify it appears in history
        history_res = session.get(f"{BASE_URL}/memory/history")
        history = history_res.json()
        
        # Check if our session_id is in the list of sessions
        # The history endpoint returns specific chat messages for a session OR a list of sessions?
        # Let's check the endpoint signature from previous reviews. 
        # SourcePanel.jsx calls '/memory/history' and expects a list of chats.
        
        found_session = any(str(h['id']) == str(session_id) for h in history)
        
        if found_session:
            print(f"✅ Chat Session {session_id} found in history list.")
        else:
            print(f"❌ Chat Session {session_id} NOT found in history. Response: {history}")
            return False
            
    except Exception as e:
        print(f"❌ Chat Exception: {e}")
        return False

    # 4. Test Notes Persistence
    print_step("Notes Creation & Persistence")
    try:
        note_title = f"Test Note {TIMESTAMP}"
        note_content = "This is a verification note."
        
        note_payload = {"title": note_title, "content": note_content}
        create_res = session.post(f"{BASE_URL}/memory/notes", json=note_payload)
        
        if create_res.status_code != 200:
            print(f"❌ Note Creation Failed: {create_res.text}")
            return False
            
        # Verify list
        notes_res = session.get(f"{BASE_URL}/memory/notes")
        notes = notes_res.json()
        
        found_note = any(n['title'] == note_title for n in notes)
        
        if found_note:
            print(f"✅ Note '{note_title}' found in list.")
        else:
            print(f"❌ Note '{note_title}' NOT found in list. Response: {notes}")
            return False
            
    except Exception as e:
        print(f"❌ Notes Exception: {e}")
        return False

    # 5. Test Study Tool "Save to Notes" (Simulated)
    print_step("Study Tools 'Save to Notes' Simulation")
    try:
        # Simulate generating a quiz (we skip the generation and just save the "result" to notes)
        quiz_title = f"Quiz Result {TIMESTAMP}"
        quiz_content = "Q1: Test? A: Yes."
        
        save_res = session.post(f"{BASE_URL}/memory/notes", json={"title": quiz_title, "content": quiz_content})
        
        if save_res.status_code != 200:
             print(f"❌ Save Study Tool Failed: {save_res.text}")
             return False
             
        # Verify
        notes_res_2 = session.get(f"{BASE_URL}/memory/notes")
        notes_2 = notes_res_2.json()
        
        found_quiz = any(n['title'] == quiz_title for n in notes_2)
        
        if found_quiz:
            print(f"✅ Study Tool Saved Note '{quiz_title}' found.")
        else:
            print(f"❌ Study Tool Saved Note '{quiz_title}' NOT found.")
            return False

    except Exception as e:
        print(f"❌ Study Tool Exception: {e}")
        return False

    print("\n" + "="*50)
    print("🎉 ALL SYSTEMS GO: Persistence Verified!")
    print("="*50)
    return True

if __name__ == "__main__":
    if not run_verification():
        sys.exit(1)
