from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.services.vector_store import vector_store
from app.services.chat_service import chat_service
from typing import List, Optional
from app.models.models import User, ChatSession, ChatMessage
from app.api.auth import get_current_user, get_current_tenant_session
from sqlmodel import Session, select, desc
import json
import logging

router = APIRouter()
logger = logging.getLogger(__name__)

class ChatRequest(BaseModel):
    query: str
    top_k: int = 5
    history: List[dict] = []
    session_id: Optional[int] = None
    model: str = "auto"  # 'auto', 'gemini', 'openai', 'groq', 'huggingface'


    
@router.post("/ask")
async def ask(

    req: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_current_tenant_session)
):
    try:
        # 1. Reformulate query if history exists
        search_query = req.query
        if req.history:
            search_query = await chat_service.reformulate_query(req.query, req.history)
            logger.debug(f"Reformulated query: {search_query}")

        # 2. Retrieve context (ROOT-CAUSE ISOLATION)
        # This method ONLY fetches this specific user's documents from SQL
        results = vector_store.search(search_query, user_id=user.id, k=req.top_k)
        
        sources = []
        if results:
            # Format sources for frontend (Backend Authority)
            seen_titles = set()
            for r in results:
                title = r['metadata']['title']
                if title not in seen_titles:
                    seen_titles.add(title)
                    sources.append({
                        'title': title, 
                        'text': r['text'][:200] + '...',  # Truncate for display
                        'score': r['score'],
                        'doc_id': r['metadata'].get('doc_id')
                    })
        
        # If no results found, sources will be General Knowledge
        if not sources:
            sources = [{"title": "General knowledge", "text": "Answered using general knowledge as no user documents matched.", "score": 1.0}]

        # 3. Generate Answer (LLM receives verified context only)
        answer = await chat_service.generate_response(req.query, results or [], req.history, req.model)
        
        # 5. Save to History
        session = None
        if req.session_id:
            session = db.get(ChatSession, req.session_id)
            if not session:
                # Invalid session for this schema, create new
                session = ChatSession(title=req.query[:30] + "...", owner_id=user.id)
                db.add(session)
                db.flush()
                db.commit()
                db.refresh(session)
        else:
            # New conversation
            session = ChatSession(title=req.query[:30] + "...", owner_id=user.id)
            db.add(session)
            db.flush()
            db.commit()
            db.refresh(session)
        
        # Save User Message
        user_msg = ChatMessage(role='user', content=req.query, session_id=session.id)
        db.add(user_msg)
        
        # Save AI Message
        import json
        ai_msg = ChatMessage(
            role='assistant', 
            content=answer, 
            session_id=session.id,
            sources=json.dumps(sources)
        )
        db.add(ai_msg)
        
        db.flush()
        db.commit()
        
        return {
            "answer": answer,
            "sources": sources,
            "session_id": session.id
        }
    except Exception as e:
        logger.exception("Error in /ask")
        raise HTTPException(status_code=500, detail="Internal server error")

class ToolRequest(BaseModel):
    source_ids: List[int] = [] # Optional, if empty use all
    topic: Optional[str] = None

@router.post("/summarize")
async def summarize(req: ToolRequest, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    # Retrieve only verified context (Structural)
    results = vector_store.search("summary", user_id=user.id, k=15)
    
    if not results:
         return {"content": "You have no uploaded sources to summarize or no relevant content was found."}

    prompt = "Provide a comprehensive summary of the provided sources. Focus on the main arguments, key findings, and conclusions."
    summary = await chat_service.generate_response(prompt, results, [])
    return {"content": summary}

@router.post("/explain")
async def explain(req: ToolRequest, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    if not req.topic:
        return {"content": "Please provide a topic to explain."}
        
    results = vector_store.search(req.topic, user_id=user.id, k=8)
    
    if not results:
        return {"content": f"I can explain '{req.topic}' using general knowledge, but you have no documents uploaded to use as a primary source."}

    prompt = f"Explain the concept of '{req.topic}' in simple terms based on the provided sources. Use analogies if helpful."
    explanation = await chat_service.generate_response(prompt, results, [])
    return {"content": explanation}

@router.post("/flashcards")
async def generate_flashcards(req: ToolRequest, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    """Generate flashcards from sources"""
    topic = req.topic or "all topics"
    
    results = vector_store.search(topic, user_id=user.id, k=10)
    
    if not results:
        return {"flashcards": [], "content": "No documents found or no relevant content matched. Please upload sources to generate flashcards."}
    
    prompt = f"""Generate flashcards from the provided sources about '{topic}'.

Return EXACTLY this JSON format (no other text):
{{
    "flashcards": [
        {{"front": "Question here", "back": "Answer here"}},
        {{"front": "Question here", "back": "Answer here"}}
    ]
}}

Generate 8-12 high-quality flashcards covering key concepts, definitions, and important facts.
Make questions clear and answers concise but complete."""

    response = await chat_service.generate_response(prompt, results, [])
    
    # Try to parse JSON from response
    try:
        import json
        import re
        # Extract JSON from response
        json_match = re.search(r'\{[\s\S]*\}', response)
        if json_match:
            data = json.loads(json_match.group())
            return {"flashcards": data.get("flashcards", []), "content": response}
    except:
        pass
    
    return {"flashcards": [], "content": response}

@router.get("/sessions")
async def get_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    # Structural isolation ensures we only query the current user's schema
    sessions = db.exec(select(ChatSession).where(ChatSession.owner_id == user.id).order_by(desc(ChatSession.created_at))).all()
    return sessions

@router.get("/sessions/{session_id}/history")
async def get_history(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    # If it exists in this schema, it belongs to the user
    history = db.exec(select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.timestamp)).all()
    return history

@router.get("/models")
async def get_models():
    """Return list of available AI models"""
    return {"models": chat_service.get_available_models()}
