"""
Manufacturing Estimation Gateway Service
Entry point — configures FastAPI, CORS, logging, and starts uvicorn.
"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.router import router
from app.utils.error_handler import gateway_exception_handler

logger = logging.getLogger("main")


# ---------------------------------------------------------------------------
# Lifespan (modern replacement for on_event)
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    logger.info(
        "Manufacturing Estimation Gateway starting on %s:%d",
        settings.GATEWAY_HOST,
        settings.GATEWAY_PORT,
    )
    logger.info(
        "Service endpoints — 2D: %s | 3D: %s | Document: %s",
        settings.SERVICE_2D_URL,
        settings.SERVICE_3D_URL,
        settings.SERVICE_DOCUMENT_URL,
    )
    yield
    # Shutdown
    logger.info("Manufacturing Estimation Gateway shutting down.")


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Manufacturing Estimation Gateway",
    description=(
        "Central orchestration gateway that fans out file URLs to the 2D Drawing, "
        "3D Model, and Document extraction microservices and aggregates their results."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # Tighten to specific UI origins in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers & exception handlers
# ---------------------------------------------------------------------------

app.include_router(router)
app.add_exception_handler(Exception, gateway_exception_handler)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.GATEWAY_HOST,
        port=settings.GATEWAY_PORT,
        reload=True,
        log_level=settings.LOG_LEVEL.lower(),
    )
