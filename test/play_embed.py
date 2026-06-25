from sentence_transformers import SentenceTransformer
import numpy as np

model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

a = model.encode("What is the capital of France?")
b = model.encode("Tell me about the capital of France.")
c = model.encode("What is the weather like today?")

def cosine_distance(x,y):
    similarity = np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y))
    distance = 1 - similarity
    return distance

print("similar pair: ", round(cosine_distance(a, b), 3))
print("dissimilar pair: ", round(cosine_distance(a, c), 3))