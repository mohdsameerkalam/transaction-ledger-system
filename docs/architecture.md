# Architecture and low-level design

## Design goals

The design optimizes for correctness, auditability, understandable failure behavior, and ease of
testing. Availability is important, but the service refuses a transfer when it cannot prove the
result is safe.

## Component responsibilities

| Component | Responsibility | Must not own |
|---|---|---|
| Route | HTTP validation, authentication wiring, status and headers | Transaction rules or SQL |
| Transfer service | Orchestrate one transfer and its failure semantics | HTTP framework behavior |
| Query service | Enforce visibility for reads | Mutating balances |
| Repository | SQL query shape, deterministic locking, pagination | Business policy |
| SQLAlchemy model | Persistence mapping and portable constraints | Request parsing |
| Alembic migration | Production schema, triggers and upgrade history | Runtime feature logic |
| PostgreSQL | Atomicity, isolation, foreign keys and final invariants | Caller authentication |

This separation keeps rules independently testable without creating abstraction layers that only
forward method calls.

## Transfer sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant S as TransferService
    participant P as PostgreSQL

    C->>A: POST /v1/transfers + API key + idempotency key
    A->>P: Authenticate hashed API key
    A->>S: TransferCommand + Principal
    S->>P: INSERT scoped idempotency claim
    alt matching completed key
        P-->>S: Unique conflict, then stored response
        S-->>A: Replayed result
    else new key
        S->>P: SELECT both accounts ORDER BY id FOR UPDATE
        S->>S: Validate ownership, state, currency, funds and bounds
        S->>P: Update both balances
        S->>P: Insert transaction and two ledger entries
        S->>P: Store response and COMMIT
        P->>P: Deferred trigger verifies two entries sum to zero
        S-->>A: Created result
    end
    A-->>C: Response + replay and request-ID headers
```

## Deadlock avoidance

A naive transfer locks the sender and then the receiver. Concurrent `A → B` and `B → A` requests
can therefore wait on each other. `AccountRepository.lock_pair` loads both rows in ascending
account-ID order, so every transfer acquires locks in the same global order.

PostgreSQL can still report a deadlock or serialization failure involving other operations. The
service recognizes SQLSTATE `40P01` and `40001`, rolls back the entire attempt, and performs a
small bounded exponential retry. Exhaustion returns `503`; the caller retries with the same
idempotency key.

## Idempotency state machine

The unique scope is `(api_client, endpoint, key)`, not a global user-controlled string.

```mermaid
stateDiagram-v2
    [*] --> Processing: unique claim
    Processing --> Completed: transfer and response commit atomically
    Processing --> [*]: transaction rollback
    Completed --> Completed: matching retry replays response
    Completed --> Conflict: different request hash
```

The claim, balance changes, transaction, ledger entries, and cached response share one database
transaction. There is no committed state where money moved but the idempotent response is absent.

API keys are stored as HMAC-SHA256 digests using a deployment pepper. Plain keys are displayed
only when created or deliberately rotated.

## Ledger invariants

Application rules:

1. Amount is a positive integer minor unit.
2. Both accounts are active and use the requested ISO-4217 currency.
3. The authenticated owner owns the debit account.
4. The sender has sufficient funds.
5. Exactly one debit and one credit are posted with balance snapshots.

Database rules:

- Account balances cannot be negative.
- Transaction amounts must be positive and accounts must differ.
- Each transaction can have at most one debit and one credit side.
- Debit values are negative and credit values are positive.
- Foreign keys use restrictive deletion behavior.
- A deferred PostgreSQL constraint trigger requires exactly two entries whose sum is zero.
- A PostgreSQL trigger rejects ledger updates and deletes.

Balances are a locked, transactional cache of the ledger state. A production reconciliation job
should periodically compare each balance with the sum of its entries and page on differences.

## Money representation

Amounts are signed 64-bit integer minor units in PostgreSQL and JSON integers at the API boundary.
Floating point never enters the transfer path. Currency belongs to accounts, transactions, and
requests, which prevents ambiguous interpretation and cross-currency transfers without an
explicit FX domain.

The API caps amounts below the signed 64-bit maximum and checks receiver overflow before posting.

## Error semantics

- `401`: missing, invalid, or inactive API client.
- `403`: valid client attempting to access or debit another owner's account.
- `404`: caller-visible resource does not exist.
- `409`: idempotency conflict or an unresolved in-progress request.
- `422`: valid syntax that violates a transfer business rule.
- `429`: distributed caller rate limit exceeded.
- `503`: database concurrency failure exhausted safe retries.

Every application error has a stable machine code and request ID. Logs are structured JSON and do
not contain API keys.

## Deliberate trade-offs

- Synchronous SQLAlchemy is used because row-locking work is database-bound and FastAPI runs sync
  routes in its thread pool. This keeps transaction boundaries straightforward.
- Cursor pagination uses monotonically increasing ledger IDs rather than offsets, avoiding page
  drift and large offset scans.
- A single-currency transfer is rejected instead of hiding foreign-exchange policy in the ledger.
- Ledger immutability is enforced in PostgreSQL; SQLite tests verify portable constraints, while
  PostgreSQL CI verifies production-specific behavior and concurrency.
