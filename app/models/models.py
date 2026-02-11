from typing import Optional, List
from datetime import datetime
import time
from sqlmodel import SQLModel, Field, Relationship

class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    hashed_password: Optional[str] = None
    full_name: Optional[str] = None
    picture: Optional[str] = None
    is_active: bool = True
    is_dark_mode: bool = Field(default=False)
    receive_notifications: bool = Field(default=True)
    
    documents: List["Document"] = Relationship(back_populates="owner")
    chats: List["ChatSession"] = Relationship(back_populates="owner")
    notes: List["Note"] = Relationship(back_populates="owner")

class Document(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    filename: str
    file_type: str # pdf, docx, txt, url
    content: str # Full extracted text
    created_at: datetime = Field(default_factory=datetime.utcnow)
    owner_id: Optional[int] = Field(default=None, foreign_key="user.id")
    status: str = Field(default="completed") # pending, processing, completed, failed
    error_message: Optional[str] = None
    
    owner: Optional[User] = Relationship(back_populates="documents")
    chunks: List["DocumentChunk"] = Relationship(back_populates="document")

class DocumentChunk(SQLModel, table=True):
    """Stores document text chunks with embeddings for persistent vector storage"""
    id: Optional[int] = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="document.id", index=True)
    chunk_index: int  # Order within document
    text: str  # Chunk text content
    embedding: str  # JSON array of floats (embedding vector)
    
    document: Optional[Document] = Relationship(back_populates="chunks")

class SupportTicket(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    message: str
    created_at: float = Field(default_factory=time.time)
    status: str = "open" # open, closed

class ChatSession(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    owner_id: Optional[int] = Field(default=None, foreign_key="user.id")
    
    owner: Optional[User] = Relationship(back_populates="chats")
    messages: List["ChatMessage"] = Relationship(back_populates="session")

class ChatMessage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    role: str # user, assistant
    content: str
    sources: Optional[str] = None # JSON string of sources
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    session_id: Optional[int] = Field(default=None, foreign_key="chatsession.id")
    
    session: Optional[ChatSession] = Relationship(back_populates="messages")

class Note(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    content: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    owner_id: Optional[int] = Field(default=None, foreign_key="user.id")
    
    owner: Optional[User] = Relationship(back_populates="notes")
