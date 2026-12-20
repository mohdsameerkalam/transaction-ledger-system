# Ledger test audit (pre-implementation)

Date: 2026-08-20

## System and write-path summary

This repository is a synchronous FastAPI and SQLAlchemy account-to-account transfer service. It
does not contain a background ledger worker, message queue, outbox, deposit endpoint, withdrawal
endpoint, reversal workflow, or external-rail integration. The browser worker in `frontend/` is a
web runtime adapter and does not participate in financial writes.

The only financial write path is `POST /v1/transfers`:

1. API-key authentication resolves a caller to an API client and user.
2. `TransferService` validates integer minor-unit amount and currency syntax.
3. An idempotency row is inserted under the unique scope `(client_id, endpoint, key)`.
4. Both account rows are selected in ascending account-ID order with `FOR UPDATE`.
5. Ownership, account state, currency, funds, and receiver overflow are checked.
6. Both cached balances are updated; one transaction and a debit/credit pair are inserted.
7. The response is stored on the idempotency record in the same database transaction.
8. `Session.commit()` is the durability boundary.

No application state is meant to become durable before that final commit. A rollback removes the
idempotency claim, balance updates, transaction, entries, and cached response together.

## Database guarantees

Production uses PostgreSQL 16 through an Alembic-managed schema. The application does not set an
explicit isolation level, so it uses the PostgreSQL/driver default (normally `READ COMMITTED`).
Correctness under concurrent transfers therefore depends on ordered row-level account locks,
unique constraints, ordinary transaction atomicity, and database constraints rather than on
serializable isolation.

Portable constraints reject negative cached balances, non-positive transaction amounts, same-side
accounts, invalid ledger signs, zero entries, and duplicate debit/credit sides. PostgreSQL adds
deferred constraint triggers that require exactly one matching debit and credit whose signed total
is zero, and a trigger that rejects update or deletion of committed ledger entries.

Cached account balances are not database-derived and can be changed independently by privileged
SQL. The reconciliation path is therefore a required detective control.

## Idempotency and retry behavior

The idempotency request hash covers the full transfer command. A matching completed request returns
the stored status/body; the same key with a different payload returns a deterministic conflict. An
in-flight claim returns a conflict. The idempotency claim and transfer commit atomically, which
supports retry after a response is lost.

The service retries PostgreSQL deadlocks (`40P01`) and serialization failures (`40001`) up to the
configured bound. It does not retry arbitrary connection failures because their commit outcome can
be ambiguous; callers are instructed to retry with the same idempotency key. There is no automated
process/container restart harness in the current repository.

## Balance and journal model

All amounts are signed 64-bit integer minor units. An account stores `opening_balance` and a mutable
cached `balance`. A successful transfer creates one negative sender debit and one positive receiver
credit. The intended account invariant is:

`balance = opening_balance + SUM(ledger_entry.amount)`

The intended transaction invariant is two entries, one debit and one credit, matching the
transaction accounts/currency/amount, with a signed sum of zero.

## Existing tests and tooling

Before this hardening pass the workspace contains:

- 20 fast SQLite API/contract/invariant/query/reconciliation tests;
- 5 PostgreSQL tests for competing debits, concurrent idempotency, lock ordering, deferred balance
  enforcement, and ledger immutability;
- 1 frontend server-render smoke test;
- Ruff formatting/lint, MyPy, and an 80% backend coverage gate in GitHub Actions.

The SQLite fixture uses a real SQLAlchemy transaction and real database constraints, but it cannot
exercise PostgreSQL row locks, isolation, deferred triggers, or ledger immutability. The existing
PostgreSQL tests use real sessions and barriers rather than mocking transaction boundaries.

There is no checked-in benchmark, soak/stress harness, crash/restart harness, failure-injection
fixture, comprehensive reconciliation report, or CI marker split for reliability/load/chaos.

## Gaps to close in this pass

1. Verify identifier uniqueness, exact account/amount mapping, invalid-input non-mutation, integer
   bounds, and balance/ledger agreement across deterministic randomized sequences.
2. Exercise 10/100/1,000 sequential idempotent replays and higher-contention duplicate calls.
3. Test rollback after a real mid-transaction flush and replay after a committed response is lost.
4. Expand reconciliation to count accounts, transactions, and entries and report malformed pairs,
   orphans, currency mismatches, duplicates, balance differences, and total monetary difference.
5. Add high-contention PostgreSQL conservation, overdraft, idempotency, and atomicity tests.
6. Add opt-in reliability, load, stress, and controlled-failure categories so expensive tests do
   not run in the normal unit job.
7. Establish measured local baselines only for workloads the available environment can execute;
   do not extrapolate them to production.

## Known architecture limits for requested scenarios

- Deposit/withdrawal and reversal behavior cannot be tested because those commands do not exist.
- Queue redelivery and worker termination cannot be tested because there is no queue or financial
  worker.
- External reconciliation cannot be tested because there is no external statement/rail adapter.
- True database crash/failover and point-in-time restore require isolated infrastructure and are
  intentionally not safe normal-CI operations.
- CPU and process-memory attribution is unreliable when tests run in-process; the benchmark will
  report it only if measured with a dedicated process.

The smallest safe approach is to strengthen service/database integration tests, add an opt-in
benchmark and stress runner, and document the remaining infrastructure drills rather than inventing
guarantees the current architecture cannot provide.
