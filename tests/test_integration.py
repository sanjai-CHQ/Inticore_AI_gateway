"""
Integration tests for the gateway API.
These tests start the FastAPI test client and mock the downstream microservices.
Run these when all 4 services are available, or with mocks for CI.
"""
import pytest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from main import app


@pytest.fixture(scope="module")
def client():
    """Create a synchronous FastAPI TestClient for integration tests."""
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Health Check
# ---------------------------------------------------------------------------


def test_health_check(client):
    """GET /health should return 200 with healthy status."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "Manufacturing Gateway" in data["service"]


# ---------------------------------------------------------------------------
# Estimation Endpoint — Happy Path
# ---------------------------------------------------------------------------


def test_estimate_all_success(client):
    """POST /api/v1/estimate with all services returning success."""
    success_data = {"status": "success", "data": {"extracted": True}, "error": None}

    with (
        patch(
            "app.services.service_client.ServiceClient.call_2d_service",
            new=AsyncMock(return_value=success_data),
        ),
        patch(
            "app.services.service_client.ServiceClient.call_3d_service",
            new=AsyncMock(return_value=success_data),
        ),
        patch(
            "app.services.service_client.ServiceClient.call_document_service",
            new=AsyncMock(return_value=success_data),
        ),
    ):
        response = client.post(
            "/api/v1/estimate",
            json={
                "2D": ["https://example.com/drawing.pdf"],
                "3D": ["https://example.com/model.stp"],
                "document": ["https://example.com/spec.docx"],
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["summary"]["total_files"] == 3
    assert data["summary"]["successful"] == 3
    assert data["errors"] == []


def test_estimate_partial_failure(client):
    """POST /api/v1/estimate returns 200 with partial status when some services fail."""
    success_data = {"status": "success", "data": {}, "error": None}
    error_data = {"status": "error", "data": None, "error": "Service timeout after 300s"}

    with (
        patch(
            "app.services.service_client.ServiceClient.call_2d_service",
            new=AsyncMock(return_value=success_data),
        ),
        patch(
            "app.services.service_client.ServiceClient.call_3d_service",
            new=AsyncMock(return_value=error_data),
        ),
        patch(
            "app.services.service_client.ServiceClient.call_document_service",
            new=AsyncMock(return_value=success_data),
        ),
    ):
        response = client.post(
            "/api/v1/estimate",
            json={
                "2D": ["https://example.com/drawing.pdf"],
                "3D": ["https://example.com/model.stp"],
                "document": ["https://example.com/spec.docx"],
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "partial"
    assert data["summary"]["failed"] == 1
    assert len(data["errors"]) == 1


# ---------------------------------------------------------------------------
# Estimation Endpoint — Edge Cases
# ---------------------------------------------------------------------------


def test_estimate_no_files_returns_422(client):
    """POST /api/v1/estimate with an empty payload should return 422."""
    response = client.post(
        "/api/v1/estimate",
        json={"2D": [], "3D": [], "document": []},
    )
    assert response.status_code == 422


def test_estimate_invalid_url_returns_422(client):
    """Pydantic should reject non-URL strings with 422."""
    response = client.post(
        "/api/v1/estimate",
        json={"2D": ["not-a-valid-url"]},
    )
    assert response.status_code == 422


def test_estimate_response_structure(client):
    """Verify the full response envelope structure."""
    success_data = {"status": "success", "data": {"key": "val"}, "error": None}

    with (
        patch(
            "app.services.service_client.ServiceClient.call_document_service",
            new=AsyncMock(return_value=success_data),
        ),
    ):
        response = client.post(
            "/api/v1/estimate",
            json={"document": ["https://example.com/spec.docx"]},
        )

    assert response.status_code == 200
    data = response.json()

    # Top-level keys
    for key in ("status", "results", "comparison", "mandatory_data", "document_data", "summary", "total_processing_time_ms", "errors"):
        assert key in data, f"Missing key: {key}"

    # Summary keys
    summary = data["summary"]
    for key in ("total_files", "successful", "failed", "success_rate", "breakdown"):
        assert key in summary, f"Missing summary key: {key}"

    # Results structure
    results = data["results"]
    for category in ("drawings_2d", "models_3d", "documents"):
        assert category in results, f"Missing results category: {category}"

    # File result structure
    doc_result = results["documents"][0]
    for key in ("url", "status", "data", "error", "processing_time_ms"):
        assert key in doc_result, f"Missing file result key: {key}"
