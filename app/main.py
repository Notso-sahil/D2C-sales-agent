"""FastAPI application entrypoint and lifespan management."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.routes import router
from app.core.config import settings
from app.core.logging import get_logger, setup_logging

# Ensure backwards-compatibility for FastAPI 0.115+ where _IncludedRouter is used
try:
    from fastapi.routing import _IncludedRouter
    if not hasattr(_IncludedRouter, "path"):
        _IncludedRouter.path = property(
            lambda self: getattr(self, "prefix", "") or ", ".join(
                r.path for r in getattr(self.original_router, "routes", [])
            )
        )
except (ImportError, AttributeError):
    pass

logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application startup and shutdown lifespan management."""
    setup_logging()
    logger.info(f"Starting {settings.APP_NAME} in '{settings.ENVIRONMENT}' mode")
    logger.info(f"USE_MOCK_SERVICES = {settings.USE_MOCK_SERVICES}")
    logger.info(f"Margin Floor = {settings.MIN_GROSS_MARGIN_FLOOR * 100}%, Max Discount Cap = {settings.MAX_DISCOUNT_CAP * 100}%")
    yield
    logger.info(f"Shutting down {settings.APP_NAME}")


app = FastAPI(
    title=settings.APP_NAME,
    description="Full-funnel conversational commerce engine across WhatsApp, Instagram, Web, SMS, and Email.",
    version="0.1.0",
    lifespan=lifespan,
)

# Enable CORS for omni-channel web chat widgets
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Ensure all unhandled exceptions return a structured JSON response."""
    logger.error(f"Unhandled error on {request.method} {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "InternalServerError", "message": str(exc)},
    )


# Include all API routes
app.include_router(router)
