from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, BackgroundTasks
from sqlmodel import Session, select, text
from app.core.database import get_session
from app.models.models import Document, User, DocumentChunk
from app.api.auth import get_current_user, get_current_tenant_session
from app.services.ingestion import IngestionService
from app.services.vector_store import vector_store
from app.core.config import settings

router = APIRouter()

def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap
    return chunks
from app.api.auth import get_current_user

@router.post("/upload")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_current_tenant_session),
    user: User = Depends(get_current_user)
):
    # 1. Save file
    file_path = await IngestionService.save_upload(file)
    
    # 2. Create Document entry (Structural Isolation: Automatically in user schema)
    ext = file.filename.split('.')[-1].lower()
    doc = Document(
        title=file.filename, 
        filename=file.filename, 
        file_type=ext, 
        content="", 
        status="pending",
        owner_id=user.id
    )
    print(f"📝 UPLOAD: Creating document: {doc.title}, owner_id={user.id}")
    db.add(doc)
    print(f"📝 UPLOAD: Document added to session")
    db.flush()  # Force write to database before commit
    print(f"📝 UPLOAD: Session flushed, doc.id={doc.id if doc.id else 'None'}")
    db.commit()
    print(f"📝 UPLOAD: Commit executed, doc.id={doc.id}")
    
    # CRITICAL: Force connection-level commit BEFORE background task
    # Otherwise background task starts before connection commit completes
    db.connection().commit()
    print(f"📝 UPLOAD: Connection committed")
    
    db.refresh(doc)
    print(f"📝 UPLOAD: Document refreshed, final doc.id={doc.id}, status={doc.status}")
    
    # 3. Trigger background processing (Pass user_id for schema scoping)
    background_tasks.add_task(process_document_background, user.id, doc.id, file_path, ext)
    
    print(f"✅ UPLOAD COMPLETE: doc_id={doc.id}, status={doc.status}")
    return {"status": "queued", "doc_id": doc.id, "message": "Upload started"}

def process_document_background(user_id: int, doc_id: int, file_path: str, ext: str):
    try:
        print(f"🔄 BACKGROUND TASK STARTED: user={user_id}, doc={doc_id}, file={file_path}")
        from app.core.database import engine
        from sqlalchemy import text
        from sqlmodel import Session
        
        # Use direct connection without schema context
        connection = engine.connect()
        
        try:
            # Use schema-qualified query instead of SET search_path
            # This is PgBouncer-safe and doesn't rely on session variables
            query = text(f"""
                SELECT id, title, filename, file_type, content, status, owner_id, created_at, error_message, file_size
                FROM "user_{user_id}".document 
                WHERE id = :doc_id
            """)
            
            result = connection.execute(query, {"doc_id": doc_id}).fetchone()
            
            if not result:
                print(f"❌ Document {doc_id} not found in user_{user_id} schema")
                return
                
            print(f"✅ Found document: {result.title}")
            
            # Update to processing using schema-qualified UPDATE
            update_query = text(f"""
                UPDATE "user_{user_id}".document 
                SET status = 'processing'
                WHERE id = :doc_id
            """)
            connection.execute(update_query, {"doc_id": doc_id})
            connection.commit()
            print(f"📝 Status updated to processing")
            
            # Parse file
            content = IngestionService.parse_file(file_path, ext)
            
            # Update content using schema-qualified UPDATE
            update_content_query = text(f"""
                UPDATE "user_{user_id}".document 
                SET content = :content
                WHERE id = :doc_id
            """)
            connection.execute(update_content_query, {"content": content, "doc_id": doc_id})
            connection.commit()
            
            # Chunk and Embed (Isolated Vector Store)
            from app.core.config import settings
            from app.services.vector_store import vector_store
            
            chunks = chunk_text(content, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP)
            docs_to_embed = [{'text': c, 'metadata': {'doc_id': doc_id, 'title': result.title}} for c in chunks]
            vector_store.add_documents(docs_to_embed, user_id=user_id, document_id=doc_id)
            
            # Mark as completed using schema-qualified UPDATE
            complete_query = text(f"""
                UPDATE "user_{user_id}".document 
                SET status = 'completed'
                WHERE id = :doc_id
            """)
            connection.execute(complete_query, {"doc_id": doc_id})
            connection.commit()
            
            print(f"✅ BACKGROUND: Processing completed for doc {doc_id}")
            
        except Exception as e:
            print(f"❌ BACKGROUND: Processing failed: {e}")
            import traceback
            traceback.print_exc()
            
            # Try to mark as failed using schema-qualified UPDATE
            try:
                fail_query = text(f"""
                    UPDATE "user_{user_id}".document 
                    SET status = 'failed', error_message = :error_msg
                    WHERE id = :doc_id
                """)
                connection.execute(fail_query, {"error_msg": str(e), "doc_id": doc_id})
                connection.commit()
            except:
                pass
        finally:
            connection.close()
    except Exception as outer_e:
        print(f"💥 BACKGROUND TASK CRASHED ON STARTUP: {outer_e}")
        import traceback
        traceback.print_exc()

