import hashlib

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import settings


def caller_key(request: Request) -> str:
    api_key = request.headers.get("X-API-Key")
    if api_key:
        return hashlib.sha256(api_key.encode()).hexdigest()
    return get_remote_address(request)


limiter = Limiter(
    key_func=caller_key,
    storage_uri=settings.RATE_LIMIT_STORAGE_URI,
    headers_enabled=True,
)
