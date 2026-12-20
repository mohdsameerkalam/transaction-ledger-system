from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import Principal, get_current_principal
from app.db.database import get_db
from app.db.models import Account, Transaction
from app.schemas.transfer import (
    AccountResponse,
    LedgerEntryResponse,
    LedgerPage,
    TransactionResponse,
    TransferCreate,
    TransferResponse,
)
from app.services.ledger_query_service import LedgerQueryService
from app.services.transfer_service import TransferCommand, TransferService

router = APIRouter(prefix="/v1", tags=["ledger"])
AuthenticatedPrincipal = Annotated[Principal, Depends(get_current_principal)]
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/transfers",
    response_model=TransferResponse,
    status_code=201,
    summary="Atomically transfer funds between accounts",
)
@limiter.limit(settings.RATE_LIMIT)
def create_transfer(
    request: Request,
    body: TransferCreate,
    principal: AuthenticatedPrincipal,
    db: DatabaseSession,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=255,
            description="A caller-generated unique key for safe retries",
        ),
    ],
) -> JSONResponse:
    execution = TransferService(db).execute(
        TransferCommand(**body.model_dump()), idempotency_key, principal
    )
    headers = {"Idempotent-Replayed": str(execution.replayed).lower()}
    return JSONResponse(
        content=execution.payload,
        status_code=execution.status_code,
        headers=headers,
    )


@router.get("/transfers/{transaction_id}", response_model=TransactionResponse)
def get_transfer(
    transaction_id: int,
    principal: AuthenticatedPrincipal,
    db: DatabaseSession,
) -> Transaction:
    return LedgerQueryService(db).get_transaction(transaction_id, principal)


@router.get("/accounts/{account_id}", response_model=AccountResponse)
def get_account(
    account_id: int,
    principal: AuthenticatedPrincipal,
    db: DatabaseSession,
) -> Account:
    return LedgerQueryService(db).get_account(account_id, principal)


@router.get("/accounts/{account_id}/ledger", response_model=LedgerPage)
def list_account_ledger(
    account_id: int,
    principal: AuthenticatedPrincipal,
    db: DatabaseSession,
    after_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> LedgerPage:
    entries = LedgerQueryService(db).list_ledger(account_id, principal, after_id, limit)
    return LedgerPage(
        data=[LedgerEntryResponse.model_validate(entry) for entry in entries],
        next_cursor=entries[-1].id if len(entries) == limit else None,
    )
