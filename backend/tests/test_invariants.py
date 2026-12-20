import random

import pytest
from sqlalchemy import select

from app.core.security import Principal, hash_api_key
from app.db.models import Account, ApiClient, IdempotencyKey, LedgerEntry, Transaction, User
from app.services.transfer_service import TransferCommand, TransferService
from tests.factories import create_scenario, payload
from tests.ledger_assertions import reconcile_and_assert_clean


def financial_counts(db_session):
    return (
        db_session.query(Transaction).count(),
        db_session.query(LedgerEntry).count(),
        db_session.query(IdempotencyKey).count(),
        tuple(db_session.scalars(select(Account.balance).order_by(Account.id))),
    )


@pytest.mark.parametrize(
    "body_patch",
    [
        {"amount": 0},
        {"amount": -1},
        {"amount": 9_000_000_000_000_000_001},
        {"amount": 1.01},
        {"currency": "US"},
        {"currency": "US1"},
    ],
)
def test_invalid_requests_do_not_mutate_financial_state(client, db_session, body_patch):
    scenario = create_scenario(db_session, suffix="invalid-request")
    before = financial_counts(db_session)

    response = client.post(
        "/v1/transfers",
        json={**payload(scenario), **body_patch},
        headers=scenario.headers,
    )

    assert response.status_code == 422
    assert financial_counts(db_session) == before


def test_receiver_overflow_is_rejected_without_mutation(client, db_session):
    scenario = create_scenario(
        db_session,
        sender_balance=10,
        receiver_balance=9_000_000_000_000_000_000,
        suffix="overflow",
    )
    before = financial_counts(db_session)

    response = client.post("/v1/transfers", json=payload(scenario, 1), headers=scenario.headers)

    assert response.status_code == 422
    assert response.json()["code"] == "balance_limit_exceeded"
    assert financial_counts(db_session) == before


def test_successful_transaction_has_exact_unique_journal_pair(client, db_session):
    scenario = create_scenario(db_session, suffix="exact-pair")
    response = client.post("/v1/transfers", json=payload(scenario, 731), headers=scenario.headers)
    assert response.status_code == 201

    transaction = db_session.get(Transaction, response.json()["id"])
    entries = sorted(transaction.ledger_entries, key=lambda entry: entry.entry_type)
    assert [(entry.entry_type, entry.account_id, entry.amount) for entry in entries] == [
        ("credit", scenario.receiver.id, 731),
        ("debit", scenario.sender.id, -731),
    ]
    assert len({entry.id for entry in entries}) == 2
    report = reconcile_and_assert_clean(db_session)
    assert report.transactions_checked == 1
    assert report.ledger_entries_checked == 2


@pytest.mark.parametrize("seed", [7, 19, 43, 71, 101])
def test_deterministic_randomized_transfers_reconcile_after_every_write(db_session, seed):
    rng = random.Random(seed)
    owner = User(name=f"Random owner {seed}", email=f"random-{seed}@example.com")
    db_session.add(owner)
    db_session.flush()
    api_key = f"tls_test_random_{seed}_secret"
    api_client = ApiClient(
        user_id=owner.id,
        name="Randomized invariant client",
        key_prefix=api_key[:16],
        key_hash=hash_api_key(api_key),
    )
    accounts = [
        Account(
            user_id=owner.id,
            balance=50_000,
            opening_balance=50_000,
            currency="INR",
        )
        for _ in range(5)
    ]
    db_session.add_all([api_client, *accounts])
    db_session.commit()
    principal = Principal(api_client.id, owner.id, api_client.name)
    initial_total = sum(account.balance for account in accounts)

    for index in range(50):
        sender, receiver = rng.sample(accounts, 2)
        db_session.refresh(sender)
        amount = rng.randint(1, min(sender.balance, 1_000))
        result = TransferService(db_session).execute(
            TransferCommand(sender.id, receiver.id, amount, "INR"),
            f"random-{seed}-{index:04d}",
            principal,
        )
        assert result.status_code == 201
        report = reconcile_and_assert_clean(db_session)
        assert report.transactions_checked == index + 1
        assert report.ledger_entries_checked == (index + 1) * 2
        assert (
            sum(account.balance for account in db_session.scalars(select(Account))) == initial_total
        )
