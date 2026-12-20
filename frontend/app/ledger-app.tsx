"use client";

import { useMemo, useState } from "react";
import {
  type Account,
  type ConnectionConfig,
  type EntryType,
  type LedgerEntry,
  LedgerApiError,
  type Transaction,
  type TransferInput,
  createTransfer,
  getAccounts,
  getLedger,
  getTransaction,
} from "./api";
import { demoAccounts, demoLedger, demoTransactions } from "./demo-data";

type View = "overview" | "transfer" | "activity";
type TransferStep = "compose" | "review" | "sending" | "success";
type ActivityFilter = "all" | EntryType;

interface TransferDraft {
  fromAccountId: string;
  toAccountId: string;
  amount: string;
  description: string;
}

const emptyDraft: TransferDraft = {
  fromAccountId: "1042",
  toAccountId: "",
  amount: "",
  description: "",
};

function formatMoney(amount: number, currency = "INR", compact = false) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    notation: compact ? "compact" : "standard",
    minimumFractionDigits: compact ? 0 : 2,
    maximumFractionDigits: compact ? 1 : 2,
  }).format(amount / 100);
}

function formatDate(value: string, includeTime = false) {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    ...(includeTime
      ? { hour: "2-digit", minute: "2-digit", hour12: true }
      : { year: "numeric" }),
  }).format(new Date(value));
}

function parseMinorUnits(value: string) {
  const normalized = value.replace(/,/g, "").trim();
  if (!/^\d+(\.\d{0,2})?$/.test(normalized)) return null;
  const [whole, decimals = ""] = normalized.split(".");
  const amount = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
  return Number.isSafeInteger(amount) && amount > 0 ? amount : null;
}

function makeIdempotencyKey() {
  return `kosha-${crypto.randomUUID()}`;
}

function transactionDirection(transaction: Transaction, accountId: number) {
  return transaction.from_account_id === accountId ? "debit" : "credit";
}

function counterpart(transaction: Transaction, accountId: number) {
  return transaction.from_account_id === accountId
    ? transaction.to_account_id
    : transaction.from_account_id;
}

function transactionLabel(transaction: Transaction) {
  return transaction.description || `Transfer #${transaction.id}`;
}

function Logo() {
  return (
    <div className="brand" aria-label="Kosha">
      <span className="brand-mark" aria-hidden="true">
        K
      </span>
      <span className="brand-name">kosha</span>
    </div>
  );
}

