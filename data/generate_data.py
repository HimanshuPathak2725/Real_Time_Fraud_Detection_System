import numpy as np
import pandas as pd
from pathlib import Path

def generate(n_legit=28_000, n_fraud=492, seed=42):
    rng = np.random.default_rng(seed)
    
    # Legit transactions
    # V1-V28 near zero mean
    legit_v = rng.multivariate_normal(
        mean=np.zeros(28),
        cov=np.eye(28)*0.5,
        size=n_legit
    )
    
    # Amount (log-normal, mean ~$88)
    legit_amount = rng.lognormal(mean=4.0, sigma=0.8, size=n_legit)
    
    # Time (chronological sorted, 0 to 172800)
    legit_time = rng.uniform(0, 172800, size=n_legit)
    legit_time.sort()
    
    legit_class = np.zeros(n_legit, dtype=int)
    
    # Fraud transactions
    # V1-V28 shifted mean, wider variance
    # Shift some dimensions more significantly
    mean_shift = np.zeros(28)
    mean_shift[0:5] = -3.0
    mean_shift[5:10] = 2.0
    
    fraud_v = rng.multivariate_normal(
        mean=mean_shift,
        cov=np.eye(28)*2.0,
        size=n_fraud
    )
    
    # Amount (log-normal, mean ~$180)
    fraud_amount = rng.lognormal(mean=4.8, sigma=1.0, size=n_fraud)
    
    # Time (random uniform within the window)
    fraud_time = rng.uniform(0, 172800, size=n_fraud)
    
    fraud_class = np.ones(n_fraud, dtype=int)
    
    # Combine
    v_all = np.vstack([legit_v, fraud_v])
    amount_all = np.concatenate([legit_amount, fraud_amount])
    time_all = np.concatenate([legit_time, fraud_time])
    class_all = np.concatenate([legit_class, fraud_class])
    
    # Create DataFrame
    columns = [f"V{i}" for i in range(1, 29)] + ["Amount", "Time", "Class"]
    data = np.column_stack([v_all, amount_all, time_all, class_all])
    df = pd.DataFrame(data, columns=columns)
    
    # Shuffle the dataset, but optionally we might want to keep chronological depending on exactly what was asked,
    # wait, "Time: sort legit transaction times so they appear chronological. Fraud times are random within the window."
    # If we shuffle the whole dataframe, the rows are mixed but the 'Time' column itself retains its values.
    # To be perfectly realistic, we should sort by 'Time' globally.
    df = df.sort_values(by="Time").reset_index(drop=True)
    
    # Class should be int
    df["Class"] = df["Class"].astype(int)
    
    return df

if __name__ == "__main__":
    df = generate()
    out_path = Path(__file__).parent / "transactions.csv"
    df.to_csv(out_path, index=False)
    
    fraud_pct = (df["Class"].sum() / len(df)) * 100
    print(f"Generated {len(df)} rows.")
    print(f"Fraud percentage: {fraud_pct:.2f}%")
    print(f"Saved to {out_path}")