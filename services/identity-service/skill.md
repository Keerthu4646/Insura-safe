# identity-skill.md — identity-service

> Agent skill for working inside `services/identity-service/`. Read together with `context/domain-context.md`,
> `context/tenant-context.md`, `docs/specs/02-service-breakdown.md` (§ identity-service) and `docs/api/openapi/identity-service.yaml`.
> If something you need is not specified, **ask** — do not invent business rules, resource names or secrets.

## Purpose
Registration, login, MFA, token issuance/rotation, JWKS, users and roles.

| Item | Value |
|------|-------|
| Language | Python 3.12 |
| Framework | FastAPI + Pydantic v2 (+ SQLAlchemy 2 async, Alembic) |
| Port | 8001 |
| Database | identity_db |
| Extra libraries | argon2-cffi, pyjwt[crypto], pyotp |
| API contract | `docs/api/openapi/identity-service.yaml` (source of truth) |
| Events | `docs/api/asyncapi/asyncapi.yaml` (filter by `x-producer` / `x-consumers` = `identity-service`) |

## Folder structure
```
services/identity-service/
├── app/
│   ├── main.py            # FastAPI app via insurasafe_common.create_service_app(); routes, DTOs, event handlers
│   ├── models.py          # SQLAlchemy 2 models (owned tables only — database-per-service)
│   ├── domain.py / *.py   # pure domain logic (state machines, calculators, rule engines) — no I/O
│   └── config.py          # pydantic-settings (env vars; secrets from Key Vault CSI mount in AKS)
├── migrations/            # Alembic (async env.py, versions/0001_initial_schema.py …) — expand/contract only
├── tests/unit/            # pytest (asyncio_mode=auto), no network, no DB
├── alembic.ini  pytest.ini  requirements.txt
├── Dockerfile             # build context = repo root (installs libs/insurasafe-common[otel])
└── skill.md               # copy of skills/identity-skill.md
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
  * Argon2id (m=64 MiB, t=3, p=4) for passwords; check against breached-password list (k-anonymity API or offline list).
  * Refresh tokens stored hashed; rotation with family reuse detection.
  * Generic error messages for login/register/forgot (no account enumeration).
  * Signing keys RS256 from Key Vault, `kid` rotation every 90 days with overlap.
  * `POST /v1/auth/entra/exchange` validates Entra ID tokens (issuer, audience, signature via Entra JWKS) and maps app roles with `ENTRA_ROLE_MAP`; JIT-provision the user, never trust client-sent roles.

## Testing standards
* Unit tests for all domain logic (coverage ≥ 95 % in `app/domain`, ≥ 85 % overall).
* End-to-end: `tests/e2e/smoke_test.py` against docker compose (PostgreSQL 16, Redis 7, Azurite); Cypress for UI journeys.
* Contract tests: `schemathesis run docs/api/openapi/identity-service.yaml` against the running app; message contract tests for each produced/consumed event.
* Security tests: authz matrix test (every route × every role), negative tests for ownership (expect 404).
* Must cover acceptance criteria / checks:
  * AC-IDN-01..05
  * Timing of login failure for unknown vs known email within 10 % (no enumeration)

## Lint Command
```bash
ruff check services/identity-service libs/insurasafe-common          # from repo root (uses ruff.toml)
ruff format --check services/identity-service
```

## Commands
| Purpose | Command |
|---------|---------|
| Install | `pip install ./libs/insurasafe-common -r services/identity-service/requirements.txt` |
| **Lint** | `ruff check services/identity-service` |
| Test | `cd services/identity-service && python -m pytest -q --cov=app` (all services: `bash tools/run_unit_tests.sh`) |
| Migrate | `cd services/identity-service && DATABASE_URL=… alembic upgrade head` · drift check: `alembic check` |
| New migration | `alembic revision --autogenerate -m "<change>"` (review, keep expand/contract) |
| **Run (local)** | `cd services/identity-service && uvicorn app.main:app --port 8001 --reload` |
| Compose (all) | `docker compose -f infrastructure/docker-compose.yml up -d --build identity-service` |
| **Docker build** | `docker build -f services/identity-service/Dockerfile -t ${ACR}/insurasafe/identity-service:${GIT_SHA} .` |
| **Deploy (AKS)** | `infrastructure/scripts/deploy.sh ${ENV} ${GIT_SHA} apps` (Helm chart `kubernetes/helm/insurasafe-service`, values `kubernetes/helm/values/identity-service.yaml`) |
| Spec drift | `python tools/check_routes_vs_spec.py` · `python tools/validate_specs.py` |

## Definition of Done
- [ ] Implements the referenced spec IDs; PR description links REQ/AC IDs.
- [ ] OpenAPI diff vs `docs/api/openapi/identity-service.yaml`: no undocumented or breaking changes.
- [ ] Events produced/consumed match AsyncAPI; schemas registered; contract tests green.
- [ ] Unit, integration, contract, authz tests green; coverage thresholds met.
- [ ] Ruff, Bandit, pip-audit, gitleaks, Trivy, Checkov: 0 High/Critical.
- [ ] Alembic migration is backward compatible (expand/contract) and has a downgrade.
- [ ] Health endpoints, metrics, traces and structured logs verified in dev.
- [ ] Audit events emitted for all state changes.
- [ ] Helm values updated (resources, HPA, probes, env, KV secrets) and deployed to dev successfully.
- [ ] Documentation (`README.md`, this skill, runbook notes) updated; 2 approvals incl. CODEOWNER.
