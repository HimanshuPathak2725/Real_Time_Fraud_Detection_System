# Architecture

This document has two halves on purpose: **what's built** and **what's proposed**. Keeping them in one diagram is how a repo ends up describing a system that doesn't exist. If you're deciding whether to depend on this project, read the first half only.

---

## Current architecture (shipped)

```
┌──────────────────┐
│ data/generate_    │
│   data.py         │──► data/transactions.csv (synthetic, Kaggle-shaped)
└──────────────────┘

┌──────────────────┐
│ ml/train.py       │──► ml/artifacts/
│                    │      isolation_forest.pkl
│ IsolationForest    │      scaler.pkl
│ fit on legit-only  │      calibration.json
└──────────────────┘

┌───────────────────────────────────────────────────┐
│ api/main.py  (FastAPI)                             │
│                                                     │
│  POST /score        ─┐                             │
│  POST /score/batch   ├─► api/scorer.py ─► artifacts │
│  GET  /stats          │      (lru_cache, loaded once)│
│  GET  /health         │                             │
│  WS   /ws/live       ─┘  broadcasts every score      │
│                                                     │
│  In-memory state: deque(10k scores), Counter,        │
│  set of WS clients. Lost on restart.                 │
└───────────────────────────────────────────────────┘
              ▲                              │
              │ POST /score                  │ pushes ScoredTransaction
              │ (--mode api)                 ▼
┌──────────────────┐                 ┌──────────────┐
│ kafka/consumer.py │                 │  WS clients   │
│                    │                 └──────────────┘
│ or --mode direct   │
│ (imports scorer     │
│  in-process)         │
└──────────────────┘
        ▲                        publishes scored result
        │ transactions topic              │
        │                                 ▼
┌──────────────────┐          ┌────────────────────────┐
│ kafka/producer.py │          │ scored-transactions      │
│ replays CSV at     │          │ topic                    │
│ N tx/s             │          └────────────────────────┘
└──────────────────┘
        │
        ▼
┌──────────────┐
│ transactions  │  (6 partitions, 24h retention)
│ topic         │
└──────────────┘
        │ malformed message
        ▼
┌──────────────┐
│ fraud-dlq     │  (1 partition, 7d retention — topic exists,
│ topic         │   consumer publishes to it on parse failure)
└──────────────┘
```

### What's real about this

- **Semi-supervised training is correct for the stated problem.** Fitting `IsolationForest` and the `StandardScaler` on legit-only rows avoids the model learning "what fraud looks like" from labels that, in a real system, wouldn't be available at scoring time — chargebacks land days to weeks later.
- **Score calibration is principled, not decorative.** Raw `decision_function()` output is unbounded and sign-flipped (higher = more normal). The `p5`/`p95` percentile mapping to `[0, 1]` in `calibration.json` is a real design decision, documented in `ml/train.py`, not an arbitrary normalization.
- **The scorer is model-agnostic by construction.** `api/scorer.py` takes a feature vector in, returns a score out. Swapping Isolation Forest for an autoencoder or a gradient-boosted model touches one file.
- **The Kafka topology has a DLQ and manual offset commits**, which is more than most portfolio projects bother with. Offsets commit only after the scored result is successfully published — not on consume — so a mid-pipeline crash reprocesses rather than silently drops.

### What's not real, despite looking finished

- **No persistence.** Every score, every flag, every stat resets when the API process restarts. There is no audit trail. If asked "why was transaction X blocked," the honest answer today is "it isn't — nothing is blocked, it's scored and forgotten."
- **No behavioral state.** The model sees one transaction in isolation. It has no concept of "this card just transacted five times in ten seconds" — the single highest-signal fraud feature in real systems — because that requires state across transactions, which requires Redis or an equivalent, which doesn't exist yet.
- **No decisioning layer.** `risk_level_from_score()` is a static threshold function. There's no rule engine, no per-merchant overrides, no explainability beyond "the model said 0.91."
- **No auth, no rate limiting, no multi-tenancy.** `/score` is open to anyone who can reach port 8000.
- **No tests.** Correctness currently rests entirely on manual `curl` verification.
- **The `contamination=0.01` parameter is a training-time knob, not a measured fraud rate.** It happens to match the synthetic data's fraud rate because the synthetic data was generated to match Kaggle's. It has not been validated against anything real.

