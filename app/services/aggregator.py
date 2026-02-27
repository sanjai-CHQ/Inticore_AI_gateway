"""
Response aggregation utilities.
Computes summary statistics and determines overall gateway status.
"""
from typing import List

from app.schemas import EstimationSummary, FileResult, ServiceResults


def compute_summary(
    drawings: List[FileResult],
    models: List[FileResult],
    documents: List[FileResult],
) -> EstimationSummary:
    """
    Compute summary statistics from all processed file results.
    """
    all_results = drawings + models + documents
    total = len(all_results)
    successful = sum(1 for r in all_results if r.status == "success")
    failed = total - successful
    rate = f"{(successful / total * 100):.1f}%" if total > 0 else "0.0%"

    return EstimationSummary(
        total_files=total,
        successful=successful,
        failed=failed,
        success_rate=rate,
        breakdown={
            "2D_drawings": len(drawings),
            "3D_models": len(models),
            "documents": len(documents),
        },
    )


def determine_overall_status(results: ServiceResults) -> str:
    """
    Determine the gateway-level status string.
    - "success"  → every file succeeded
    - "partial"  → some succeeded, some failed
    - "error"    → all failed or no files provided
    """
    all_results = (
        results.drawings_2d + results.models_3d + results.documents
    )

    if not all_results:
        return "error"

    successes = [r for r in all_results if r.status == "success"]
    if len(successes) == len(all_results):
        return "success"
    if len(successes) == 0:
        return "error"
    return "partial"


def collect_errors(results: ServiceResults) -> List[str]:
    """
    Collect a flat list of error messages for failed files.
    Format: "<url>: <error message>"
    """
    errors: List[str] = []
    for result in results.drawings_2d + results.models_3d + results.documents:
        if result.status == "error" and result.error:
            errors.append(f"{result.url}: {result.error}")
    return errors
