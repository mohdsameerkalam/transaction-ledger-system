from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Account, LedgerEntry, Transaction
from app.services.reconciliation_service import ReconciliationReport, ReconciliationService


def reconcile_and_assert_clean(session: Session) -> ReconciliationReport:
    session.expire_all()
    report = ReconciliationService(session).reconcile()
    assert report.is_clean, report
    assert report.debit_total == report.credit_total
    assert report.net_ledger_total == 0
    assert all(total == 0 for total in report.currency_net_totals.values())

    transaction_ids = list(session.scalars(select(Transaction.id)))
    entry_ids = list(session.scalars(select(LedgerEntry.id)))
    assert len(transaction_ids) == len(set(transaction_ids))
    assert len(entry_ids) == len(set(entry_ids))

    for account in session.scalars(select(Account)):
        ledger_sum = sum(
            session.scalars(select(LedgerEntry.amount).where(LedgerEntry.account_id == account.id))
        )
        assert account.balance == account.opening_balance + ledger_sum
    return report
