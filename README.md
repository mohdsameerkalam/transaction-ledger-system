# Transaction Ledger System

A production-oriented money-transfer service built to demonstrate financial correctness,
concurrency control, idempotent APIs, and maintainable low-level design.

The service transfers integer minor units between same-currency accounts and records every
successful operation as an immutable, balanced pair of ledger entries.

## Why this project is different

This is not a CRUD demo. Its main deliverable is a set of explicit safety guarantees:

- A transfer either commits completely or has no effect.
- Concurrent debits cannot overdraw an account.
- Retrying the same request cannot create a second transfer.
- Opposite-direction transfers lock accounts in deterministic order and avoid application-level
  deadlocks.
- Every transfer has one debit and one equal credit.
- PostgreSQL prevents negative balances and rejects malformed ledger rows.
- Ledger rows cannot be updated or deleted; corrections require compensating entries.
- A caller can debit only accounts it owns.

See [Architecture](docs/architecture.md) for the design and failure analysis.

## Architecture

```mermaid
flowchart LR
    Client[Authenticated client] --> API[FastAPI controller]
    API --> Service[Transfer service]
    Service --> Idem[Idempotency claim]
    Service --> Repo[Repositories]
    Repo --> Locks[Ordered row locks]
    Locks --> Accounts[(Accounts)]
    Service --> Tx[(Transactions)]
    Service --> Ledger[(Immutable ledger)]
    API --> Redis[(Redis rate limits)]
    API --> Metrics[Prometheus metrics]
```

The HTTP, application, persistence, and domain-error concerns are separate. The controller
validates and translates HTTP. `TransferService` owns the use case. Repositories own query and
locking mechanics. PostgreSQL is the final invariant boundary.

## Technology

- Python 3.12, FastAPI and Pydantic
- SQLAlchemy 2 and PostgreSQL 16
- Alembic migrations
- Redis-backed distributed rate limiting
- Prometheus metrics and structured JSON logs
- Pytest, PostgreSQL concurrency tests, Ruff, MyPy and coverage enforcement
- Docker Compose and GitHub Actions
- React 19, TypeScript and vinext for the responsive operator console

## Product experience

`frontend/` contains **Kosha**, a complete responsive web console rather than a placeholder UI.
It includes a zero-setup demo workspace and can connect directly to this repository's authenticated
API. The main flows are:

- portfolio and per-account balance overview;
- reviewed transfers with safe retry using the same idempotency key;
- searchable debit/credit activity and transaction receipts;
- cursor-based ledger loading;
- in-memory API credentials that are never persisted to browser storage;
- mobile navigation, keyboard-visible focus states, accessible dialogs, empty states and errors.

## API

All money fields are integer minor units. For INR, `10000` means ₹100.00.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/transfers` | Create an atomic transfer |
| `GET` | `/v1/transfers/{id}` | Read a visible transaction |
| `GET` | `/v1/accounts/{id}` | Read an owned account |
| `GET` | `/v1/accounts/{id}/ledger` | Cursor-paginated ledger history |
| `GET` | `/health/live` | Process liveness |
| `GET` | `/health/ready` | Database readiness |
| `GET` | `/metrics` | Prometheus exposition |

Every protected request requires `X-API-Key`. Every transfer additionally requires a unique
`Idempotency-Key` between 8 and 255 characters.

```bash
curl -X POST http://localhost:8000/v1/transfers \
  -H "Content-Type: application/json" \
  -H "X-API-Key: tls_test_..." \
  -H "Idempotency-Key: checkout-order-18492" \
  -d '{
    "from_account_id": 1,
    "to_account_id": 2,
    "amount": 10000,
    "currency": "INR",
    "description": "Invoice 18492"
  }'
