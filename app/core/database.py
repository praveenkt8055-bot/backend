from sqlmodel import SQLModel, create_engine, Session, text
from contextlib import contextmanager
from app.core.config import settings
import os
import time
import logging

# Production-safe logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Database URL from environment (Railway PostgreSQL)
database_url = os.getenv("DATABASE_URL")

engine = None

def create_db_engine():
    """Create database engine with Railway-optimized settings."""
    global engine
    db_url = os.getenv("DATABASE_URL")
    
    if db_url:
        # Production: Use PostgreSQL (Railway)
        # Railway provides DATABASE_URL in postgres:// format, need to convert
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql://", 1)
        
        # Railway-optimized connection pool settings
        engine = create_engine(
            db_url,
            echo=False,
            pool_pre_ping=True,  # Verify connections before using (prevents stale connections)
            pool_size=3,         # Small pool for free tier
            max_overflow=5,      # Allow some overflow
            pool_recycle=280,    # Recycle before Railway's 5-min idle timeout
            pool_timeout=10,     # Don't wait too long for connections
        )
        logger.info("Database engine created for PostgreSQL (Railway)")
    else:
        # Development: Use SQLite
        sqlite_url = f"sqlite:///{settings.SQLITE_DB_PATH}"
        connect_args = {"check_same_thread": False}
        engine = create_engine(sqlite_url, echo=False, connect_args=connect_args)
        logger.info("Database engine created for SQLite (dev mode)")
    
    return engine

def init_db_with_retry(max_retries: int = 5, delay: int = 2):
    """Initialize database with retry logic. Only creates global tables (User, SupportTicket) in public."""
    global engine
    
    if engine is None:
        create_db_engine()
    
    from app.models.models import User, SupportTicket
    
    for attempt in range(max_retries):
        try:
            # ONLY create global tables in public schema
            # Tenant tables (Document, ChatSession, etc.) are created in user schemas only
            User.__table__.create(engine, checkfirst=True)
            SupportTicket.__table__.create(engine, checkfirst=True)
            logger.info("Global tables (User, SupportTicket) initialized in public schema")
            return True
        except Exception as e:
            logger.warning(f"Database init attempt {attempt + 1}/{max_retries} failed: {e}")
            if attempt < max_retries - 1:
                time.sleep(delay)
            else:
                logger.error("Failed to initialize database after all retries")
                return False
    return False

def init_db():
    """Backward compatible init_db function."""
    return init_db_with_retry()

def get_session():
    """Get standard database session (public schema)."""
    global engine
    if engine is None:
        create_db_engine()
    with Session(engine) as session:
        yield session


@contextmanager
def _tenant_session_context(user_id: int):
    """
    Internal context manager for tenant session.
    Ensures proper connection lifecycle with search_path.
    """
    global engine
    if engine is None:
        create_db_engine()
    
    schema_name = f"user_{user_id}"
    
    # Ensure schema exists (cached after first call)
    from app.core import schema_manager
    schema_manager.ensure_schema_exists(user_id)
    
    # Create a fresh connection for this request
    with engine.connect() as connection:
        # Set search_path BEFORE creating session
        connection.execute(text(f'SET search_path TO "{schema_name}", public'))
        connection.commit()
        
        # Verify
        result = connection.execute(text("SELECT current_schema()")).scalar()
        logger.info(f"[TENANT] Schema for user {user_id}: {result}")
        
        
        # Create session bound to this connection
        session = Session(bind=connection)
        try:
            yield session
            # CRITICAL: Force session to commit all pending operations
            session.commit()
            # CRITICAL: Force connection to commit transaction
            connection.commit()
            logger.info(f"[TENANT] Session and connection committed for user {user_id}")
        except Exception as e:
            logger.error(f"[TENANT] Session error for user {user_id}: {e}")
            session.rollback()
            connection.rollback()
            raise
        finally:
            session.close()


def get_tenant_session(user_id: int):
    """
    FastAPI dependency generator for tenant session.
    Uses context manager for proper lifecycle.
    """
    with _tenant_session_context(user_id) as session:
        yield session


def check_db_health() -> bool:
    """Check database connectivity for health endpoint."""
    global engine
    if engine is None:
        return False
    try:
        with Session(engine) as session:
            session.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.warning(f"Database health check failed: {e}")
        return False
