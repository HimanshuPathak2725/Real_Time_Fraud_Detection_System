from __future__ import annotations
import time
import json
import joblib
from pathlib import Path
from functools import lru_cache
import numpy as np

from api.schemas import TransactionIn, ScoredTransaction, risk_level_from_score

MODEL_VERSION = "isolation-forest-v1.0"
FEATURE_ORDER = [f"V{i}" for i in range(1, 29)] + ["Amount", "Time"]

@lru_cache(maxsize=1)
def _load_artifacts():
    artifacts_dir = Path(__file__).parent.parent / "ml" / "artifacts"
    
    clf_path = artifacts_dir / "isolation_forest.pkl"
    scaler_path = artifacts_dir / "scaler.pkl"
    calib_path = artifacts_dir / "calibration.json"
    
    if not (clf_path.exists() and scaler_path.exists() and calib_path.exists()):
        raise RuntimeError(
            f"Model not found at {artifacts_dir}. "
            "Run 'python -m data.generate_data && python -m ml.train' to build the model."
        )
        
    clf = joblib.load(clf_path)
    scaler = joblib.load(scaler_path)
    with open(calib_path, "r") as f:
        calib = json.load(f)
        
    return clf, scaler, calib

def _extract_features(tx: TransactionIn) -> list[float]:
    return [getattr(tx, col) for col in FEATURE_ORDER]

def _raw_to_risk(raw_score: float, calib: dict) -> float:
    p5 = calib["p5"]
    p95 = calib["p95"]
    # The higher raw_score -> more anomalous. Wait, sklearn's IF: negative is anomalous.
    # In train.py, we computed raw_scores_all = -clf.decision_function(X_all).
    # So `raw_score` here should be `-decision_function(x)`.
    # Let's ensure raw_score passed is already negated, or we negate it here.
    # Let's say raw_score is already -decision_function(x).
    
    # Clip and normalize
    clipped = np.clip(raw_score, p5, p95)
    if p95 == p5:
        return 0.0
    risk = (clipped - p5) / (p95 - p5)
    return float(risk)

def score_transaction(tx: TransactionIn) -> ScoredTransaction:
    t0 = time.perf_counter()
    clf, scaler, calib = _load_artifacts()
    
    features = np.array([_extract_features(tx)], dtype=float)
    scaled_feats = scaler.transform(features)
    
    # decision_function returns > 0 for normal, < 0 for anomaly. 
    raw_if = float(clf.decision_function(scaled_feats)[0])
    risk_raw = -raw_if
    
    risk_score = _raw_to_risk(risk_raw, calib)
    risk_level, is_flagged = risk_level_from_score(risk_score)
    
    t1 = time.perf_counter()
    latency_ms = (t1 - t0) * 1000.0
    
    return ScoredTransaction(
        transaction_id=tx.transaction_id,
        timestamp=tx.timestamp,
        amount=tx.Amount,
        risk_score=risk_score,
        risk_level=risk_level,
        is_flagged=is_flagged,
        raw_if_score=raw_if,
        model_version=MODEL_VERSION,
        latency_ms=latency_ms,
        merchant_id=tx.merchant_id,
        merchant_category=tx.merchant_category,
        payment_method=tx.payment_method,
        country=tx.country,
        ip_address=tx.ip_address
    )

def score_batch(transactions: list[TransactionIn]) -> list[ScoredTransaction]:
    t0 = time.perf_counter()
    clf, scaler, calib = _load_artifacts()
    
    if not transactions:
        return []
        
    features = np.array([_extract_features(tx) for tx in transactions], dtype=float)
    scaled_feats = scaler.transform(features)
    raw_ifs = clf.decision_function(scaled_feats)
    
    t1 = time.perf_counter()
    total_latency_ms = (t1 - t0) * 1000.0
    latency_ms_per_tx = total_latency_ms / len(transactions)
    
    scored_txs = []
    for tx, raw_if in zip(transactions, raw_ifs):
        risk_raw = -float(raw_if)
        risk_score = _raw_to_risk(risk_raw, calib)
        risk_level, is_flagged = risk_level_from_score(risk_score)
        
        scored_txs.append(ScoredTransaction(
            transaction_id=tx.transaction_id,
            timestamp=tx.timestamp,
            amount=tx.Amount,
            risk_score=risk_score,
            risk_level=risk_level,
            is_flagged=is_flagged,
            raw_if_score=float(raw_if),
            model_version=MODEL_VERSION,
            latency_ms=latency_ms_per_tx,
            merchant_id=tx.merchant_id,
            merchant_category=tx.merchant_category,
            payment_method=tx.payment_method,
            country=tx.country,
            ip_address=tx.ip_address
        ))
        
    return scored_txs