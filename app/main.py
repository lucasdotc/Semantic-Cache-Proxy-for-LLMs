from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
import os
import httpx
import json

from app.keys import message_to_text
from app.cache import cache_service
from app.config import settings
from contextlib import asynccontextmanager
import time
from app import metrics
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST


UPSTREAM_URL = settings.upstream_url


def _is_tool_request(body: dict) -> bool:
    if "tools" in body or "tool_choice" in body or "functions" in body:
        return True
    for m in body.get("messages", []):
        if m.get("role") == "tool":
            return True
        content = m.get("content")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") in ("tool_use", "tool_result"):
                    return True
    return False

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=120)
    yield
    await app.state.http.aclose()

app = FastAPI(lifespan=lifespan)

async def stream_miss(body,auth,model,prompt):
    accumulated = {"text": "", "id": None}

    async def generator():
        buffer = ""
        async with app.state.http.stream(
            "POST", f"{settings.upstream_url}/chat/completions",
            json=body, headers={"Authorization": auth},
        ) as upstream:
            async for chunk in upstream.aiter_bytes():
                yield chunk
                buffer += chunk.decode("utf-8", "ignore")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[len("data:"):].strip()
                    if data in ("", "[DONE]"):
                        continue
                    obj = json.loads(data)
                    accumulated["id"] = obj.get("id", accumulated["id"])
                    delta = obj["choices"][0].get("delta", {})
                    accumulated["text"] += delta.get("content", "")

        if accumulated["text"]:
            synthetic = {
                "id": accumulated["id"], "object": "chat.completion", "model": model,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": accumulated["text"]}, "finish_reason": "stop"}]
            }
            cache_service.store(prompt=prompt, model=model,
                                response_text=accumulated["text"], raw_response=synthetic)
    return StreamingResponse(generator(), media_type="text/event-stream", headers={"X-Cache": "MISS"})

@app.get("/healthz")
def healthz():
    return {"status": "healthy"}

@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    started = time.perf_counter()
    body = await request.json()
    auth = request.headers.get("Authorization", "")
    model = body.get("model", "")
    messages = body.get("messages", [])

    if _is_tool_request(body):
        upstream = await app.state.http.post(
            f"{UPSTREAM_URL}/chat/completions",
            json=body,
            headers={"Authorization": auth, "Content-Type": "application/json"},
        )
        metrics.cache_misses.inc()
        metrics.request_seconds.labels(cache_status="skip").observe(time.perf_counter() - started)
        return JSONResponse(upstream.json(), status_code=upstream.status_code, headers={"X-Cache": "SKIP"})

    prompt = message_to_text(messages, mode="full")

    hit = cache_service.check(prompt=prompt, model=model)
    if hit:
        metrics.cache_hits.inc()
        metrics.request_seconds.labels(cache_status="hit").observe(time.perf_counter() - started)
        raw = json.loads(hit["metadata"]["raw_response"])
        return JSONResponse(raw, headers={"X-Cache": "HIT"})

    upstream = await app.state.http.post(
        f"{UPSTREAM_URL}/chat/completions",
        json=body,
        headers={"Authorization": auth, "Content-Type": "application/json"},
    )
    payload = upstream.json()

    if upstream.status_code == 200 and "choices" in payload:
        text = payload["choices"][0]["message"]["content"]
        cache_service.store(prompt=prompt, model=model, response_text=text, raw_response=payload)
    metrics.cache_misses.inc()
    metrics.request_seconds.labels(cache_status="miss").observe(time.perf_counter() - started)
    return JSONResponse(payload, status_code=upstream.status_code, headers={"X-Cache": "MISS"})

@app.post("/v1/messages")
async def anthropic_messages(request: Request):
    started = time.perf_counter()
    body = await request.json()

    api_key = (request.headers.get("x-api-key")
               or settings.upstream_api_key
               or "")

    model = body.get("model", "")
    messages = body.get("messages", [])

    if _is_tool_request(body):
        upstream = await app.state.http.post(
            "https://api.anthropic.com/v1/messages",
            json=body,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
        )
        metrics.cache_misses.inc()
        metrics.request_seconds.labels(cache_status="skip").observe(
            time.perf_counter() - started)
        return JSONResponse(upstream.json(), status_code=upstream.status_code,
                            headers={"X-Cache": "SKIP"})

    prompt = message_to_text(messages, mode="full")

    hit = cache_service.check(prompt=prompt, model=model)
    if hit:
        metrics.cache_hits.inc()
        print(f"HIT  | {prompt[:80]}")
        metrics.request_seconds.labels(cache_status="hit").observe(
            time.perf_counter() - started)
        raw = json.loads(hit["metadata"]["raw_response"])
        return JSONResponse(raw, headers={"X-Cache": "HIT"})

    print(f"MISS  | {prompt[:80]}")
    upstream = await app.state.http.post(
        "https://api.anthropic.com/v1/messages",
        json=body,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
    )
    payload = upstream.json()

    if upstream.status_code == 200 and "content" in payload:
        try:
            text = payload["content"][0]["text"]
        except (KeyError, IndexError):
            text = ""

        if text:
            cache_service.store(prompt=prompt, model=model,
                                response_text=text, raw_response=payload)

    metrics.cache_misses.inc()
    metrics.request_seconds.labels(cache_status="miss").observe(
        time.perf_counter() - started)
    return JSONResponse(payload, status_code=upstream.status_code,
                        headers={"X-Cache": "MISS"})
@app.post("/cache/flush")
def cache_flush():
    cache_service.flush()
    return {"status": "flushed"}

@app.get("/metrics")
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
