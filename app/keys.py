import re
from typing import Any, List


WHITESPACE = re.compile(r"\s+")

def content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(content_to_text(item) for item in content
                        if isinstance(item, dict) and item.get("type")=="text")
    
    return "" if content is None else str(content)

def normalize(text: str, max_length: int = 8000) -> str:
    text = WHITESPACE.sub(" ", text).strip()
    return text[:max_length]

def message_to_text(messages: List[dict], mode: str = "full") -> str:
    if not messages:
        return ""
    if mode == "last_user":
        for message in reversed(messages):
            if message.get("role") == "user":
                return normalize(content_to_text(message.get("content")))
    lines = [f"{message.get('role', 'user')}: {content_to_text(message.get('content', ''))}"
             for message in messages]
    return normalize("\n".join(lines))