If you're citing this project as evidence of production fraud-engineering experience, the honest framing is "designed and built the scoring core of a fraud pipeline" — not "built a production fraud platform." The gap between those two claims is exactly the second half of this document.

---

## Proposed architecture (not built — see RFC-0001)

The direction, not yet code:

```
                    ┌──────────────────┐
                    │ Transaction       │
                    │ ingress (API/SDK) │
                    └────────┬──────────┘
                             ▼
                    ┌──────────────────┐
                    │ Kafka: txn.raw    │
                    └────────┬──────────┘
                             ▼
                 ┌────────────────────────┐
                 │ Scoring consumer         │
                 │ (idempotent on txn_id)   │
                 └────────┬────────────────┘
                          ▼
              ┌────────────────────────┐
              │ Feature builder          │
              │  - static (V1-V28, Amt)  │
              │  - behavioral (Redis)    │
              │    velocity, deviation,   │
              │    country/device change  │
              └────────┬────────────────┘
                       ▼
              ┌────────────────┐
              │ ML score (IF)   │
              └────────┬────────┘
                       ▼
              ┌────────────────┐        each signal is named
              │ Rule layer      │◄────── and weighted, not a
              │ (transparent,   │        black box addition
              │  additive)      │
              └────────┬────────┘
                       ▼
              ┌────────────────┐
              │ Decision:        │
              │ ALLOW/REVIEW/    │
              │ BLOCK             │
              └────────┬────────┘
                       │
         ┌─────────────┼─────────────┐
         ▼             ▼             ▼
   Postgres       Kafka: txn.       WS broadcast
   (audit trail)   scored /         (live view)
                    fraud.alerts
```

### Why each addition earns its place

| Component | Problem it solves | Why not sooner |
|---|---|---|
| **Redis (behavioral state)** | The single model input most correlated with real fraud — transaction velocity — doesn't exist without state across requests. A per-user rolling window (`txns_last_60s`, `amount_deviation_from_avg`) needs a fast key-value store; hitting Postgres per transaction for this is the wrong latency budget. | Needs the rule layer to consume it, or it's state with no use. |
| **Rule layer (additive, on top of ML score)** | The ML score alone gives no explanation. A rule layer that adds named, weighted signals (`+0.12 velocity`, `+0.08 country change`) turns "the model said 0.91" into an auditable decision. | This is the actual next increment — see RFC-0001. |
| **Postgres (audit trail)** | "Why was this blocked" needs an answer that outlives the process. Every decision, its score, its signals, and the model version that produced it need to be queryable after the fact. | Pointless without a decision worth auditing — i.e., after the rule layer exists. |
| **Idempotent consumers** | Kafka's at-least-once delivery means the same `transaction_id` can arrive twice. Without a dedup key, that's two fraud decisions and a corrupted audit trail. | Correctness issue that becomes real the moment Postgres exists — currently there's nothing to double-write. |
| **Model versioning** | A decision made under model v1 must stay interpretable after v2 ships. Store `model_version` on every persisted decision. | Same dependency — needs persistence first. |

### Explicitly deferred, not forgotten

- **Kubernetes.** Docker Compose is the right tool until there's a reason it isn't — multiple environments, autoscaling need, or a team bigger than one. Adopting K8s before that reason exists adds operational surface with no corresponding benefit. Revisit if/when this needs to run somewhere other than one host.
- **A dashboard.** Valuable for demoing, not for correctness. Comes after the decision layer has something worth displaying.
- **Prometheus/Grafana.** Right instinct, wrong order — instrumenting a system with no persistent decisions to alert on produces dashboards of vanity metrics. Add once the decision pipeline (Redis + rules + Postgres) exists and has failure modes worth watching.

See [ROADMAP.md](ROADMAP.md) for sequencing and [docs/rfc/0001-decisioning-platform-v2.md](docs/rfc/0001-decisioning-platform-v2.md) for the detailed design of the next increment.
