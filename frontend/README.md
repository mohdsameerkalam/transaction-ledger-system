# Kosha web console

Kosha is the product interface for the transaction ledger service. It is built with React 19,
TypeScript, vinext and Vite, and is packaged for edge hosting.

## Commands

```bash
pnpm install --frozen-lockfile
pnpm dev
pnpm lint
pnpm exec tsc --noEmit
pnpm test
```

The development server runs at <http://localhost:3000>. The application starts in a safe,
deterministic demo workspace. Use **Connect API** to provide a ledger API URL, an API key, and a
comma-separated list of account IDs owned by that key.

API credentials are held in React memory only: they are not stored in local storage, cookies, or
the repository. In production, serve the web app and API over TLS and configure the backend's
`ALLOWED_ORIGINS` with the exact web origin.

## Product behavior

- Transfers use integer minor units at the API boundary.
- A generated idempotency key is retained for retries of an unchanged transfer.
- The review step prevents accidental submission and checks the displayed available balance.
- The activity screen supports debit/credit filters, search, pagination and receipt details.
- The demo workspace is deliberately isolated from the live API connection.
