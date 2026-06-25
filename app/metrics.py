from prometheus_client import Counter, Histogram

cache_hits = Counter("cache_hits_total", "Requests served from cache.")
cache_misses = Counter("cache_misses_total", "Requests forwarded upstream.")
request_seconds = Histogram("request_duration_seconds", "Time to handle a request.", ["cache_status"])