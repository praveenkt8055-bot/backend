"""
ONE-TIME MIGRATION ENDPOINT - Add to main.py temporarily
Run this ONCE to reset user schemas, then remove the endpoint

Add this to your main.py and deploy to Railway, then call:
GET https://your-app.railway.app/api/admin/reset-schemas?secret=RESET_NOW_2025
"""

from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from app.core.database import engine, create_db_engine
import logging

logger = logging.getLogger(__name__)

@app.get("/admin/reset-schemas")
def reset_schemas_migration(secret: str):
    """
    ONE-TIME MIGRATION: Drop all user schemas and let them recreate on next login
    
    WARNING: This deletes all user data!
    Call with: GET /admin/reset-schemas?secret=RESET_NOW_2025
    """
    if secret != "RESET_NOW_2025":
        raise HTTPException(403, "Invalid secret")
    
    if engine is None:
        create_db_engine()
    
    try:
        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            
            # Find all user schemas
            result = conn.execute(text("""
                SELECT schema_name 
                FROM information_schema.schemata 
                WHERE schema_name LIKE 'user_%'
                ORDER BY schema_name
            """))
            
            schemas = [row[0] for row in result.fetchall()]
            logger.info(f"Found {len(schemas)} user schemas to drop: {schemas}")
            
            # Drop each schema
            dropped = []
            for schema_name in schemas:
                try:
                    conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
                    dropped.append(schema_name)
                    logger.info(f"Dropped schema: {schema_name}")
                except Exception as e:
                    logger.error(f"Failed to drop {schema_name}: {e}")
            
            return {
                "status": "success",
                "message": f"Dropped {len(dropped)} user schemas",
                "dropped_schemas": dropped,
                "next_steps": "Users will recreate schemas on next login with correct table structure"
            }
            
    except Exception as e:
        logger.error(f"Schema reset migration failed: {e}")
        raise HTTPException(500, str(e))
