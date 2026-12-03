# gateway-skill.md — api-gateway

> Agent skill for working inside `services/api-gateway/`. Read together with `context/domain-context.md`,
> `context/tenant-context.md`, `docs/specs/02-service-breakdown.md` (§ api-gateway) and `docs/api/openapi/api-gateway.yaml`.
> If something you need is not specified, **ask** — do not invent business rules, resource names or secrets.

## Purpose
Single public entry point: JWT verification, routing, rate limiting, correlation IDs, security headers, circuit breaking.

| Item | Value |
|------|-------|
| Language | Python 3.12 |
| Framework | FastAPI + Pydantic v2 (+ SQLAlchemy 2 async, Alembic) |
| Port | 8000 |
| Database | none (Redis only) |
| Extra libraries | httpx[http2], pybreaker, redis |
| API contract | `docs/api/openapi/api-gateway.yaml` (source of truth) |
| Events | `docs/api/asyncapi/asyncapi.yaml` (filter by `x-producer` / `x-consumers` = `api-gateway`) |

## Folder structure
```
services/api-gateway/
├── app/
│   ├── main.py            # FastAPI app via insurasafe_common.create_service_app(); routes, DTOs, event handlers
│   ├── models.py          # SQLAlchemy 2 models (owned tables only — database-per-service)
│   ├── domain.py / *.py   # pure domain logic (state machines, calculators, rule engines) — no I/O
│   └── config.py          # pydantic-settings (env vars; secrets from Key Vault CSI mount in AKS)
├── migrations/            # Alembic (async env.py, versions/0001_initial_schema.py …) — expand/contract only
├── tests/unit/            # pytest (asyncio_mode=auto), no network, no DB
├── alembic.ini  pytest.ini  requirements.txt
├── Dockerfile             # build context = repo root (installs libs/insurasafe-common[otel])
└── skill.md               # copy of skills/gateway-skill.md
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
  * Never terminate business logic here — routing and cross-cutting concerns only.
  * Deny `/v1/internal/*` at the edge.
  * Retries only for idempotent methods (GET/PUT/DELETE) and POSTs carrying `Idempotency-Key`.
  * Rate-limit keys: `rl:ip:{hash}` and `rl:user:{sub}`; return RFC `RateLimit-*` headers.
  * Upstream httpx client must not keep cookies (`DefaultCookiePolicy(allowed_domains=[])`) — a shared jar leaks refresh cookies between users.

## Testing standards
* Unit tests for all domain logic (coverage ≥ 95 % in `app/domain`, ≥ 85 % overall).
* End-to-end: `tests/e2e/smoke_test.py` against docker compose (PostgreSQL 16, Redis 7, Azurite); Cypress for UI journeys.
* Contract tests: `schemathesis run docs/api/openapi/api-gateway.yaml` against the running app; message contract tests for each produced/consumed event.
* Security tests: authz matrix test (every route × every role), negative tests for ownership (expect 404).
* Must cover acceptance criteria / checks:
  * JWT with wrong `aud`/`iss`/expired/`alg=none` rejected
  * Revoked JTI rejected within 60 s of `identity.session.revoked`
  * Circuit opens after 5 consecutive upstream 5xx and half-opens after 30 s

## Lint Command
```bash
ruff check services/api-gateway libs/insurasafe-common          # from repo root (uses ruff.toml)
ruff format --check services/api-gateway
```

## Commands
| Purpose | Command |
|---------|---------|
| Install | `pip install ./libs/insurasafe-common -r services/api-gateway/requirements.txt` |
| **Lint** | `ruff check services/api-gateway` |
| Test | `cd services/api-gateway && python -m pytest -q --cov=app` (all services: `bash tools/run_unit_tests.sh`) |
| Migrate | `cd services/api-gateway && DATABASE_URL=… alembic upgrade head` · drift check: `alembic check` |
| New migration | `alembic revision --autogenerate -m "<change>"` (review, keep expand/contract) |
| **Run (local)** | `cd services/api-gateway && uvicorn app.main:app --port 8000 --reload` |
| Compose (all) | `docker compose -f infrastructure/docker-compose.yml up -d --build api-gateway` |
| **Docker build** | `docker build -f services/api-gateway/Dockerfile -t ${ACR}/insurasafe/api-gateway:${GIT_SHA} .` |
| **Deploy (AKS)** | `infrastructure/scripts/deploy.sh ${ENV} ${GIT_SHA} apps` (Helm chart `kubernetes/helm/insurasafe-service`, values `kubernetes/helm/values/api-gateway.yaml`) |
| Spec drift | `python tools/check_routes_vs_spec.py` · `python tools/validate_specs.py` |

## Definition of Done
- [ ] Implements the referenced spec IDs; PR description links REQ/AC IDs.
- [ ] OpenAPI diff vs `docs/api/openapi/api-gateway.yaml`: no undocumented or breaking changes.
- [ ] Events produced/consumed match AsyncAPI; schemas registered; contract tests green.
- [ ] Unit, integration, contract, authz tests green; coverage thresholds met.
- [ ] Ruff, Bandit, pip-audit, gitleaks, Trivy, Checkov: 0 High/Critical.
- [ ] Alembic migration is backward compatible (expand/contract) and has a downgrade.
- [ ] Health endpoints, metrics, traces and structured logs verified in dev.
- [ ] Audit events emitted for all state changes.
- [ ] Helm values updated (resources, HPA, probes, env, KV secrets) and deployed to dev successfully.
- [ ] Documentation (`README.md`, this skill, runbook notes) updated; 2 approvals incl. CODEOWNER.
