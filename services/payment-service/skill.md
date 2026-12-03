# payment-skill.md — payment-service

> Agent skill for working inside `services/payment-service/`. Read together with `context/domain-context.md`,
> `context/tenant-context.md`, `docs/specs/02-service-breakdown.md` (§ payment-service) and `docs/api/openapi/payment-service.yaml`.
> If something you need is not specified, **ask** — do not invent business rules, resource names or secrets.

## Purpose
Payment intents, provider integration, webhooks, premium schedules, refunds, payouts and reconciliation.

| Item | Value |
|------|-------|
| Language | Python 3.12 |
| Framework | FastAPI + Pydantic v2 (+ SQLAlchemy 2 async, Alembic) |
| Port | 8006 |
| Database | payment_db |
| Extra libraries | provider SDK (TBD) behind `PaymentProvider` port |
| API contract | `docs/api/openapi/payment-service.yaml` (source of truth) |
| Events | `docs/api/asyncapi/asyncapi.yaml` (filter by `x-producer` / `x-consumers` = `payment-service`) |

## Folder structure
```
services/payment-service/
├── app/
│   ├── main.py            # FastAPI app via insurasafe_common.create_service_app(); routes, DTOs, event handlers
│   ├── models.py          # SQLAlchemy 2 models (owned tables only — database-per-service)
│   ├── domain.py / *.py   # pure domain logic (state machines, calculators, rule engines) — no I/O
│   └── config.py          # pydantic-settings (env vars; secrets from Key Vault CSI mount in AKS)
├── migrations/            # Alembic (async env.py, versions/0001_initial_schema.py …) — expand/contract only
├── tests/unit/            # pytest (asyncio_mode=auto), no network, no DB
├── alembic.ini  pytest.ini  requirements.txt
├── Dockerfile             # build context = repo root (installs libs/insurasafe-common[otel])
└── skill.md               # copy of skills/payment-skill.md
```

## Coding standards
* Domain modules (`domain.py`, `risk.py`, calculators) are pure: no FastAPI, DB or HTTP imports.
* Type hints everywhere; `ruff` clean with the repo `ruff.toml` (E,F,I,B,UP,S,ASYNC); line length 120.
* Pydantic models use `model_config = ConfigDict(extra="forbid", strict=True)` for requests.
* Errors raised as domain exceptions → mapped to RFC 9457 Problem Details by a single exception handler.
* Writes that change state: one DB transaction including the **outbox** row; consumers use the **inbox** table.
* Every route declares required roles (`Depends(require_roles(...))`) and applies ownership filtering for customers.
* Structured JSON logging with the shared PII redactor (`insurasafe_common.pii`); include `correlation_id`, never log tokens/secrets/C4 data.
* Observability is automatic via `insurasafe_common.observability`: Prometheus `/metrics` (`insurasafe_http_*`, `insurasafe_events_total`) and OpenTelemetry → Azure Monitor when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set.
* No secrets in code, env files or images; config from env + Key Vault CSI mount.
* Money: `Decimal` only. Time: timezone-aware UTC `datetime`.
* Service-specific rules:
  * Never store card data; hosted checkout only.
  * Webhooks: verify HMAC on raw body, dedupe by provider event id, respond 200 fast and process via outbox.
  * Amount/currency mismatch ⇒ HELD, never auto-applied.
  * All money movements double-entry logged (`transactions`).
  * Emit `payment.invoice.issued.v1` with every payable and `payment.schedule.created.v1` with instalments — document-service renders INVOICE / PREMIUM_STATEMENT PDFs.

## Testing standards
* Unit tests for all domain logic (coverage ≥ 95 % in `app/domain`, ≥ 85 % overall).
* End-to-end: `tests/e2e/smoke_test.py` against docker compose (PostgreSQL 16, Redis 7, Azurite); Cypress for UI journeys.
* Contract tests: `schemathesis run docs/api/openapi/payment-service.yaml` against the running app; message contract tests for each produced/consumed event.
* Security tests: authz matrix test (every route × every role), negative tests for ownership (expect 404).
* Must cover acceptance criteria / checks:
  * AC-PAY-01..05
  * Provider sandbox contract tests (recorded with VCR)

## Lint Command
```bash
ruff check services/payment-service libs/insurasafe-common          # from repo root (uses ruff.toml)
ruff format --check services/payment-service
```

## Commands
| Purpose | Command |
|---------|---------|
| Install | `pip install ./libs/insurasafe-common -r services/payment-service/requirements.txt` |
| **Lint** | `ruff check services/payment-service` |
| Test | `cd services/payment-service && python -m pytest -q --cov=app` (all services: `bash tools/run_unit_tests.sh`) |
| Migrate | `cd services/payment-service && DATABASE_URL=… alembic upgrade head` · drift check: `alembic check` |
| New migration | `alembic revision --autogenerate -m "<change>"` (review, keep expand/contract) |
| **Run (local)** | `cd services/payment-service && uvicorn app.main:app --port 8006 --reload` |
| Compose (all) | `docker compose -f infrastructure/docker-compose.yml up -d --build payment-service` |
| **Docker build** | `docker build -f services/payment-service/Dockerfile -t ${ACR}/insurasafe/payment-service:${GIT_SHA} .` |
| **Deploy (AKS)** | `infrastructure/scripts/deploy.sh ${ENV} ${GIT_SHA} apps` (Helm chart `kubernetes/helm/insurasafe-service`, values `kubernetes/helm/values/payment-service.yaml`) |
| Spec drift | `python tools/check_routes_vs_spec.py` · `python tools/validate_specs.py` |

## Definition of Done
- [ ] Implements the referenced spec IDs; PR description links REQ/AC IDs.
- [ ] OpenAPI diff vs `docs/api/openapi/payment-service.yaml`: no undocumented or breaking changes.
- [ ] Events produced/consumed match AsyncAPI; schemas registered; contract tests green.
- [ ] Unit, integration, contract, authz tests green; coverage thresholds met.
- [ ] Ruff, Bandit, pip-audit, gitleaks, Trivy, Checkov: 0 High/Critical.
- [ ] Alembic migration is backward compatible (expand/contract) and has a downgrade.
- [ ] Health endpoints, metrics, traces and structured logs verified in dev.
- [ ] Audit events emitted for all state changes.
- [ ] Helm values updated (resources, HPA, probes, env, KV secrets) and deployed to dev successfully.
- [ ] Documentation (`README.md`, this skill, runbook notes) updated; 2 approvals incl. CODEOWNER.
