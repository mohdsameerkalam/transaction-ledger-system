from decimal import Decimal

from pydantic import BaseModel, Field


class TransferRequest(BaseModel):
    from_account: int = Field(gt=0)
    to_account: int = Field(gt=0)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
