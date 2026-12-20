from dataclasses import dataclass

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from app.db.models import Account, LedgerEntry, Transaction


@dataclass(frozen=True, slots=True)
class BalanceDiscrepancy:
    account_id: int
    stored_balance: int
    expected_balance: int

    @property
    def difference(self) -> int:
        return self.stored_balance - self.expected_balance


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    accounts_checked: int
    transactions_checked: int
    ledger_entries_checked: int
    balance_discrepancies: tuple[BalanceDiscrepancy, ...]
    malformed_transaction_ids: tuple[int, ...]
    orphan_transaction_ids: tuple[int, ...]
    orphan_entry_ids: tuple[int, ...]
    duplicate_transaction_ids: tuple[int, ...]
    duplicate_entry_ids: tuple[int, ...]
    currency_mismatch_transaction_ids: tuple[int, ...]
    balance_snapshot_mismatch_entry_ids: tuple[int, ...]
    missing_entries: int
    debit_total: int
    credit_total: int
    net_ledger_total: int
    currency_net_totals: dict[str, int]
    total_reconciliation_difference: int
    total_absolute_reconciliation_difference: int

    @property
    def mismatch_count(self) -> int:
        return (
            len(self.balance_discrepancies)
            + len(self.malformed_transaction_ids)
            + len(self.orphan_entry_ids)
            + len(self.duplicate_transaction_ids)
            + len(self.duplicate_entry_ids)
            + len(self.currency_mismatch_transaction_ids)
            + len(self.balance_snapshot_mismatch_entry_ids)
        )

    @property
    def is_clean(self) -> bool:
        return (
            self.mismatch_count == 0
            and self.net_ledger_total == 0
            and all(total == 0 for total in self.currency_net_totals.values())
        )


