import os
import pickle
import json
import numpy as np
from typing import List, Dict
from app.core.config import settings
from app.core.database import get_session
from app.models.models import DocumentChunk
from sqlmodel import select, Session
import logging

logger = logging.getLogger(__name__)


class VectorStoreService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(VectorStoreService, cls).__new__(cls)
            # do not initialize heavy dependencies at import time
            cls._instance.initialized = False
            cls._instance.enabled = True
            cls._instance.dimension = 768
            cls._instance.use_openai_embeddings = False
            # Remove global index reference
            cls._instance.index = None
            cls._instance.metadata = []
        return cls._instance

    def initialize(self):
        if self.initialized:
            return

        logger.info("Initializing Vector Store...")

        # Import heavy or optional deps lazily and guard failures
        try:
            import faiss
            self._faiss = faiss
        except Exception as e:
            logger.error(f"FAISS unavailable: {e}")
            self.enabled = False
            self.initialized = True
            return

        # Try Gemini first - using new google.genai package
        self._genai_client = None
        self._genai = None
        self._openai_client = None
        
        if settings.GOOGLE_API_KEY:
            try:
                from google import genai
                self._genai_client = genai.Client(api_key=settings.GOOGLE_API_KEY)
                self._genai = genai  # Keep reference for backwards compat
                self.dimension = 768  # text-embedding-004
                logger.info("Using Gemini embeddings (new google.genai)")
            except Exception as e:
                logger.warning(f"Gemini embedding init failed: {e}")
        
        # Fallback to OpenAI embeddings
        if not self._genai and settings.OPENAI_API_KEY:
            try:
                from openai import OpenAI
                self._openai_client = OpenAI(api_key=settings.OPENAI_API_KEY)
                self.use_openai_embeddings = True
                self.dimension = 1536  # OpenAI text-embedding-ada-002
                logger.info("Using OpenAI embeddings as fallback")
            except Exception as e:
                logger.warning(f"OpenAI embedding init failed: {e}")
        
        if not self._genai and not self._openai_client:
            logger.warning("No embedding API available. Vector store disabled.")
            self.enabled = False
            self.initialized = True
            return

        # Ensure base vector directory exists
        os.makedirs(os.path.join("data", "vectors"), exist_ok=True)
        self.initialized = True

    def _get_openai_embedding(self, text: str) -> List[float]:
        """Get embedding using OpenAI API"""
        try:
            response = self._openai_client.embeddings.create(
                model="text-embedding-ada-002",
                input=text
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"OpenAI embedding failed: {e}")
            return [0.0] * self.dimension

    def _get_gemini_embedding(self, text: str, task_type: str) -> List[float]:
        """Get embedding using Gemini API (new google.genai package)"""
        try:
            # Map old task types to new API format
            task_type_map = {
                "retrieval_query": "RETRIEVAL_QUERY",
                "retrieval_document": "RETRIEVAL_DOCUMENT",
            }
            gemini_task_type = task_type_map.get(task_type, "RETRIEVAL_QUERY")
            
            result = self._genai_client.models.embed_content(
                model="text-embedding-004",
                contents=text,
                config={"task_type": gemini_task_type}
            )
            # New API returns embeddings differently
            if hasattr(result, 'embeddings') and result.embeddings:
                return list(result.embeddings[0].values)
            return [0.0] * self.dimension
        except Exception as e:
            error_msg = str(e).lower()
            if "rate" in error_msg or "quota" in error_msg or "limit" in error_msg:
                logger.warning(f"Gemini rate limited: {e}")
                # Try OpenAI fallback
                if self._openai_client:
                    logger.info("Falling back to OpenAI embedding")
                    return self._get_openai_embedding(text)
            logger.error(f"Gemini embedding failed: {e}")
            return [0.0] * self.dimension

    def get_embedding(self, text: str, task_type="retrieval_query") -> List[float]:
        if not self.initialized:
            self.initialize()
        if not self.enabled:
            return [0.0] * self.dimension

        if self.use_openai_embeddings or not self._genai:
            return self._get_openai_embedding(text)
        else:
            return self._get_gemini_embedding(text, task_type)

    def get_embeddings(self, texts: List[str], task_type="retrieval_document") -> List[List[float]]:
        if not self.initialized:
            self.initialize()
        if not self.enabled:
            return [[0.0] * self.dimension for _ in texts]

        embeddings = [None] * len(texts)
        batch_size = 20
        batches = []
        
        # Prepare batches
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i : i + batch_size]
            batches.append((i, batch_texts))

        import concurrent.futures

        def process_batch_gemini(start_index, batch_texts):
            batch_embeddings = []
            try:
                # Map task types for new API
                task_type_map = {
                    "retrieval_query": "RETRIEVAL_QUERY",
                    "retrieval_document": "RETRIEVAL_DOCUMENT",
                }
                gemini_task_type = task_type_map.get(task_type, "RETRIEVAL_DOCUMENT")
                
                result = self._genai_client.models.embed_content(
                    model="text-embedding-004",
                    contents=batch_texts,
                    config={"task_type": gemini_task_type}
                )
                # New API returns embeddings list
                if hasattr(result, 'embeddings') and result.embeddings:
                    embeds = [list(e.values) for e in result.embeddings]
                    return start_index, embeds
            except Exception as e:
                error_msg = str(e).lower()
                if "rate" in error_msg or "quota" in error_msg or "limit" in error_msg:
                    logger.warning(f"Gemini batch rate limited, trying OpenAI: {e}")
                    if self._openai_client:
                        return process_batch_openai(start_index, batch_texts)
                
                logger.warning(f"Batch embedding failed: {e}")
                # Fallback to individual using the correct method
                for j, text in enumerate(batch_texts):
                    try:
                        emb = self._get_gemini_embedding(text, task_type)
                        batch_embeddings.append(emb)
                    except Exception as inner_e:
                        logger.warning(f"Individual embedding failed: {inner_e}")
                        batch_embeddings.append([0.0] * self.dimension)
                return start_index, batch_embeddings
            return start_index, []
        
        def process_batch_openai(start_index, batch_texts):
            try:
                response = self._openai_client.embeddings.create(
                    model="text-embedding-ada-002",
                    input=batch_texts
                )
                return start_index, [item.embedding for item in response.data]
            except Exception as e:
                logger.error(f"OpenAI batch embedding failed: {e}")
                # Fallback to individual
                batch_embeddings = []
                for text in batch_texts:
                    batch_embeddings.append(self._get_openai_embedding(text))
                return start_index, batch_embeddings

        # Choose processor based on available API
        if self.use_openai_embeddings or not self._genai:
            process_batch = process_batch_openai
        else:
            process_batch = process_batch_gemini

        # Execute in parallel
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(process_batch, b[0], b[1]) for b in batches]
            for future in concurrent.futures.as_completed(futures):
                start_idx, result_embeddings = future.result()
                for k, emb in enumerate(result_embeddings):
                    if start_idx + k < len(embeddings):
                        embeddings[start_idx + k] = emb

        # Fill any missing with zeros (shouldn't happen if logic is correct)
        return [e if e is not None else [0.0] * self.dimension for e in embeddings]

    def _get_user_index_dir(self, user_id: int) -> str:
        path = os.path.join("data", "vectors", f"user_{user_id}")
        os.makedirs(path, exist_ok=True)
        return path

    def _load_user_index(self, user_id: int):
        """Load user-specific FAISS index and metadata"""
        index_dir = self._get_user_index_dir(user_id)
        index_path = os.path.join(index_dir, "index.faiss")
        meta_path = index_path + ".meta"
        
        index = self._faiss.IndexFlatL2(self.dimension)
        metadata = []
        
        if os.path.exists(index_path):
            try:
                index = self._faiss.read_index(index_path)
                with open(meta_path, "rb") as f:
                    metadata = pickle.load(f)
                logger.debug(f"Loaded index for user {user_id} with {len(metadata)} items")
            except Exception as e:
                logger.error(f"Failed to load index for user {user_id}: {e}")
                
        return index, metadata

    def _save_user_index(self, user_id: int, index, metadata):
        """Save user-specific FAISS index and metadata"""
        index_dir = self._get_user_index_dir(user_id)
        index_path = os.path.join(index_dir, "index.faiss")
        meta_path = index_path + ".meta"
        
        try:
            self._faiss.write_index(index, index_path)
            with open(meta_path, "wb") as f:
                pickle.dump(metadata, f)
            logger.debug(f"Saved index for user {user_id}")
        except Exception as e:
            logger.error(f"Failed to save index for user {user_id}: {e}")

    def add_documents(self, documents: List[Dict], user_id: int, document_id: int = None):
        """
        documents: List of {text: str, metadata: dict}
        user_id: MANDATORY for structural isolation
        document_id: Optional document ID for PostgreSQL persistence
        """
        if not documents or user_id is None:
            return

        if not self.initialized:
            self.initialize()
        if not self.enabled:
            return

        # 1. Load user's private index
        index, metadata = self._load_user_index(user_id)

        # 2. Add embeddings
        texts = [d['text'] for d in documents]
        embeddings = self.get_embeddings(texts, task_type="retrieval_document")
        try:
            index.add(np.array(embeddings).astype('float32'))
        except Exception as e:
            logger.error(f"Failed to add embeddings to user {user_id} index: {e}")
        
        # 3. Update metadata
        start_idx = len(metadata)
        for i, doc in enumerate(documents):
            metadata.append({
                'id': start_idx + i,
                'text': doc['text'],
                'metadata': doc['metadata']
            })
        
        # 4. Save back to disk (Hardware isolation)
        self._save_user_index(user_id, index, metadata)
        
        # 5. Save to SQL (Schema isolation)
        if document_id:
            try:
                from app.core.database import get_tenant_session
                # proper generator management
                session_gen = get_tenant_session(user_id)
                session = next(session_gen)
                try:
                    for i, (doc, emb) in enumerate(zip(documents, embeddings)):
                        chunk = DocumentChunk(
                            document_id=document_id,
                            chunk_index=i,
                            text=doc['text'],
                            embedding=json.dumps(emb)
                        )
                        session.add(chunk)
                    session.commit()
                    logger.info(f"Saved {len(documents)} chunks to isolated schema for user {user_id}")
                except Exception as e:
                    logger.error(f"Failed to save chunks to isolated schema: {e}")
                finally:
                    try:
                        next(session_gen, None)
                    except StopIteration:
                        pass
            except Exception as e:
                logger.error(f"Failed to save chunks (outer): {e}")

    def search(self, query: str, user_id: int, k: int = 5) -> List[Dict]:
        """
        Structural Isolation Search.
        1. Loads user-specific FAISS index.
        2. Performs similarity search within private namespace.
        3. Cross-user leakage is technically impossible.
        """
        if user_id is None:
            logger.error("Security Violation: Search attempted without user_id")
            raise ValueError("user_id is mandatory for structural search")

        if not self.initialized:
            self.initialize()
        if not self.enabled:
            return []

        try:
            # 1. Load user's private index
            index, metadata = self._load_user_index(user_id)
            if not metadata:
                return []

            # 2. Vectorize query
            query_vec = np.array(self.get_embedding(query, task_type="retrieval_query")).astype('float32')
            
            # 3. FAISS Search (Isolated)
            distances, indices = index.search(np.array([query_vec]), k)

            results = []
            for i, idx in enumerate(indices[0]):
                if idx != -1 and idx < len(metadata):
                    item = metadata[idx]
                    results.append({
                        'text': item['text'],
                        'metadata': item['metadata'],
                        'score': float(distances[0][i]),
                    })
            
            logger.info(f"Structural isolated search for user {user_id}: found {len(results)} matches")
            return results

        except Exception as e:
            logger.error(f"Structural Search failed for user {user_id}: {e}")
            return []

    # Old global methods removed to prevent accidental usage
    def save_index(self): pass
    def load_index(self): pass
    def reset(self): pass
    def load_from_db(self): pass


    def delete_document_chunks(self, document_id: int):
        """Delete chunks for a specific document from PostgreSQL"""
        try:
            session = next(get_session())
            chunks = session.exec(select(DocumentChunk).where(DocumentChunk.document_id == document_id)).all()
            for chunk in chunks:
                session.delete(chunk)
            session.commit()
            logger.info(f"Deleted chunks for document {document_id} from PostgreSQL")
        except Exception as e:
            logger.error(f"Failed to delete chunks: {e}")

# Global instance (created lazily)
vector_store = VectorStoreService()
