"""
Diagnostic script to check RAG system status
Run this to see:
1. Document upload and processing status
2. Vector store state
3. Search functionality
"""
import os
import sys

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from app.core.database import engine, get_tenant_session
from app.services.vector_store import vector_store
from sqlalchemy import text
import json

def check_schemas():
    """Check what user schemas exist"""
    print("\n" + "="*60)
    print("CHECKING USER SCHEMAS")
    print("="*60)
    
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT schema_name 
            FROM information_schema.schemata 
            WHERE schema_name LIKE 'user_%'
            ORDER BY schema_name
        """))
        schemas = [row[0] for row in result]
        
        if not schemas:
            print("❌ No user schemas found!")
            return []
        
        print(f"✅ Found {len(schemas)} user schema(s):")
        for schema in schemas:
            user_id = schema.replace('user_', '')
            print(f"  - {schema} (user_id: {user_id})")
        
        return schemas

def check_documents(schema_name):
    """Check documents in a user schema"""
    user_id = int(schema_name.replace('user_', ''))
    print(f"\n" + "="*60)
    print(f"CHECKING DOCUMENTS FOR {schema_name}")
    print("="*60)
    
    with engine.connect() as conn:
        # Check if document table exists
        table_check = conn.execute(text(f"""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = '{schema_name}'
                AND table_name = 'document'
            )
        """))
        
        if not table_check.fetchone()[0]:
            print(f"❌ No document table found in {schema_name}")
            return
        
        # Get all documents
        result = conn.execute(text(f"""
            SELECT id, title, status, created_at, error_message
            FROM "{schema_name}".document
            ORDER BY created_at DESC
        """))
        
        docs = result.fetchall()
        
        if not docs:
            print(f"⚠️  No documents found in {schema_name}")
            print("   User needs to upload documents first!")
            return
        
        print(f"Found {len(docs)} document(s):\n")
        
        for doc in docs:
            doc_id, title, status, created_at, error_msg = doc
            status_icon = {
                'completed': '✅',
                'processing': '⏳',
                'pending': '⏸️',
                'failed': '❌'
            }.get(status, '❓')
            
            print(f"{status_icon} ID: {doc_id}")
            print(f"   Title: {title}")
            print(f"   Status: {status}")
            print(f"   Created: {created_at}")
            
            if error_msg:
                print(f"   Error: {error_msg}")
            
            # Check chunks
            chunks_result = conn.execute(text(f"""
                SELECT COUNT(*) 
                FROM "{schema_name}".documentchunk
                WHERE document_id = {doc_id}
            """))
            chunk_count = chunks_result.fetchone()[0]
            print(f"   Chunks in DB: {chunk_count}")
            print()
        
        # Summary
        status_counts = {}
        for doc in docs:
            status = doc[2]
            status_counts[status] = status_counts.get(status, 0) + 1
        
        print("Summary:")
        for status, count in status_counts.items():
            print(f"  {status}: {count}")
        
        return user_id

def check_vector_store(user_id):
    """Check vector store for a user"""
    print(f"\n" + "="*60)
    print(f"CHECKING VECTOR STORE FOR USER {user_id}")
    print("="*60)
    
    # Initialize vector store
    if not vector_store.initialized:
        vector_store.initialize()
    
    if not vector_store.enabled:
        print("❌ Vector store is DISABLED!")
        print("   Check your API keys (GOOGLE_API_KEY or OPENAI_API_KEY)")
        return
    
    # Check for index files
    index_dir = vector_store._get_user_index_dir(user_id)
    index_path = os.path.join(index_dir, "index.faiss")
    meta_path = index_path + ".meta"
    
    print(f"Index directory: {index_dir}")
    print(f"Index file: {index_path}")
    
    if not os.path.exists(index_path):
        print("❌ No FAISS index found!")
        print("   Documents may not be indexed yet.")
        return
    
    print("✅ FAISS index exists")
    
    # Load and check metadata
    try:
        import pickle
        with open(meta_path, 'rb') as f:
            metadata = pickle.load(f)
        
        print(f"✅ Found {len(metadata)} embeddings in index")
        
        if metadata:
            print("\nSample metadata:")
            for i, item in enumerate(metadata[:3]):
                print(f"  {i+1}. '{item['text'][:100]}...'")
                print(f"     Metadata: {item['metadata']}")
        
    except Exception as e:
        print(f"❌ Error loading metadata: {e}")
        return
    
    return True

def test_search(user_id, query="test"):
    """Test vector search"""
    print(f"\n" + "="*60)
    print(f"TESTING VECTOR SEARCH")
    print("="*60)
    
    if not vector_store.initialized:
        vector_store.initialize()
    
    if not vector_store.enabled:
        print("❌ Vector store disabled, skipping search test")
        return
    
    print(f"Query: '{query}'")
    print("Searching...")
    
    try:
        results = vector_store.search(query, user_id=user_id, k=3)
        
        if not results:
            print("⚠️  No results found!")
            print("   This means:")
            print("   1. No documents are indexed, OR")
            print("   2. Your query doesn't match any indexed content")
            return
        
        print(f"✅ Found {len(results)} result(s):\n")
        
        for i, result in enumerate(results, 1):
            print(f"{i}. Score: {result['score']:.4f}")
            print(f"   Text: '{result['text'][:150]}...'")
            print(f"   Source: {result['metadata'].get('title', 'Unknown')}")
            print()
        
    except Exception as e:
        print(f"❌ Search failed: {e}")
        import traceback
        traceback.print_exc()

def main():
    print("="*60)
    print("RAG SYSTEM DIAGNOSTIC")
    print("="*60)
    
    # 1. Check schemas
    schemas = check_schemas()
    
    if not schemas:
        print("\n❌ PROBLEM: No user schemas found!")
        print("   User needs to register/login first")
        return
    
    # 2. Check documents for each schema
    user_ids = []
    for schema in schemas:
        user_id = check_documents(schema)
        if user_id:
            user_ids.append(user_id)
    
    if not user_ids:
        print("\n⚠️  No documents found in any schema")
        return
    
    # 3. Check vector store for first user
    user_id = user_ids[0]
    has_vectors = check_vector_store(user_id)
    
    # 4. Test search
    if has_vectors:
        print("\n" + "="*60)
        test_query = input("Enter a test query (or press Enter for default): ").strip()
        if not test_query:
            test_query = "test"
        test_search(user_id, test_query)
    
    print("\n" + "="*60)
    print("DIAGNOSTIC COMPLETE")
    print("="*60)
    print("\nRECOMMENDATIONS:")
    print("1. If documents are 'pending' or 'processing', wait a bit")
    print("2. If documents are 'failed', check error messages")
    print("3. If no vector index exists, documents weren't embedded")
    print("4. If search returns nothing, content might not match query")
    print("5. Make sure API keys are set (GOOGLE_API_KEY or OPENAI_API_KEY)")

if __name__ == "__main__":
    main()