class ReconciliationService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def find_discrepancies(self) -> list[BalanceDiscrepancy]:
        ledger_total = func.coalesce(func.sum(LedgerEntry.amount), 0)
        expected = Account.opening_balance + ledger_total
        statement = (
            select(Account.id, Account.balance, expected.label("expected_balance"))
            .outerjoin(LedgerEntry, LedgerEntry.account_id == Account.id)
            .group_by(Account.id, Account.balance, Account.opening_balance)
            .having(Account.balance != expected)
            .order_by(Account.id)
        )
        return [
            BalanceDiscrepancy(
                account_id=row.id,
                stored_balance=row.balance,
                expected_balance=row.expected_balance,
            )
            for row in self.session.execute(statement)
        ]

    def reconcile(self) -> ReconciliationReport:
        balances = tuple(self.find_discrepancies())
        accounts_checked = self.session.scalar(select(func.count(Account.id))) or 0
        transactions_checked = self.session.scalar(select(func.count(Transaction.id))) or 0
        entries_checked = self.session.scalar(select(func.count(LedgerEntry.id))) or 0

        entry_count = func.count(LedgerEntry.id)
        entry_total = func.coalesce(func.sum(LedgerEntry.amount), 0)
        exact_debits = func.sum(
            case(
                (
                    (LedgerEntry.entry_type == "debit")
                    & (LedgerEntry.account_id == Transaction.from_account_id)
                    & (LedgerEntry.amount == -Transaction.amount),
                    1,
                ),
                else_=0,
            )
        )
        exact_credits = func.sum(
            case(
                (
                    (LedgerEntry.entry_type == "credit")
                    & (LedgerEntry.account_id == Transaction.to_account_id)
                    & (LedgerEntry.amount == Transaction.amount),
                    1,
                ),
                else_=0,
            )
        )
        transaction_rows = self.session.execute(
            select(
                Transaction.id,
                entry_count.label("entry_count"),
                entry_total.label("entry_total"),
                exact_debits.label("exact_debits"),
                exact_credits.label("exact_credits"),
            )
            .outerjoin(LedgerEntry, LedgerEntry.transaction_id == Transaction.id)
            .group_by(Transaction.id)
            .order_by(Transaction.id)
        )
        malformed: list[int] = []
        orphans: list[int] = []
        missing_entries = 0
        for row in transaction_rows:
            count = int(row.entry_count)
            if count == 0:
                orphans.append(row.id)
            missing_entries += max(0, 2 - count)
            if (
                count != 2
                or int(row.entry_total) != 0
                or int(row.exact_debits) != 1
                or int(row.exact_credits) != 1
            ):
                malformed.append(row.id)

        orphan_entries = tuple(
            self.session.scalars(
                select(LedgerEntry.id)
                .outerjoin(Transaction, Transaction.id == LedgerEntry.transaction_id)
                .where(Transaction.id.is_(None))
                .order_by(LedgerEntry.id)
            )
        )
        duplicate_transactions = tuple(
            self.session.scalars(
                select(Transaction.id)
                .group_by(Transaction.id)
                .having(func.count() > 1)
                .order_by(Transaction.id)
            )
        )
        duplicate_entries = tuple(
            self.session.scalars(
                select(LedgerEntry.id)
                .group_by(LedgerEntry.id)
                .having(func.count() > 1)
                .order_by(LedgerEntry.id)
            )
        )

        sender = aliased(Account)
        receiver = aliased(Account)
        currency_mismatches = tuple(
            self.session.scalars(
                select(Transaction.id)
                .join(sender, sender.id == Transaction.from_account_id)
                .join(receiver, receiver.id == Transaction.to_account_id)
                .where(
                    (Transaction.currency != sender.currency)
                    | (Transaction.currency != receiver.currency)
                )
                .order_by(Transaction.id)
            )
        )

        snapshot_mismatches: list[int] = []
        running_balances = {
            account.id: account.opening_balance
            for account in self.session.scalars(select(Account).order_by(Account.id))
        }
        for entry in self.session.scalars(
            select(LedgerEntry).order_by(LedgerEntry.account_id, LedgerEntry.id)
        ):
            running_balances[entry.account_id] += entry.amount
            if entry.balance_after != running_balances[entry.account_id]:
                snapshot_mismatches.append(entry.id)

        debit_total = (
            self.session.scalar(
                select(func.coalesce(func.sum(-LedgerEntry.amount), 0)).where(
                    LedgerEntry.entry_type == "debit"
                )
            )
            or 0
        )
        credit_total = (
            self.session.scalar(
                select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
                    LedgerEntry.entry_type == "credit"
                )
            )
            or 0
        )
        net_ledger_total = (
            self.session.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0))) or 0
        )
        currency_net_totals = {
            currency: int(total)
            for currency, total in self.session.execute(
                select(Transaction.currency, func.coalesce(func.sum(LedgerEntry.amount), 0))
                .join(LedgerEntry, LedgerEntry.transaction_id == Transaction.id)
                .group_by(Transaction.currency)
                .order_by(Transaction.currency)
            )
        }
        differences = [item.difference for item in balances]

        return ReconciliationReport(
            accounts_checked=accounts_checked,
            transactions_checked=transactions_checked,
            ledger_entries_checked=entries_checked,
            balance_discrepancies=balances,
            malformed_transaction_ids=tuple(malformed),
            orphan_transaction_ids=tuple(orphans),
            orphan_entry_ids=orphan_entries,
            duplicate_transaction_ids=duplicate_transactions,
            duplicate_entry_ids=duplicate_entries,
            currency_mismatch_transaction_ids=currency_mismatches,
            balance_snapshot_mismatch_entry_ids=tuple(snapshot_mismatches),
            missing_entries=missing_entries,
            debit_total=int(debit_total),
            credit_total=int(credit_total),
            net_ledger_total=int(net_ledger_total),
            currency_net_totals=currency_net_totals,
            total_reconciliation_difference=sum(differences),
            total_absolute_reconciliation_difference=sum(abs(value) for value in differences),
        )
