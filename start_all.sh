#!/bin/bash
# =========================================================
# Manufacturing Estimation Platform — Start All Services
# =========================================================
# Prerequisites:
#   - Each service's virtual environment must exist
#   - Run from the parent directory that contains all service folders

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARENT_DIR="$(dirname "$SCRIPT_DIR")"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }

# Start a service in the background
start_service() {
    local name="$1"
    local dir="$2"
    local command="$3"
    local port="$4"

    log "Starting $name on port $port..."
    cd "$dir"
    eval "$command" &
    local pid=$!
    echo "$pid" > "/tmp/${name// /_}.pid"
    log "$name started (PID: $pid)"
    cd - > /dev/null
}

# ---- 3D Model Extractor (Port 8000) -----------------------------------------
start_service \
    "3D Model Extractor" \
    "$PARENT_DIR/3d_extractor_service" \  # Adjust path as needed
    "python main.py" \
    8000

# ---- 2D Drawing Extractor (Port 8001) ----------------------------------------
start_service \
    "2D Drawing Extractor" \
    "$PARENT_DIR/2d_extractor_service" \  # Adjust path as needed
    "python main.py" \
    8001

# ---- Document Extractor (Port 8002) ------------------------------------------
start_service \
    "Document Extractor" \
    "$PARENT_DIR/document_extractor_service" \  # Adjust path as needed
    "python main.py" \
    8002

# ---- Gateway Service (Port 8080) ---------------------------------------------
log "Waiting 3s for microservices to initialise..."
sleep 3

log "Starting Gateway Service on port 8080..."
cd "$SCRIPT_DIR"
python main.py

# ---- Cleanup on Ctrl+C -------------------------------------------------------
trap 'log "Shutting down all services..."; kill $(cat /tmp/3D_Model_Extractor.pid /tmp/2D_Drawing_Extractor.pid /tmp/Document_Extractor.pid 2>/dev/null) 2>/dev/null; exit 0' SIGINT SIGTERM
