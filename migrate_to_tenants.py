import sys
import os

# Add the project root to sys.path to allow importing app modules
sys.path.append(os.getcwd())

from sqlmodel import Session, select, text
from app.core import database
from app.models.models import User, Document, DocumentChunk, ChatSession, ChatMessage, Note
from app.core.schema_manager import create_user_schema
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("migration")

def migrate_all():
    database.create_db_engine()
    
    with Session(database.engine) as session:
        # 1. Fetch all users
        users = session.exec(select(User)).all()
        logger.info(f"Found {len(users)} users to migrate.")
        
        for user in users:
            logger.info(f"Migrating user {user.id} ({user.email})...")
            
            # 2. Create schema and tables
            create_user_schema(user.id)
            
            schema_name = f"user_{user.id}"
            
            # 3. Move Documents and their Chunks
            # We use raw SQL to handle the cross-schema move efficiently
            try:
                # Move Documents
                session.execute(text(f"""
                    INSERT INTO {schema_name}.document 
                    SELECT * FROM public.document 
                    WHERE owner_id = :uid
                    ON CONFLICT DO NOTHING
                """), {"uid": user.id})
                
                # Move Chunks (joined by doc_id)
                session.execute(text(f"""
                    INSERT INTO {schema_name}.documentchunk 
                    SELECT dc.* FROM public.documentchunk dc
                    JOIN public.document d ON dc.document_id = d.id
                    WHERE d.owner_id = :uid
                    ON CONFLICT DO NOTHING
                """), {"uid": user.id})
                
                # Move ChatSessions
                session.execute(text(f"""
                    INSERT INTO {schema_name}.chatsession 
                    SELECT * FROM public.chatsession 
                    WHERE owner_id = :uid
                    ON CONFLICT DO NOTHING
                """), {"uid": user.id})
                
                # Move ChatMessages
                session.execute(text(f"""
                    INSERT INTO {schema_name}.chatmessage 
                    SELECT cm.* FROM public.chatmessage cm
                    JOIN public.chatsession cs ON cm.session_id = cs.id
                    WHERE cs.owner_id = :uid
                    ON CONFLICT DO NOTHING
                """), {"uid": user.id})
                
                # Move Notes
                session.execute(text(f"""
                    INSERT INTO {schema_name}.note 
                    SELECT * FROM public.note 
                    WHERE owner_id = :uid
                    ON CONFLICT DO NOTHING
                """), {"uid": user.id})
                
                session.commit()
                logger.info(f"Successfully migrated data for user {user.id} to schema {schema_name}")
                
            except Exception as e:
                logger.error(f"Failed to migrate data for user {user.id}: {e}")
                session.rollback()
                continue
                
        # 4. Cleanup Public Schema (Delete moved records)
        logger.info("Starting cleanup of public schema...")
        try:
            # We delete in reverse order of dependencies
            session.execute(text("DELETE FROM public.documentchunk WHERE document_id IN (SELECT id FROM public.document WHERE owner_id IS NOT NULL)"))
            session.execute(text("DELETE FROM public.document WHERE owner_id IS NOT NULL"))
            session.execute(text("DELETE FROM public.chatmessage WHERE session_id IN (SELECT id FROM public.chatsession WHERE owner_id IS NOT NULL)"))
            session.execute(text("DELETE FROM public.chatsession WHERE owner_id IS NOT NULL"))
            session.execute(text("DELETE FROM public.note WHERE owner_id IS NOT NULL"))
            
            session.commit()
            logger.info("Public schema cleanup complete.")
        except Exception as e:
            logger.error(f"Failed to cleanup public schema: {e}")
            session.rollback()

if __name__ == "__main__":
    migrate_all()
