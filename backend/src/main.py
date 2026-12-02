"""
Main FastAPI Application Entrypoint.
Enterprise CRM Engine with OWASP Security Hardening, Correlation IDs, and Structured Logging.
"""

import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.api.v1.router import api_v1_router
from src.core import database
from src.core.config import settings
from src.core.logging import configure_logging
from src.core.rate_limit import get_redis_client

configure_logging()
logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up Enterprise CRM Engine", environment=settings.ENVIRONMENT)
    yield
    logger.info("Shutting down Enterprise CRM Engine")
    await database.engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
    openapi_url=f"{settings.API_V1_STR}/openapi.json" if settings.ENVIRONMENT != "production" else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_HOSTS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID", "X-Tenant-ID"],
    expose_headers=["X-Next-Cursor", "X-Correlation-ID", "X-Stage-Gate-Fields"],
    max_age=600,
)


@app.middleware("http")
async def add_security_headers_and_correlation(request: Request, call_next):
    correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)

    try:
        response: Response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()

    response.headers["X-Correlation-ID"] = correlation_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none';"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled internal server exception", path=request.url.path, error=str(exc))
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error_code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred while processing your request. The incident has been logged.",
            "status": 500,
        },
    )


app.include_router(api_v1_router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["Health"])
@app.get("/health/live", tags=["Health"])
async def health_check():
    """Liveness: the process is up and serving requests. Never touches dependencies."""
    return {"status": "healthy", "service": settings.PROJECT_NAME, "version": "1.0.0"}


@app.get("/health/ready", tags=["Health"])
async def readiness_check():
    """
    Readiness: PostgreSQL must answer, otherwise the instance should get no traffic (503).
    Redis only backs rate limiting, which falls back to process memory, so an outage there
    reports `degraded` but keeps the instance in rotation.
    """
    checks: dict[str, str] = {}
    try:
        async with database.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        logger.error("Readiness check failed: database unreachable", error=str(exc))
        checks["database"] = "unavailable"

    redis_client = get_redis_client()
    if redis_client is None:
        checks["redis"] = "disabled"
    else:
        try:
            await redis_client.ping()
            checks["redis"] = "ok"
        except Exception as exc:
            logger.warning("Readiness check: redis unreachable, rate limiting uses memory", error=str(exc))
            checks["redis"] = "unavailable"

    if checks["database"] != "ok":
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "checks": checks},
        )
    overall = "ready" if checks["redis"] in ("ok", "disabled") else "degraded"
    return {"status": overall, "checks": checks}
