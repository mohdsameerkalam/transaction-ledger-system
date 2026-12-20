from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# SQLite requires the literal INTEGER type for auto-incrementing primary keys.
ID_TYPE = BigInteger().with_variant(Integer, "sqlite")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    accounts: Mapped[list["Account"]] = relationship(back_populates="user")
    api_clients: Mapped[list["ApiClient"]] = relationship(back_populates="user")


class ApiClient(Base):
    __tablename__ = "api_clients"

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped[User] = relationship(back_populates="api_clients")
    idempotency_keys: Mapped[list["IdempotencyKey"]] = relationship(back_populates="client")


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_accounts_non_negative_balance"),
        CheckConstraint("opening_balance >= 0", name="ck_accounts_non_negative_opening_balance"),
        CheckConstraint("length(currency) = 3", name="ck_accounts_currency_length"),
        CheckConstraint(
            "status IN ('active', 'frozen', 'closed')",
            name="ck_accounts_valid_status",
        ),
        Index("ix_accounts_user_status", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    balance: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    opening_balance: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped[User] = relationship(back_populates="accounts")
    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(back_populates="account")


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("client_id", "endpoint", "key", name="uq_idempotency_scope"),
        CheckConstraint(
            "status IN ('processing', 'completed')",
            name="ck_idempotency_valid_status",
        ),
        Index("ix_idempotency_expiry", "expires_at"),
    )

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("api_clients.id", ondelete="CASCADE"), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(String(100), nullable=False)
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="processing", nullable=False)
    response_code: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    client: Mapped[ApiClient] = relationship(back_populates="idempotency_keys")
    transaction: Mapped["Transaction | None"] = relationship(
        back_populates="idempotency_key", uselist=False
    )


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_transactions_positive_amount"),
        CheckConstraint(
            "from_account_id <> to_account_id", name="ck_transactions_distinct_accounts"
        ),
        CheckConstraint("length(currency) = 3", name="ck_transactions_currency_length"),
        CheckConstraint(
            "status IN ('completed', 'reversed')",
            name="ck_transactions_valid_status",
        ),
        Index("ix_transactions_from_created", "from_account_id", "created_at"),
        Index("ix_transactions_to_created", "to_account_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    idempotency_key_id: Mapped[int | None] = mapped_column(
        ForeignKey("idempotency_keys.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    from_account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    to_account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="completed", nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )

    idempotency_key: Mapped[IdempotencyKey] = relationship(back_populates="transaction")
    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(back_populates="transaction")


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        UniqueConstraint("transaction_id", "entry_type", name="uq_ledger_transaction_side"),
        CheckConstraint("amount <> 0", name="ck_ledger_non_zero_amount"),
        CheckConstraint("balance_after >= 0", name="ck_ledger_non_negative_balance"),
        CheckConstraint(
            "(entry_type = 'debit' AND amount < 0) OR " "(entry_type = 'credit' AND amount > 0)",
            name="ck_ledger_entry_sign",
        ),
        Index("ix_ledger_account_created", "account_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="RESTRICT"), nullable=False
    )
    entry_type: Mapped[str] = mapped_column(String(8), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    account: Mapped[Account] = relationship(back_populates="ledger_entries")
    transaction: Mapped[Transaction] = relationship(back_populates="ledger_entries")
