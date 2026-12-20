from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "ledger_http_requests_total",
    "Total HTTP requests",
    ("method", "path", "status"),
)
HTTP_LATENCY = Histogram(
    "ledger_http_request_duration_seconds",
    "HTTP request latency",
    ("method", "path"),
)
TRANSFERS = Counter(
    "ledger_transfers_total",
    "Transfer execution outcomes",
    ("outcome",),
)
