"""
Schema Manager - Production-ready PostgreSQL multi-tenant schema handling.

Key Design Decisions:
1. CREATE SCHEMA uses AUTOCOMMIT (DDL should never be transactional in PostgreSQL)
2. Schema existence is verified before table creation
3. Tables created in separate session AFTER schema confirmed
4. Schema creation runs only once per user (idempotent)
5. Proper quoting for PostgreSQL identifiers
"""
import logging
from sqlmodel import Session, text
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from app.core import database

logger = logging.getLogger(__name__)

# Track schemas that have been verified to exist (per-process cache)
_verified_schemas: set = set()


def _get_autocommit_connection():
    """
    Get a connection with AUTOCOMMIT isolation for DDL operations.
    DDL in PostgreSQL should NOT be inside a transaction.
    """
    if database.engine is None:
        database.create_db_engine()
    
    # Create a connection with autocommit for DDL
    conn = database.engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    return conn


def schema_exists(schema_name: str) -> bool:
    """
    Check if a schema exists in PostgreSQL.
    Uses a separate autocommit connection to ensure accurate reading.
    """
    conn = _get_autocommit_connection()
    try:
        result = conn.execute(text(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = :schema"
        ), {"schema": schema_name}).fetchone()
        return result is not None
    finally:
        conn.close()


