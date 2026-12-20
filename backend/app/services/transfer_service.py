import hashlib
import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import (
    AuthorizationError,
    BusinessRuleError,
    ConflictError,
    ResourceNotFoundError,
    ServiceUnavailableError,
)
from app.core.metrics import TRANSFERS
from app.core.security import Principal
from app.db.models import IdempotencyKey, LedgerEntry, Transaction
from app.repositories.ledger_repository import AccountRepository, IdempotencyRepository

logger = logging.getLogger(__name__)
TRANSFER_ENDPOINT = "POST:/v1/transfers"
RETRYABLE_POSTGRES_CODES = {"40001", "40P01"}
MAX_MINOR_AMOUNT = 9_000_000_000_000_000_000


@dataclass(frozen=True, slots=True)
class TransferCommand:
    from_account_id: int
    to_account_id: int
    amount: int
    currency: str
    description: str | None = None


@dataclass(frozen=True, slots=True)
class TransferPayload:
    id: int
    from_account_id: int
    to_account_id: int
    amount: int
    currency: str
    status: str
    sender_balance: int
    receiver_balance: int
    created_at: str


@dataclass(frozen=True, slots=True)
class TransferExecution:
    payload: dict[str, object]
    status_code: int
    replayed: bool


class TransferService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.accounts = AccountRepository(session)
        self.idempotency = IdempotencyRepository(session)

    def execute(
        self, command: TransferCommand, idempotency_key: str, principal: Principal
    ) -> TransferExecution:
        self._validate_command(command)
        request_hash = self._hash(command)

        for attempt in range(1, settings.TRANSFER_RETRY_ATTEMPTS + 1):
            try:
                return self._execute_once(command, idempotency_key, request_hash, principal)
            except OperationalError as exc:
                self.session.rollback()
                exhausted = attempt == settings.TRANSFER_RETRY_ATTEMPTS
                if not self._is_retryable(exc) or exhausted:
                    logger.warning("transfer database operation failed", exc_info=True)
                    raise ServiceUnavailableError(
                        "The transfer could not be completed safely; "
                        "retry with the same idempotency key"
                    ) from exc
                time.sleep(0.025 * (2 ** (attempt - 1)))
            except Exception:
                self.session.rollback()
                raise

        raise ServiceUnavailableError("The transfer could not be completed safely")

    def _execute_once(
        self,
        command: TransferCommand,
        idempotency_key: str,
        request_hash: str,
        principal: Principal,
    ) -> TransferExecution:
        replay = self._claim_idempotency(idempotency_key, request_hash, principal.client_id)
        if replay is not None:
            TRANSFERS.labels("replayed").inc()
            return replay

        record = self.idempotency.find(principal.client_id, TRANSFER_ENDPOINT, idempotency_key)
        if record is None:
            raise ServiceUnavailableError("The idempotency claim was lost")

        accounts = self.accounts.lock_pair(command.from_account_id, command.to_account_id)
        sender = accounts.get(command.from_account_id)
        receiver = accounts.get(command.to_account_id)

        if sender is None:
            raise ResourceNotFoundError("Sender account")
        if receiver is None:
            raise ResourceNotFoundError("Receiver account")
        if sender.user_id != principal.user_id:
            raise AuthorizationError("The caller does not own the sender account")
        if sender.status != "active" or receiver.status != "active":
            raise BusinessRuleError("account_not_active", "Both accounts must be active")
        if sender.currency != command.currency or receiver.currency != command.currency:
            raise BusinessRuleError(
                "currency_mismatch", "Transfer currency must match both accounts"
            )
        if sender.balance < command.amount:
            raise BusinessRuleError("insufficient_funds", "The sender has insufficient funds")
        if receiver.balance > MAX_MINOR_AMOUNT - command.amount:
            raise BusinessRuleError(
                "balance_limit_exceeded",
                "The receiver balance would exceed the supported limit",
            )

        sender.balance -= command.amount
        receiver.balance += command.amount

        transaction = Transaction(
            idempotency_key_id=record.id,
            from_account_id=sender.id,
            to_account_id=receiver.id,
            amount=command.amount,
            currency=command.currency,
            status="completed",
            description=command.description,
        )
        self.session.add(transaction)
        self.session.flush()

        self.session.add_all(
            [
                LedgerEntry(
                    account_id=sender.id,
                    transaction_id=transaction.id,
                    entry_type="debit",
                    amount=-command.amount,
                    balance_after=sender.balance,
                ),
                LedgerEntry(
                    account_id=receiver.id,
                    transaction_id=transaction.id,
                    entry_type="credit",
                    amount=command.amount,
                    balance_after=receiver.balance,
                ),
            ]
        )

        payload = asdict(
            TransferPayload(
                id=transaction.id,
                from_account_id=sender.id,
                to_account_id=receiver.id,
                amount=transaction.amount,
                currency=transaction.currency,
                status=transaction.status,
                sender_balance=sender.balance,
                receiver_balance=receiver.balance,
                created_at=transaction.created_at.isoformat(),
            )
        )
        record.status = "completed"
        record.response_code = 201
        record.response_body = payload
        self.session.commit()

        logger.info(
            "transfer completed transaction_id=%s from_account_id=%s "
            "to_account_id=%s amount=%s currency=%s",
            transaction.id,
            sender.id,
            receiver.id,
            command.amount,
            command.currency,
        )
        TRANSFERS.labels("completed").inc()
        return TransferExecution(payload=payload, status_code=201, replayed=False)

    def _claim_idempotency(
        self, key: str, request_hash: str, client_id: int
    ) -> TransferExecution | None:
        expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.IDEMPOTENCY_TTL_HOURS)
        record = IdempotencyKey(
            client_id=client_id,
            endpoint=TRANSFER_ENDPOINT,
            key=key,
            request_hash=request_hash,
            status="processing",
            expires_at=expires_at,
        )
        self.session.add(record)
        try:
            self.session.flush()
            return None
        except IntegrityError:
            self.session.rollback()

        existing = self.idempotency.find(client_id, TRANSFER_ENDPOINT, key)
        if existing is None:
            raise ConflictError(
                "request_in_progress",
                "A request with this idempotency key is in progress",
            )
        if existing.request_hash != request_hash:
            raise ConflictError(
                "idempotency_key_reused",
                "The idempotency key was already used with a different request",
            )
        if existing.status != "completed" or existing.response_body is None:
            raise ConflictError(
                "request_in_progress", "A request with this idempotency key is in progress"
            )
        return TransferExecution(
            payload=existing.response_body,
            status_code=existing.response_code or 200,
            replayed=True,
        )

    @staticmethod
    def _hash(command: TransferCommand) -> str:
        canonical = json.dumps(asdict(command), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    @staticmethod
    def _validate_command(command: TransferCommand) -> None:
        if command.from_account_id == command.to_account_id:
            raise BusinessRuleError(
                "same_account", "Sender and receiver accounts must be different"
            )
        if command.amount <= 0 or command.amount > MAX_MINOR_AMOUNT:
            raise BusinessRuleError("invalid_amount", "Amount is outside the supported range")
        if len(command.currency) != 3 or not command.currency.isalpha():
            raise BusinessRuleError("invalid_currency", "Currency must be ISO-4217")

    @staticmethod
    def _is_retryable(exc: OperationalError) -> bool:
        original = getattr(exc, "orig", None)
        code = getattr(original, "pgcode", None) or getattr(original, "sqlstate", None)
        return code in RETRYABLE_POSTGRES_CODES
