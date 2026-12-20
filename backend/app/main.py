import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from app.core.config import settings
from app.core.errors import ServiceError
from app.core.metrics import HTTP_LATENCY, HTTP_REQUESTS
from app.core.rate_limiter import limiter
from app.core.request_context import (
    configure_logging,
    request_id_context,
)
from app.routes.system_routes import router as system_router
from app.routes.transfer_routes import router as transfer_router

configure_logging(settings.LOG_LEVEL)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logger.info("application started version=%s", settings.APP_VERSION)
    yield
    logger.info("application stopped")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Authenticated account transfers backed by an immutable double-entry ledger. "
        "All monetary amounts are integer minor units."
    ),
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in settings.ALLOWED_ORIGINS.split(",") if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "Idempotency-Key", "X-API-Key"],
    expose_headers=["Idempotent-Replayed", "X-Request-ID", "X-RateLimit-Remaining"],
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[host.strip() for host in settings.ALLOWED_HOSTS.split(",")],
)


@app.middleware("http")
async def operational_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = request.headers.get("X-Request-ID", "")
    if not request_id or len(request_id) > 128:
        request_id = str(uuid.uuid4())
    token = request_id_context.set(request_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        duration = time.perf_counter() - started
        HTTP_REQUESTS.labels(request.method, path, str(response.status_code)).inc()
        HTTP_LATENCY.labels(request.method, path).observe(duration)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        logger.info(
            "request completed method=%s path=%s status=%s duration_ms=%.2f",
            request.method,
            path,
            response.status_code,
            duration * 1000,
        )
        return response
    finally:
        request_id_context.reset(token)


def problem_response(
    request: Request, status: int, code: str, title: str, detail: str
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "type": f"https://errors.ledger.local/{code}",
            "title": title,
            "status": status,
            "detail": detail,
            "code": code,
            "request_id": request_id_context.get(),
        },
    )


@app.exception_handler(ServiceError)
async def service_error_handler(request: Request, exc: ServiceError) -> JSONResponse:
    return problem_response(
        request,
        exc.status_code,
        exc.code,
        exc.code.replace("_", " ").title(),
        exc.message,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, _: RequestValidationError) -> JSONResponse:
    return problem_response(
        request,
        422,
        "validation_failed",
        "Validation Failed",
        "The request body, path, query, or headers are invalid",
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_error_handler(request: Request, _: RateLimitExceeded) -> JSONResponse:
    return problem_response(
        request,
        429,
        "rate_limit_exceeded",
        "Rate Limit Exceeded",
        "Too many requests; retry later",
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled request failure", exc_info=exc)
    return problem_response(
        request,
        500,
        "internal_error",
        "Internal Error",
        "An unexpected error occurred",
    )


app.include_router(system_router)
app.include_router(transfer_router)
