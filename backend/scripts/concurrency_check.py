import argparse
import threading

import requests


def main():
    parser = argparse.ArgumentParser(description="Send concurrent idempotent transfers")
    parser.add_argument("--url", default="http://127.0.0.1:8000/transfer")
    parser.add_argument("--from-account", type=int, default=1)
    parser.add_argument("--to-account", type=int, default=2)
    parser.add_argument("--amount", type=float, default=10)
    parser.add_argument("--requests", type=int, default=2)
    parser.add_argument("--key", default="concurrency-demo-key")
    args = parser.parse_args()

    payload = {
        "from_account": args.from_account,
        "to_account": args.to_account,
        "amount": args.amount,
    }

    def send_request():
        response = requests.post(
            args.url,
            json=payload,
            headers={"Idempotency-Key": args.key},
            timeout=10,
        )
        print(response.status_code, response.text)

    threads = [threading.Thread(target=send_request) for _ in range(args.requests)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
