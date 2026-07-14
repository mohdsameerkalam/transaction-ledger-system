import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.db import models  # noqa: F401 - registers SQLAlchemy models
from app.db.database import Base, engine
from app.routes.transfer_routes import router as transfer_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    max_retries = 5
    retry_delay_seconds = 2

    for attempt in range(1, max_retries + 1):
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Database tables are ready")
            break
        except Exception:
            logger.warning(
                "Database initialization failed (attempt %s/%s)",
                attempt,
                max_retries,
                exc_info=True,
            )
            if attempt == max_retries:
                raise
            await asyncio.sleep(retry_delay_seconds)

    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Atomic account transfers backed by a double-entry ledger.",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
app.include_router(transfer_router)


@app.get("/health", tags=["system"])
def health_check():
    return {
        "status": "ok",
        "app_name": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }
