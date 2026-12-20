import argparse
import json
import math
import os
import statistics
import threading
import time
import tracemalloc
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(percentile_value * len(ordered)) - 1)
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run an HTTP transfer load baseline")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--api-key", default=os.getenv("LOAD_TEST_API_KEY"))
    parser.add_argument("--from-account", type=int, required=True)
    parser.add_argument("--to-account", type=int, required=True)
    parser.add_argument("--transactions", type=int, default=1_000)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--amount", type=int, default=1)
    parser.add_argument("--currency", default="INR")
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    if not args.api_key:
        parser.error("provide --api-key or LOAD_TEST_API_KEY")
    if args.transactions < 1 or args.concurrency < 1:
        parser.error("transactions and concurrency must be positive")

    run_id = uuid.uuid4().hex
    local = threading.local()

    def send(index: int) -> tuple[int, float, bool]:
        session = getattr(local, "session", None)
        if session is None:
            session = requests.Session()
            local.session = session
        body = {
            "from_account_id": args.from_account,
            "to_account_id": args.to_account,
            "amount": args.amount,
            "currency": args.currency.upper(),
            "description": f"load baseline {run_id}",
        }
        started = time.perf_counter()
        try:
            response = session.post(
                f"{args.url.rstrip('/')}/v1/transfers",
                json=body,
                headers={
                    "X-API-Key": args.api_key,
                    "Idempotency-Key": f"load-{run_id}-{index:08d}",
                },
                timeout=args.timeout,
            )
            return response.status_code, (time.perf_counter() - started) * 1_000, False
        except requests.RequestException:
            return 0, (time.perf_counter() - started) * 1_000, True

    tracemalloc.start()
    cpu_started = time.process_time()
    wall_started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(send, index) for index in range(args.transactions)]
        results = [future.result() for future in as_completed(futures)]
    wall_seconds = time.perf_counter() - wall_started
    cpu_seconds = time.process_time() - cpu_started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    statuses = Counter(status for status, _, _ in results)
    latencies = [latency for _, latency, _ in results]
    succeeded = statuses[201]
    transport_errors = sum(transport_error for _, _, transport_error in results)
    errors = args.transactions - succeeded
    report = {
        "workload": "http_transfer_load",
        "transactions_submitted": args.transactions,
        "concurrency": args.concurrency,
        "transactions_succeeded": succeeded,
        "errors": errors,
        "transport_errors": transport_errors,
        "error_rate_percent": errors * 100 / args.transactions,
        "wall_seconds": wall_seconds,
        "transactions_per_second": succeeded / wall_seconds,
        "requests_per_second": args.transactions / wall_seconds,
        "latency_ms": {
            "min": min(latencies),
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
            "max": max(latencies),
            "mean": statistics.fmean(latencies),
        },
        "status_counts": dict(sorted(statuses.items())),
        "load_generator_cpu_seconds": cpu_seconds,
        "load_generator_peak_python_memory_mib": peak_bytes / (1024 * 1024),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if errors == 0 else 1)


if __name__ == "__main__":
    main()
