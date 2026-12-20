import type { Account, LedgerEntry, Transaction } from "./api";

const now = Date.parse("2026-08-15T01:30:00+05:30");
const minutesAgo = (minutes: number) =>
  new Date(now - minutes * 60_000).toISOString();

export const demoAccounts: Account[] = [
  {
    id: 1042,
    label: "Operating account",
    balance: 12_485_000,
    currency: "INR",
    status: "active",
    created_at: new Date("2025-08-04T10:00:00Z").toISOString(),
  },
  {
    id: 1088,
    label: "Reserve account",
    balance: 3_500_000,
    currency: "INR",
    status: "active",
    created_at: new Date("2025-09-16T10:00:00Z").toISOString(),
  },
];

export const demoTransactions: Transaction[] = [
  {
    id: 84729,
    from_account_id: 1042,
    to_account_id: 3150,
    amount: 185_000,
    currency: "INR",
    status: "completed",
    description: "Cloud infrastructure — August",
    created_at: minutesAgo(18),
  },
  {
    id: 84728,
    from_account_id: 4701,
    to_account_id: 1042,
    amount: 640_000,
    currency: "INR",
    status: "completed",
    description: "Settlement · INV-2026-0814",
    created_at: minutesAgo(94),
  },
  {
    id: 84727,
    from_account_id: 1042,
    to_account_id: 1088,
    amount: 500_000,
    currency: "INR",
    status: "completed",
    description: "Weekly reserve allocation",
    created_at: minutesAgo(280),
  },
  {
    id: 84726,
    from_account_id: 2884,
    to_account_id: 1042,
    amount: 275_000,
    currency: "INR",
    status: "completed",
    description: "Marketplace payout",
    created_at: minutesAgo(1_430),
  },
  {
    id: 84725,
    from_account_id: 1042,
    to_account_id: 6205,
    amount: 92_500,
    currency: "INR",
    status: "completed",
    description: "Contractor payment · Design",
    created_at: minutesAgo(2_870),
  },
  {
    id: 84724,
    from_account_id: 1088,
    to_account_id: 1042,
    amount: 300_000,
    currency: "INR",
    status: "completed",
    description: "Reserve release",
    created_at: minutesAgo(4_350),
  },
];

export const demoLedger: LedgerEntry[] = demoTransactions.flatMap(
  (transaction, index) => {
    const entries: LedgerEntry[] = [];
    if (transaction.from_account_id === 1042) {
      entries.push({
        id: 9900 - index,
        transaction_id: transaction.id,
        entry_type: "debit",
        amount: -transaction.amount,
        balance_after: 12_485_000 + index * 100_000,
        created_at: transaction.created_at,
      });
    }
    if (transaction.to_account_id === 1042) {
      entries.push({
        id: 9900 - index,
        transaction_id: transaction.id,
        entry_type: "credit",
        amount: transaction.amount,
        balance_after: 12_485_000 - index * 100_000,
        created_at: transaction.created_at,
      });
    }
    return entries;
  },
);
