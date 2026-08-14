# Contributing

## Setup

```bash
git clone https://github.com/HimanshuPathak2725/Real_Time_Fraud_Detection_System.git
cd Real_Time_Fraud_Detection_System
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m data.generate_data
python -m ml.train
uvicorn api.main:app --reload
```

For the full stack including Kafka: `docker compose up --build -d`. See `README.md`.

## Before opening a PR

1. **Read `AGENTS.md`.** It documents conventions this codebase already assumes (import style, where logic belongs, error-handling patterns). PRs that don't follow it will get review comments asking for the same changes AGENTS.md already specifies — reading it first saves a review round-trip.
2. **If the change adds a new external dependency, a new data store, or a breaking API change, write an RFC first** (`docs/rfc/0000-rfc-template.md`), or reference the existing RFC section it implements. See `docs/rfc/`.
3. **If the change is user-visible, add a `CHANGELOG.md` entry** under `[Unreleased]`.

## Branch and commit conventions

- Branch names: `feat/short-description`, `fix/short-description`, `docs/short-description`, `rfc/short-description`.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`) — this is what will drive automated changelog generation once that's set up; starting the convention now costs nothing and saves a migration later.

## Code style

- `ruff` for linting (config to be added — until then, match the style already in `api/` and `kafka/`: type hints on every function signature, `from __future__ import annotations`, docstrings on public functions explaining *why*, not just *what*).
- `mypy` for type checking (not yet enforced in CI — see `ROADMAP.md`).
- No relative imports. See `AGENTS.md`.

## Tests

There is no test suite yet (see `ROADMAP.md`). If your PR is the one adding the first tests, put unit tests in `tests/unit/`, integration tests requiring Docker/Kafka in `tests/integration/` marked `@pytest.mark.integration`. If your PR changes scoring behavior, model hyperparameters, or risk thresholds and there's no test covering it yet, adding one is expected as part of the PR, not deferred to "someone will add tests later."

## PR checklist

- [ ] Follows `AGENTS.md` conventions
- [ ] RFC written/referenced if this introduces new infrastructure or breaks a contract
- [ ] `CHANGELOG.md` updated if user-visible
- [ ] Ran the manual verification in `README.md` (or the relevant automated test, once tests exist)
- [ ] No secrets, credentials, or real transaction data anywhere in the diff

## Scope discipline

If a PR touches more than one section of an RFC (e.g., both the Redis velocity features and the Postgres audit trail in RFC-0001), split it. Independently-mergeable increments are the entire point of writing the RFC in phases — see `AGENTS.md`'s "what not to do" section.
