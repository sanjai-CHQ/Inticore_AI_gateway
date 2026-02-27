"""
Unit tests for the Orchestrator and Aggregator.
All external service calls are mocked — no real HTTP required.
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.schemas import EstimationRequest, FileResult, ServiceResults
from app.services.aggregator import (
    collect_errors,
    compute_summary,
    determine_overall_status,
)
from app.services.orchestrator import Orchestrator


# ---------------------------------------------------------------------------
# Aggregator tests
# ---------------------------------------------------------------------------


class TestComputeSummary:
    def _make_results(self, statuses):
        return [FileResult(url="http://x.com/f", status=s) for s in statuses]

    def test_all_success(self):
        drawings = self._make_results(["success", "success"])
        models = self._make_results(["success"])
        docs = self._make_results(["success"])
        summary = compute_summary(drawings, models, docs)
        assert summary.total_files == 4
        assert summary.successful == 4
        assert summary.failed == 0
        assert summary.success_rate == "100.0%"
        assert summary.breakdown["2D_drawings"] == 2

    def test_partial_failure(self):
        drawings = self._make_results(["success", "error"])
        models = self._make_results([])
        docs = self._make_results(["error"])
        summary = compute_summary(drawings, models, docs)
        assert summary.total_files == 3
        assert summary.successful == 1
        assert summary.failed == 2
        assert summary.success_rate == "33.3%"

    def test_empty_input(self):
        summary = compute_summary([], [], [])
        assert summary.total_files == 0
        assert summary.success_rate == "0.0%"


class TestDetermineOverallStatus:
    def _service_results(self, d_s, m_s, doc_s):
        return ServiceResults(
            drawings_2d=[FileResult(url="http://x.com/a", status=s) for s in d_s],
            models_3d=[FileResult(url="http://x.com/b", status=s) for s in m_s],
            documents=[FileResult(url="http://x.com/c", status=s) for s in doc_s],
        )

    def test_all_success(self):
        r = self._service_results(["success"], ["success"], ["success"])
        assert determine_overall_status(r) == "success"

    def test_partial(self):
        r = self._service_results(["success"], ["error"], [])
        assert determine_overall_status(r) == "partial"

    def test_all_failure(self):
        r = self._service_results(["error"], ["error"], ["error"])
        assert determine_overall_status(r) == "error"

    def test_empty(self):
        r = self._service_results([], [], [])
        assert determine_overall_status(r) == "error"


class TestCollectErrors:
    def test_collects_error_messages(self):
        results = ServiceResults(
            drawings_2d=[
                FileResult(url="http://x.com/a.pdf", status="success"),
                FileResult(url="http://x.com/b.pdf", status="error", error="Timeout"),
            ],
            models_3d=[],
            documents=[
                FileResult(url="http://x.com/c.docx", status="error", error="500"),
            ],
        )
        errors = collect_errors(results)
        assert len(errors) == 2
        assert "http://x.com/b.pdf: Timeout" in errors
        assert "http://x.com/c.docx: 500" in errors


# ---------------------------------------------------------------------------
# Orchestrator tests
# ---------------------------------------------------------------------------


@pytest.fixture
def orchestrator():
    return Orchestrator()


@pytest.mark.asyncio
async def test_orchestrator_all_success(orchestrator):
    """All services return success — overall status should be 'success'."""
    success_resp = {"status": "success", "data": {"key": "value"}, "error": None}

    with (
        patch.object(orchestrator.client, "call_2d_service", new=AsyncMock(return_value=success_resp)),
        patch.object(orchestrator.client, "call_3d_service", new=AsyncMock(return_value=success_resp)),
        patch.object(orchestrator.client, "call_document_service", new=AsyncMock(return_value=success_resp)),
    ):
        request = EstimationRequest(**{
            "2D": ["http://example.com/drawing.pdf"],
            "3D": ["http://example.com/model.stp"],
            "document": ["http://example.com/spec.docx"],
        })
        response = await orchestrator.process_estimation(request)

    assert response.status == "success"
    assert response.summary.total_files == 3
    assert response.summary.successful == 3
    assert response.summary.failed == 0
    assert response.errors == []
    # Comparison field must always be a list (may have entries if data was present)
    assert isinstance(response.comparison, list)


@pytest.mark.asyncio
async def test_orchestrator_partial_failure(orchestrator):
    """One service fails — overall status should be 'partial'."""
    success_resp = {"status": "success", "data": {}, "error": None}
    error_resp = {"status": "error", "data": None, "error": "Timeout after 300s"}

    with (
        patch.object(orchestrator.client, "call_2d_service", new=AsyncMock(return_value=success_resp)),
        patch.object(orchestrator.client, "call_3d_service", new=AsyncMock(return_value=error_resp)),
        patch.object(orchestrator.client, "call_document_service", new=AsyncMock(return_value=success_resp)),
    ):
        request = EstimationRequest(**{
            "2D": ["http://example.com/drawing.pdf"],
            "3D": ["http://example.com/model.stp"],
            "document": ["http://example.com/spec.docx"],
        })
        response = await orchestrator.process_estimation(request)

    assert response.status == "partial"
    assert response.summary.successful == 2
    assert response.summary.failed == 1
    assert len(response.errors) == 1


@pytest.mark.asyncio
async def test_orchestrator_all_failure(orchestrator):
    """All services fail — overall status should be 'error'."""
    error_resp = {"status": "error", "data": None, "error": "Connection refused"}

    with (
        patch.object(orchestrator.client, "call_2d_service", new=AsyncMock(return_value=error_resp)),
        patch.object(orchestrator.client, "call_3d_service", new=AsyncMock(return_value=error_resp)),
        patch.object(orchestrator.client, "call_document_service", new=AsyncMock(return_value=error_resp)),
    ):
        request = EstimationRequest(**{
            "2D": ["http://example.com/drawing.pdf"],
            "3D": ["http://example.com/model.stp"],
            "document": ["http://example.com/spec.docx"],
        })
        response = await orchestrator.process_estimation(request)

    assert response.status == "error"
    assert response.summary.successful == 0
    assert len(response.errors) == 3


@pytest.mark.asyncio
async def test_orchestrator_empty_categories():
    """Some categories are empty — only provided files are processed."""
    orch = Orchestrator()
    success_resp = {"status": "success", "data": {"x": 1}, "error": None}

    with patch.object(orch.client, "call_3d_service", new=AsyncMock(return_value=success_resp)):
        request = EstimationRequest(**{"3D": ["http://example.com/model.stp"]})
        response = await orch.process_estimation(request)

    assert response.summary.total_files == 1
    assert response.summary.successful == 1
    assert len(response.results.drawings_2d) == 0
    assert len(response.results.models_3d) == 1
    assert len(response.results.documents) == 0


@pytest.mark.asyncio
async def test_orchestrator_preserves_order(orchestrator):
    """Results must maintain the same order as the input URLs."""
    urls_2d = [
        "http://example.com/a.pdf",
        "http://example.com/b.pdf",
        "http://example.com/c.pdf",
    ]

    async def fake_2d(url):
        return {"status": "success", "data": {"url": url}, "error": None}

    with patch.object(orchestrator.client, "call_2d_service", side_effect=fake_2d):
        request = EstimationRequest(**{"2D": urls_2d})
        response = await orchestrator.process_estimation(request)

    returned_urls = [r.url for r in response.results.drawings_2d]
    assert returned_urls == urls_2d


@pytest.mark.asyncio
async def test_processing_time_recorded(orchestrator):
    """Each FileResult must have a positive processing_time_ms."""
    success_resp = {"status": "success", "data": {}, "error": None}

    with patch.object(orchestrator.client, "call_2d_service", new=AsyncMock(return_value=success_resp)):
        request = EstimationRequest(**{"2D": ["http://example.com/d.pdf"]})
        response = await orchestrator.process_estimation(request)

    result = response.results.drawings_2d[0]
    assert result.processing_time_ms is not None
    assert result.processing_time_ms >= 0
