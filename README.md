# PayLink

Bill-payment and wallet backend (electricity, water, mobile, internet) - Year Work Project.

## Run from a clean clone

Prerequisite: Docker Desktop with Docker Compose available. From a directory
where you want the clone to live, run these two commands:

```powershell
git clone https://github.com/AhmedMehanny/paylink.git
docker compose -f paylink/docker-compose.yml up --build
```

The second command starts the stack in the foreground. The repository owner
should verify these commands from a fresh clone before submission.

- API docs: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/health>
- RabbitMQ management UI: <http://localhost:15672> (local development credentials: `guest` / `guest`)

## Team
| Member | Phase 1 role |
|---|---|
| TBD | Requirements & Product Lead |
| TBD | Quality & DevOps Lead |
| TBD | Architecture Lead |

## Tech stack
Python 3.13, FastAPI, SQLAlchemy and Alembic, PostgreSQL 16, RabbitMQ,
pytest, Ruff, Docker Compose, and GitHub Actions.

## Git workflow
1. Every task is a GitHub Issue.
2. Branch from `main`: `feature/<name>`, `docs/<name>`, `fix/<name>`.
3. Small commits. If AI wrote more than half of a change, name the tool in the commit message.
4. Open a Pull Request; one teammate must review. CI must be green.
5. Merge into `main`. No direct pushes to `main`.

## Structure
- `src/accounts/`, `src/billers/`, `src/fees/`, `src/payments/`, `src/notifications/`, `src/reconciliation/`, `src/events/`, `src/shared/`
- `mock_billers/` local biller mock services
- `tests/` unit and integration tests
- `migrations/` database schema migrations
- `scripts/` Windows deployment and rollback scripts
- `docs/` requirements, design diagrams, ADRs, prompt log, and operational notes

Architecture and operations docs: [ADRs](docs/adr/README.md),
[architecture quality](docs/architecture-quality.md),
[deployment comparison](docs/deployment-comparison.md),
[deployment and rollback](docs/deployment.md), [events](docs/events.md),
[notifications](docs/notifications.md),
[contributing](CONTRIBUTING.md), and
[reconciliation](docs/reconciliation.md).