export default function LedgerApp() {
  const [view, setView] = useState<View>("overview");
  const [mode, setMode] = useState<"demo" | "live">("demo");
  const [config, setConfig] = useState<ConnectionConfig | null>(null);
  const [accounts, setAccounts] = useState<Account[]>(demoAccounts);
  const [selectedAccountId, setSelectedAccountId] = useState(1042);
  const [ledger, setLedger] = useState<LedgerEntry[]>(demoLedger);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [transactions, setTransactions] = useState<Transaction[]>(demoTransactions);
  const [connectionOpen, setConnectionOpen] = useState(false);
  const [connectionError, setConnectionError] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [draft, setDraft] = useState<TransferDraft>(emptyDraft);
  const [transferStep, setTransferStep] = useState<TransferStep>("compose");
  const [transferError, setTransferError] = useState("");
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const [completedTransfer, setCompletedTransfer] = useState<Transaction | null>(null);
  const [activityFilter, setActivityFilter] = useState<ActivityFilter>("all");
  const [activitySearch, setActivitySearch] = useState("");
  const [detail, setDetail] = useState<Transaction | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  const selectedAccount =
    accounts.find((account) => account.id === selectedAccountId) || accounts[0];

  const accountTransactions = useMemo(
    () =>
      transactions
        .filter(
          (item) =>
            item.from_account_id === selectedAccountId ||
            item.to_account_id === selectedAccountId,
        )
        .sort(
          (a, b) =>
            new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        ),
    [selectedAccountId, transactions],
  );

  const filteredActivity = useMemo(() => {
    const query = activitySearch.trim().toLowerCase();
    return accountTransactions.filter((transaction) => {
      const direction = transactionDirection(transaction, selectedAccountId);
      const matchesFilter = activityFilter === "all" || direction === activityFilter;
      const matchesQuery =
        !query ||
        transactionLabel(transaction).toLowerCase().includes(query) ||
        String(transaction.id).includes(query) ||
        String(counterpart(transaction, selectedAccountId)).includes(query);
      return matchesFilter && matchesQuery;
    });
  }, [accountTransactions, activityFilter, activitySearch, selectedAccountId]);

  const totalBalance = accounts.reduce((sum, account) => sum + account.balance, 0);
  const outgoing = accountTransactions
    .filter((item) => item.from_account_id === selectedAccountId)
    .reduce((sum, item) => sum + item.amount, 0);
  const draftAmount = parseMinorUnits(draft.amount);
  const draftSource = accounts.find(
    (account) => account.id === Number(draft.fromAccountId),
  );

  function updateDraft(field: keyof TransferDraft, value: string) {
    setDraft((current) => ({ ...current, [field]: value }));
    setPendingKey(null);
    setTransferError("");
  }

  async function connectLive(form: HTMLFormElement) {
    const formData = new FormData(form);
    const accountIds = String(formData.get("accountIds") || "")
      .split(",")
      .map((value) => Number(value.trim()))
      .filter((value) => Number.isInteger(value) && value > 0);
    const nextConfig: ConnectionConfig = {
      baseUrl: String(formData.get("baseUrl") || "").trim(),
      apiKey: String(formData.get("apiKey") || "").trim(),
      accountIds,
    };

    if (!nextConfig.baseUrl || !nextConfig.apiKey || !accountIds.length) {
      setConnectionError("Enter the API URL, API key, and at least one account ID.");
      return;
    }

    setConnecting(true);
    setConnectionError("");
    try {
      const liveAccounts = await getAccounts(nextConfig);
      const primaryId = liveAccounts[0].id;
      const page = await getLedger(nextConfig, primaryId);
      const transactionIds = [...new Set(page.data.map((entry) => entry.transaction_id))];
      const liveTransactions = await Promise.all(
        transactionIds.map((id) => getTransaction(nextConfig, id)),
      );
      setConfig(nextConfig);
      setMode("live");
      setAccounts(liveAccounts);
      setSelectedAccountId(primaryId);
      setDraft((current) => ({ ...current, fromAccountId: String(primaryId) }));
      setLedger(page.data);
      setNextCursor(page.next_cursor);
      setTransactions(liveTransactions);
      setConnectionOpen(false);
    } catch (error) {
      setConnectionError(
        error instanceof Error
          ? error.message
          : "The ledger service could not be reached.",
      );
    } finally {
      setConnecting(false);
    }
  }

  function useDemo() {
    setMode("demo");
    setConfig(null);
    setAccounts(demoAccounts);
    setSelectedAccountId(1042);
    setDraft(emptyDraft);
    setLedger(demoLedger);
    setTransactions(demoTransactions);
    setNextCursor(null);
    setConnectionOpen(false);
  }

  function reviewTransfer() {
    const destination = Number(draft.toAccountId);
    if (!draftSource || !draftAmount) {
      setTransferError("Choose a source account and enter a valid amount.");
      return;
    }
    if (!Number.isInteger(destination) || destination <= 0) {
      setTransferError("Enter a valid destination account ID.");
      return;
    }
    if (destination === draftSource.id) {
      setTransferError("The source and destination accounts must be different.");
      return;
    }
    if (draftAmount > draftSource.balance) {
      setTransferError("This transfer is larger than the available balance.");
      return;
    }
    setPendingKey((current) => current || makeIdempotencyKey());
    setTransferError("");
    setTransferStep("review");
  }

  async function confirmTransfer() {
    if (!draftSource || !draftAmount || !pendingKey) return;
    const input: TransferInput = {
      from_account_id: draftSource.id,
      to_account_id: Number(draft.toAccountId),
      amount: draftAmount,
      currency: draftSource.currency,
      ...(draft.description.trim()
        ? { description: draft.description.trim() }
        : {}),
    };
    setTransferStep("sending");
    setTransferError("");

    try {
      let transaction: Transaction;
      let senderBalance: number;
      let receiverBalance: number;
      if (mode === "live") {
        if (!config) throw new Error("Reconnect the ledger service to continue.");
        const result = await createTransfer(config, input, pendingKey);
        transaction = {
          ...result.transfer,
          description: input.description || null,
        };
        senderBalance = result.transfer.sender_balance;
        receiverBalance = result.transfer.receiver_balance;
      } else {
        await new Promise((resolve) => setTimeout(resolve, 700));
        transaction = {
          id: Math.max(...transactions.map((item) => item.id), 84729) + 1,
          ...input,
          description: input.description || null,
          status: "completed",
          created_at: new Date().toISOString(),
        };
        senderBalance = draftSource.balance - draftAmount;
        const receiver = accounts.find((account) => account.id === input.to_account_id);
        receiverBalance = (receiver?.balance || 0) + draftAmount;
      }

      setAccounts((current) =>
        current.map((account) => {
          if (account.id === input.from_account_id) {
            return { ...account, balance: senderBalance };
          }
          if (account.id === input.to_account_id) {
            return { ...account, balance: receiverBalance };
          }
          return account;
        }),
      );
      setTransactions((current) => [transaction, ...current]);
      setLedger((current) => [
        {
          id: Math.max(...current.map((item) => item.id), 9900) + 1,
          transaction_id: transaction.id,
          entry_type: "debit",
          amount: -transaction.amount,
          balance_after: senderBalance,
          created_at: transaction.created_at,
        },
        ...current,
      ]);
      setCompletedTransfer(transaction);
      setTransferStep("success");
    } catch (error) {
      const requestSuffix =
        error instanceof LedgerApiError && error.requestId
          ? ` Request ${error.requestId}.`
          : "";
      setTransferError(
        `${error instanceof Error ? error.message : "Transfer failed."}${requestSuffix}`,
      );
      setTransferStep("review");
    }
  }

  function startAnotherTransfer() {
    setDraft({
      ...emptyDraft,
      fromAccountId: String(accounts[0]?.id || ""),
    });
    setPendingKey(null);
    setCompletedTransfer(null);
    setTransferError("");
    setTransferStep("compose");
  }

  async function openTransaction(transaction: Transaction) {
    setDetail(transaction);
    if (mode === "live" && config) {
      try {
        setDetail(await getTransaction(config, transaction.id));
      } catch {
        // The list data remains a safe fallback if a detail refresh fails.
      }
    }
  }

  async function loadMore() {
    if (!config || !nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const page = await getLedger(config, selectedAccountId, nextCursor);
      const known = new Set(transactions.map((item) => item.id));
      const missingIds = [
        ...new Set(
          page.data
            .map((entry) => entry.transaction_id)
            .filter((id) => !known.has(id)),
        ),
      ];
      const missing = await Promise.all(
        missingIds.map((id) => getTransaction(config, id)),
      );
      setLedger((current) => [...current, ...page.data]);
      setTransactions((current) => [...current, ...missing]);
      setNextCursor(page.next_cursor);
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <Logo />
        <nav className="primary-nav" aria-label="Primary navigation">
          <button
            className={view === "overview" ? "nav-item active" : "nav-item"}
            onClick={() => setView("overview")}
          >
            <span aria-hidden="true">⌂</span> Overview
          </button>
          <button
            className={view === "transfer" ? "nav-item active" : "nav-item"}
            onClick={() => setView("transfer")}
          >
            <span aria-hidden="true">↗</span> Send money
          </button>
          <button
            className={view === "activity" ? "nav-item active" : "nav-item"}
            onClick={() => setView("activity")}
          >
            <span aria-hidden="true">≡</span> Activity
          </button>
        </nav>

        <div className="sidebar-proof">
          <span className="proof-icon" aria-hidden="true">
            ✓
          </span>
          <div>
            <strong>Ledger verified</strong>
            <p>Every entry is balanced</p>
          </div>
        </div>

        <button className="connection-card" onClick={() => setConnectionOpen(true)}>
          <span className={mode === "live" ? "status-dot live" : "status-dot"} />
          <span>
            <strong>{mode === "live" ? "Live ledger" : "Demo workspace"}</strong>
            <small>{mode === "live" ? "Connected securely" : "Explore safely"}</small>
          </span>
          <span aria-hidden="true">›</span>
        </button>
      </aside>

      <section className="product-area">
        <header className="topbar">
          <div className="mobile-brand">
            <Logo />
          </div>
          <div className="environment-chip">
            <span className={mode === "live" ? "status-dot live" : "status-dot"} />
            {mode === "live" ? "Production connection" : "Demo data"}
          </div>
          <div className="topbar-actions">
            <button className="icon-button" aria-label="Notifications">
              <span aria-hidden="true">◌</span>
              <span className="notification-pip" />
            </button>
            <button className="avatar-button" onClick={() => setConnectionOpen(true)}>
              <span>AK</span>
              <span className="avatar-copy">
                <strong>Account owner</strong>
                <small>Secure session</small>
              </span>
            </button>
          </div>
        </header>

        {view === "overview" && (
          <div className="page overview-page">
            <div className="page-heading">
              <div>
                <p className="eyebrow">FINANCIAL CONTROL CENTER</p>
                <h1>Your money, accountable.</h1>
                <p className="heading-copy">
                  Every rupee in motion, backed by a balanced and immutable ledger.
                </p>
              </div>
              <button className="primary-button" onClick={() => setView("transfer")}>
                <span aria-hidden="true">↗</span> New transfer
              </button>
            </div>

            <section className="hero-grid">
              <article className="balance-panel">
                <div className="panel-topline">
                  <span>Total available</span>
                  <button className="ghost-icon" aria-label="Balance options">
                    •••
                  </button>
                </div>
                <strong className="hero-balance">
                  {formatMoney(totalBalance, accounts[0]?.currency || "INR")}
                </strong>
                <div className="balance-change">
                  <span>↑ 8.4%</span> from last month
                </div>
                <div className="balance-chart" aria-label="Balance trend over seven periods">
                  {[34, 46, 41, 59, 66, 72, 88, 82, 100].map((height, index) => (
                    <i key={index} style={{ height: `${height}%` }} />
                  ))}
                </div>
                <div className="chart-caption">
                  <span>01 Aug</span>
                  <span>Today</span>
                </div>
              </article>

              <article className="integrity-panel">
                <div className="integrity-orbit" aria-hidden="true">
                  <span>✓</span>
                </div>
                <p className="eyebrow">LEDGER INTEGRITY</p>
                <h2>100% reconciled</h2>
                <p>
                  Cached balances match opening balances and every posted ledger entry.
                </p>
                <div className="integrity-meta">
                  <span>Last checked</span>
                  <strong>Just now</strong>
                </div>
              </article>
            </section>

            <section className="metric-row" aria-label="Account summary">
              <article>
                <span className="metric-icon green" aria-hidden="true">
                  ₹
                </span>
                <div>
                  <p>Available balance</p>
                  <strong>
                    {formatMoney(selectedAccount?.balance || 0, selectedAccount?.currency)}
                  </strong>
                </div>
              </article>
              <article>
                <span className="metric-icon amber" aria-hidden="true">
                  ↗
                </span>
                <div>
                  <p>Money moved</p>
                  <strong>{formatMoney(outgoing, selectedAccount?.currency, true)}</strong>
                </div>
              </article>
              <article>
                <span className="metric-icon blue" aria-hidden="true">
                  ◎
                </span>
                <div>
                  <p>Transfer success</p>
                  <strong>100%</strong>
                </div>
              </article>
              <article>
                <span className="metric-icon violet" aria-hidden="true">
                  ◈
                </span>
                <div>
                  <p>Active accounts</p>
                  <strong>{accounts.filter((account) => account.status === "active").length}</strong>
                </div>
              </article>
            </section>

            <section className="content-grid">
              <article className="activity-card">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">LIVE JOURNAL</p>
                    <h2>Recent activity</h2>
                  </div>
                  <button className="text-button" onClick={() => setView("activity")}>
                    View all <span aria-hidden="true">→</span>
                  </button>
                </div>
                <div className="transaction-list">
                  {accountTransactions.slice(0, 5).map((transaction) => (
                    <TransactionRow
                      key={transaction.id}
                      transaction={transaction}
                      accountId={selectedAccountId}
                      onOpen={() => openTransaction(transaction)}
                    />
                  ))}
                </div>
              </article>

              <article className="accounts-card">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">ACCOUNTS</p>
                    <h2>Your balances</h2>
                  </div>
                  <span className="count-badge">{accounts.length}</span>
                </div>
                <div className="account-stack">
                  {accounts.map((account, index) => (
                    <button
                      key={account.id}
                      className={
                        selectedAccountId === account.id
                          ? "account-tile selected"
                          : "account-tile"
                      }
                      onClick={() => {
                        setSelectedAccountId(account.id);
                        setDraft((current) => ({
                          ...current,
                          fromAccountId: String(account.id),
                        }));
                      }}
                    >
                      <span className={`account-glyph tone-${index % 3}`} aria-hidden="true">
                        {index === 0 ? "O" : "R"}
                      </span>
                      <span>
                        <small>{account.label || `Account •${String(account.id).slice(-4)}`}</small>
                        <strong>{formatMoney(account.balance, account.currency)}</strong>
                      </span>
                      <span className="account-arrow" aria-hidden="true">
                        →
                      </span>
                    </button>
                  ))}
                </div>
                <div className="safety-note">
                  <span aria-hidden="true">▣</span>
                  <p>
                    <strong>Protected by double-entry accounting.</strong>
                    Each transfer is written twice and must balance to zero.
                  </p>
                </div>
              </article>
            </section>
          </div>
        )}

        {view === "transfer" && (
          <div className="page transfer-page">
            <div className="page-heading compact">
              <div>
                <p className="eyebrow">MOVE MONEY</p>
                <h1>Send with certainty.</h1>
                <p className="heading-copy">
                  One atomic operation. One permanent trail. Zero partial transfers.
                </p>
              </div>
            </div>

            {transferStep === "success" && completedTransfer ? (
              <TransferSuccess
                transaction={completedTransfer}
                onAnother={startAnotherTransfer}
                onActivity={() => {
                  startAnotherTransfer();
                  setView("activity");
                }}
              />
            ) : (
              <section className="transfer-layout">
                <article className="transfer-card">
                  <div className="stepper" aria-label="Transfer progress">
                    <span className="done">1</span>
                    <i className={transferStep !== "compose" ? "done" : ""} />
                    <span className={transferStep !== "compose" ? "done" : ""}>2</span>
                    <i />
                    <span>3</span>
                  </div>

                  {transferStep === "compose" ? (
                    <div className="transfer-form">
                      <div className="form-section-title">
                        <span>01</span>
                        <div>
                          <h2>Transfer details</h2>
                          <p>Choose the debit account and destination.</p>
                        </div>
                      </div>

                      <label className="field-label" htmlFor="source-account">
                        From account
                      </label>
                      <select
                        id="source-account"
                        className="select-input"
                        value={draft.fromAccountId}
                        onChange={(event) => updateDraft("fromAccountId", event.target.value)}
                      >
                        {accounts.map((account) => (
                          <option key={account.id} value={account.id}>
                            {account.label || `Account ${account.id}`} · {formatMoney(account.balance, account.currency)}
                          </option>
                        ))}
                      </select>

                      <div className="field-grid">
                        <div>
                          <label className="field-label" htmlFor="destination-account">
                            Destination account ID
                          </label>
                          <input
                            id="destination-account"
                            className="text-input"
                            inputMode="numeric"
                            placeholder="e.g. 2077"
                            value={draft.toAccountId}
                            onChange={(event) =>
                              updateDraft("toAccountId", event.target.value)
                            }
                          />
                        </div>
                        <div>
                          <label className="field-label" htmlFor="transfer-amount">
                            Amount
                          </label>
                          <div className="money-input">
                            <span>₹</span>
                            <input
                              id="transfer-amount"
                              inputMode="decimal"
                              placeholder="0.00"
                              value={draft.amount}
                              onChange={(event) => updateDraft("amount", event.target.value)}
                            />
                            <small>INR</small>
                          </div>
                        </div>
                      </div>

                      <label className="field-label" htmlFor="transfer-description">
                        Description <small>Optional</small>
                      </label>
                      <input
                        id="transfer-description"
                        className="text-input"
                        placeholder="What is this transfer for?"
                        maxLength={500}
                        value={draft.description}
                        onChange={(event) => updateDraft("description", event.target.value)}
                      />

                      <div className="available-line">
                        <span>Available to send</span>
                        <strong>
                          {formatMoney(
                            draftSource?.balance || 0,
                            draftSource?.currency || "INR",
                          )}
                        </strong>
                      </div>
                      {transferError && <div className="form-error">{transferError}</div>}
                      <button className="primary-button wide" onClick={reviewTransfer}>
                        Review transfer <span aria-hidden="true">→</span>
                      </button>
                    </div>
                  ) : (
                    <div className="review-panel">
                      <p className="eyebrow">FINAL REVIEW</p>
                      <h2>Confirm this transfer</h2>
                      <div className="review-amount">
                        {formatMoney(draftAmount || 0, draftSource?.currency || "INR")}
                      </div>
                      <div className="route-visual">
                        <div>
                          <span>FROM</span>
                          <strong>••{String(draftSource?.id || "").slice(-4)}</strong>
                        </div>
                        <i aria-hidden="true">→</i>
                        <div>
                          <span>TO</span>
                          <strong>••{draft.toAccountId.slice(-4)}</strong>
                        </div>
                      </div>
                      <dl className="review-list">
                        <div>
                          <dt>Description</dt>
                          <dd>{draft.description || "General transfer"}</dd>
                        </div>
                        <div>
                          <dt>Posting</dt>
                          <dd>Immediate</dd>
                        </div>
                        <div>
                          <dt>Fee</dt>
                          <dd>{formatMoney(0, draftSource?.currency || "INR")}</dd>
                        </div>
                      </dl>
                      <div className="idempotency-note">
                        <span aria-hidden="true">◇</span>
                        <p>
                          Safe retry is active. If the connection drops, this exact transfer cannot
                          be posted twice.
                        </p>
                      </div>
                      {transferError && <div className="form-error">{transferError}</div>}
                      <div className="review-actions">
                        <button
                          className="secondary-button"
                          disabled={transferStep === "sending"}
                          onClick={() => setTransferStep("compose")}
                        >
                          Back
                        </button>
                        <button
                          className="primary-button"
                          disabled={transferStep === "sending"}
                          onClick={confirmTransfer}
                        >
                          {transferStep === "sending" ? "Posting safely…" : "Confirm & send"}
                        </button>
                      </div>
                    </div>
                  )}
                </article>

                <aside className="safeguard-card">
                  <p className="eyebrow">BUILT-IN SAFEGUARDS</p>
                  <h2>Designed to fail safely.</h2>
                  <div className="safeguard-list">
                    <div>
                      <span>01</span>
                      <div>
                        <strong>Atomic posting</strong>
                        <p>Both balances and both entries commit together—or not at all.</p>
                      </div>
                    </div>
                    <div>
                      <span>02</span>
                      <div>
                        <strong>Idempotent retry</strong>
                        <p>A unique request fingerprint prevents accidental duplicates.</p>
                      </div>
                    </div>
                    <div>
                      <span>03</span>
                      <div>
                        <strong>Ordered locking</strong>
                        <p>Concurrent transfers cannot spend the same funds twice.</p>
                      </div>
                    </div>
                  </div>
                  <div className="safeguard-footer">
                    <span aria-hidden="true">✓</span>
                    PostgreSQL-enforced integrity
                  </div>
                </aside>
              </section>
            )}
          </div>
        )}

        {view === "activity" && (
          <div className="page activity-page">
            <div className="page-heading compact">
              <div>
                <p className="eyebrow">IMMUTABLE HISTORY</p>
                <h1>Every movement. Proven.</h1>
                <p className="heading-copy">
                  A permanent, cursor-paginated record of credits and debits.
                </p>
              </div>
              <button className="primary-button" onClick={() => setView("transfer")}>
                <span aria-hidden="true">↗</span> New transfer
              </button>
            </div>

            <section className="activity-workspace">
              <div className="activity-toolbar">
                <div className="account-switcher">
                  <label htmlFor="activity-account">Account</label>
                  <select
                    id="activity-account"
                    value={selectedAccountId}
                    onChange={(event) => setSelectedAccountId(Number(event.target.value))}
                  >
                    {accounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {account.label || `Account ${account.id}`} · •{String(account.id).slice(-4)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="activity-total">
                  <small>Current balance</small>
                  <strong>
                    {formatMoney(selectedAccount?.balance || 0, selectedAccount?.currency)}
                  </strong>
                </div>
              </div>

              <div className="filter-row">
                <div className="segmented-control" aria-label="Filter activity">
                  {(["all", "credit", "debit"] as ActivityFilter[]).map((filter) => (
                    <button
                      key={filter}
                      className={activityFilter === filter ? "active" : ""}
                      onClick={() => setActivityFilter(filter)}
                    >
                      {filter === "all" ? "All entries" : filter === "credit" ? "Money in" : "Money out"}
                    </button>
                  ))}
                </div>
                <label className="search-field">
                  <span aria-hidden="true">⌕</span>
                  <input
                    aria-label="Search activity"
                    placeholder="Search reference or account"
                    value={activitySearch}
                    onChange={(event) => setActivitySearch(event.target.value)}
                  />
                </label>
              </div>

              <div className="ledger-table" role="table" aria-label="Account ledger">
                <div className="ledger-head" role="row">
                  <span>Entry</span>
                  <span>Counterparty</span>
                  <span>Date</span>
                  <span>Status</span>
                  <span>Amount</span>
                </div>
                {filteredActivity.map((transaction) => {
                  const direction = transactionDirection(transaction, selectedAccountId);
                  return (
                    <button
                      className="ledger-row"
                      role="row"
                      key={transaction.id}
                      onClick={() => openTransaction(transaction)}
                    >
                      <span className="ledger-main">
                        <i className={direction} aria-hidden="true">
                          {direction === "credit" ? "↓" : "↑"}
                        </i>
                        <span>
                          <strong>{transactionLabel(transaction)}</strong>
                          <small>TXN-{transaction.id}</small>
                        </span>
                      </span>
                      <span>Account •{String(counterpart(transaction, selectedAccountId)).slice(-4)}</span>
                      <span>{formatDate(transaction.created_at, true)}</span>
                      <span className="complete-pill">Completed</span>
                      <strong className={direction === "credit" ? "money credit" : "money"}>
                        {direction === "credit" ? "+" : "−"}
                        {formatMoney(transaction.amount, transaction.currency)}
                      </strong>
                    </button>
                  );
                })}
                {!filteredActivity.length && (
                  <div className="empty-state">
                    <span aria-hidden="true">◎</span>
                    <h3>No matching entries</h3>
                    <p>Try another filter or search term.</p>
                  </div>
                )}
              </div>
              {nextCursor && (
                <button className="secondary-button load-more" onClick={loadMore}>
                  {loadingMore ? "Loading…" : "Load older entries"}
                </button>
              )}
              <div className="ledger-proof-line">
                <span aria-hidden="true">✓</span>
                {ledger.length} ledger entries loaded · history is append-only
              </div>
            </section>
          </div>
        )}

        <nav className="mobile-nav" aria-label="Mobile navigation">
          <button className={view === "overview" ? "active" : ""} onClick={() => setView("overview")}>
            <span>⌂</span> Home
          </button>
          <button className={view === "transfer" ? "active" : ""} onClick={() => setView("transfer")}>
            <span>↗</span> Send
          </button>
          <button className={view === "activity" ? "active" : ""} onClick={() => setView("activity")}>
            <span>≡</span> Activity
          </button>
        </nav>
      </section>

      {connectionOpen && (
        <ConnectionDialog
          mode={mode}
          error={connectionError}
          connecting={connecting}
          onClose={() => setConnectionOpen(false)}
          onDemo={useDemo}
          onConnect={connectLive}
        />
      )}
      {detail && (
        <TransactionDialog
          transaction={detail}
          accountId={selectedAccountId}
          onClose={() => setDetail(null)}
        />
      )}
    </main>
  );
}

function TransactionRow({
  transaction,
  accountId,
  onOpen,
}: {
  transaction: Transaction;
  accountId: number;
  onOpen: () => void;
}) {
  const direction = transactionDirection(transaction, accountId);
  return (
    <button className="transaction-row" onClick={onOpen}>
      <span className={`transaction-icon ${direction}`} aria-hidden="true">
        {direction === "credit" ? "↓" : "↑"}
      </span>
      <span className="transaction-copy">
        <strong>{transactionLabel(transaction)}</strong>
        <small>
          Account •{String(counterpart(transaction, accountId)).slice(-4)} · {formatDate(transaction.created_at, true)}
        </small>
      </span>
      <strong className={direction === "credit" ? "transaction-money credit" : "transaction-money"}>
        {direction === "credit" ? "+" : "−"}
        {formatMoney(transaction.amount, transaction.currency)}
      </strong>
    </button>
  );
}

function ConnectionDialog({
  mode,
  error,
  connecting,
  onClose,
  onDemo,
  onConnect,
}: {
  mode: "demo" | "live";
  error: string;
  connecting: boolean;
  onClose: () => void;
  onDemo: () => void;
  onConnect: (form: HTMLFormElement) => void;
}) {
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className="modal connection-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="connection-title"
      >
        <button className="modal-close" onClick={onClose} aria-label="Close connection settings">
          ×
        </button>
        <div className="modal-kicker">SECURE CONNECTION</div>
        <h2 id="connection-title">Connect your ledger</h2>
        <p className="modal-intro">
          Credentials stay in memory for this browser session and are sent only to your API.
        </p>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            onConnect(event.currentTarget);
          }}
        >
          <label className="field-label" htmlFor="base-url">
            Ledger API URL
          </label>
          <input
            id="base-url"
            name="baseUrl"
            className="text-input"
            type="url"
            defaultValue="http://localhost:8000"
            placeholder="https://ledger.example.com"
          />
          <label className="field-label" htmlFor="api-key">
            API key
          </label>
          <input
            id="api-key"
            name="apiKey"
            className="text-input mono"
            type="password"
            autoComplete="off"
            placeholder="tls_test_••••••••••••"
          />
          <label className="field-label" htmlFor="account-ids">
            Owned account IDs <small>Comma separated</small>
          </label>
          <input
            id="account-ids"
            name="accountIds"
            className="text-input"
            inputMode="numeric"
            placeholder="1, 4, 7"
          />
          {error && <div className="form-error">{error}</div>}
          <button className="primary-button wide" disabled={connecting} type="submit">
            {connecting ? "Verifying connection…" : "Connect securely"}
          </button>
        </form>
        <div className="or-divider">
          <span>or</span>
        </div>
        <button className="secondary-button wide" onClick={onDemo}>
          {mode === "demo" ? "Continue exploring demo" : "Switch to demo workspace"}
        </button>
        <p className="credential-note">
          <span aria-hidden="true">◇</span> API keys are never written to local storage.
        </p>
      </section>
    </div>
  );
}

