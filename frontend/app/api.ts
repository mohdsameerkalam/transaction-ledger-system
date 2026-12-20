export type AccountStatus = "active" | "frozen" | "closed";
export type EntryType = "debit" | "credit";

export interface Account {
  id: number;
  balance: number;
  currency: string;
  status: AccountStatus;
  created_at: string;
  label?: string;
}

export interface Transaction {
  id: number;
  from_account_id: number;
  to_account_id: number;
  amount: number;
  currency: string;
  status: "completed" | "reversed";
  description: string | null;
  created_at: string;
  sender_balance?: number;
  receiver_balance?: number;
}

export interface LedgerEntry {
  id: number;
  transaction_id: number;
  entry_type: EntryType;
  amount: number;
  balance_after: number;
  created_at: string;
}

export interface LedgerPage {
  data: LedgerEntry[];
  next_cursor: number | null;
}

export interface TransferInput {
  from_account_id: number;
  to_account_id: number;
  amount: number;
  currency: string;
  description?: string;
}

export interface TransferResult {
  id: number;
  from_account_id: number;
  to_account_id: number;
  amount: number;
  currency: string;
  status: "completed" | "reversed";
  created_at: string;
  sender_balance: number;
  receiver_balance: number;
}

export interface ConnectionConfig {
  baseUrl: string;
  apiKey: string;
  accountIds: number[];
}

export interface ApiProblem {
  status?: number;
  code?: string;
  detail?: string;
  request_id?: string;
}

export class LedgerApiError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(status: number, problem: ApiProblem) {
    super(problem.detail || "The ledger service could not complete the request.");
    this.name = "LedgerApiError";
    this.status = status;
    this.code = problem.code || "request_failed";
    this.requestId = problem.request_id;
  }
}

function endpoint(baseUrl: string, path: string) {
  return `${baseUrl.replace(/\/$/, "")}${path}`;
}

async function request<T>(
  config: ConnectionConfig,
  path: string,
  init?: RequestInit,
): Promise<{ data: T; response: Response }> {
  const response = await fetch(endpoint(config.baseUrl, path), {
    ...init,
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-API-Key": config.apiKey,
      ...init?.headers,
    },
  });

  const payload = (await response.json().catch(() => ({}))) as T & ApiProblem;
  if (!response.ok) {
    throw new LedgerApiError(response.status, payload);
  }
  return { data: payload, response };
}

export async function getAccounts(config: ConnectionConfig) {
  return Promise.all(
    config.accountIds.map(async (id) => {
      const { data } = await request<Account>(config, `/v1/accounts/${id}`);
      return data;
    }),
  );
}

export async function getLedger(
  config: ConnectionConfig,
  accountId: number,
  afterId?: number | null,
) {
  const query = new URLSearchParams({ limit: "25" });
  if (afterId) query.set("after_id", String(afterId));
  const { data } = await request<LedgerPage>(
    config,
    `/v1/accounts/${accountId}/ledger?${query}`,
  );
  return data;
}

export async function getTransaction(
  config: ConnectionConfig,
  transactionId: number,
) {
  const { data } = await request<Transaction>(
    config,
    `/v1/transfers/${transactionId}`,
  );
  return data;
}

export async function createTransfer(
  config: ConnectionConfig,
  input: TransferInput,
  idempotencyKey: string,
) {
  const { data, response } = await request<TransferResult>(
    config,
    "/v1/transfers",
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
    },
  );
  return {
    transfer: data,
    replayed: response.headers.get("Idempotent-Replayed") === "true",
  };
}
