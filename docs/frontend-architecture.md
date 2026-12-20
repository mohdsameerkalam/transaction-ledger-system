# Frontend architecture

Kosha is a thin product client over the ledger API. Financial invariants remain server-owned;
the browser is responsible for input ergonomics, review, safe retry, and presenting ledger proof.

## Boundaries

```mermaid
flowchart LR
    UI[React product shell] --> State[View and transfer state]
    State --> Client[Typed API client]
    Client -->|X-API-Key| Read[Account and ledger reads]
    Client -->|Idempotency-Key| Write[Atomic transfer command]
    Read --> API[FastAPI ledger service]
    Write --> API
    API --> DB[(PostgreSQL ledger)]
```

- `ledger-app.tsx` owns the screen-level state machine and interaction orchestration.
- `api.ts` owns transport contracts, authentication headers, problem responses, and URL creation.
- `demo-data.ts` is a deterministic adapter used only when the product is in demo mode.
- The backend remains the source of truth for authorization, balances, currency, idempotency, and
  double-entry correctness.

## Transfer state machine

```mermaid
stateDiagram-v2
    [*] --> Compose
    Compose --> Review: valid amount and accounts
    Review --> Compose: edit
    Review --> Sending: confirm
    Sending --> Success: committed or replayed
    Sending --> Review: recoverable error
    Success --> Compose: another transfer
```

An idempotency key is generated when the user reviews a valid transfer. It is retained across a
failed submission and reused on retry. Editing any transfer field clears it, ensuring a changed
command cannot accidentally reuse the previous key.

## Security decisions

- API keys exist only in in-memory React state. They are not persisted in local storage, session
  storage, cookies, URLs, or rendered markup.
- The API connection is explicit; demo mode never sends network requests.
- Production deployments must use TLS and an exact backend CORS allowlist.
- Browser-side balance checks improve feedback but are not trusted. The locked database
  transaction makes the authoritative decision.
- API errors expose a stable code and request ID without revealing internal exception details.

## Scalability and evolution

The initial product intentionally avoids global state and a client cache because one screen owns
the small working set. The API already uses cursor pagination, so activity history does not grow
without bound. Natural next steps are an API-key exchange for short-lived browser tokens, route
splitting, background revalidation, virtualized activity rows, and event-driven balance refresh.
