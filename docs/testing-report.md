# Ledger correctness and performance engineering report

Date: 2026-08-20

This report records observed results from a local Windows development machine. It is not a claim
about production capacity. The pre-implementation architecture audit is in
[`testing-audit.md`](testing-audit.md).

## 1. Architecture summary

The financial write path is a synchronous FastAPI request backed by one SQLAlchemy/PostgreSQL
transaction. A scoped idempotency claim, ordered `FOR UPDATE` account locks, both cached balance
updates, one transaction, two signed ledger entries, and the stored response commit together.
PostgreSQL deferred triggers enforce an exact debit/credit pair and ledger immutability. This pass
also added database enforcement that the transaction currency matches both account currencies.

There are no financial workers, queues, deposits, withdrawals, reversals, or external-rail
adapters. Those scenarios are out of scope for the present architecture rather than mocked.

## 2. Tests and tooling added

- Exact journal pair/account/amount and identifier uniqueness assertions.
- Invalid zero, negative, floating-point, overflow, and malformed-currency non-mutation tests.
- Five deterministic randomized 50-transfer sequences with reconciliation after every write.
- Same-request idempotency replay tests at 10, 100, and 1,000 calls.
- PostgreSQL concurrent same-key, different-payload, 100-withdrawal, and multi-account tests.
- Real failure injection after database flush but before commit on SQLite and PostgreSQL.
- Post-commit response-path failure and new-session replay tests.
- Real API-process restart and PostgreSQL restart replay checks.
- Comprehensive reconciliation counts and detection for malformed/missing pairs, orphans,
  duplicate IDs, currency mismatches, cached-balance drift, balance-snapshot drift, debit/credit
  totals, per-currency net totals, and total/absolute monetary difference.
- External HTTP load generator with TPS/RPS, p50/p95/p99, error, generator CPU, and peak Python
  allocation measurements.
- Deterministic mixed-operation stress runner and isolated workload seeder.
- CI marker split for integration, concurrency, reliability, load, stress, and manual-only chaos.

The workspace now has 53 executed automated cases: 40 fast backend cases, 12 PostgreSQL cases,
and one frontend server-render smoke case.

## 3. Commands executed

Representative commands (temporary dependency paths and ephemeral credentials omitted):

```bash
ruff format --check .
ruff check .
mypy app
pytest -m "not integration and not load and not stress and not chaos" \
  --cov=app --cov-report=term-missing --cov-fail-under=80
alembic downgrade base
alembic upgrade head
pytest tests/integration -m "not chaos and not load and not stress"
pytest tests/integration -m chaos

node node_modules/eslint/bin/eslint.js . --ignore-pattern dist --ignore-pattern .next
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vinext/dist/cli.js build
node --test tests/rendered-html.test.mjs

python scripts/load_test.py ... --transactions 1000 --concurrency 1
python scripts/load_test.py ... --transactions 1000 --concurrency 10
python scripts/load_test.py ... --transactions 1000 --concurrency 50
python scripts/load_test.py ... --transactions 10000 --concurrency 10
python scripts/stress_test.py ... --duration 30 --concurrency 10 --seed 20260820
python -m scripts.reconcile
```

The PostgreSQL suites and workloads used an isolated PostgreSQL 16.13 cluster bound only to
`127.0.0.1:55432`. The API workload used one local Uvicorn process on `127.0.0.1:58000`.

## 4. Correctness results

| Category | Result | Important metric |
|---|---|---|
| Ledger invariants | PASS | 0 violations |
| Idempotency | PASS | 0 duplicate transactions; 1,000-call replay passed |
| Concurrency | PASS | 0 double-spends or conservation failures |
| Atomicity | PASS | 0 partial commits after injected post-flush failure |
| Recovery | PASS | 0 lost and 0 duplicate transfers across API/DB restarts |
| Reconciliation | PASS | 0 mismatches; monetary difference 0 |
| Load correctness | PASS | 13,000/13,000 measured load transfers; 0 errors |
| Latency SLO | FAIL | 10k hot-pair p99 745.7 ms vs repository's suggested 300 ms |
| Stress | PASS | 0 errors and 0 invariant failures |
| Chaos/retry storm | PASS | 20 callers, 1 commit, 19 replays, 0 duplicates |

Backend fast suite: **40 passed**, 11 deselected, **91.99% coverage** (80% gate passed).
PostgreSQL suite: **11 non-chaos passed** and **1 chaos passed**.
Frontend: lint passed, TypeScript passed, production build passed, smoke test **1 passed**.
Static backend gates: Ruff format passed, Ruff lint passed, MyPy passed.

The fast suite emits 29 copies of one known `httpx` deprecation warning from FastAPI's legacy
test-client `app` shortcut; it does not affect test outcomes.

### High-contention outcomes

- Starting balance 100; 100 simultaneous transfers of 2: exactly 50 succeeded, 50 returned
  `insufficient_funds`, sender ended at 0, receiver at 100, and 50 transactions/100 entries
  reconciled cleanly.
- Twenty concurrent identical keys: one financial commit, 19 stored-response replays, and zero
  duplicate transactions.
- Sixty concurrent transfers around six accounts: all 60 committed, every account returned to
  1,000, total remained 6,000, and all 120 entries reconciled.
