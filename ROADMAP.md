# Roadmap

Sequencing, and the reasoning for the order — the order is the point of this document, not just the list of items. Each phase produces something independently useful; none of them require the next phase to already exist to be worth merging.

## Done

**Scoring core.** Synthetic data generation, Isolation Forest training with legit-only fit and percentile calibration, a FastAPI scoring service, and a Kafka replay pipeline with a DLQ and manual offset commits. Detailed in `CHANGELOG.md [0.1.0]` and `ARCHITECTURE.md`.

## Next — RFC-0001: Decisioning platform v2

Full design: `docs/rfc/0001-decisioning-platform-v2.md`. Summary of the phases and why this order:

1. **Idempotent consumer processing.** Before anything writes state that persists (Redis, Postgres), the consumer needs to handle Kafka's at-least-once delivery correctly — the same `transaction_id` arriving twice must not produce two decisions. This is cheap to get right now and expensive to retrofit after persistent side effects exist.
2. **Redis behavioral state.** Per-account rolling counters (transaction count and amount in the last N seconds, last-seen country/device). This is the single highest-value addition — velocity is the strongest fraud signal the current system has no access to, because it requires state across transactions, which nothing here has yet.
3. **Transparent rule layer.** A small, explicit function that takes the ML score plus the behavioral features and produces a final score as a sum of named, weighted signals (`+0.12 velocity`, `+0.08 country change`), then a decision (`ALLOW`/`REVIEW`/`BLOCK`). This is what turns "the model said 0.91" into something a human can audit. Deliberately not a second ML model — a rule layer stays interpretable, which is the actual goal at this stage.
4. **Postgres audit trail.** Once there's a decision worth explaining, persist it: the transaction, the score, the named signals that contributed, the model version, and the timestamp. This is also the point where "restart loses everything" stops being true.
5. **Model versioning.** Tag every persisted decision with the model version that produced it. Trivial to add once Postgres exists; actively wrong to add before, since there's nothing to version against.

Each of these is a separately mergeable PR against one RFC. See `AGENTS.md`.

## After that

- **Test suite.** `tests/unit/` for `api/scorer.py`, `api/schemas.py`, and the new rule-layer logic; `tests/integration/` for the Kafka round-trip and the Postgres write path. This belongs right after the decisioning platform because that's the first point where there's meaningfully complex logic (the rule layer's signal weighting) worth protecting with tests — the current scoring path is thin enough that manual `curl` verification has been an acceptable (if not ideal) substitute.
- **CI.** GitHub Actions: lint (`ruff`), type check (`mypy`), run the test suite, build the Docker image. Gated on the test suite existing — CI that runs zero tests is a checkbox, not a safety net.
- **Retry + DLQ handling on the scoring consumer**, not just the current parse-failure DLQ. If Redis or Postgres is briefly unavailable, the consumer should retry with backoff before dead-lettering, rather than dropping a transaction it could have scored a second later.

## Later, once there's something real to observe

- **Prometheus metrics + Grafana dashboard.** Deliberately sequenced after the decisioning platform, not before. Instrumenting throughput and latency on a system whose only failure mode is "the demo dies" produces dashboards nobody looks at twice. Once there's Kafka consumer lag, Redis latency, and Postgres write latency in a real request path, those numbers mean something.
- **Investigator-facing view** (read the Postgres audit trail, show recent decisions and why). This is a demo/portfolio surface, not a correctness requirement — it comes after the data underneath it is real, not before.

## Explicitly not planned right now

- **Kubernetes.** Docker Compose is the correct tool for a single-host, single-operator system. The reason to move to K8s is operational need — multiple environments, horizontal scaling requirements, a team large enough that deployment coordination matters — and none of those exist yet. Adopting it earlier adds real operational surface (manifests, a cluster to manage, RBAC) with no corresponding problem it solves. If that need shows up, it gets its own RFC at that point, not a checkbox on this list.
- **MongoDB, or any second data store beyond Redis + Postgres.** Two data stores already covers the two access patterns this system needs (fast ephemeral state, durable structured audit trail). A third store needs its own justification, not "more infrastructure looks more serious."
- **Multi-model ensembles / supervised fraud classifier.** Worth revisiting once there's an actual labeled feedback loop (confirmed fraud outcomes flowing back into training) — see `CONTEXT.md`'s note on this. Building it before that loop exists means training on nothing, which isn't a real improvement over Isolation Forest.

## How this roadmap is meant to be used

If you're picking up work here, RFC-0001 is where to start reading, not this list — this document tells you the order and the reasoning; the RFC tells you the design. Update this file when an RFC ships or a phase's sequencing changes; it should always be a reasonably accurate one-page summary of "where is this project going and why in this order," not a wishlist that drifts from reality.