def _create_schema_only(schema_name: str) -> bool:
    """
    Create schema using AUTOCOMMIT connection.
    This is the ONLY correct way to do DDL in PostgreSQL.
    """
    conn = _get_autocommit_connection()
    try:
        # Quote schema name for safety (PostgreSQL identifier quoting)
        quoted_schema = f'"{schema_name}"'
        
        logger.info(f"[SCHEMA-DDL] Creating schema {quoted_schema} with AUTOCOMMIT...")
        print(f"[SCHEMA-DDL] Creating schema {quoted_schema} with AUTOCOMMIT...")
        
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted_schema}"))
        
        # Verify immediately
        exists = conn.execute(text(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = :schema"
        ), {"schema": schema_name}).fetchone()
        
        if exists:
            logger.info(f"[SCHEMA-DDL] Schema {schema_name} VERIFIED in database")
            print(f"[SCHEMA-DDL] Schema {schema_name} VERIFIED in database")
            return True
        else:
            logger.error(f"[SCHEMA-DDL] Schema {schema_name} NOT FOUND after creation!")
            print(f"[SCHEMA-DDL] Schema {schema_name} NOT FOUND after creation!")
            return False
    except Exception as e:
        logger.error(f"[SCHEMA-DDL] Failed to create schema {schema_name}: {e}")
        print(f"[SCHEMA-DDL] FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        conn.close()


def _create_tables_in_schema(schema_name: str) -> bool:
    """
    Create tables inside an existing schema using a Session.
    Tables are created with explicit schema qualification.
    This runs ONLY after schema is confirmed to exist.
    """
    if database.engine is None:
        database.create_db_engine()
    
    # Quote schema name
    qs = f'"{schema_name}"'
    
    logger.info(f"[SCHEMA-TABLES] Creating tables in {schema_name}...")
    print(f"[SCHEMA-TABLES] Creating tables in {schema_name}...")
    
    with Session(database.engine) as session:
        try:
            # Document table
            session.execute(text(f"""
                CREATE TABLE IF NOT EXISTS {qs}.document (
                    id SERIAL PRIMARY KEY,
                    filename VARCHAR NOT NULL,
                    title VARCHAR,
                    content TEXT,
                    file_type VARCHAR,
                    file_size INTEGER,
                    status VARCHAR DEFAULT 'completed',
                    error_message VARCHAR,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    owner_id INTEGER
                )
            """))
            
            # DocumentChunk table
            session.execute(text(f"""
                CREATE TABLE IF NOT EXISTS {qs}.documentchunk (
                    id SERIAL PRIMARY KEY,
                    document_id INTEGER REFERENCES {qs}.document(id) ON DELETE CASCADE,
                    chunk_index INTEGER,
                    text TEXT,
                    embedding TEXT
                )
            """))
            
            # ChatSession table
            session.execute(text(f"""
                CREATE TABLE IF NOT EXISTS {qs}.chatsession (
                    id SERIAL PRIMARY KEY,
                    title VARCHAR,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    owner_id INTEGER
                )
            """))
            
            # ChatMessage table
            session.execute(text(f"""
                CREATE TABLE IF NOT EXISTS {qs}.chatmessage (
                    id SERIAL PRIMARY KEY,
                    session_id INTEGER REFERENCES {qs}.chatsession(id) ON DELETE CASCADE,
                    role VARCHAR NOT NULL,
                    content TEXT NOT NULL,
                    sources TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            
            # Note table
            session.execute(text(f"""
                CREATE TABLE IF NOT EXISTS {qs}.note (
                    id SERIAL PRIMARY KEY,
                    title VARCHAR,
                    content TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    owner_id INTEGER
                )
            """))
            
            session.commit()
            logger.info(f"[SCHEMA-TABLES] All tables created in {schema_name}")
            print(f"[SCHEMA-TABLES] All tables created in {schema_name}")
            return True
            
        except Exception as e:
            session.rollback()
            logger.error(f"[SCHEMA-TABLES] Failed to create tables in {schema_name}: {e}")
            print(f"[SCHEMA-TABLES] FAILED: {e}")
            import traceback
            traceback.print_exc()
            return False


def create_user_schema(user_id: int) -> bool:
    """
    Create a user's private schema and tables.
    
    This is idempotent - safe to call multiple times.
    Uses in-memory cache to skip redundant operations.
    
    1. Check cache first (fast path for repeated calls)
    2. Check database if schema exists
    3. Create schema with AUTOCOMMIT if missing
    4. Create tables only after schema confirmed
    """
    schema_name = f"user_{user_id}"
    
    # Fast path: already verified this process
    if schema_name in _verified_schemas:
        logger.debug(f"[SCHEMA] {schema_name} already verified in cache")
        return True
    
    # Check if schema exists in database
    if schema_exists(schema_name):
        logger.info(f"[SCHEMA] {schema_name} already exists in database")
        print(f"[SCHEMA] {schema_name} already exists in database")
        _verified_schemas.add(schema_name)
        return True
    
    # Create schema (AUTOCOMMIT)
    logger.info(f"[SCHEMA] ========== Creating schema for user {user_id} ==========")
    print(f"[SCHEMA] ========== Creating schema for user {user_id} ==========")
    
    if not _create_schema_only(schema_name):
        return False
    
    # Create tables (Session with transaction)
    if not _create_tables_in_schema(schema_name):
        return False
    
    # Mark as verified
    _verified_schemas.add(schema_name)
    
    logger.info(f"[SCHEMA] ========== SUCCESS: {schema_name} fully initialized ==========")
    print(f"[SCHEMA] ========== SUCCESS: {schema_name} fully initialized ==========")
    return True


def drop_user_schema(user_id: int) -> bool:
    """Drop a user's isolated schema. Irreversible."""
    schema_name = f"user_{user_id}"
    
    conn = _get_autocommit_connection()
    try:
        quoted_schema = f'"{schema_name}"'
        conn.execute(text(f"DROP SCHEMA IF EXISTS {quoted_schema} CASCADE"))
        logger.warning(f"[SCHEMA] Dropped schema {schema_name}")
        
        # Remove from cache
        _verified_schemas.discard(schema_name)
        return True
    except Exception as e:
        logger.error(f"[SCHEMA] Failed to drop schema {schema_name}: {e}")
        return False
    finally:
        conn.close()


def get_user_schema(user_id: int) -> str:
    """Get the schema name for a user."""
    return f"user_{user_id}"


def ensure_schema_exists(user_id: int) -> bool:
    """
    Ensure user's schema exists. Call this at auth time.
    Returns True if schema exists or was created successfully.
    """
    return create_user_schema(user_id)
