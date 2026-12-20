import sys

from app.db.database import SessionLocal
from app.services.reconciliation_service import ReconciliationService


def main() -> int:
    with SessionLocal() as session:
        report = ReconciliationService(session).reconcile()

    print(
        "Reconciliation summary: "
        f"accounts={report.accounts_checked} "
        f"transactions={report.transactions_checked} "
        f"entries={report.ledger_entries_checked} "
        f"mismatches={report.mismatch_count} "
        f"missing_entries={report.missing_entries} "
        f"debits={report.debit_total} "
        f"credits={report.credit_total} "
        f"ledger_net={report.net_ledger_total} "
        f"currency_nets={report.currency_net_totals} "
        f"balance_difference={report.total_reconciliation_difference} "
        f"absolute_balance_difference={report.total_absolute_reconciliation_difference}"
    )

    for item in report.balance_discrepancies:
        print(
            f"account_id={item.account_id} stored={item.stored_balance} "
            f"expected={item.expected_balance}"
        )
    if report.malformed_transaction_ids:
        print(f"malformed_transactions={list(report.malformed_transaction_ids)}")
    if report.orphan_transaction_ids:
        print(f"orphan_transactions={list(report.orphan_transaction_ids)}")
    if report.orphan_entry_ids:
        print(f"orphan_entries={list(report.orphan_entry_ids)}")
    if report.duplicate_transaction_ids:
        print(f"duplicate_transaction_ids={list(report.duplicate_transaction_ids)}")
    if report.duplicate_entry_ids:
        print(f"duplicate_entry_ids={list(report.duplicate_entry_ids)}")
    if report.currency_mismatch_transaction_ids:
        print(f"currency_mismatches={list(report.currency_mismatch_transaction_ids)}")
    if report.balance_snapshot_mismatch_entry_ids:
        print(f"balance_snapshot_mismatches={list(report.balance_snapshot_mismatch_entry_ids)}")

    return 0 if report.is_clean else 1


if __name__ == "__main__":
    sys.exit(main())
