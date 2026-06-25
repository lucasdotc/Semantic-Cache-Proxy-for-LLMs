from redisvl.extensions.cache.llm import SemanticCache
from redisvl.utils.vectorize import HFTextVectorizer

cache = SemanticCache(
    name = "play",
    redis_url = "redis://localhost:6379",
    distance_threshold = 0.5,
    vectorizer = HFTextVectorizer(model="sentence-transformers/all-MiniLM-L6-v2")
)

cache.store(prompt="What is the capital of France?", response="Paris")

result = cache.check(prompt="Tell me the capital of France.")
print(result)