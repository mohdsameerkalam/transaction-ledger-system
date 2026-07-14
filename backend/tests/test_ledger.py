from app.db import models


def create_accounts(db_session, sender_balance=10_000, receiver_balance=5_000):
    sender_user = models.User(name="Sender", email="ledger-sender@example.com")
    receiver_user = models.User(name="Receiver", email="ledger-receiver@example.com")
    db_session.add_all([sender_user, receiver_user])
    db_session.flush()

    sender = models.Account(user_id=sender_user.id, balance=sender_balance)
    receiver = models.Account(user_id=receiver_user.id, balance=receiver_balance)
    db_session.add_all([sender, receiver])
    db_session.commit()
    return sender, receiver


def test_ledger_balance_invariant(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 50},
        headers={"idempotency-key": "ledger-test-1"},
    )

    assert response.status_code == 200
    transaction = db_session.query(models.Transaction).one()
    entries = (
        db_session.query(models.LedgerEntry)
        .filter(models.LedgerEntry.transaction_id == transaction.id)
        .all()
    )
    assert sum(entry.amount for entry in entries) == 0


def test_exactly_two_ledger_entries_are_created(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 20},
        headers={"idempotency-key": "ledger-test-2"},
    )

    assert response.status_code == 200
    transaction = db_session.query(models.Transaction).one()
    entries = (
        db_session.query(models.LedgerEntry)
        .filter(models.LedgerEntry.transaction_id == transaction.id)
        .all()
    )
    assert len(entries) == 2


def test_ledger_debit_and_credit_are_correct(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 30},
        headers={"idempotency-key": "ledger-test-3"},
    )

    assert response.status_code == 200
    transaction = db_session.query(models.Transaction).one()
    amounts = [
        entry.amount
        for entry in db_session.query(models.LedgerEntry)
        .filter(models.LedgerEntry.transaction_id == transaction.id)
        .all()
    ]
    assert sorted(amounts) == [-3000, 3000]


def test_failure_creates_no_partial_ledger_entries(client, db_session):
    sender, receiver = create_accounts(db_session, sender_balance=1000)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 50},
        headers={"idempotency-key": "ledger-test-4"},
    )

    assert response.status_code == 400
    assert db_session.query(models.Transaction).count() == 0
    assert db_session.query(models.LedgerEntry).count() == 0
