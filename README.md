# Semantic Caching Proxy for LLM APIs

A middleware proxy that sits between your application and any LLM provider. It detects **semantically similar** requests — not just identical ones — and serves cached responses instantly, cutting API costs and reducing latency without changing a single line of your application code.

```
Your app  ──▶  Semantic Cache Proxy  ──▶  Anthropic / OpenAI / any provider
                      │
                      ├── similar request seen before?
                      │
                      ├── YES → return cached answer in ~5ms
                      │
                      └── NO  → call the LLM, cache the result, return it
```

---

## What problem does this solve?

LLM API calls are slow (1–5 seconds) and expensive. In real applications, users ask the same question in different words constantly:

- *"What activities are good for kids?"*
- *"What are some fun things for children to do?"*
- *"Suggest activities for my child"*

A normal cache misses all three — the text is different. A **semantic cache** embeds each prompt into a vector (a list of numbers representing meaning) and finds prompts that point in the same direction, even when the words differ. All three questions above would hit the same cached answer.

---

## Demo

```
# First request — forwarded to the LLM (MISS)
POST /v1/messages
{"messages": [{"role": "user", "content": "What is the capital of France?"}]}
→ X-Cache: MISS  (took 1.8s, cost tokens)

# Reworded request — served from Redis instantly (HIT)
POST /v1/messages
{"messages": [{"role": "user", "content": "Tell me France's capital city."}]}
→ X-Cache: HIT   (took 4ms, cost nothing)
```

---

## Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| Proxy server | FastAPI + Uvicorn | Async Python web framework |
| Semantic cache | Redis + RedisVL | Vector index + KNN search |
| Embeddings | HuggingFace sentence-transformers | Local model — fast, free, no API call per lookup |
| Observability | Prometheus + Grafana | Hit ratio, latency, cost savings over time |
| Containerization | Docker + docker-compose | One command to run the full stack |

### Why local embeddings?

