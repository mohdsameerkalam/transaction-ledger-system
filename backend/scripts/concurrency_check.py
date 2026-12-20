import argparse
import threading

import requests


def main() -> None:
    parser = argparse.ArgumentParser(description="Send concurrent idempotent transfers")
    parser.add_argument("--url", default="http://127.0.0.1:8000/v1/transfers")
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--from-account", type=int, required=True)
    parser.add_argument("--to-account", type=int, required=True)
    parser.add_argument("--amount", type=int, default=1_000, help="Integer minor units")
    parser.add_argument("--currency", default="INR")
    parser.add_argument("--requests", type=int, default=2)
    parser.add_argument("--key", default="concurrency-demo-key")
    args = parser.parse_args()

    body = {
        "from_account_id": args.from_account,
        "to_account_id": args.to_account,
        "amount": args.amount,
        "currency": args.currency,
    }
    barrier = threading.Barrier(args.requests)

    def send_request() -> None:
        barrier.wait()
        response = requests.post(
            args.url,
            json=body,
            headers={
                "X-API-Key": args.api_key,
                "Idempotency-Key": args.key,
            },
            timeout=10,
        )
        print(
            response.status_code,
            response.headers.get("Idempotent-Replayed"),
            response.text,
        )

    threads = [threading.Thread(target=send_request) for _ in range(args.requests)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
