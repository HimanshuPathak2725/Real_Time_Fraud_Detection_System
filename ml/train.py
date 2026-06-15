import sys
import json
import joblib
import numpy as np
import pandas as pd
from pathlib import Path
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, average_precision_score, confusion_matrix

def train():
    data_path = Path(__file__).parent.parent / "data" / "transactions.csv"
    if not data_path.exists():
        print(f"Error: {data_path} not found. Run 'python -m data.generate_data' first.", file=sys.stderr)
        sys.exit(1)
        
    print(f"Loading data from {data_path}...")
    df = pd.read_csv(data_path)
    
    legit_df = df[df["Class"] == 0]
    fraud_df = df[df["Class"] == 1]
    
    print(f"Loaded {len(legit_df)} legit | {len(fraud_df)} fraud")
    
    # Feature columns (V1-V28, Amount, Time)
    features = [f"V{i}" for i in range(1, 29)] + ["Amount", "Time"]
    
    # Fit scaler on legit only
    print("Fitting scaler on legit transactions...")
    scaler = StandardScaler()
    scaler.fit(legit_df[features])
    
    # Transform everything
    X_legit = scaler.transform(legit_df[features])
    X_all = scaler.transform(df[features])
    y_all = df["Class"].values
    
    # Train Isolation Forest on legit only
    print("Training Isolation Forest (n_estimators=200)...")
    clf = IsolationForest(
        n_estimators=200,
        max_samples="auto",
        contamination=0.01,
        random_state=42,
        n_jobs=-1
    )
    clf.fit(X_legit)
    
    # Calibration
    raw_scores_all = -clf.decision_function(X_all) # Higher = more anomalous
    p5 = float(np.percentile(raw_scores_all, 5))
    p50 = float(np.percentile(raw_scores_all, 50))
    p95 = float(np.percentile(raw_scores_all, 95))
    
    print(f"Calibration anchors -> p5={p5:.4f} p50={p50:.4f} p95={p95:.4f}")
    
    # Evaluation
    # For IsolationForest predict(), 1 = normal, -1 = anomaly
    # The default threshold is based on the contamination parameter we set
    preds = clf.predict(X_all)
    # Convert predictions to 0 = normal, 1 = anomaly to match our 'Class'
    preds_binary = (preds == -1).astype(int)
    
    auc = roc_auc_score(y_all, raw_scores_all)
    ap = average_precision_score(y_all, raw_scores_all)
    
    cm = confusion_matrix(y_all, preds_binary)
    # cm[1,1] is true positives (fraud detected), sum(cm[1,:]) is total fraud
    tp = cm[1, 1]
    total_fraud = cm[1, :].sum()
    detection_rate = (tp / total_fraud) * 100 if total_fraud > 0 else 0
    
    print("\n── Evaluation ──────────────────────────")
    print(f"  ROC-AUC              : {auc:.4f}")
    print(f"  Average Precision    : {ap:.4f}")
    print(f"  Fraud detection rate : {detection_rate:.2f}% (at default threshold)")
    print("────────────────────────────────────────\n")
    
    # Save artifacts
    artifacts_dir = Path(__file__).parent / "artifacts"
    artifacts_dir.mkdir(exist_ok=True)
    
    joblib.dump(clf, artifacts_dir / "isolation_forest.pkl")
    joblib.dump(scaler, artifacts_dir / "scaler.pkl")
    
    calib_data = {
        "p5": p5,
        "p50": p50,
        "p95": p95
    }
    with open(artifacts_dir / "calibration.json", "w") as f:
        json.dump(calib_data, f, indent=2)
        
    print(f"Artifacts saved -> {artifacts_dir.relative_to(Path.cwd())}")

if __name__ == "__main__":
    train()