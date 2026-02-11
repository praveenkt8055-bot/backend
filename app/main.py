from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session
from app.core.config import settings
from app.core.database import init_db, check_db_health
from app.api import documents, chat, auth, export, exam, memory
from fastapi.staticfiles import StaticFiles
import os
import logging

# Production-safe logging (Railway captures stdout/stderr)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(title=settings.PROJECT_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Create uploads directory if not exists
os.makedirs("uploads", exist_ok=True)
os.makedirs("uploads/profiles", exist_ok=True)

app.mount("/static", StaticFiles(directory="uploads"), name="static")

@app.on_event("startup")
def on_startup():
    logger.info("Starting MyNotebook API on Railway...")
    # Don't crash if DB init fails - let health checks handle it
    try:
        init_db()
        logger.info("Database initialized successfully")
        
        # Load embeddings from PostgreSQL (persistence across redeploys)
        from app.services.vector_store import vector_store
        vector_store.initialize()
        vector_store.load_from_db()
        logger.info("Vector store initialized from PostgreSQL")
    except Exception as e:
        logger.error(f"Startup init failed (will retry on first request): {e}")

app.include_router(documents.router, prefix="/api/docs", tags=["documents"])
app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(export.router, prefix="/api/export", tags=["export"])
app.include_router(exam.router, prefix="/api/exam", tags=["exam"])
app.include_router(memory.router, prefix="/api/memory", tags=["memory"])

@app.get("/")
def root():
    return {"message": f"{settings.PROJECT_NAME} API is running"}

@app.api_route("/health", methods=["GET", "HEAD"])
def health_check():
    """
    Health check endpoint for Railway and UptimeRobot.
    Returns 200 immediately to prevent Railway from killing the service.
    """
    db_healthy = check_db_health()
    return {
        "status": "healthy" if db_healthy else "degraded",
        "database": "connected" if db_healthy else "disconnected",
        "service": "running"
    }
