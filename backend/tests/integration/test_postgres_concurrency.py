import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.core.errors import ServiceError
from app.core.security import Principal, hash_api_key
from app.db.models import (
    Account,
    ApiClient,
    IdempotencyKey,
    LedgerEntry,
    Transaction,
    User,
)
from app.services.reconciliation_service import ReconciliationService
from app.services.transfer_service import TransferCommand, TransferService

POSTGRES_TEST_URL = os.getenv("POSTGRES_TEST_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not POSTGRES_TEST_URL, reason="POSTGRES_TEST_URL is required"),
]


@pytest.fixture
def postgres_sessions():
    engine = create_engine(POSTGRES_TEST_URL, pool_size=20, max_overflow=0, pool_timeout=30)
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE ledger_entries, transactions, idempotency_keys, "
                "accounts, api_clients, users RESTART IDENTITY CASCADE"
            )
        )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


def seed(factory, *, balance_a=1_000, balance_b=1_000):
    with factory() as session:
        first_user = User(name="First", email="first@concurrency.test")
        second_user = User(name="Second", email="second@concurrency.test")
        session.add_all([first_user, second_user])
        session.flush()
        first_key = "tls_test_concurrency_first"
        second_key = "tls_test_concurrency_second"
        clients = [
            ApiClient(
                user_id=first_user.id,
                name="First client",
                key_prefix=first_key[:16],
                key_hash=hash_api_key(first_key),
            ),
            ApiClient(
                user_id=second_user.id,
                name="Second client",
                key_prefix=second_key[:16],
                key_hash=hash_api_key(second_key),
            ),
        ]
        accounts = [
            Account(
                user_id=first_user.id,
                balance=balance_a,
                opening_balance=balance_a,
                currency="INR",
            ),
            Account(
                user_id=second_user.id,
                balance=balance_b,
                opening_balance=balance_b,
                currency="INR",
            ),
        ]
        session.add_all([*clients, *accounts])
        session.commit()
        return (
            Principal(clients[0].id, first_user.id, clients[0].name),
            Principal(clients[1].id, second_user.id, clients[1].name),
            accounts[0].id,
            accounts[1].id,
        )


def seed_many(factory, *, account_count=6, balance=1_000):
    with factory() as session:
        user = User(name="Multi-account owner", email="multi@concurrency.test")
        session.add(user)
        session.flush()
        api_key = "tls_test_concurrency_multi"
        client = ApiClient(
            user_id=user.id,
            name="Multi-account client",
            key_prefix=api_key[:16],
            key_hash=hash_api_key(api_key),
        )
        accounts = [
            Account(
                user_id=user.id,
                balance=balance,
                opening_balance=balance,
                currency="INR",
            )
            for _ in range(account_count)
        ]
        session.add_all([client, *accounts])
        session.commit()
        return Principal(client.id, user.id, client.name), [account.id for account in accounts]


def execute_at_barrier(factory, barrier, command, key, principal):
    with factory() as session:
        barrier.wait()
        try:
            result = TransferService(session).execute(command, key, principal)
            return "ok", result.replayed
        except ServiceError as exc:
            return exc.code, False


def assert_reconciled(factory, *, transactions, entries):
    with factory() as session:
        report = ReconciliationService(session).reconcile()
        assert report.is_clean, report
        assert report.transactions_checked == transactions
        assert report.ledger_entries_checked == entries
        assert report.debit_total == report.credit_total
        assert report.net_ledger_total == 0
        assert report.total_reconciliation_difference == 0


@pytest.mark.concurrency
def test_competing_debits_cannot_overdraw(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions, balance_a=1_000, balance_b=0)
    barrier = threading.Barrier(2)
    command = TransferCommand(account_a, account_b, 800, "INR")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda key: execute_at_barrier(postgres_sessions, barrier, command, key, first),
                ["idem-overdraw-001", "idem-overdraw-002"],
            )
        )

    assert sorted(result[0] for result in results) == ["insufficient_funds", "ok"]
    with postgres_sessions() as session:
        assert session.get(Account, account_a).balance == 200
        assert session.scalar(select(func.count(Transaction.id))) == 1

    assert_reconciled(postgres_sessions, transactions=1, entries=2)


@pytest.mark.concurrency
def test_same_key_is_executed_exactly_once(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    barrier = threading.Barrier(2)
    command = TransferCommand(account_a, account_b, 100, "INR")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                execute_at_barrier,
                postgres_sessions,
                barrier,
                command,
                "idem-same-key-001",
                first,
            )
            for _ in range(2)
        ]
        results = [future.result(timeout=10) for future in futures]

    assert sorted(result[1] for result in results) == [False, True]
    with postgres_sessions() as session:
        assert session.scalar(select(func.count(Transaction.id))) == 1
        assert session.get(Account, account_a).balance == 900

    assert_reconciled(postgres_sessions, transactions=1, entries=2)