- Concurrent opposite-direction transfers completed without a deadlock and conserved both balances.

### Atomicity and recovery outcomes

An injected exception after the debit/credit flush but before commit left zero transactions, zero
entries, zero idempotency rows, and unchanged balances on both SQLite and PostgreSQL. A separate
failure raised after the database commit; retry returned the stored response without another
financial write.

A known transaction (`id=14720`) was committed, then replayed after a real API-process restart and
again after a real PostgreSQL stop/start. Both replays returned the identical body with
`Idempotent-Replayed: true`. The cumulative post-workload/recovery reconciliation checked 6
accounts, 14,720 transactions, and 29,440 entries: mismatches 0, missing entries 0, debit total
18,112, credit total 18,112, ledger net 0, and balance difference 0.

The isolated schema was subsequently reset with a successful Alembic downgrade/upgrade cycle and
the full PostgreSQL suites were rerun against the rebuilt schema.

## 5. Actual benchmark results

All transfer load cases targeted the same account pair, deliberately measuring a hot-row lock path.

| Transfers | Concurrency | TPS/RPS | p50 | p95 | p99 | Errors |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 1 | 41.39 | 23.5 ms | 26.2 ms | 29.1 ms | 0 |
| 1,000 | 10 | 61.67 | 105.9 ms | 405.1 ms | 595.4 ms | 0 |
| 1,000 | 50 | 61.56 | 467.4 ms | 2,421.0 ms | 2,832.6 ms | 0 |
| 10,000 | 10 | 55.24 | 117.6 ms | 496.0 ms | 745.7 ms | 0 |

For the 10,000-transfer case, wall time was 181.04 seconds, generator CPU time was 68.28 seconds,
and peak traced Python allocation in the generator was 19.44 MiB. These CPU/memory values describe
the load generator, not the API or PostgreSQL process.

Throughput flattened near 62 TPS while tail latency grew sharply between concurrency 10 and 50.
That behavior is consistent with serialization on one hot account pair. It is an inference from
the measured curve, not a database-profiler measurement.

A 100,000-transfer run was not executed: at the measured 55.24 TPS it would occupy this local
single-pair environment for roughly 30 minutes and add little information beyond the established
contention ceiling. It remains an opt-in reproducible workload.

## 6. Stress result

The 30-second, 10-client deterministic mixed workload completed 3,200 requests at 106.51 RPS:

- 1,718 new transfers;
- 162 idempotent retries;
- 642 account reads;
- 678 ledger reads;
- p50 90.6 ms, p95 132.8 ms, p99 158.1 ms;
- 0 HTTP/transport errors;
- 0 duplicate or lost transfers;
- final reconciliation difference 0.

## 7. Bugs and gaps found

### Fixed

1. **Database currency invariant:** a direct database writer could create a balanced USD transaction
   between INR accounts because the deferred trigger checked accounts/amounts but not currency.
   The trigger now rejects it, and a PostgreSQL regression test proves the constraint.
2. **Broken MyPy gate:** environment-provided required settings appeared as missing constructor
   arguments to MyPy. A narrow documented `type: ignore[call-arg]` fixes the gate without changing
   runtime validation.
3. **Incomplete reconciliation:** the previous command detected only cached-balance drift. It now
   reports structural, currency, snapshot, identifier, count, and monetary invariants.

No tested service-path race, duplicate, partial commit, balance loss, deadlock, or reconciliation
bug remains reproducible after these changes.

## 8. Remaining weaknesses

- The repository has no deposit, withdrawal, reversal/refund, worker, queue, or external settlement
  model, so those behaviors and message-redelivery cases cannot be tested.
- No process was killed at an arbitrary instruction during an in-flight database commit. The suite
  covers deterministic pre-commit failure, post-commit response failure, and real restarts after a
  durable commit; ambiguous network/commit failure still needs an infrastructure chaos harness.
- No managed-database failover, point-in-time restore, backup corruption, replica lag, or regional
  recovery drill was performed.
- The stress run lasted 30 seconds, not hours. Memory leaks, connection churn, and long-duration
  lock behavior remain unproven.
- The comprehensive reconciliation implementation scans account/entry history for balance-snapshot
  verification. Production-scale use needs batching/checkpoints and an alerting worker.
- PostgreSQL is the only complete invariant boundary. SQLite remains a fast contract-test database
  and does not reproduce locks, deferred triggers, or immutability.
- Idempotency TTL cleanup/retention and retry behavior after record expiry are not implemented or
  tested.
- The 10,000-transfer hot-pair p99 misses the repository's suggested 300 ms starting SLO. Database
  query/lock telemetry and workload-aware capacity work are required before setting an SLO.
- The frontend test stack emits a package-install policy warning for ignored dependency build
  scripts in this environment, although direct lint, typecheck, build, and smoke execution passed.

## 9. Overall assessment

The repository is now a strong portfolio-grade ledger core with credible automated evidence for
double-entry correctness, idempotency, atomicity, PostgreSQL concurrency, reconciliation, and basic
restart recovery. It is **not production-grade for real funds**: operational recovery, external
reconciliation, long soak/chaos, security/compliance controls, and the measured hot-account tail
latency must be addressed before launch.
