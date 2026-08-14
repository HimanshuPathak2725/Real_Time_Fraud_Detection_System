#!/bin/bash
set -euo pipefail

ARTIFACTS_DIR="ml/artifacts"
DATA_FILE="data/transactions.csv"

echo "[entrypoint] Fraud Radar API container starting..."

# Generate synthetic data if missing (idempotent — same seed every time)
if [ ! -f "$DATA_FILE" ]; then
    echo "[entrypoint] Synthetic data not found at $DATA_FILE — generating..."
    python -m data.generate_data
else
    echo "[entrypoint] Using existing data: $DATA_FILE ($(wc -l < "$DATA_FILE" | tr -d ' ') rows)"
fi

# Train model if any artifact is missing — avoids retraining on every restart
if [ ! -f "$ARTIFACTS_DIR/isolation_forest.pkl" ] || \
   [ ! -f "$ARTIFACTS_DIR/scaler.pkl" ] || \
   [ ! -f "$ARTIFACTS_DIR/calibration.json" ]; then
    echo "[entrypoint] Model artifacts missing — training Isolation Forest..."
    python -m ml.train
else
    echo "[entrypoint] Using existing model artifacts."
fi

echo "[entrypoint] Starting API server on 0.0.0.0:8000..."
exec uvicorn api.main:app --host 0.0.0.0 --port 8000
