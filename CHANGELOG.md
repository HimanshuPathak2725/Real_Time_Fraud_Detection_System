# Changelog

All notable changes to this project are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [Semantic Versioning](https://semver.org/) once tagged releases begin.

## [Unreleased]

Tracking work in progress against `docs/rfc/0001-decisioning-platform-v2.md`. Nothing in this section has shipped to `main` yet.

### Planned
- Redis-backed behavioral velocity features (RFC-0001, Phase A)
- Transparent additive rule layer on top of the ML score (RFC-0001, Phase B)
- Postgres audit trail for scored decisions (RFC-0001, Phase C)
- Idempotent Kafka consumer keyed on `transaction_id` (RFC-0001, Phase C)
- `tests/unit/` covering `api/scorer.py` and `api/schemas.py`
- GitHub Actions CI: lint (`ruff`), type check (`mypy`), test

## [0.1.0] — Initial scoring pipeline

The state of the repository as of this writing. Establishes the three-plane architecture (ML / API / streaming) documented in `ARCHITECTURE.md`.

### Added
- `data/generate_data.py` — synthetic transaction generator matching the Kaggle Credit Card Fraud dataset schema (28 PCA-like features, `Amount`, `Time`, `Class`), ~1.73% fraud rate.
- `ml/train.py` — `IsolationForest` trained on legitimate transactions only; `StandardScaler` fit on the same subset; percentile-based score calibration (`p5`/`p95`) to map raw `decision_function()` output to a `[0,1]` risk score. Artifacts exported to `ml/artifacts/`.
- `api/schemas.py` — `TransactionIn`, `ScoredTransaction`, `RiskLevel`, `PaymentMethod`, `StatsResponse` Pydantic v2 models. `risk_level_from_score()` risk-bucketing function with documented thresholds.
- `api/scorer.py` — model-agnostic scoring interface (`score_transaction`, `score_batch`), artifact loading cached via `lru_cache(maxsize=1)`.
- `api/main.py` — FastAPI app: `POST /score`, `POST /score/batch`, `GET /stats`, `GET /health`, `WS /ws/live`. In-memory rolling state (last 10,000 scores, last 100 transactions for WebSocket replay-on-connect).
- `kafka/producer.py` — replays `data/transactions.csv` to the `transactions` topic at a configurable rate, with `confluent-kafka`/`kafka-python` fallback.
- `kafka/consumer.py` — scores messages from `transactions` (via direct in-process call or HTTP to the API), publishes to `scored-transactions`, routes malformed messages to `fraud-dlq`. Manual offset commit after successful downstream publish.
- `docker-compose.yml` — Zookeeper, Kafka, one-shot topic creation, API, producer, consumer, with `depends_on`/`condition` gating correct startup order. Optional Confluent Control Center behind the `monitoring` profile.
- `Dockerfile`, `requirements.txt` — pinned dependencies, `librdkafka` system dependency for `confluent-kafka`.

### Known limitations at this version
See `ARCHITECTURE.md`'s "What's not real, despite looking finished" section. Summary: no persistence, no behavioral/velocity features, no decisioning layer beyond static thresholds, no auth, no automated tests.

---

## How to add an entry

Every PR that changes user-visible behavior (API contract, scoring behavior, CLI flags, deployment topology) adds a line under `[Unreleased]`. On tagging a release, `[Unreleased]` becomes the new version section and a fresh empty `[Unreleased]` is added above it. Changing risk thresholds, model hyperparameters, or Kafka topic configuration always gets an entry — these are the kinds of changes that are invisible in a diff but change production behavior.
