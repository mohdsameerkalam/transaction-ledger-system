import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import Account, LedgerEntry, Transaction
from tests.factories import create_scenario, payload


def post_transfer(client, scenario, key="idem-ledger-001", amount=1_000):
    headers = {**scenario.headers, "Idempotency-Key": key}
    return client.post("/v1/transfers", json=payload(scenario, amount), headers=headers)


def test_double_entry_ledger_is_balanced_and_complete(client, db_session):
    scenario = create_scenario(db_session, suffix="balanced")
    response = post_transfer(client, scenario)

    transaction = db_session.get(Transaction, response.json()["id"])
    entries = transaction.ledger_entries
    assert len(entries) == 2
    assert sum(entry.amount for entry in entries) == 0
    assert {entry.entry_type for entry in entries} == {"debit", "credit"}
    assert {entry.account_id for entry in entries} == {
        scenario.sender.id,
        scenario.receiver.id,
    }


def test_ledger_captures_balance_after_posting(client, db_session):
    scenario = create_scenario(db_session, suffix="snapshot")
    post_transfer(client, scenario, amount=2_000)

    debit = db_session.query(LedgerEntry).filter_by(entry_type="debit").one()
    credit = db_session.query(LedgerEntry).filter_by(entry_type="credit").one()
    assert debit.balance_after == 8_000
    assert credit.balance_after == 7_000


def test_database_rejects_negative_account_balance(db_session):
    scenario = create_scenario(db_session, suffix="negative-db")
    scenario.sender.balance = -1

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_database_rejects_incorrect_ledger_sign(client, db_session):
    scenario = create_scenario(db_session, suffix="sign")
    response = post_transfer(client, scenario)
    transaction_id = response.json()["id"]
    invalid = LedgerEntry(
        account_id=scenario.sender.id,
        transaction_id=transaction_id,
        entry_type="debit",
        amount=1,
        balance_after=1,
    )
    db_session.add(invalid)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_total_account_balance_is_conserved(client, db_session):
    scenario = create_scenario(db_session, suffix="conservation")
    before = sum(account.balance for account in db_session.query(Account))
    post_transfer(client, scenario, amount=3_333)
    db_session.expire_all()
    after = sum(account.balance for account in db_session.query(Account))

    assert before == after