```

The first response is `201 Created`. A matching retry returns the stored response and the header
`Idempotent-Replayed: true`. Reusing the key with a different request returns `409 Conflict`.

Errors use a stable problem-details shape with `code`, `status`, `detail`, and `request_id`.

## Run locally

Prerequisites: Docker with Compose.

```powershell
cd backend
Copy-Item .env.example .env
```

Replace the example database password and API-key pepper in `.env`, then run:

```bash
docker compose up --build -d
docker compose exec app python -m scripts.seed_demo
docker compose exec app python -m scripts.reconcile
```

The seed command prints account IDs and prints a generated API key only when it creates the
client. Set `DEMO_API_KEY` before running it to use or rotate a known local key.

- API: <http://localhost:8000>
- Swagger: <http://localhost:8000/docs>
- ReDoc: <http://localhost:8000/redoc>

Start the web product in a second terminal:

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open <http://localhost:3000>. Choose **Demo workspace** to explore immediately, or select
**Connect API** and provide the local API URL, generated API key, and owned account IDs. The
backend allows the local frontend origin by default; production deployments should set
`ALLOWED_ORIGINS` to the exact deployed web origin.

Migrations run in a one-shot Compose service before the API starts. Application startup never
modifies the schema.

## Development checks

```bash
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

ruff format --check .
ruff check .
mypy app
pytest --cov=app --cov-report=term-missing --cov-fail-under=80

cd ../frontend
pnpm lint
pnpm exec tsc --noEmit
pnpm test
```

The backend suite is split into fast correctness/reliability tests, real PostgreSQL integration and
concurrency tests, and an opt-in retry-storm test:

```bash
pytest -m "not integration and not load and not stress and not chaos"
pytest tests/integration -m "not chaos and not load and not stress"
pytest tests/integration -m chaos
```

Load and stress runners target a separately seeded test environment; they are never part of normal
CI. Run full reconciliation after each workload:

```bash
python -m scripts.seed_workload --accounts 4 --balance 1000000
python scripts/load_test.py --api-key <test-key> --from-account 1 --to-account 2
python scripts/stress_test.py --api-key <test-key> --accounts 1 2 3 4 --duration 60
python -m scripts.reconcile
```

See [the pre-implementation test audit](docs/testing-audit.md) and
[the measured engineering report](docs/testing-report.md) for scope, results, and limitations.

The local suite uses SQLite for fast contract tests. The CI integration job provisions
PostgreSQL, applies Alembic migrations, and verifies:

- competing debits cannot overdraw;
- concurrent identical idempotency keys execute once;
- opposite-direction transfers do not deadlock.
- incomplete transaction postings are rejected by PostgreSQL;
- committed ledger entries cannot be mutated.

To run those tests manually:

```bash
set POSTGRES_TEST_URL=postgresql://ledger:password@localhost:5432/ledger_test
pytest tests/integration
```

## Repository map

```text
backend/
├── app/
│   ├── core/          # configuration, auth, errors, logging, metrics, limits
│   ├── db/            # engine and SQLAlchemy mappings
│   ├── repositories/  # persistence and lock-order details
│   ├── routes/        # thin HTTP adapters
│   ├── schemas/       # versioned API contracts
│   └── services/      # transfer and ledger use cases
├── migrations/        # reviewed schema history and PostgreSQL invariant triggers
├── scripts/           # demo seed and manual concurrency probe
└── tests/             # contract, invariant, authorization, query and concurrency tests
frontend/
├── app/               # responsive product UI, API client and deterministic demo data
├── public/            # product sharing artwork
├── tests/             # server-rendered product smoke test
└── worker/            # edge runtime entry point
```

## Scope boundaries

This repository demonstrates a ledger core, not a regulated banking product. A real deployment
would additionally require managed secrets, TLS termination, KMS-backed key rotation, compliance
controls, backups and restore drills, multi-region strategy, fraud/risk systems, reconciliation
against external rails, on-call ownership, SLOs, and an independent security review.

See [Production Readiness](docs/production-readiness.md) for the launch checklist and deliberate
trade-offs.
