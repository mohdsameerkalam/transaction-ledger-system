from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, IdempotencyKey, LedgerEntry, Transaction


class AccountRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def lock_pair(self, first_id: int, second_id: int) -> dict[int, Account]:
        statement = (
            select(Account)
            .where(Account.id.in_((first_id, second_id)))
            .order_by(Account.id)
            .with_for_update()
        )
        return {account.id: account for account in self.session.scalars(statement)}

    def get(self, account_id: int) -> Account | None:
        return self.session.get(Account, account_id)


class IdempotencyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def find(self, client_id: int, endpoint: str, key: str) -> IdempotencyKey | None:
        return self.session.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.client_id == client_id,
                IdempotencyKey.endpoint == endpoint,
                IdempotencyKey.key == key,
            )
        )


class TransactionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_visible(self, transaction_id: int, user_id: int) -> Transaction | None:
        sender = Account.__table__.alias("sender_account")
        receiver = Account.__table__.alias("receiver_account")
        statement = (
            select(Transaction)
            .join(sender, sender.c.id == Transaction.from_account_id)
            .join(receiver, receiver.c.id == Transaction.to_account_id)
            .where(
                Transaction.id == transaction_id,
                or_(sender.c.user_id == user_id, receiver.c.user_id == user_id),
            )
        )
        return self.session.scalar(statement)

    def list_ledger(self, account_id: int, after_id: int | None, limit: int) -> list[LedgerEntry]:
        statement = (
            select(LedgerEntry)
            .where(LedgerEntry.account_id == account_id)
            .order_by(LedgerEntry.id)
            .limit(limit)
        )
        if after_id is not None:
            statement = statement.where(LedgerEntry.id > after_id)
        return list(self.session.scalars(statement))
