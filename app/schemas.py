"""
Pydantic schemas for request and response validation.
"""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, HttpUrl


class EstimationRequest(BaseModel):
    """
    Input payload from the UI.
    Supports both alias keys ("2D", "3D", "document") and Python-friendly names.
    """
    drawings_2d: List[HttpUrl] = Field(default_factory=list, alias="2D")
    models_3d: List[HttpUrl] = Field(default_factory=list, alias="3D")
    documents: List[HttpUrl] = Field(default_factory=list, alias="document")

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "2D": ["https://s3.amazonaws.com/bucket/drawing1.pdf"],
                "3D": ["https://s3.amazonaws.com/bucket/model.stp"],
                "document": ["https://s3.amazonaws.com/bucket/spec.docx"],
            }
        },
    }


class FileResult(BaseModel):
    """Result for a single file processed by a microservice."""
    url: str
    status: str                                # "success" | "error"
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    processing_time_ms: Optional[float] = None


class ServiceResults(BaseModel):
    """Aggregated results grouped by file category."""
    drawings_2d: List[FileResult] = []
    models_3d: List[FileResult] = []
    documents: List[FileResult] = []


class SummaryBreakdown(BaseModel):
    """Per-category file count breakdown."""
    drawings_2d: int = Field(0, alias="2D_drawings")
    models_3d: int = Field(0, alias="3D_models")
    documents: int = Field(0, alias="documents")

    model_config = {"populate_by_name": True}


class EstimationSummary(BaseModel):
    """High-level processing summary."""
    total_files: int
    successful: int
    failed: int
    success_rate: str
    breakdown: Dict[str, int]


class ComparisonResult(BaseModel):
    """Result of a single 2D drawing ↔ 3D model comparison."""
    drawing_file: str
    model_file: str
    comparison_result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    model_config = {"protected_namespaces": ()}


class EstimationData(BaseModel):
    """Unified cost-estimation payload for a single 2D+3D file pair."""
    drawing_file: str
    model_file: str
    mandatory_data: Optional[Dict[str, Any]] = None
    document_data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    model_config = {"protected_namespaces": ()}


class EstimationResponse(BaseModel):
    """Full gateway response returned to the UI."""
    status: str                               # "success" | "partial" | "error"
    results: ServiceResults
    comparison: List["ComparisonResult"] = []
    mandatory_data: Optional[Dict[str, Any]] = None   # wraps costing_data + document_data
    summary: EstimationSummary
    total_processing_time_ms: float
    errors: List[str] = []
