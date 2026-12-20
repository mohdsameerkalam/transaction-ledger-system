import os

from app.core.security import generate_api_key, hash_api_key
from app.db.database import SessionLocal
from app.db.models import Account, ApiClient, User


def get_or_create_user(db, name: str, email: str) -> User:
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        user = User(name=name, email=email)
        db.add(user)
        db.flush()
    return user


def get_or_create_account(db, user: User, balance: int) -> Account:
    account = db.query(Account).filter(Account.user_id == user.id).first()
    if account is None:
        account = Account(
            user_id=user.id,
            balance=balance,
            opening_balance=balance,
            currency="INR",
        )
        db.add(account)
        db.flush()
    return account


def main() -> None:
    db = SessionLocal()
    try:
        sender = get_or_create_user(db, "Demo Sender", "sender@demo.local")
        receiver = get_or_create_user(db, "Demo Receiver", "receiver@demo.local")
        sender_account = get_or_create_account(db, sender, 100_000)
        receiver_account = get_or_create_account(db, receiver, 50_000)

        api_key = os.getenv("DEMO_API_KEY") or generate_api_key()
        client = db.query(ApiClient).filter(ApiClient.user_id == sender.id).first()
        created_client = client is None
        if client is None:
            client = ApiClient(
                user_id=sender.id,
                name="Demo CLI",
                key_prefix=api_key[:16],
                key_hash=hash_api_key(api_key),
            )
            db.add(client)
        elif os.getenv("DEMO_API_KEY"):
            client.key_prefix = api_key[:16]
            client.key_hash = hash_api_key(api_key)

        db.commit()
        print("Demo data is ready (all amounts are paise):")
        print(f"  sender_account_id={sender_account.id} balance={sender_account.balance}")
        print(f"  receiver_account_id={receiver_account.id} balance={receiver_account.balance}")
        if os.getenv("DEMO_API_KEY") or created_client:
            print(f"  api_key={api_key}")
        else:
            print("  API key already exists; set DEMO_API_KEY to rotate it")
    finally:
        db.close()


if __name__ == "__main__":
    main()
