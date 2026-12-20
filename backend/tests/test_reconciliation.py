from app.db.models import LedgerEntry, Transaction
from app.services.reconciliation_service import ReconciliationService
from tests.factories import create_scenario, payload


def test_reconciliation_passes_after_transfers(client, db_session):
    scenario = create_scenario(db_session, suffix="reconcile-pass")
    for index in range(3):
        headers = {
            **scenario.headers,
            "Idempotency-Key": f"idem-reconcile-{index:03d}",
        }
        response = client.post("/v1/transfers", json=payload(scenario, 500), headers=headers)
        assert response.status_code == 201

    report = ReconciliationService(db_session).reconcile()
    assert report.is_clean
    assert report.accounts_checked == 2
    assert report.transactions_checked == 3
    assert report.ledger_entries_checked == 6
    assert report.debit_total == report.credit_total == 1_500
    assert report.net_ledger_total == 0
    assert report.currency_net_totals == {"INR": 0}


def test_reconciliation_detects_balance_drift(db_session):
    scenario = create_scenario(db_session, suffix="reconcile-drift")
    scenario.sender.balance += 1
    db_session.commit()

    discrepancies = ReconciliationService(db_session).find_discrepancies()

    assert len(discrepancies) == 1
    assert discrepancies[0].account_id == scenario.sender.id
    assert discrepancies[0].stored_balance - discrepancies[0].expected_balance == 1

    report = ReconciliationService(db_session).reconcile()
    assert not report.is_clean
    assert report.total_reconciliation_difference == 1
    assert report.total_absolute_reconciliation_difference == 1


def test_reconciliation_reports_incomplete_and_mismatched_transaction(db_session):
    scenario = create_scenario(db_session, suffix="reconcile-incomplete")
    transaction = Transaction(
        from_account_id=scenario.sender.id,
        to_account_id=scenario.receiver.id,
        amount=250,
        currency="USD",
        status="completed",
    )
    db_session.add(transaction)
    db_session.flush()
    db_session.add(
        LedgerEntry(
            account_id=scenario.sender.id,
            transaction_id=transaction.id,
            entry_type="debit",
            amount=-250,
            balance_after=scenario.sender.balance - 999,
        )
    )
    db_session.commit()

    report = ReconciliationService(db_session).reconcile()

    assert not report.is_clean
    assert report.malformed_transaction_ids == (transaction.id,)
    assert report.missing_entries == 1
    assert report.currency_mismatch_transaction_ids == (transaction.id,)
    assert len(report.balance_snapshot_mismatch_entry_ids) == 1
    assert report.net_ledger_total == -250