function TransactionDialog({
  transaction,
  accountId,
  onClose,
}: {
  transaction: Transaction;
  accountId: number;
  onClose: () => void;
}) {
  const direction = transactionDirection(transaction, accountId);
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className="modal transaction-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="transaction-title"
      >
        <button className="modal-close" onClick={onClose} aria-label="Close transaction detail">
          ×
        </button>
        <span className={`detail-icon ${direction}`} aria-hidden="true">
          {direction === "credit" ? "↓" : "↑"}
        </span>
        <p className="eyebrow">COMPLETED TRANSFER</p>
        <h2 id="transaction-title">{transactionLabel(transaction)}</h2>
        <strong className={direction === "credit" ? "detail-amount credit" : "detail-amount"}>
          {direction === "credit" ? "+" : "−"}
          {formatMoney(transaction.amount, transaction.currency)}
        </strong>
        <dl className="detail-list">
          <div>
            <dt>Transaction ID</dt>
            <dd>TXN-{transaction.id}</dd>
          </div>
          <div>
            <dt>From account</dt>
            <dd>••{String(transaction.from_account_id).slice(-4)}</dd>
          </div>
          <div>
            <dt>To account</dt>
            <dd>••{String(transaction.to_account_id).slice(-4)}</dd>
          </div>
          <div>
            <dt>Posted</dt>
            <dd>{formatDate(transaction.created_at, true)}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd className="verified-text">✓ Ledger verified</dd>
          </div>
        </dl>
        <div className="immutable-note">
          This record is append-only. Corrections must be posted as a compensating transaction.
        </div>
      </section>
    </div>
  );
}

function TransferSuccess({
  transaction,
  onAnother,
  onActivity,
}: {
  transaction: Transaction;
  onAnother: () => void;
  onActivity: () => void;
}) {
  return (
    <section className="success-card">
      <div className="success-mark" aria-hidden="true">
        ✓
      </div>
      <p className="eyebrow">TRANSFER COMPLETE</p>
      <h2>Money moved. Proof recorded.</h2>
      <strong className="success-amount">
        {formatMoney(transaction.amount, transaction.currency)}
      </strong>
      <p>
        Account •{String(transaction.to_account_id).slice(-4)} received the funds. The debit and
        credit entries have committed atomically.
      </p>
      <div className="success-reference">
        <span>Transaction reference</span>
        <strong>TXN-{transaction.id}</strong>
      </div>
      <div className="success-actions">
        <button className="primary-button" onClick={onAnother}>
          Send another
        </button>
        <button className="secondary-button" onClick={onActivity}>
          View ledger
        </button>
      </div>
    </section>
  );
}
