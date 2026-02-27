"""
HTTP client wrapper for communicating with the three microservices.
Implements retry logic, timeout handling, and standardized error responses.
"""
import asyncio
import logging
from typing import Any, Dict

import httpx

from app.config import settings

logger = logging.getLogger("service_client")


class ServiceClient:
    """Async HTTP client for calling all three extraction microservices."""

    async def _post_with_retry(
        self,
        url: str,
        payload: Dict[str, Any],
        service_name: str,
    ) -> Dict[str, Any]:
        """
        Send a POST request with retry logic.

        Retries on timeout or network errors only (not on 4xx/5xx).
        Returns a standardized dict: {"status": ..., "data": ..., "error": ...}
        """
        last_error: str = "Unknown error"

        for attempt in range(1, settings.MAX_RETRIES + 2):  # +2 because range is exclusive
            try:
                logger.info(
                    "Calling %s (attempt %d/%d): %s",
                    service_name,
                    attempt,
                    settings.MAX_RETRIES + 1,
                    payload,
                )
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(settings.SERVICE_TIMEOUT)
                ) as client:
                    response = await client.post(url, json=payload)

                # Raise on 4xx/5xx — we do NOT retry these
                response.raise_for_status()

                data = response.json()
                logger.info("%s responded successfully.", service_name)
                return {"status": "success", "data": data, "error": None}

            except httpx.TimeoutException as exc:
                last_error = f"Service timeout after {settings.SERVICE_TIMEOUT}s"
                logger.error(
                    "%s timeout (attempt %d): %s", service_name, attempt, exc
                )
                if attempt <= settings.MAX_RETRIES:
                    logger.info(
                        "Retrying %s in %ds…", service_name, settings.RETRY_DELAY
                    )
                    await asyncio.sleep(settings.RETRY_DELAY)

            except httpx.HTTPStatusError as exc:
                # Do not retry HTTP errors — they indicate a service-side issue
                last_error = (
                    f"Service returned {exc.response.status_code}: "
                    f"{exc.response.reason_phrase}"
                )
                logger.error("%s HTTP error: %s", service_name, last_error)
                return {"status": "error", "data": None, "error": last_error}

            except httpx.ConnectError as exc:
                last_error = f"Connection refused / unreachable: {exc}"
                logger.error(
                    "%s connection error (attempt %d): %s",
                    service_name,
                    attempt,
                    exc,
                )
                if attempt <= settings.MAX_RETRIES:
                    await asyncio.sleep(settings.RETRY_DELAY)

            except Exception as exc:  # pylint: disable=broad-except
                last_error = str(exc)
                logger.error(
                    "%s unexpected error (attempt %d): %s",
                    service_name,
                    attempt,
                    exc,
                )
                if attempt <= settings.MAX_RETRIES:
                    await asyncio.sleep(settings.RETRY_DELAY)

        return {"status": "error", "data": None, "error": last_error}

    # ------------------------------------------------------------------
    # Public service methods
    # ------------------------------------------------------------------

    async def call_2d_service(self, file_url: str) -> Dict[str, Any]:
        """Call the 2D Drawing Extractor at /analyze."""
        url = f"{settings.SERVICE_2D_URL}/analyze"
        return await self._post_with_retry(
            url=url,
            payload={"file_url": file_url},
            service_name="2D Extractor",
        )

    async def call_3d_service(self, file_url: str) -> Dict[str, Any]:
        """Call the 3D Model Extractor at /api/v1/analyse."""
        url = f"{settings.SERVICE_3D_URL}/api/v1/analyse"
        return await self._post_with_retry(
            url=url,
            payload={"file_url": file_url},
            service_name="3D Extractor",
        )

    async def call_document_service(self, file_url: str) -> Dict[str, Any]:
        """Call the Document Extractor at /api/v1/extract."""
        url = f"{settings.SERVICE_DOCUMENT_URL}/api/v1/extract"
        return await self._post_with_retry(
            url=url,
            payload={"document_url": file_url},  # NOTE: key differs for this service
            service_name="Document Extractor",
        )
