from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.security import hash_api_key
from app.db.models import Account, ApiClient, User


@dataclass(slots=True)
class AccountScenario:
    sender: Account
    receiver: Account
    owner: User
    receiver_owner: User
    api_key: str

    @property
    def headers(self) -> dict[str, str]:
        return {
            "X-API-Key": self.api_key,
            "Idempotency-Key": "idem-default-001",
        }


def create_scenario(
    db: Session,
    *,
    sender_balance: int = 10_000,
    receiver_balance: int = 5_000,
    currency: str = "INR",
    sender_status: str = "active",
    receiver_status: str = "active",
    suffix: str = "default",
) -> AccountScenario:
    owner = User(name="Sender", email=f"sender-{suffix}@example.com")
    receiver_owner = User(name="Receiver", email=f"receiver-{suffix}@example.com")
    db.add_all([owner, receiver_owner])
    db.flush()

    api_key = f"tls_test_{suffix}_secret_value"
    client = ApiClient(
        user_id=owner.id,
        name="Test client",
        key_prefix=api_key[:16],
        key_hash=hash_api_key(api_key),
    )
    sender = Account(
        user_id=owner.id,
        balance=sender_balance,
        opening_balance=sender_balance,
        currency=currency,
        status=sender_status,
    )
    receiver = Account(
        user_id=receiver_owner.id,
        balance=receiver_balance,
        opening_balance=receiver_balance,
        currency=currency,
        status=receiver_status,
    )
    db.add_all([client, sender, receiver])
    db.commit()
    return AccountScenario(sender, receiver, owner, receiver_owner, api_key)


def payload(scenario: AccountScenario, amount: int = 1_000) -> dict[str, object]:
    return {
        "from_account_id": scenario.sender.id,
        "to_account_id": scenario.receiver.id,
        "amount": amount,
        "currency": scenario.sender.currency,
        "description": "Test transfer",
    }
