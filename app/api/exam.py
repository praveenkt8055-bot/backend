from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from app.services.chat_service import chat_service
from app.services.vector_store import vector_store
from app.models.models import User
from app.api.auth import get_current_user, get_current_tenant_session
from sqlmodel import Session

router = APIRouter()

class ExamRequest(BaseModel):
    topic: str
    difficulty: str = "medium" # easy, medium, hard
    type: str = "mcq" # mcq, short, long, concept_map
    count: int = 10

@router.post("/generate")
async def generate_exam(req: ExamRequest, user: User = Depends(get_current_user), db: Session = Depends(get_current_tenant_session)):
    # 1. Retrieve context (ROOT-CAUSE ISOLATION)
    # This method strictly queries only this user's data from PostgreSQL
    results = vector_store.search(req.topic, user_id=user.id, k=10)
    
    if not results:
        return {"error": "You have no uploaded documents or no relevant content was found for this topic."}
        
    # 2. Generate Quiz using Gemini
    prompt = f"""Generate a {req.difficulty} difficulty {req.type} exam with {req.count} questions about '{req.topic}'.
    
    Use the following context as the source material:
    """
    
    # Add context
    for r in results:
        prompt += f"\n- {r['text'][:500]}..."
        
    prompt += """
    
    Format the output as JSON with the following structure:
    {
        "questions": [
            {
                "id": 1,
                "question": "...",
                "options": ["a", "b", "c", "d"], (if mcq)
                "answer": "correct answer",
                "explanation": "..."
            }
        ]
    }
    Return ONLY the JSON string, no markdown formatting.
    """
    
    try:
        response = await chat_service.generate_response(prompt, [], [])
        import json
        
        # Clean up response
        clean_response = response.replace("```json", "").replace("```", "").strip()
        if not clean_response.startswith("{"):
             start = clean_response.find("{")
             end = clean_response.rfind("}") + 1
             if start != -1 and end != -1:
                 clean_response = clean_response[start:end]

        try:
            # Parse in backend to ensure validity
            exam_data = json.loads(clean_response)
            return {"exam": exam_data}
        except json.JSONDecodeError:
            # If strict parse fails, try to return as is but marked as error or raw
            print(f"JSON Parse Error. Raw: {clean_response}")
            # Try loosely finding the list
            return {"exam": clean_response, "parse_error": True}
    except Exception as e:
        print(f"Exam generation failed: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate exam: {str(e)}")
