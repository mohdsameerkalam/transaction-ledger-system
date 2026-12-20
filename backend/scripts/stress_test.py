import argparse
import json
import math
import os
import random
import statistics
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests


@dataclass(frozen=True, slots=True)
class RecordedRequest:
    body: dict[str, object]
    key: str


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(percentile_value * len(ordered)) - 1)
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run sustained mixed ledger API traffic")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--api-key", default=os.getenv("LOAD_TEST_API_KEY"))
    parser.add_argument("--accounts", type=int, nargs="+", required=True)
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--currency", default="INR")
    parser.add_argument("--seed", type=int, default=20260820)
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    if not args.api_key:
        parser.error("provide --api-key or LOAD_TEST_API_KEY")
    if len(args.accounts) < 2:
        parser.error("provide at least two account IDs")
    if args.duration <= 0 or args.concurrency < 1:
        parser.error("duration and concurrency must be positive")

    base_url = args.url.rstrip("/")
    run_id = uuid.uuid4().hex
    deadline = time.perf_counter() + args.duration
    result_lock = threading.Lock()
    results: list[tuple[str, int, float]] = []
    retry_candidates: list[RecordedRequest] = []
    retry_lock = threading.Lock()

    def worker(worker_id: int) -> None:
        rng = random.Random(args.seed + worker_id)
        session = requests.Session()
        sequence = 0
        while time.perf_counter() < deadline:
            choice = rng.random()
            operation = "transfer"
            key = f"stress-{run_id}-{worker_id:03d}-{sequence:08d}"
            request_started = time.perf_counter()
            try:
                if choice < 0.55:
                    sender, receiver = rng.sample(args.accounts, 2)
                    body: dict[str, object] = {
                        "from_account_id": sender,
                        "to_account_id": receiver,
                        "amount": rng.randint(1, 5),
                        "currency": args.currency.upper(),
                    }
                    response = session.post(
                        f"{base_url}/v1/transfers",
                        json=body,
                        headers={"X-API-Key": args.api_key, "Idempotency-Key": key},
                        timeout=args.timeout,
                    )
                    if response.status_code == 201:
                        with retry_lock:
                            retry_candidates.append(RecordedRequest(body, key))
                elif choice < 0.75:
                    operation = "account_read"
                    account_id = rng.choice(args.accounts)
                    response = session.get(
                        f"{base_url}/v1/accounts/{account_id}",
                        headers={"X-API-Key": args.api_key},
                        timeout=args.timeout,
                    )
                elif choice < 0.95:
                    operation = "ledger_read"
                    account_id = rng.choice(args.accounts)
                    response = session.get(
                        f"{base_url}/v1/accounts/{account_id}/ledger?limit=25",
                        headers={"X-API-Key": args.api_key},
                        timeout=args.timeout,
                    )
                else:
                    operation = "idempotent_retry"
                    with retry_lock:
                        candidate = rng.choice(retry_candidates) if retry_candidates else None
                    if candidate is None:
                        sequence += 1
                        continue
                    response = session.post(
                        f"{base_url}/v1/transfers",
                        json=candidate.body,
                        headers={
                            "X-API-Key": args.api_key,
                            "Idempotency-Key": candidate.key,
                        },
                        timeout=args.timeout,
                    )
                status = response.status_code
            except requests.RequestException:
                status = 0
            latency = (time.perf_counter() - request_started) * 1_000
            with result_lock:
                results.append((operation, status, latency))
            sequence += 1

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(worker, worker_id) for worker_id in range(args.concurrency)]
        for future in futures:
            future.result()
    wall_seconds = time.perf_counter() - started

    latencies = [latency for _, _, latency in results]
    statuses = Counter(status for _, status, _ in results)
    operations = Counter(operation for operation, _, _ in results)
    errors = sum(status not in {200, 201} for _, status, _ in results)
    report = {
        "workload": "mixed_api_stress",
        "duration_target_seconds": args.duration,
        "wall_seconds": wall_seconds,
        "concurrency": args.concurrency,
        "requests": len(results),
        "requests_per_second": len(results) / wall_seconds,
        "errors": errors,
        "error_rate_percent": errors * 100 / len(results) if results else 0,
        "operation_counts": dict(sorted(operations.items())),
        "status_counts": dict(sorted(statuses.items())),
        "latency_ms": {
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
            "max": max(latencies),
            "mean": statistics.fmean(latencies),
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if errors == 0 else 1)


if __name__ == "__main__":
    main()
