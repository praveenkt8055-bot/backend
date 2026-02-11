def embed_text(texts):
    # Placeholder: return list of dummy vectors (length 1)
    return [[len(t)] for t in texts]

def nearest_neighbors(query_vec, vectors, k=3):
    # very naive: sort by vector value
    scored = sorted(enumerate(vectors), key=lambda x: abs(x[1][0]-query_vec[0]))
    return [i for i,_ in scored[:k]]
