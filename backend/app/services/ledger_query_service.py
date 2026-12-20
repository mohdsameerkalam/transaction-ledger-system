from sqlalchemy.orm import Session

from app.core.errors import AuthorizationError, ResourceNotFoundError
from app.core.security import Principal
from app.db.models import Account, LedgerEntry, Transaction
from app.repositories.ledger_repository import AccountRepository, TransactionRepository


class LedgerQueryService:
    def __init__(self, session: Session) -> None:
        self.accounts = AccountRepository(session)
        self.transactions = TransactionRepository(session)

    def get_account(self, account_id: int, principal: Principal) -> Account:
        account = self.accounts.get(account_id)
        if account is None:
            raise ResourceNotFoundError("Account")
        if account.user_id != principal.user_id:
            raise AuthorizationError("The caller does not own this account")
        return account

    def get_transaction(self, transaction_id: int, principal: Principal) -> Transaction:
        transaction = self.transactions.get_visible(transaction_id, principal.user_id)
        if transaction is None:
            raise ResourceNotFoundError("Transaction")
        return transaction

    def list_ledger(
        self,
        account_id: int,
        principal: Principal,
        after_id: int | None,
        limit: int,
    ) -> list[LedgerEntry]:
        self.get_account(account_id, principal)
        return self.transactions.list_ledger(account_id, after_id, limit)