Every request — including cache hits — must be embedded to do the similarity lookup. If embedding required a network call (e.g. OpenAI's embedding API), you'd add cost and latency to every single request, partially defeating the cache. A local `sentence-transformers` model embeds in a few milliseconds, for free, with no rate limits.

---

## Architecture

```
app/
├── main.py       # FastAPI app — routes, cache hit/miss logic, streaming
├── cache.py      # RedisVL SemanticCache wrapper (store, check, flush)
├── keys.py       # Flattens chat messages into a single embeddable string
├── config.py     # All settings via environment variables (pydantic-settings)
├── metrics.py    # Prometheus counters, histograms, gauges
monitoring/
├── prometheus/   # Scrape config
└── grafana/      # Auto-provisioned dashboard + datasource
Dockerfile        # Bakes embedding model into image (no cold-start delay)
docker-compose    # proxy + redis + prometheus + grafana
```

### Request lifecycle

1. Incoming request arrives at `/v1/messages` (Anthropic) or `/v1/chat/completions` (OpenAI)
2. `keys.py` flattens the messages array into one string
3. `cache.py` embeds the string and searches Redis for a semantically similar past prompt
4. **Hit** → return the stored response immediately with `X-Cache: HIT`
5. **Miss** → forward to the upstream LLM, store the response, return it with `X-Cache: MISS`

---

## Quickstart

### Prerequisites
- Docker Desktop
- An API key for your LLM provider (Anthropic, OpenAI, etc.)

### 1. Clone and configure

```bash
git clone https://github.com/lucasdotc/semantic-cache-proxy
cd semantic-cache-proxy
cp .env.example .env
```

Open `.env` and set at minimum:

```
UPSTREAM_BASE_URL=https://api.anthropic.com
UPSTREAM_API_KEY=your-api-key-here
```

### 2. Start everything

```bash
docker compose up --build
```

The first build takes a few minutes — it downloads and bakes the embedding model into the image so the first real request isn't slow. Subsequent starts are fast.

### 3. Verify it's running

```bash
curl http://localhost:8000/healthz
# {"status": "healthy"}
```

Four services are now running:

| Service | URL | What it is |
|---------|-----|-----------|
| Proxy | http://localhost:8000 | The cache proxy |
| RedisInsight | http://localhost:8001 | Visual Redis browser |
| Prometheus | http://localhost:9090 | Metrics collector |
| Grafana | http://localhost:3000 | Dashboards (admin/admin) |

---

## Integration

### Anthropic SDK

```python
import anthropic

client = anthropic.Anthropic(
    api_key="your-anthropic-key",
    base_url="http://localhost:8000",  # point at the proxy
)

# use exactly as normal — nothing else changes
response = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Hello"}]
)
```

### OpenAI SDK

```python
from openai import OpenAI

client = OpenAI(
    api_key="your-openai-key",
    base_url="http://localhost:8000/v1",  # point at the proxy
)

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello"}]
)
```

### LangChain

```python
from langchain.chat_models import init_chat_model

model = init_chat_model(
    model="claude-sonnet-4-6",
    base_url="http://localhost:8000",
    api_key="your-anthropic-key",
)
```

The proxy is a **drop-in replacement** — it speaks the same API format as the provider, so your application code doesn't need to know a cache exists. The only change is the `base_url`.

---

## Configuration

All settings are environment variables. Copy `.env.example` to `.env` and edit:

| Variable | Default | Description |
|----------|---------|-------------|
| `UPSTREAM_BASE_URL` | `https://api.anthropic.com` | Where to forward cache misses |
| `UPSTREAM_API_KEY` | — | API key for the upstream provider |
| `REDIS_URL` | `redis://localhost:6379` | Redis connection string |
| `DISTANCE_THRESHOLD` | `0.15` | Cosine distance cutoff for "similar enough" (0–2, lower = stricter) |
| `CACHE_TTL_SECONDS` | `3600` | How long entries live before expiring (0 = never) |
| `CACHE_KEY_MODE` | `full` | `full` (all messages) or `last_user` (latest user turn only) |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | HuggingFace model for embeddings |
| `SCOPE_BY_USER` | `false` | Isolate cache entries per user (set `true` for multi-user apps) |

### Tuning the distance threshold

`DISTANCE_THRESHOLD` is the most important knob. It's a cosine distance where:
- **Lower (e.g. 0.08)** = stricter matching, fewer hits, but safer — only very similar prompts match
- **Higher (e.g. 0.25)** = looser matching, more hits, but risks serving a cached answer to a loosely related question

Start at `0.15` and watch the hit ratio in Grafana. Tune from there based on your traffic.

---

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/v1/messages` | Anthropic-compatible chat endpoint |
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat endpoint |
| `GET` | `/healthz` | Liveness check |
| `GET` | `/readyz` | Readiness check (confirms Redis is reachable) |
| `GET` | `/metrics` | Prometheus metrics |
| `GET` | `/cache/stats` | Entry count and active config |
| `POST` | `/cache/flush` | Clear all cache entries |

### Per-request headers

| Header | Effect |
|--------|--------|
| `x-cache-bypass: true` | Skip cache for this request |
| `x-user-id: <id>` | Scope cache to this user (when `SCOPE_BY_USER=true`) |

Response headers on every proxied request:
- `X-Cache: HIT` or `X-Cache: MISS` — tells you which path was taken

---

## Observability

The Grafana dashboard (auto-provisioned at http://localhost:3000) shows:

- **Cache hit ratio** — what percentage of requests are being served from cache
- **Requests per second** by status (hit / miss)
- **Latency p95** — hits vs misses side by side (the difference is dramatic)
- **Cache lookup vs upstream latency** — embedding + Redis search time vs LLM call time
- **Tokens saved** — estimated tokens not sent to the upstream
- **Upstream errors** — 4xx, 5xx, network failures

Prometheus metrics are exposed at `/metrics`, all prefixed `scp_`:

```
scp_cache_hits_total
scp_cache_misses_total
scp_request_duration_seconds
scp_cache_lookup_duration_seconds
scp_upstream_duration_seconds
scp_tokens_saved_total
scp_cost_saved_usd_total
scp_upstream_errors_total
scp_cache_entries
```

---

## Multi-user safety

By default the cache is shared across all callers, which is ideal for general-knowledge questions. If your application returns anything **personalised** — user-specific data, private information, personalised recommendations — enable user scoping:

```
SCOPE_BY_USER=true
```

Then pass a user identifier on each request:

```python
client.messages.create(
    ...,
    extra_headers={"x-user-id": "user_abc123"}
)
```

Each user's cache entries are isolated — one user's cached response is never served to another.

---

## Running tests

```bash
pip install -r requirements.txt pytest
pytest -q
```

The test suite covers prompt key derivation, message flattening, multimodal content handling, and the SSE replay logic.

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `readyz` returns 503 | Redis isn't reachable. Make sure you're using `redis/redis-stack` not plain `redis` — the search module is required |
| First request is slow | The embedding model is loading. In Docker it's pre-baked into the image; subsequent requests are fast |
| Cache returns a wrong answer | `DISTANCE_THRESHOLD` is too high. Lower it and flush the cache with `POST /cache/flush` |
| Index dimension mismatch after changing models | Flush the cache and restart — the old index was built for a different embedding size |
| Grafana dashboard is empty | Send a few requests first, then check Prometheus → Status → Targets to confirm it can reach the proxy |

---

## Project background

Built as a learning project to deepen understanding of:
- Semantic similarity and vector embeddings
- Redis vector search (RedisVL)
- FastAPI async patterns (lifespan, streaming responses, SSE)
- Prometheus/Grafana observability
- Docker multi-container orchestration

The proxy is used in production with [FreeToBeKidz](https://github.com/lucasdotc/freetobekidz), a Telegram-based childcare assistant bot built with LangChain and the Anthropic API.

---

## License

MIT