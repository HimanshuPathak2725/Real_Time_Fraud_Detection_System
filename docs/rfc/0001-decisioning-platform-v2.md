# RFC-0001: Decisioning Platform v2

- **Status:** Proposed
- **Author:** (fill in)
- **Date:** (fill in)
- **Supersedes / Superseded by:** none

## Summary

Evolve the current system from *"score a transaction in isolation and forget it"* to *"score a transaction with behavioral context, produce an explainable ALLOW/REVIEW/BLOCK decision, and persist it."* Four additions, in dependency order: idempotent consumer processing, Redis-backed behavioral state, a transparent additive rule layer, and a Postgres audit trail with model versioning. Each phase is independently mergeable and independently useful — none of them requires a later phase to justify its own merge.

This RFC explicitly does not cover observability tooling, a dashboard, or any deployment topology change (Kubernetes). Those are sequenced later in `ROADMAP.md` and, if they need design decisions of their own, get their own RFC.

## Motivation

`ARCHITECTURE.md`'s "what's not real" section names three specific gaps this RFC closes:

1. **No behavioral state.** The model sees one transaction, in isolation, every time. The strongest real-world fraud signal — velocity ("five transactions from this account in the last ten seconds") — is structurally invisible to a system with no memory across requests.
2. **No decisioning layer.** `risk_level_from_score()` is a static threshold on a single number. There is no way to answer "why was this flagged" beyond "the model output was 0.91."
3. **No persistence.** Every score is forgotten on restart. There is no audit trail, and no way to retrain or evaluate against outcomes later, because there are no outcomes to look at.

These three gaps are load-bearing for each other: behavioral state is only useful if a decision layer consumes it, and a decision worth persisting doesn't exist until the decision layer exists. That dependency chain is why this is one RFC with ordered phases, not four independent ones.

## Non-goals

- **No dashboard.** Read path for the audit trail (a UI, or even a documented query pattern) is a follow-up, not part of this RFC.
- **No Prometheus/Grafana.** Instrumentation of this new pipeline is a follow-up RFC once the pipeline exists to instrument.
- **No supervised ML model / ensemble.** The rule layer described here is intentionally not a second model. See `CONTEXT.md` for why a supervised layer is deferred until there's a real labeled feedback loop.
- **No Kubernetes, no change to `docker-compose.yml`'s deployment shape** beyond adding two new services (Redis, Postgres).
- **No auth.** Still explicitly out of scope; tracked in `SECURITY.md`'s known-gaps list, not silently bundled into this RFC because it touches the API layer.
- **No rename of existing Kafka topics.** `transactions`, `scored-transactions`, `fraud-dlq` keep their names; this RFC adds fields to the messages on `scored-transactions`, it doesn't restructure the topology.

## Detailed design

### Phase A — Idempotent consumer processing

**Problem:** Kafka's at-least-once delivery means `kafka/consumer.py` can process the same message twice (rebalance during processing, retry after a transient failure before commit). Today that just means a transaction gets scored twice and both scores get broadcast — harmless, because nothing persists. The moment Phase C (Postgres) exists, a duplicate becomes a duplicate row in the audit trail and, worse, a duplicate `REVIEW`/`BLOCK` decision that could double-count against a per-account rate limit or trigger a duplicate alert.

**Design:** Before writing to Redis (Phase B) or Postgres (Phase C), check for existence of `transaction_id` as the idempotency key.

- Redis: `SET dedupe:{transaction_id} 1 NX EX 3600` — the `NX` (only-if-not-exists) flag makes this an atomic check-and-set. If the key already existed, skip reprocessing and log it; don't re-publish to `scored-transactions` a second time.
- Postgres (Phase C): `transaction_id` is the primary key on `fraud_decisions`. A duplicate insert is a constraint violation, caught and treated as "already processed," not an error.

This phase has no new external dependency by itself — it's a correctness fix that becomes testable once Phase B's Redis connection exists, so it's implemented alongside Phase B rather than fully standalone, but the logic is described here separately because it's a distinct concern from behavioral features.

### Phase B — Redis behavioral state

**New component:** Redis, added as a service in `docker-compose.yml`.

**Key design.** Per-account (using `merchant_id` as the available identifier in the current schema — see Open Questions on whether a real account/card identifier should be added to `TransactionIn`) rolling windows:

```
velocity:{account_id}:count_60s     → sorted set of transaction timestamps, trimmed to last 60s
velocity:{account_id}:amount_60s    → sorted set of (timestamp, amount) pairs, same window
context:{account_id}:last_country   → string, TTL 24h
context:{account_id}:last_device    → string, TTL 24h  (device not in current schema — see Open Questions)
dedupe:{transaction_id}             → idempotency marker, TTL 1h (Phase A)
```

Use Redis sorted sets (`ZADD` with the timestamp as score) for the rolling windows, `ZREMRANGEBYSCORE` to trim anything older than the window on each read, `ZCARD`/`ZRANGE` to compute the count and sum for the rule layer. This avoids a separate cleanup job — the trim happens inline on access.

**Feature builder.** A new module, `api/features.py`, computes:

```python
def build_behavioral_features(tx: TransactionIn, redis_client) -> BehavioralFeatures:
    # returns: txn_count_60s, amount_sum_60s, amount_deviation_from_avg,
    #          country_changed (bool), is_new_account (bool, no prior Redis keys)
```

**Failure mode:** if Redis is unavailable, `build_behavioral_features` returns a zero-valued/neutral `BehavioralFeatures` object and logs a warning — the system degrades to today's behavior (ML-score-only) rather than failing the request. This is a deliberate choice: a fraud-scoring API returning 503 because a cache is down is worse than returning a slightly less-informed score.

### Phase C — Transparent rule layer + decision

**New module:** `api/rules.py`. Takes the calibrated `risk_score` (from the existing Isolation Forest path) and `BehavioralFeatures` (Phase B), returns a `Decision`:

```python
@dataclass
class Signal:
    name: str
    weight: float
    triggered: bool

@dataclass
class Decision:
    final_score: float          # base ML score + sum of triggered signal weights, clamped [0,1]
    action: Literal["ALLOW", "REVIEW", "BLOCK"]
    signals: list[Signal]       # every signal evaluated, triggered or not — full transparency
    model_version: str
```

Starting signal set (tunable, not final — this is the kind of constant `AGENTS.md` says needs a `CHANGELOG.md` entry if changed later):

| Signal | Condition | Weight |
|---|---|---|
| `high_velocity` | `txn_count_60s > 5` | `+0.12` |
| `amount_spike` | `amount_deviation_from_avg > 3` (std devs) | `+0.10` |
| `country_change` | `country_changed == True` | `+0.08` |
| `new_account` | `is_new_account == True` | `+0.05` |

Decision boundary reuses the existing `risk_level_from_score` bucketing conceptually but maps to actions: `LOW`/`MEDIUM` → `ALLOW`, `HIGH` → `REVIEW`, `CRITICAL` → `BLOCK`. (Whether to keep both a `risk_level` and an `action` field, or collapse them, is an open question below.)

This is the piece that directly answers the motivating question from `ARCHITECTURE.md`: a `Decision` object can render as

```
Final risk: 0.91 → BLOCK
  ✓ high_velocity     (+0.12)   6 transactions in last 60s
  ✓ country_change    (+0.08)   last seen US, now RU
  ✗ amount_spike       (+0.00)   within normal range
  ✗ new_account         (+0.00)   account seen before
  base ML score: 0.71
```

### Phase D — Postgres audit trail + model versioning

**New component:** Postgres, added as a service in `docker-compose.yml`.

**Schema (initial):**

```sql
CREATE TABLE fraud_decisions (
    transaction_id   TEXT PRIMARY KEY,
    "timestamp"      TIMESTAMPTZ NOT NULL,
    amount           NUMERIC(12,2) NOT NULL,
    risk_score       DOUBLE PRECISION NOT NULL,   -- base ML score
    final_score      DOUBLE PRECISION NOT NULL,   -- after rule layer
    action           TEXT NOT NULL,                -- ALLOW / REVIEW / BLOCK
    model_version    TEXT NOT NULL,
    merchant_id      TEXT,
    country          TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE decision_signals (
    id               BIGSERIAL PRIMARY KEY,
    transaction_id   TEXT NOT NULL REFERENCES fraud_decisions(transaction_id),
    signal_name      TEXT NOT NULL,
    weight           DOUBLE PRECISION NOT NULL,
    triggered        BOOLEAN NOT NULL
);

CREATE INDEX idx_decision_signals_txn ON decision_signals(transaction_id);
CREATE INDEX idx_fraud_decisions_created_at ON fraud_decisions(created_at);
```

Two tables, not one denormalized table with a JSON signals column — signals need to be individually queryable ("how often does `country_change` fire") without a JSON operator, and the row count per transaction (typically 4-8 signals) is small enough that the join cost is negligible.