@router.post("/ingest_url")
async def ingest_url(url: str = Form(...), db: Session = Depends(get_current_tenant_session), user: User = Depends(get_current_user)):
    try:
        content = IngestionService.parse_url(url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
        
    doc = Document(title=url, filename=url, file_type="url", content=content)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    
    chunks = chunk_text(content, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP)
    docs_to_embed = [{'text': c, 'metadata': {'doc_id': doc.id, 'title': doc.title}} for c in chunks]
    vector_store.add_documents(docs_to_embed, user_id=user.id, document_id=doc.id)
    
    return {"status": "ok", "doc_id": doc.id, "chunks": len(chunks)}

@router.get("/list")
def list_docs(db: Session = Depends(get_current_tenant_session), user: User = Depends(get_current_user)):
    # Automatic schema-level isolation + Explicit Owner Check
    docs = db.exec(select(Document).where(Document.owner_id == user.id)).all()
    return docs

@router.delete("/{doc_id}")
def delete_doc(doc_id: int, db: Session = Depends(get_current_tenant_session), user: User = Depends(get_current_user)):
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    
    # 1. Delete DB record (CASCADE handles chunks in SQL)
    # The DocumentChunk has a foreign key to Document. 
    # If using structural isolation, DocumentChunk is in the same schema.
    db.delete(doc)
    db.commit()
    
    # Force connection commit for instant deletion
    db.connection().commit()
    
    # 2. Delete physical storage if exists
    try:
        file_path = os.path.join(settings.UPLOAD_DIR, doc.filename)
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception as e:
        print(f"Error deleting file: {e}")
        
    # 3. Delete from Vector Store (Isolated by user_id)
    try:
        vector_store.delete_by_document_id(user.id, doc_id)
    except Exception as e:
        print(f"Error deleting vector embeddings: {e}")
    
    return {"message": "Document deleted successfully"}

@router.delete("/clear")
def clear_docs(db: Session = Depends(get_current_tenant_session), user: User = Depends(get_current_user)):
    # Structural Clear: Simple and Absolute
    db.exec(text("TRUNCATE TABLE document CASCADE")) # Truncate everything in this schema's document table
    db.commit()
    
    # Reset user's vector index
    import shutil
    user_vec_dir = vector_store._get_user_index_dir(user.id)
    if os.path.exists(user_vec_dir):
        shutil.rmtree(user_vec_dir)
    
    return {"status": "cleared"}
    
from fastapi.responses import FileResponse
import os

@router.get("/content/{doc_id}")
def get_document_content(doc_id: int, db: Session = Depends(get_current_tenant_session), user: User = Depends(get_current_user)):
    # Document is already isolated by schema
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
        
    file_path = os.path.join(settings.UPLOAD_DIR, doc.filename)
    if not os.path.exists(file_path):
        # Fallback to serving extracted text content (crucial for Railway ephemeral fs)
        from fastapi.responses import Response
        if not doc.content:
             return Response(content="File missing and no extracted content available.", media_type="text/plain")
        return Response(content=doc.content, media_type="text/plain")
        
    return FileResponse(file_path, filename=doc.filename)
