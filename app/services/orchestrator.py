"""
Main orchestration logic.
Fans out file processing to all three microservices in parallel using asyncio.
"""
import asyncio
import logging
import time
from typing import Any, Callable, Coroutine, List, Optional

from app.schemas import (
    ComparisonResult,
    EstimationData,
    EstimationRequest,
    EstimationResponse,
    FileResult,
    ServiceResults,
)
from app.services.aggregator import collect_errors, compute_summary, determine_overall_status
from app.services.comparison_engine import ComparisonEngine
from app.services.estimation_engine import EstimationEngine
from app.services.service_client import ServiceClient

logger = logging.getLogger("orchestrator")


class Orchestrator:
    """Coordinates parallel file processing across all microservices."""

    def __init__(self) -> None:
        self.client = ServiceClient()
        self._comparison_engine = ComparisonEngine()
        self._estimation_engine = EstimationEngine()

    async def _process_file(
        self,
        url: str,
        service_fn: Callable[[str], Coroutine[Any, Any, dict]],
    ) -> FileResult:
        """
        Call a single service for one file URL, track timing, and return a FileResult.
        Never raises — errors are captured and returned as FileResult(status="error").
        """
        start = time.time()
        url_str = str(url)
        try:
            result = await service_fn(url_str)
            elapsed_ms = (time.time() - start) * 1000

            if result["status"] == "success":
                return FileResult(
                    url=url_str,
                    status="success",
                    data=result["data"],
                    error=None,
                    processing_time_ms=round(elapsed_ms, 2),
                )
            else:
                return FileResult(
                    url=url_str,
                    status="error",
                    data=None,
                    error=result.get("error", "Unknown error"),
                    processing_time_ms=round(elapsed_ms, 2),
                )
        except Exception as exc:  # pylint: disable=broad-except
            elapsed_ms = (time.time() - start) * 1000
            logger.error("Unexpected error processing %s: %s", url_str, exc)
            return FileResult(
                url=url_str,
                status="error",
                data=None,
                error=str(exc),
                processing_time_ms=round(elapsed_ms, 2),
            )

    async def process_estimation(
        self, request: EstimationRequest
    ) -> EstimationResponse:
        """
        Fan out all file URLs to the appropriate services concurrently,
        aggregate results, and return a unified EstimationResponse.
        """
        total_start = time.time()

        n_2d = len(request.drawings_2d)
        n_3d = len(request.models_3d)
        n_doc = len(request.documents)
        total_files = n_2d + n_3d + n_doc

        logger.info(
            "Processing %d files: %d 2D drawings, %d 3D models, %d documents",
            total_files,
            n_2d,
            n_3d,
            n_doc,
        )

        # Build per-category task lists so we can split results back by type
        tasks_2d = [
            self._process_file(url, self.client.call_2d_service)
            for url in request.drawings_2d
        ]
        tasks_3d = [
            self._process_file(url, self.client.call_3d_service)
            for url in request.models_3d
        ]
        tasks_doc = [
            self._process_file(url, self.client.call_document_service)
            for url in request.documents
        ]

        # Execute ALL tasks in parallel
        all_tasks = tasks_2d + tasks_3d + tasks_doc
        all_results: List[FileResult] = await asyncio.gather(
            *all_tasks, return_exceptions=False  # _process_file never raises
        )

        # Split results back by category (order is preserved by asyncio.gather)
        drawings_results = list(all_results[:n_2d])
        models_results = list(all_results[n_2d: n_2d + n_3d])
        documents_results = list(all_results[n_2d + n_3d:])

        service_results = ServiceResults(
            drawings_2d=drawings_results,
            models_3d=models_results,
            documents=documents_results,
        )

        # Run 2D-3D comparison (synchronous — always fast, no I/O)
        comparison_results = self._run_comparison(service_results)

        # Build unified estimation data from the comparison results
        mandatory_data = self._run_estimation(service_results, comparison_results)

        summary = compute_summary(drawings_results, models_results, documents_results)
        status = determine_overall_status(service_results)
        errors = collect_errors(service_results)
        total_ms = round((time.time() - total_start) * 1000, 2)

        logger.info(
            "Completed with %d/%d success (%.1f%%). Status: %s. "
            "Total time: %.0fms",
            summary.successful,
            summary.total_files,
            (summary.successful / summary.total_files * 100)
            if summary.total_files
            else 0,
            status,
            total_ms,
        )

        return EstimationResponse(
            status=status,
            results=service_results,
            comparison=comparison_results,
            mandatory_data=mandatory_data,
            summary=summary,
            total_processing_time_ms=total_ms,
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------

    def _run_comparison(self, service_results: ServiceResults) -> list:
        """
        Compare each successful 2D drawing against each successful 3D model.
        Returns an empty list when no 2D or 3D results are available.
        Errors inside the comparison engine are captured per-pair — they
        never propagate to the caller.
        """
        comparisons: list = []

        if not service_results.models_3d or not service_results.drawings_2d:
            return comparisons

        for drawing in service_results.drawings_2d:
            if drawing.status != "success" or not drawing.data:
                continue

            for model in service_results.models_3d:
                if model.status != "success" or not model.data:
                    continue

                try:
                    result = self._comparison_engine.compare(drawing.data, model.data)
                    comparisons.append(
                        ComparisonResult(
                            drawing_file=drawing.url,
                            model_file=model.url,
                            comparison_result=result,
                        )
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    logger.error(
                        "Comparison failed for %s × %s: %s",
                        drawing.url, model.url, exc,
                    )
                    comparisons.append(
                        ComparisonResult(
                            drawing_file=drawing.url,
                            model_file=model.url,
                            error=str(exc),
                        )
                    )

        return comparisons

    # ------------------------------------------------------------------
    # Estimation data
    # ------------------------------------------------------------------

    def _run_estimation(
        self,
        service_results: ServiceResults,
        comparison_results: list,
    ) -> Optional[dict]:
        """
        Build costing_data + document_data for each successful 2D × 3D pair.
        Returns a single mandatory_data dict with both nested inside, for the first
        successful pair. Returns None if no successful pair is found.
        """
        if not service_results.models_3d or not service_results.drawings_2d:
            return None

        # Build a lookup from (drawing_url, model_url) → comparison_result dict
        cmp_lookup: dict = {}
        for cmp in comparison_results:
            key = (cmp.drawing_file, cmp.model_file)
            cmp_lookup[key] = cmp.comparison_result

        # Pick the first successful document result's data (if any)
        doc_data: dict = {}
        for doc in (service_results.documents or []):
            if doc.status == "success" and doc.data:
                # The document service returns {"status": "success", "data": {...}}
                doc_data = doc.data.get("data") or doc.data
                break

        for drawing in service_results.drawings_2d:
            if drawing.status != "success" or not drawing.data:
                continue

            for model in service_results.models_3d:
                if model.status != "success" or not model.data:
                    continue

                comparison_result = cmp_lookup.get((drawing.url, model.url))

                try:
                    built = self._estimation_engine.build(
                        drawing.data,
                        model.data,
                        comparison=comparison_result,
                        document=doc_data,
                    )
                    # Return the VERY FIRST successful build to avoid extra grouping
                    return {
                        "costing_data":  built.get("mandatory_data"),
                        "document_data": built.get("document_data"),
                    }

                except Exception as exc:  # pylint: disable=broad-except
                    logger.error(
                        "EstimationEngine failed for %s × %s: %s",
                        drawing.url, model.url, exc,
                    )

        return None