@pytest.mark.concurrency
def test_opposite_direction_transfers_do_not_deadlock(postgres_sessions):
    first, second, account_a, account_b = seed(postgres_sessions)
    barrier = threading.Barrier(2)
    commands = [
        (TransferCommand(account_a, account_b, 100, "INR"), "idem-ab-001", first),
        (TransferCommand(account_b, account_a, 100, "INR"), "idem-ba-001", second),
    ]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                execute_at_barrier,
                postgres_sessions,
                barrier,
                command,
                key,
                principal,
            )
            for command, key, principal in commands
        ]
        results = [future.result(timeout=10) for future in futures]

    assert [result[0] for result in results] == ["ok", "ok"]
    with postgres_sessions() as session:
        assert session.get(Account, account_a).balance == 1_000
        assert session.get(Account, account_b).balance == 1_000
        assert session.scalar(select(func.count(Transaction.id))) == 2

    assert_reconciled(postgres_sessions, transactions=2, entries=4)


@pytest.mark.concurrency
def test_one_hundred_competing_debits_have_exact_outcome(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions, balance_a=100, balance_b=0)
    requests = 100
    barrier = threading.Barrier(requests)
    command = TransferCommand(account_a, account_b, 2, "INR")

    with ThreadPoolExecutor(max_workers=requests) as pool:
        futures = [
            pool.submit(
                execute_at_barrier,
                postgres_sessions,
                barrier,
                command,
                f"idem-100-debits-{index:03d}",
                first,
            )
            for index in range(requests)
        ]
        results = [future.result(timeout=60) for future in futures]

    assert sum(result[0] == "ok" for result in results) == 50
    assert sum(result[0] == "insufficient_funds" for result in results) == 50
    with postgres_sessions() as session:
        assert session.get(Account, account_a).balance == 0
        assert session.get(Account, account_b).balance == 100
        assert session.scalar(select(func.count(Transaction.id))) == 50
    assert_reconciled(postgres_sessions, transactions=50, entries=100)


@pytest.mark.concurrency
@pytest.mark.chaos
def test_twenty_concurrent_matching_keys_commit_once(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    requests = 20
    barrier = threading.Barrier(requests)
    command = TransferCommand(account_a, account_b, 5, "INR")

    with ThreadPoolExecutor(max_workers=requests) as pool:
        futures = [
            pool.submit(
                execute_at_barrier,
                postgres_sessions,
                barrier,
                command,
                "idem-same-key-high-contention",
                first,
            )
            for _ in range(requests)
        ]
        results = [future.result(timeout=60) for future in futures]

    assert [result[0] for result in results].count("ok") == requests
    assert [result[1] for result in results].count(False) == 1
    assert [result[1] for result in results].count(True) == requests - 1
    with postgres_sessions() as session:
        assert session.get(Account, account_a).balance == 995
        assert session.get(Account, account_b).balance == 1_005
        assert session.scalar(select(func.count(Transaction.id))) == 1
    assert_reconciled(postgres_sessions, transactions=1, entries=2)


@pytest.mark.concurrency
def test_concurrent_same_key_different_payload_rejects_one(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    barrier = threading.Barrier(2)
    commands = [
        TransferCommand(account_a, account_b, 5, "INR"),
        TransferCommand(account_a, account_b, 7, "INR"),
    ]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                execute_at_barrier,
                postgres_sessions,
                barrier,
                command,
                "idem-conflicting-payloads",
                first,
            )
            for command in commands
        ]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(result[0] for result in results) == ["idempotency_key_reused", "ok"]
    with postgres_sessions() as session:
        transaction = session.scalar(select(Transaction))
        assert transaction.amount in {5, 7}
        assert session.scalar(select(func.count(Transaction.id))) == 1
    assert_reconciled(postgres_sessions, transactions=1, entries=2)


@pytest.mark.concurrency
def test_concurrent_multi_account_transfers_conserve_money(postgres_sessions):
    principal, account_ids = seed_many(postgres_sessions)
    requests = 60
    barrier = threading.Barrier(requests)
    work = [
        (
            TransferCommand(
                account_ids[index % len(account_ids)],
                account_ids[(index + 1) % len(account_ids)],
                1,
                "INR",
            ),
            f"idem-multi-{index:03d}",
        )
        for index in range(requests)
    ]

    with ThreadPoolExecutor(max_workers=requests) as pool:
        futures = [
            pool.submit(
                execute_at_barrier,
                postgres_sessions,
                barrier,
                command,
                key,
                principal,
            )
            for command, key in work
        ]
        results = [future.result(timeout=60) for future in futures]

    assert all(result == ("ok", False) for result in results)
    with postgres_sessions() as session:
        balances = list(session.scalars(select(Account.balance).where(Account.id.in_(account_ids))))
        assert balances == [1_000] * len(account_ids)
        assert sum(balances) == len(account_ids) * 1_000
    assert_reconciled(postgres_sessions, transactions=requests, entries=requests * 2)


