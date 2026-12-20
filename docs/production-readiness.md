# Production readiness

## Implemented in this repository

- Explicit Alembic schema migrations.
- Non-root container and one-shot migration job.
- PostgreSQL health checks and separate liveness/readiness endpoints.
- Redis-backed per-client rate limiting.
- API-key authentication with HMAC hashes and account ownership checks.
- Structured JSON logs, request IDs, security headers, and Prometheus metrics.
- Bounded retries for PostgreSQL deadlock and serialization failures.
- Database connection validation and bounded connection pools.
- Stable problem-detail errors without internal exception disclosure.
- A reconciliation command that detects cached-balance drift from opening balance plus ledger.
- Unit, API, invariant, authorization, pagination and PostgreSQL concurrency tests.
- CI gates for formatting, lint, typing, coverage, migrations and concurrency.

## Required before handling real funds

This list requires deployment-specific systems and cannot be solved honestly by application code
alone:

- Store peppers, database credentials, and issued API keys in a managed secret store.
- Put TLS and an authenticated gateway in front of the service.
- Rotate API keys, support multiple active keys, record revocation events, and alert on misuse.
- Use a managed PostgreSQL service with point-in-time recovery; test restoration regularly.
- Add reconciliation workers, alerts, dashboards, SLOs and an incident runbook.
- Export traces through OpenTelemetry and connect metrics to an alert manager.
- Define retention and safe cleanup for idempotency response bodies.
- Add reversal/refund workflows as new postings; never relax ledger immutability.
- Add fraud, velocity, sanctions, dispute and manual-review systems where applicable.
- Perform threat modeling, penetration testing, dependency scanning and independent review.
- Decide regional, residency, privacy, audit, and regulatory requirements with specialists.
- Load test against the intended PostgreSQL instance and set evidence-based pool/timeout limits.

## Suggested service-level objectives

These are starting points to validate with load tests, not claims made by the repository:

- 99.95% successful transfer API availability, excluding caller errors.
- p99 transfer latency below 300 ms within the primary region.
- Zero accepted transfers with an unbalanced ledger.
- Zero duplicate transfers for a retained idempotency scope.
- Reconciliation lag below five minutes.

## Launch gates

1. CI passes on the exact release commit.
2. Migration upgrade and downgrade are tested on a sanitized production-sized snapshot.
3. Restore, credential rotation, dependency failure, and database failover drills pass.
4. Concurrency and soak tests show no overdrafts, duplicates, or balance drift.
5. Dashboards, alerts, ownership, escalation, rollback, and communication plans are approved.
6. Security and compliance reviews sign off for the deployment's actual use case.
