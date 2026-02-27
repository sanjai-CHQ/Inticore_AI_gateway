"""
Centralized error handling utilities for the gateway.
"""
import logging
from typing import Any, Dict

from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("error_handler")


def create_error_response(status_code: int, message: str, detail: str = "") -> JSONResponse:
    """Return a standardized JSON error response."""
    logger.error("Gateway error [%d]: %s %s", status_code, message, detail)
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "error",
            "message": message,
            "detail": detail or message,
        },
    )


async def gateway_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Global exception handler for unhandled gateway-level errors.
    Returns HTTP 500 with a structured error body.
    """
    logger.exception("Unhandled exception on %s: %s", request.url, exc)
    return create_error_response(
        status_code=500,
        message="Internal gateway error",
        detail=str(exc),
    )
