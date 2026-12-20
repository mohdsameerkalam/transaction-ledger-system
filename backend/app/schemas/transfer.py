from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

MAX_MINOR_AMOUNT = 9_000_000_000_000_000_000


class TransferCreate(BaseModel):
    from_account_id: int = Field(gt=0)
    to_account_id: int = Field(gt=0)
    amount: int = Field(gt=0, le=MAX_MINOR_AMOUNT)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    description: str | None = Field(default=None, max_length=500)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("to_account_id")
    @classmethod
    def accounts_must_differ(cls, value: int, info: ValidationInfo) -> int:
        if value == info.data.get("from_account_id"):
            raise ValueError("sender and receiver accounts must be different")
        return value


class TransferResponse(BaseModel):
    id: int
    from_account_id: int
    to_account_id: int
    amount: int
    currency: str
    status: str
    sender_balance: int
    receiver_balance: int
    created_at: datetime


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_account_id: int
    to_account_id: int
    amount: int
    currency: str
    status: str
    description: str | None
    created_at: datetime


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    balance: int
    currency: str
    status: str
    created_at: datetime


class LedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transaction_id: int
    entry_type: str
    amount: int
    balance_after: int
    created_at: datetime


class LedgerPage(BaseModel):
    data: list[LedgerEntryResponse]
    next_cursor: int | None
