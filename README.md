# Manufacturing Estimation Gateway Service

Central orchestration gateway that routes file URLs to the appropriate
extraction microservices, processes them in **parallel**, and returns a
unified JSON response to the UI.

---

## Architecture

```
UI Request
    │
    ▼
┌──────────────────────────────────────┐
│       Gateway Service  :8080          │
│  POST /api/v1/estimate               │
│                                      │
│  asyncio.gather → parallel dispatch  │
│       ├── 2D Drawing Extractor :8001 │
│       ├── 3D Model Extractor   :8000 │
│       └── Document Extractor   :8002 │
│                                      │
│  Aggregate → Return unified JSON     │
└──────────────────────────────────────┘
```

---

## Project Structure

```
gateway_service/
├── main.py                    # FastAPI app + uvicorn entry point
├── requirements.txt
├── .env                       # Configuration
├── start_all_services.sh      # Master startup script (at parent Inticore/ level)
├── app/
│   ├── config.py              # Pydantic Settings
│   ├── schemas.py             # Request/Response models
│   ├── router.py              # API routes
│   ├── services/
│   │   ├── orchestrator.py    # Parallel orchestration
│   │   ├── service_client.py  # HTTP client with retry
│   │   └── aggregator.py      # Summary / status helpers
│   └── utils/
│       ├── validators.py      # URL validation
│       └── error_handler.py   # Centralized error handling
└── tests/
    ├── test_orchestrator.py   # Unit tests
    └── test_integration.py    # Integration tests
```

---

## Quick Start

### 1. Create a virtual environment

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

Edit `.env` to point at the actual microservice URLs if they differ
from the defaults (`localhost:8000/8001/8002`).

### 3. Run the gateway only

```bash
cd /Users/commandhq/Documents/Inticore/gateway_service
source .venv/bin/activate
uvicorn main:app --port 8080 --host 0.0.0.0
```

### 4. Run all four services together

Use the master startup script (located one level up):

```bash
~/Documents/Inticore/start_all_services.sh
```

This starts each service in the background and prints PIDs and log file paths.

---

## Individual Service Run Commands

| Service | Directory | venv | Command |
|---|---|---|---|
| 🌐 Gateway | `gateway_service/` | `.venv` | `uvicorn main:app --port 8080 --host 0.0.0.0` |
| 📐 2D Extractor | `AI_estimation/` | `venv` | `python run_api.py --port 8001` |
| 🔷 3D Extractor | `3D_Extraction/` | `venv_3d_extraction` | `./run_api.sh` |
| 📄 Doc Extractor | `Doument_extraction/manufacturing_extractor/` | `.venv` | `uvicorn main:app --port 8002 --host 0.0.0.0` |

> **Note:** The document extractor folder is named `Doument_extraction` (missing the 'c') — this is the actual folder name on disk.

## API Reference

### `GET /health`

```json
{"status": "healthy", "service": "Manufacturing Gateway"}
```

### `POST /api/v1/estimate`

**Request**
```json
{
  "2D":       ["https://s3.amazonaws.com/bucket/drawing1.pdf"],
  "3D":       ["https://s3.amazonaws.com/bucket/model.stp"],
  "document": ["https://s3.amazonaws.com/bucket/spec.docx"]
}
```

**Response**
```json
{
  "status": "success",
  "results": {
    "drawings_2d": [{"url": "...", "status": "success", "data": {}, "processing_time_ms": 12345}],
    "models_3d":   [{"url": "...", "status": "success", "data": {}}],
    "documents":   [{"url": "...", "status": "success", "data": {}}]
  },
  "summary": {
    "total_files": 3,
    "successful": 3,
    "failed": 0,
    "success_rate": "100.0%",
    "breakdown": {"2D_drawings": 1, "3D_models": 1, "documents": 1}
  },
  "total_processing_time_ms": 15230.8,
  "errors": []
}
```

| Status value | Meaning |
|---|---|
| `success` | All files processed successfully |
| `partial` | Some succeeded, some failed |
| `error` | All files failed |

---

## cURL Examples

```bash
# Health check
curl http://localhost:8080/health

# Full estimation
curl -X POST http://localhost:8080/api/v1/estimate \
  -H "Content-Type: application/json" \
  -d '{
    "2D": ["https://example.com/drawing.pdf"],
    "3D": ["https://example.com/model.stp"],
    "document": ["https://example.com/spec.docx"]
  }'
```

---

## Running Tests

```bash
# All tests
pytest tests/ -v

# Unit tests only
pytest tests/test_orchestrator.py -v

# Integration tests only
pytest tests/test_integration.py -v
```

---

## Configuration Reference (`.env`)

| Variable | Default | Description |
|---|---|---|
| `GATEWAY_PORT` | `8080` | Gateway listen port |
| `SERVICE_2D_URL` | `http://localhost:8001` | 2D Drawing Extractor base URL |
| `SERVICE_3D_URL` | `http://localhost:8000` | 3D Model Extractor base URL |
| `SERVICE_DOCUMENT_URL` | `http://localhost:8002` | Document Extractor base URL |
| `SERVICE_TIMEOUT` | `300` | Per-service timeout (seconds) |
| `GATEWAY_TOTAL_TIMEOUT` | `600` | Total gateway timeout (seconds) |
| `MAX_RETRIES` | `2` | Retry attempts on timeout/network errors |
| `RETRY_DELAY` | `5` | Seconds between retries |
| `LOG_LEVEL` | `INFO` | Logging level |

---

## Performance

Parallel processing via `asyncio.gather` means total time ≈ **max(all individual file times)**, not the sum.

| Scenario | Expected Time |
|---|---|
| 1 PDF (2D) | 60–180 s |
| 1 STEP (3D) | 10–30 s |
| 1 DOCX (Document) | 15–45 s |
| Mixed 7-file batch | 60–180 s (parallel) |

---

## Microservice Endpoints

| Service | Port | Endpoint | Payload key |
|---|---|---|---|
| 2D Drawing Extractor | 8001 | `POST /analyze` | `file_url` |
| 3D Model Extractor | 8000 | `POST /api/v1/analyse` | `file_url` |
| Document Extractor | 8002 | `POST /api/v1/extract` | `document_url` |
