import hashlib
import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.rate_limiter import limiter
from app.db import models
from app.db.database import get_db
from app.schemas.transfer import TransferRequest

router = APIRouter(tags=["transfers"])
logger = logging.getLogger(__name__)


@router.post("/transfer")
@limiter.limit("20/minute")
def transfer_money(
    request: Request,
    transfer_request: TransferRequest,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(None, alias="idempotency-key"),
):
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")

    if transfer_request.from_account == transfer_request.to_account:
        raise HTTPException(
            status_code=400,
            detail="Sender and receiver accounts must be different",
        )

    amount_in_paise = int(transfer_request.amount * 100)
    request_data = transfer_request.model_dump(mode="json")
    request_hash = hashlib.sha256(
        json.dumps(request_data, sort_keys=True).encode()
    ).hexdigest()

    logger.info(
        "Transfer initiated | from=%s to=%s amount_paise=%s",
        transfer_request.from_account,
        transfer_request.to_account,
        amount_in_paise,
    )

    # Insert the idempotency key before processing. Under PostgreSQL's unique
    # constraint, concurrent requests with the same key serialize safely.
    idempotent_record = models.IdempotencyKey(
        key=idempotency_key,
        request_hash=request_hash,
        response=None,
    )
    db.add(idempotent_record)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing_key = (
            db.query(models.IdempotencyKey)
            .filter(models.IdempotencyKey.key == idempotency_key)
            .first()
        )

        if existing_key is None:
            raise HTTPException(status_code=409, detail="Request is being processed")

        if existing_key.request_hash != request_hash:
            raise HTTPException(
                status_code=400,
                detail="Idempotency key reused with different request",
            )

        if existing_key.response is None:
            raise HTTPException(status_code=409, detail="Request is being processed")

        return existing_key.response

    try:
        sender = (
            db.query(models.Account)
            .filter(models.Account.id == transfer_request.from_account)
            .with_for_update()
            .first()
        )
        if sender is None:
            raise HTTPException(status_code=404, detail="Sender account not found")

        receiver = (
            db.query(models.Account)
            .filter(models.Account.id == transfer_request.to_account)
            .with_for_update()
            .first()
        )
        if receiver is None:
            raise HTTPException(status_code=404, detail="Receiver account not found")

        if sender.balance < amount_in_paise:
            raise HTTPException(status_code=400, detail="Insufficient balance")

        sender.balance -= amount_in_paise
        receiver.balance += amount_in_paise

        transaction = models.Transaction(amount=amount_in_paise, status="completed")
        db.add(transaction)
        db.flush()

        db.add_all(
            [
                models.LedgerEntry(
                    account_id=sender.id,
                    transaction_id=transaction.id,
                    amount=-amount_in_paise,
                ),
                models.LedgerEntry(
                    account_id=receiver.id,
                    transaction_id=transaction.id,
                    amount=amount_in_paise,
                ),
            ]
        )

        response = {
            "message": "Transfer completed successfully",
            "transaction_id": transaction.id,
            "from_account": sender.id,
            "to_account": receiver.id,
            "sender_balance": sender.balance / 100,
            "receiver_balance": receiver.balance / 100,
        }
        idempotent_record.response = response
        db.commit()

        logger.info(
            "Transfer completed | transaction_id=%s from=%s to=%s amount_paise=%s",
            transaction.id,
            sender.id,
            receiver.id,
            amount_in_paise,
        )
        return response

    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("Transfer failed")
        raise HTTPException(status_code=500, detail="Internal server error")
