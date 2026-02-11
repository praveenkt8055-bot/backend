try:
    import faiss
    print("faiss: OK")
except ImportError as e:
    print(f"faiss: FAIL - {e}")

try:
    import google.generativeai as genai
    print("google.generativeai: OK")
except ImportError as e:
    print(f"google.generativeai: FAIL - {e}")
