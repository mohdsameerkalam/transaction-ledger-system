import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AuthenticationError
from app.db.database import get_db
from app.db.models import ApiClient


@dataclass(frozen=True, slots=True)
class Principal:
    client_id: int
    user_id: int
    name: str


def hash_api_key(api_key: str) -> str:
    return hmac.new(
        settings.API_KEY_PEPPER.encode(),
        api_key.encode(),
        hashlib.sha256,
    ).hexdigest()


def generate_api_key() -> str:
    return f"tls_test_{secrets.token_urlsafe(32)}"


def get_current_principal(
    db: Annotated[Session, Depends(get_db)],
    api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> Principal:
    if not api_key or len(api_key) > 200:
        raise AuthenticationError()

    client = db.scalar(
        select(ApiClient).where(
            ApiClient.key_hash == hash_api_key(api_key),
            ApiClient.is_active.is_(True),
        )
    )
    if client is None:
        raise AuthenticationError()

    return Principal(client_id=client.id, user_id=client.user_id, name=client.name)
