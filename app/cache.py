import json
from typing import Any, Dict, Optional

from redisvl.extensions.cache.llm import SemanticCache
from redisvl.utils.vectorize import HFTextVectorizer
from redisvl.query.filter import Tag
from app.config import settings

class SemanticCacheManager:
    def __init__(self):
        self.cache = SemanticCache(
            name = "semantic_cache",
            redis_url=settings.redis_url,
            distance_threshold=settings.distance_threshold,
            ttl=settings.cache_ttl_seconds,
            vectorizer=HFTextVectorizer(model=settings.embedding_model),
            filterable_fields=[{"name": "model", "type": "tag"}],
        )
    def check(self, prompt: str, model: str) -> Optional[Dict[str, Any]]:
        results = self.cache.check(
            prompt=prompt, num_results=1, filter_expression=Tag("model") == model
        )
        return results[0] if results else None
    
    def store(self, prompt: str, model: str, response_text: str, raw_response: dict):
        self.cache.store(
            prompt=prompt,
            response=response_text,
            metadata={"raw_response": json.dumps(raw_response)},
            filters={"model":model},
        )
cache_service = SemanticCacheManager()
