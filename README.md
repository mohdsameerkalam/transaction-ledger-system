# Transaction Ledger System

Status: This project is currently in progress.

A backend service for safe account-to-account money transfers using FastAPI, PostgreSQL, SQLAlchemy, idempotency keys, row-level locking, and a double-entry ledger.

The service stores money in the smallest currency unit (paise) and records every successful transfer as two balanced ledger entries: one debit and one credit.

## Features

- Atomic account-to-account transfers
- Double-entry ledger accounting
- Idempotent transfer requests
- PostgreSQL row-level locking with `SELECT ... FOR UPDATE`
- Integer-based money storage to avoid floating-point errors
- Validation for positive amounts and two-decimal precision
- Protection against same-account transfers
- Per-IP transfer rate limiting
- Docker and Docker Compose support
- Automated API and ledger-invariant tests
- GitHub Actions test workflow
- Interactive OpenAPI documentation

## Tech Stack

- Python 3.10
- FastAPI
- SQLAlchemy
- PostgreSQL 15
- Pydantic
- SlowAPI
- Pytest
- Docker Compose

## Architecture

```mermaid
flowchart LR
    Client[API Client] --> API[FastAPI Transfer API]
    API --> Rate[Rate Limiter]
    API --> Idem[Idempotency Check]
    Idem --> Lock[Account Row Locks]
    Lock --> Tx[Transaction Record]
    Tx --> Ledger[Double-Entry Ledger]
    Ledger --> DB[(PostgreSQL)]
```

A successful transfer is committed as one database transaction. If any step fails, the balance updates, transaction record, ledger entries, and idempotency record are rolled back together.

## Project Structure

```text
transactions-ledger-system/
├── .github/
│   └── workflows/
│       └── tests.yml
├── backend/
│   ├── app/
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── rate_limiter.py
│   │   ├── db/
│   │   │   ├── database.py
│   │   │   └── models.py
│   │   ├── routes/
│   │   │   └── transfer_routes.py
│   │   ├── schemas/
│   │   │   └── transfer.py
│   │   └── main.py
│   ├── scripts/
│   │   ├── concurrency_check.py
│   │   └── seed_demo.py
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── test_ledger.py
│   │   └── test_transfer.py
│   ├── .env.example
│   ├── docker-compose.yml
│   ├── Dockerfile
│   ├── pytest.ini
│   ├── requirements-dev.txt
│   └── requirements.txt
├── .gitignore
└── README.md
```

## Run with Docker

### 1. Open the backend directory

```bash
cd backend
```

### 2. Create the environment file

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

The default configuration is designed for Docker Compose:

```env
APP_NAME=Transaction Ledger System
APP_ENV=development
DATABASE_URL=postgresql://postgres:postgres123@db:5432/ledger_db
```

### 3. Start the application

```bash
docker compose up --build
```

The services will be available at:

- API: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- PostgreSQL: `localhost:5432`

### 4. Create demo accounts

Open another terminal in the `backend` directory:

```bash
docker compose exec app python scripts/seed_demo.py
```

The script prints the generated account IDs and balances.

## API Usage

### Health check

```http
GET /health
```

```bash
curl http://localhost:8000/health
```

Example response:

```json
{
  "status": "ok",
  "app_name": "Transaction Ledger System",
  "environment": "development"
}
```

### Transfer money

```http
POST /transfer
```

Every transfer requires a unique `Idempotency-Key` header.

```bash
curl -X POST http://localhost:8000/transfer \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: transfer-001" \
  -d '{
    "from_account": 1,
    "to_account": 2,
    "amount": 100.00
  }'
```

Example response:

```json
{
  "message": "Transfer completed successfully",
  "transaction_id": 1,
  "from_account": 1,
  "to_account": 2,
  "sender_balance": 900.0,
  "receiver_balance": 600.0
}
```

Repeating the same request with the same idempotency key returns the original response without transferring the money again. Reusing the key with a different request is rejected.

## Transfer Rules

- The amount must be greater than zero.
- The amount can contain at most two decimal places.
- Sender and receiver accounts must be different.
- The sender must have sufficient funds.
- An `Idempotency-Key` header is required.
- A single idempotency key cannot represent different requests.
- Each successful transaction creates exactly two ledger entries whose sum is zero.

## Local Development

PostgreSQL must be running locally before starting the API without Docker.

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

```bash
# macOS/Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements-dev.txt
```

Create `.env` from `.env.example` and change the database hostname from `db` to `localhost`:

```env
DATABASE_URL=postgresql://postgres:postgres123@localhost:5432/ledger_db
```

Start the API:

```bash
uvicorn app.main:app --reload
```

## Tests

Run the complete test suite from the `backend` directory:

```bash
pytest
```

The tests use an isolated in-memory SQLite database and cover:

- Successful transfers
- Insufficient balances
- Missing and reused idempotency keys
- Duplicate request handling
- Invalid accounts
- Negative amounts
- Invalid decimal precision
- Same-account transfers
- Balanced ledger entries
- Atomic rollback on failure

## Concurrency Check

After starting the Docker services and creating demo accounts, send concurrent requests with the same idempotency key:

```bash
python scripts/concurrency_check.py \
  --from-account 1 \
  --to-account 2 \
  --amount 10 \
  --requests 2
```

Only one transfer should be processed. The other request should receive the stored response or a temporary processing conflict, depending on timing.

## Data Model

- **User**: owns one or more accounts.
- **Account**: stores its balance in paise.
- **Transaction**: represents a completed transfer.
- **LedgerEntry**: stores the debit or credit side of a transaction.
- **IdempotencyKey**: maps a client-generated key and request hash to the original response.

## Important Implementation Decisions

### Integer money representation

Amounts are converted to paise before storage. This avoids floating-point rounding errors in account balances and ledger entries.

### Double-entry ledger

Each successful transfer creates:

- A negative ledger entry for the sender
- An equal positive ledger entry for the receiver

The two entries must always sum to zero.

### Idempotency

The service inserts a unique idempotency record before changing balances. PostgreSQL's unique constraint prevents two concurrent requests with the same key from being processed independently.

### Atomic transactions

Balance changes, transaction creation, ledger entries, and the stored idempotent response share the same database commit. A failure rolls back all of them.

## Reset Local Docker Data

To remove the PostgreSQL volume and recreate the database from scratch:

```bash
docker compose down -v
docker compose up --build
```

## Future Production Improvements

For a production deployment, consider adding database migrations, authentication and authorization, structured audit logs, observability, database-level balance constraints, and a dedicated PostgreSQL integration-test suite.
