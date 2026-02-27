"""
API routes for the Manufacturing Estimation Gateway Service.
"""
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.schemas import EstimationRequest, EstimationResponse
from app.services.orchestrator import Orchestrator

logger = logging.getLogger("router")
router = APIRouter()

# Single shared orchestrator instance (stateless, safe to reuse)
_orchestrator = Orchestrator()


# -------------------------------------------------------------------------
# Health Check
# -------------------------------------------------------------------------

@router.get("/health", tags=["Health"])
async def health_check() -> dict:
    """Returns a simple health status — useful for load balancers and k8s probes."""
    return {"status": "healthy", "service": "Manufacturing Gateway"}


# -------------------------------------------------------------------------
# Estimation Endpoint
# -------------------------------------------------------------------------

@router.post(
    "/api/v1/estimate",
    response_model=EstimationResponse,
    tags=["Estimation"],
    summary="Process multi-file manufacturing estimation",
    description=(
        "Accepts categorised file URLs (2D drawings, 3D models, documents), "
        "fans them out to the appropriate microservices in parallel, and returns "
        "aggregated results. Returns HTTP 200 even on partial failures."
    ),
)
async def estimate(request: EstimationRequest) -> EstimationResponse:
    """
    Main estimation endpoint.

    - Returns **200** with `status: success` when all files succeed.
    - Returns **200** with `status: partial` when some files fail.
    - Returns **500** only when the gateway itself crashes.
    """
    total_files = (
        len(request.drawings_2d) + len(request.models_3d) + len(request.documents)
    )

    logger.info(
        "Estimation request received: %d total files "
        "(%d 2D, %d 3D, %d documents)",
        total_files,
        len(request.drawings_2d),
        len(request.models_3d),
        len(request.documents),
    )

    if total_files == 0:
        logger.warning("Estimation request received with no files.")
        raise HTTPException(
            status_code=422,
            detail="No files provided. Supply at least one URL in '2D', '3D', or 'document'.",
        )

    try:
        response = await _orchestrator.process_estimation(request)
        logger.info(
            "Estimation complete: status=%s, %d/%d succeeded",
            response.status,
            response.summary.successful,
            response.summary.total_files,
        )
        return response
    except Exception as exc:
        logger.exception("Orchestrator crashed: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Gateway internal error: {exc}",
        ) from exc
