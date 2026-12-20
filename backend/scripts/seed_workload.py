import argparse
import json
import uuid

from app.core.security import generate_api_key, hash_api_key
from app.db.database import SessionLocal
from app.db.models import Account, ApiClient, User


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed isolated accounts for load/stress tests")
    parser.add_argument("--accounts", type=int, default=4)
    parser.add_argument("--balance", type=int, default=1_000_000)
    parser.add_argument("--currency", default="INR")
    args = parser.parse_args()
    if args.accounts < 2:
        parser.error("--accounts must be at least 2")
    if args.balance <= 0:
        parser.error("--balance must be positive")

    run_id = uuid.uuid4().hex[:12]
    api_key = generate_api_key()
    with SessionLocal.begin() as session:
        user = User(name=f"Workload {run_id}", email=f"workload-{run_id}@test.local")
        session.add(user)
        session.flush()
        client = ApiClient(
            user_id=user.id,
            name=f"Workload {run_id}",
            key_prefix=api_key[:16],
            key_hash=hash_api_key(api_key),
        )
        accounts = [
            Account(
                user_id=user.id,
                balance=args.balance,
                opening_balance=args.balance,
                currency=args.currency.upper(),
            )
            for _ in range(args.accounts)
        ]
        session.add_all([client, *accounts])
        session.flush()
        account_ids = [account.id for account in accounts]

    print(
        json.dumps(
            {
                "run_id": run_id,
                "api_key": api_key,
                "account_ids": account_ids,
                "opening_balance_each": args.balance,
                "currency": args.currency.upper(),
            }
        )
    )


if __name__ == "__main__":
    main()
