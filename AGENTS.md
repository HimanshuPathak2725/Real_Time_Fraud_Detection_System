# AGENTS.md

Conventions for anyone — human or AI coding assistant (Claude Code, Copilot, Cursor, etc.) — making changes in this repository. If you're an AI assistant reading this file automatically, treat it as binding for this repo; it encodes decisions already made, not suggestions.

## Before changing anything

1. Read `CONTEXT.md` if you're unfamiliar with why the system is built the way it is.
2. Read `ARCHITECTURE.md` — specifically, know whether what you're about to build is in the "current" or "proposed" half. If it's proposed and there's no RFC yet, write the RFC first (`docs/rfc/0000-rfc-template.md`). Don't implement proposed-but-unwritten architecture directly from a chat conversation or an issue comment — the RFC is where the design gets pressure-tested before it's code.
3. Check `CHANGELOG.md`'s `Unreleased` section for in-flight work that might overlap with what you're about to do.

## Repository structure rules

```
fraud-radar/
├── data/     synthetic data generation ONLY. No scoring logic here.
├── ml/       training, calibration, artifact export ONLY. No API/Kafka imports here.
├── api/      HTTP/WebSocket layer. schemas.py (contracts) / scorer.py (pure scoring
│             logic, no HTTP) / main.py (routes + state, thin).
├── kafka/    producer.py (replay) / consumer.py (score + republish).
└── docs/rfc/ design proposals, written before the code that implements them.
```

Every subdirectory is a package (`__init__.py` present). Imports are absolute from the project root — `from api.scorer import score_transaction`, never relative imports (`from .scorer import ...`). The project root is on `PYTHONPATH`; don't work around that with `sys.path` hacks in application code (the one exception, `kafka/producer.py`'s `sys.path.insert`, exists because it's invoked as a standalone script outside the package context — don't copy that pattern elsewhere without the same justification).

**Do not put business logic in `api/main.py`.** It owns routes, in-memory state, and the WebSocket broadcast. Scoring logic belongs in `api/scorer.py`. Schema/contract definitions belong in `api/schemas.py`. If you're tempted to add a calibration function or a feature-extraction helper to `main.py`, it belongs in `scorer.py` instead.

**Do not couple the three planes (ML / API / Kafka) directly.** The API must run and be useful with Kafka entirely absent. The scorer must run without either FastAPI or Kafka imported. `kafka/consumer.py`'s `--mode direct` importing `api.scorer` directly (not `api.main`) is the correct pattern — it reuses scoring logic without pulling in the HTTP layer.

## Code conventions already established

- **Python 3.11+, `from __future__ import annotations` at the top of every module** that uses type hints, for postponed evaluation.
- **Pydantic v2** (`pydantic==2.9.2`), not v1 syntax. `field_validator`, not `validator`.
- **Pin exact versions in `requirements.txt`.** Never `>=`. If you add a dependency, pin it to what you tested against.
- **`@functools.lru_cache(maxsize=1)`** is the established pattern for lazy-loading model artifacts once per process (see `api/scorer.py::_load_artifacts`). Don't introduce a second caching mechanism for the same artifacts.
- **Raise `RuntimeError` with an actionable message (including the fix command) when artifacts are missing.** Not `FileNotFoundError` — it leaks path structure without telling the caller what to do about it.
- **`time.sleep()` is never acceptable inside an `async def` route or consumer loop.** It blocks the event loop. Use `await asyncio.sleep()`. This has been correct throughout `api/main.py`; keep it that way.
- **Manual Kafka offset commits, committed only after successful downstream publish** (see `kafka/consumer.py`). Do not switch to auto-commit — it was deliberately rejected because it can commit an offset before the message is actually scored, silently losing transactions on a crash.
- **Every `except` block either re-raises, logs with context, or explicitly handles the failure mode (e.g., the WebSocket broadcast's dead-client collection).** No bare `except Exception: pass`.
- **Paths built with `Path(__file__).parent`, never hardcoded absolute paths.** The code must run the same from a bare `uvicorn` invocation, inside Docker, and under a test runner.

## Testing (once `tests/` exists — see ROADMAP.md)

There is no test suite yet. If you're the one adding it: unit tests for `api/scorer.py` and `api/schemas.py` (pure functions, no I/O beyond artifact loading — mock the artifacts) go in `tests/unit/`. Anything that needs a running Kafka or a running API goes in `tests/integration/` and must be skippable when those aren't available (`pytest.mark.integration`, gated in CI behind the docker-compose stack being up). Don't write a "unit test" that actually needs Docker running — that's an integration test wearing a unit test's name, and it will be skipped in the wrong CI stage.

## What not to do

- Don't add Redis, Postgres, or any new external dependency without an RFC. This isn't process for its own sake — every one of those additions changes the deployment story (`docker-compose.yml`), and retrofitting that discussion after the code exists is how scope creep happens silently.
- Don't implement the full `ARCHITECTURE.md` "proposed" diagram in one PR. RFC-0001 exists specifically to break it into ordered, independently-mergeable increments. If a task looks like "add the rule engine, Redis state, and Postgres audit trail," that's three PRs against three sections of one RFC, not one PR.
- Don't change the risk threshold constants in `risk_level_from_score()` without noting it in `CHANGELOG.md` — those numbers are a precision/recall tradeoff, and silently changing them changes production behavior for anyone depending on this as a reference.
- Don't add authentication, rate limiting, or any other "make this production-ready" feature speculatively. Each of those is real scope; add them against an RFC when there's an actual reason (see `ROADMAP.md`), not because a production system "should have" them.
