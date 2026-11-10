# PayLink

Bill-payment and wallet backend (electricity, water, mobile, internet) - Year Work Project.

## Run (after Phase 1 setup is complete)

```bash
git clone <repo-url> && cd paylink
docker compose up
```

## Team

| Member | Phase 1 role |
|Ahmd|Ahmed is testing this branch ;)|
| TBD | Requirements & Product Lead |
| TBD | Quality & DevOps Lead |
| TBD | Architecture Lead |

## Tech stack

TBD (declared in Phase 1, fixed afterwards)

## Git workflow

1. Every task is a GitHub Issue.
2. Branch from `main`: `feature/<name>`, `docs/<name>`, `fix/<name>`.
3. Small commits. If AI wrote more than half of a change, name the tool in the commit message.
4. Open a Pull Request; one teammate must review. CI must be green.
5. Merge into `main`. No direct pushes to `main`.

## Structure

- `docs/` requirements, design (PlantUML/Mermaid sources), ADRs, prompt log
- `src/` one folder per module: accounts, billers, payments, fees, notifications
- `tests/` unit and integration tests
- `migrations/` database schema migrations
- `mock-billers/` ElectroCo, AquaCo, TopUpNet mock servers