`model_version` is written on every row from `api/scorer.py`'s existing `MODEL_VERSION` constant. This is the entire "model versioning" requirement — it doesn't need its own subsystem, just discipline about writing it everywhere a decision is persisted.

**Write path:** the Kafka consumer (`kafka/consumer.py`), after computing a `Decision`, writes to Postgres before committing the Kafka offset — same "commit only after the durable write succeeds" pattern already used for the `scored-transactions` publish. If the Postgres write fails, the message is not committed and will be reprocessed (idempotently, per Phase A).

## Alternatives considered

**A second ML model instead of a rule layer (Phase C).** Rejected for now. A supervised model needs labels; there's no labeled feedback loop in this system (see `CONTEXT.md`). An unsupervised second model (e.g., a separate autoencoder) adds complexity without adding interpretability, which is the actual gap being closed here. Revisit once real outcome labels exist.

**A single denormalized `fraud_decisions` table with signals as a JSON column**, instead of two tables. Rejected: querying "what fraction of BLOCK decisions had `high_velocity` triggered" is a straightforward join with two tables and a JSON-path query with one; the two-table cost (one extra join) is small and the query ergonomics win outright for a table whose entire purpose is being queried after the fact.

**Storing behavioral state in Postgres instead of introducing Redis.** Rejected on latency grounds: the rolling-window read/write pattern (append a timestamp, trim the window, read the count) needs to happen on every scored transaction, and doing that against Postgres row locks under load is a materially different latency budget than an in-memory sorted set. This is the same reasoning `ARCHITECTURE.md`'s "why Redis" table already gives; restated here because it's the actual tradeoff being decided.

**Doing nothing / staying with ML-score-only.** The status quo. Rejected because it's the literal motivation for this RFC — see the three gaps in Motivation.

## Sequencing

Matches `ROADMAP.md`:

1. Phase A + B together (idempotency needs Redis to check against; shipping them separately means Phase A has nothing to test against).
2. Phase C, independently mergeable once B exists — it's a pure function over `(risk_score, BehavioralFeatures)`.
3. Phase D, independently mergeable once C exists — persists the `Decision` object C already produces.

Each phase should land as its own PR. A PR implementing more than one phase should be split — see `AGENTS.md`.

## Open questions

- **Account/card identifier.** The current `TransactionIn` schema has no stable per-account or per-card identifier — `merchant_id` identifies the *merchant*, not the *customer*. Behavioral velocity features need a customer-side identifier. This needs to be added to the schema (e.g., `account_id`, optional, defaulting to a per-transaction UUID when absent, with a note that velocity features are meaningless without a real one) before Phase B can be fully implemented. Flagging here rather than silently assuming `merchant_id` works for this purpose.
- **`risk_level` vs `action`.** Should `ScoredTransaction.risk_level` (existing) be replaced by `Decision.action`, or should both exist (one describing the raw ML anomaly bucket, one describing the post-rule-layer decision)? Leaning toward keeping both — they answer different questions — but this changes the API response shape and deserves explicit sign-off before Phase C lands.
- **Signal weights.** The starting weights in Phase C's table are reasonable defaults, not derived from anything. Whether they need a config file (versus a Python constant) depends on how often they're expected to change — punting that decision to whoever implements Phase C, with a note that if it's "often," it should be config from the start rather than refactored into config later.
- **Rebalance handling for Phase A's idempotency check.** `SET NX` handles duplicate delivery across restarts/retries but not a true concurrent double-processing race under a rebalance mid-flight (two consumer instances briefly owning the same partition). Given this system runs a single consumer instance today, this is a documented gap, not a blocker — revisit if/when multiple consumer instances are introduced.

## Rollback

Each phase's rollback:

- **Phase A/B (Redis):** remove the `redis` service from `docker-compose.yml`; `build_behavioral_features` already degrades gracefully to neutral values when Redis is unreachable (see Phase B's failure mode), so the rollback is "Redis is gone" behaving identically to "Redis is down," which is already a tested path.
- **Phase C (rule layer):** revert to `risk_level_from_score()` directly on the ML score; `Decision.action` mapping is additive on top of the existing risk bucketing, not a replacement of it, so this reverts cleanly.
- **Phase D (Postgres):** remove the `postgres` service and the consumer's write step. The audit trail stops accumulating; nothing else in the pipeline depends on Postgres being present (the WebSocket broadcast and `scored-transactions` publish both happen independently of the Postgres write, in the design above — worth double-checking this ordering holds at implementation time).
