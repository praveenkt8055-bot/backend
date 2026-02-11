from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from sqlmodel import Session, select, desc, text
from app.api.auth import get_current_user, get_current_tenant_session
from app.models.models import User, ChatSession, ChatMessage, Note
from datetime import datetime

router = APIRouter()

class NoteCreate(BaseModel):
    title: str
    content: str

class NoteResponse(BaseModel):
    id: int
    title: str
    content: str
    created_at: datetime

# Using a simple in-memory store for notes for now as per original design, 
# but linked to user. In a real app, this should be a DB table.
# For this upgrade, I'll add a Note model to models.py or just use a dict for now to save time
# given the complexity of migration. Let's stick to the requested "Memory" endpoints.

# Actually, let's use the DB properly.
# I need to add a Note model.

@router.get("/history")
def get_history(user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    # Structural Isolation: Automatically filtered by search_path AND owner_id
    statement = select(ChatSession).where(ChatSession.owner_id == user.id).order_by(ChatSession.created_at.desc())
    results = db.exec(statement).all()
    return results

@router.delete("/history")
def clear_history(user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    # Structural Clear: Absolute deletion within schema
    db.exec(text("TRUNCATE TABLE chatsession CASCADE"))
    db.commit()
    return {"status": "cleared"}

@router.delete("/history/{session_id}")
def delete_chat_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    session = db.get(ChatSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    db.delete(session) # CASCADE handles messages in the same schema
    db.commit()
    return {"status": "deleted"}

@router.get("/history/{session_id}")
def get_chat_details(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    session = db.get(ChatSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return session.messages # Sorted automatically by relationship if configured

@router.post("/save-conversation")
def save_conversation(title: str, messages: List[dict], user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    session = ChatSession(title=title, owner_id=user.id)
    db.add(session)
    db.commit()
    db.refresh(session)
    
    for msg in messages:
        db_msg = ChatMessage(
            role=msg['role'],
            content=msg['content'],
            session_id=session.id
        )
        db.add(db_msg)
    db.commit()
    return {"status": "saved", "id": session.id}

@router.get("/notes")
def get_notes(user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    notes = db.exec(select(Note).where(Note.owner_id == user.id)).all()
    return notes

@router.post("/notes")
def create_note(note: NoteCreate, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    new_note = Note(
        title=note.title,
        content=note.content,
        owner_id=user.id
    )
    db.add(new_note)
    db.flush()
    db.commit()
    db.refresh(new_note)
    return new_note

@router.delete("/notes/{note_id}")
def delete_note(note_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    note = db.get(Note, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    
    db.delete(note)
    db.commit()
    db.connection().commit()  # Instant deletion
    return {"status": "deleted"}