@pytest.mark.reliability
def test_postgres_failure_after_ledger_flush_rolls_back_atomically(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    with postgres_sessions() as session:
        flushes = 0

        def fail_after_entries_flush(current_session, _):
            nonlocal flushes
            flushes += 1
            if flushes == 3:
                raise RuntimeError("controlled PostgreSQL pre-commit failure")

        event.listen(session, "after_flush_postexec", fail_after_entries_flush)
        try:
            with pytest.raises(RuntimeError, match="controlled PostgreSQL"):
                TransferService(session).execute(
                    TransferCommand(account_a, account_b, 100, "INR"),
                    "idem-postgres-atomicity",
                    first,
                )
        finally:
            event.remove(session, "after_flush_postexec", fail_after_entries_flush)

    with postgres_sessions() as session:
        assert session.get(Account, account_a).balance == 1_000
        assert session.get(Account, account_b).balance == 1_000
        assert session.scalar(select(func.count(Transaction.id))) == 0
        assert session.scalar(select(func.count(LedgerEntry.id))) == 0
        assert session.scalar(select(func.count(IdempotencyKey.id))) == 0
    assert_reconciled(postgres_sessions, transactions=0, entries=0)


@pytest.mark.reliability
def test_committed_postgres_transfer_replays_after_session_restart(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    command = TransferCommand(account_a, account_b, 100, "INR")
    with postgres_sessions() as session:
        original = TransferService(session).execute(command, "idem-postgres-restart", first)

    with postgres_sessions() as restarted_session:
        replay = TransferService(restarted_session).execute(command, "idem-postgres-restart", first)
        assert replay.replayed is True
        assert replay.payload == original.payload
        assert restarted_session.scalar(select(func.count(Transaction.id))) == 1
    assert_reconciled(postgres_sessions, transactions=1, entries=2)


def test_postgres_rejects_transaction_without_balanced_entries(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    with postgres_sessions() as session:
        idempotency = IdempotencyKey(
            client_id=first.client_id,
            endpoint="POST:/v1/transfers",
            key="idem-incomplete-001",
            request_hash="0" * 64,
            status="processing",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        session.add(idempotency)
        session.flush()
        session.add(
            Transaction(
                idempotency_key_id=idempotency.id,
                from_account_id=account_a,
                to_account_id=account_b,
                amount=100,
                currency="INR",
                status="completed",
            )
        )

        with pytest.raises(DBAPIError, match="exact debit and credit pair"):
            session.commit()


def test_postgres_rejects_transaction_with_account_currency_mismatch(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    with postgres_sessions() as session:
        idempotency = IdempotencyKey(
            client_id=first.client_id,
            endpoint="POST:/v1/transfers",
            key="idem-currency-invariant-001",
            request_hash="0" * 64,
            status="processing",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        session.add(idempotency)
        session.flush()
        transaction = Transaction(
            idempotency_key_id=idempotency.id,
            from_account_id=account_a,
            to_account_id=account_b,
            amount=100,
            currency="USD",
            status="completed",
        )
        session.add(transaction)
        session.flush()
        session.add_all(
            [
                LedgerEntry(
                    account_id=account_a,
                    transaction_id=transaction.id,
                    entry_type="debit",
                    amount=-100,
                    balance_after=900,
                ),
                LedgerEntry(
                    account_id=account_b,
                    transaction_id=transaction.id,
                    entry_type="credit",
                    amount=100,
                    balance_after=1_100,
                ),
            ]
        )

        with pytest.raises(DBAPIError, match="exact debit and credit pair"):
            session.commit()


def test_postgres_ledger_entries_are_immutable(postgres_sessions):
    first, _, account_a, account_b = seed(postgres_sessions)
    with postgres_sessions() as session:
        TransferService(session).execute(
            TransferCommand(account_a, account_b, 100, "INR"),
            "idem-immutable-001",
            first,
        )

    with postgres_sessions() as session:
        entry = session.scalar(select(LedgerEntry).limit(1))
        entry.balance_after += 1
        with pytest.raises(DBAPIError, match="ledger entries are immutable"):
            session.commit()
