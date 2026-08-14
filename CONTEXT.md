# Context

Background a new contributor (human or AI) needs before touching this codebase. Read this before `ARCHITECTURE.md` if you're unfamiliar with fraud detection as a domain.

## What problem this simulates

Card-not-present fraud detection: a transaction arrives, a system has milliseconds to score it, and a decision (allow / hold for review / block) has real financial consequences in both directions — block real customers too often and you lose revenue and trust; miss fraud too often and you eat chargebacks. This project simulates the *scoring* half of that problem. It does not simulate settlement, chargebacks, KYC, or any of the regulatory apparatus a real payments company carries.

## Why Isolation Forest, specifically

Two properties of real fraud data drove this choice, and they're worth understanding rather than taking on faith:

1. **Severe class imbalance.** Fraud is typically well under 1% of transactions. A supervised classifier trained naively on this will often just learn to predict "not fraud" for everything and score 99%+ accuracy while catching nothing — accuracy is close to meaningless here. Isolation Forest sidesteps the imbalance problem entirely by not requiring a balanced (or even labeled) training signal.
2. **Label latency.** Real fraud labels (confirmed chargebacks) arrive days to weeks after the transaction. A model that requires fresh labels to stay accurate is a model you can't retrain on the timescale fraud patterns actually shift. Semi-supervised anomaly detection — learn what "normal" looks like, flag deviations — doesn't have this dependency.

This is a deliberate, defensible choice for a v1. It is not the only correct choice, and `ARCHITECTURE.md` and RFC-0001 both note where a supervised model or an ensemble would eventually add value (specifically: once there's a labeled feedback loop from confirmed fraud/chargeback outcomes, a supervised model layered on top of the anomaly score can sharpen precision on the cases IF flags as borderline).

## Why the dataset is synthetic

The real reference dataset — [Kaggle's Credit Card Fraud Detection dataset](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud), ULB Machine Learning Group — has a license that doesn't permit redistribution in this repo, and it's PCA-transformed precisely because the original features are sensitive. `data/generate_data.py` reproduces the *statistical shape* (28 near-Gaussian PCA-like features, log-normal amounts, ~1.7% fraud rate, partial class overlap) without touching the real data or its license terms.

If you have the real dataset, it's a drop-in replacement: download `creditcard.csv`, rename to `transactions.csv`, place in `data/`. Column names match exactly. Model quality (ROC-AUC) will be noticeably better on the real data — the synthetic generator's fraud/legit clusters are separable enough to be useful for testing the pipeline, not tuned to be maximally realistic.

## Non-goals

Stated explicitly so they don't get silently assumed later:

- **Not PCI-DSS compliant, and not attempting to be.** No real card data ever touches this system, by design.
- **Not a KYC/AML system.** Card-not-present transaction scoring is a different problem from identity verification.
- **Not intended to process real payment data**, ever, in its current form. See `SECURITY.md`.
- **Not optimized for a specific fraud loss/false-positive tradeoff.** The thresholds in `risk_level_from_score()` are a reasonable starting point, not a number backed by a real cost model. A real deployment would tune these against an actual chargeback-cost vs. false-decline-cost tradeoff specific to the business.

## Terminology used throughout the codebase

| Term | Meaning here |
|---|---|
| `risk_score` | Calibrated `[0,1]` output. Higher = more anomalous. Not a probability in the strict statistical sense — it's a percentile-normalized anomaly score. |
| `raw_if_score` | Uncalibrated `IsolationForest.decision_function()` output. Sign convention: **higher = more normal** (opposite of `risk_score`). Kept in the response for debugging; don't build logic on it directly. |
| `contamination` | `sklearn` training parameter — the expected fraction of the training set that's anomalous. It's a training-time hyperparameter, not a live fraud-rate measurement. Don't confuse the two. |
| `legit-only training` | Both the scaler and the model are fit exclusively on `Class == 0` rows. This is a semi-supervised setup, not unsupervised — the label is used to *select the training set*, not as a target. |
| `is_flagged` | `True` for `HIGH` and `CRITICAL` risk levels. This is the closest thing the current system has to a "decision" — it is not a block/allow/review decision, see `ARCHITECTURE.md` proposed section. |

## How this project relates to its own documentation

- `ARCHITECTURE.md` — system design, current vs. proposed, updated when either changes.
- `docs/rfc/` — a proposal is written here *before* it becomes code for anything non-trivial (new external dependency, new data store, breaking API change). See `docs/rfc/0000-rfc-template.md`.
- `ROADMAP.md` — sequencing across RFCs; answers "what's next and why in this order."
- `CHANGELOG.md` — what actually shipped, in `Keep a Changelog` format.
- `AGENTS.md` — conventions for anyone (human or AI assistant) writing code in this repo.

If a document and the code disagree, the code is correct and the document is stale — open an issue or a PR fixing the doc rather than assuming the doc describes intended-but-unbuilt behavior. That ambiguity is exactly what this file structure exists to prevent.
