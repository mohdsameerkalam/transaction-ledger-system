"""Create the production ledger schema.

Revision ID: 20260815_0001
Revises:
Create Date: 2026-08-15
"""

import sqlalchemy as sa
from alembic import op

revision = "20260815_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "api_clients",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("key_prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("key_hash", name="uq_api_clients_key_hash"),
    )
    op.create_index("ix_api_clients_user_id", "api_clients", ["user_id"])
    op.create_index("ix_api_clients_key_prefix", "api_clients", ["key_prefix"])

    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("balance", sa.BigInteger(), nullable=False),
        sa.Column("opening_balance", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("balance >= 0", name="ck_accounts_non_negative_balance"),
        sa.CheckConstraint(
            "opening_balance >= 0",
            name="ck_accounts_non_negative_opening_balance",
        ),
        sa.CheckConstraint("length(currency) = 3", name="ck_accounts_currency_length"),
        sa.CheckConstraint(
            "status IN ('active', 'frozen', 'closed')",
            name="ck_accounts_valid_status",
        ),
    )
    op.create_index("ix_accounts_user_id", "accounts", ["user_id"])
    op.create_index("ix_accounts_user_status", "accounts", ["user_id", "status"])

    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "client_id",
            sa.BigInteger(),
            sa.ForeignKey("api_clients.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("endpoint", sa.String(100), nullable=False),
        sa.Column("key", sa.String(255), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("response_code", sa.Integer()),
        sa.Column("response_body", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('processing', 'completed')",
            name="ck_idempotency_valid_status",
        ),
        sa.UniqueConstraint("client_id", "endpoint", "key", name="uq_idempotency_scope"),
    )
    op.create_index("ix_idempotency_expiry", "idempotency_keys", ["expires_at"])

    op.create_table(
        "transactions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "idempotency_key_id",
            sa.BigInteger(),
            sa.ForeignKey("idempotency_keys.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column(
            "from_account_id",
            sa.BigInteger(),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "to_account_id",
            sa.BigInteger(),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_transactions_positive_amount"),
        sa.CheckConstraint(
            "from_account_id <> to_account_id",
            name="ck_transactions_distinct_accounts",
        ),
        sa.CheckConstraint("length(currency) = 3", name="ck_transactions_currency_length"),
        sa.CheckConstraint(
            "status IN ('completed', 'reversed')",
            name="ck_transactions_valid_status",
        ),
    )
    op.create_index("ix_transactions_created_at", "transactions", ["created_at"])
    op.create_index(
        "ix_transactions_from_created",
        "transactions",
        ["from_account_id", "created_at"],
    )
    op.create_index(
        "ix_transactions_to_created",
        "transactions",
        ["to_account_id", "created_at"],
    )

    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "account_id",
            sa.BigInteger(),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "transaction_id",
            sa.BigInteger(),
            sa.ForeignKey("transactions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("entry_type", sa.String(8), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("balance_after", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount <> 0", name="ck_ledger_non_zero_amount"),
        sa.CheckConstraint("balance_after >= 0", name="ck_ledger_non_negative_balance"),
        sa.CheckConstraint(
            "(entry_type = 'debit' AND amount < 0) OR " "(entry_type = 'credit' AND amount > 0)",
            name="ck_ledger_entry_sign",
        ),
        sa.UniqueConstraint("transaction_id", "entry_type", name="uq_ledger_transaction_side"),
    )
    op.create_index(
        "ix_ledger_account_created",
        "ledger_entries",
        ["account_id", "created_at"],
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE FUNCTION enforce_balanced_transaction() RETURNS trigger AS $$
            DECLARE
                target_transaction_id BIGINT;
                entry_count INTEGER;
                entry_total BIGINT;
                valid_debits INTEGER;
                valid_credits INTEGER;
                valid_currency BOOLEAN;
            BEGIN
                IF TG_TABLE_NAME = 'transactions' THEN
                    target_transaction_id := COALESCE(NEW.id, OLD.id);
                ELSE
                    target_transaction_id := COALESCE(NEW.transaction_id, OLD.transaction_id);
                END IF;

                SELECT COUNT(le.id),
                       COALESCE(SUM(le.amount), 0),
                       COUNT(*) FILTER (
                           WHERE le.entry_type = 'debit'
                             AND le.account_id = tx.from_account_id
                             AND le.amount = -tx.amount
                       ),
                       COUNT(*) FILTER (
                           WHERE le.entry_type = 'credit'
                             AND le.account_id = tx.to_account_id
                             AND le.amount = tx.amount
                       ),
                       tx.currency = sender.currency
                           AND tx.currency = receiver.currency
                  INTO entry_count, entry_total, valid_debits, valid_credits, valid_currency
                  FROM transactions tx
                  JOIN accounts sender ON sender.id = tx.from_account_id
                  JOIN accounts receiver ON receiver.id = tx.to_account_id
                  LEFT JOIN ledger_entries le ON le.transaction_id = tx.id
                 WHERE tx.id = target_transaction_id
                 GROUP BY tx.id, sender.currency, receiver.currency;

                IF entry_count <> 2 OR entry_total <> 0
                   OR valid_debits <> 1 OR valid_credits <> 1
                   OR NOT valid_currency THEN
                    RAISE EXCEPTION
                        'transaction % must have an exact debit and credit pair',
                        target_transaction_id;
                END IF;
                RETURN NULL;
            END;
            $$ LANGUAGE plpgsql;

            CREATE CONSTRAINT TRIGGER ledger_entries_must_balance
            AFTER INSERT OR UPDATE OR DELETE ON ledger_entries
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION enforce_balanced_transaction();

            CREATE CONSTRAINT TRIGGER transactions_must_balance
            AFTER INSERT OR UPDATE ON transactions
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION enforce_balanced_transaction();

            CREATE FUNCTION prevent_ledger_mutation() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'ledger entries are immutable; post a reversal instead';
            END;
            $$ LANGUAGE plpgsql;

            CREATE TRIGGER ledger_entries_are_immutable
            BEFORE UPDATE OR DELETE ON ledger_entries
            FOR EACH ROW EXECUTE FUNCTION prevent_ledger_mutation();
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS ledger_entries_are_immutable ON ledger_entries")
        op.execute("DROP FUNCTION IF EXISTS prevent_ledger_mutation")
        op.execute("DROP TRIGGER IF EXISTS transactions_must_balance ON transactions")
        op.execute("DROP TRIGGER IF EXISTS ledger_entries_must_balance ON ledger_entries")
        op.execute("DROP FUNCTION IF EXISTS enforce_balanced_transaction")

    op.drop_table("ledger_entries")
    op.drop_table("transactions")
    op.drop_table("idempotency_keys")
    op.drop_table("accounts")
    op.drop_table("api_clients")
    op.drop_table("users")
