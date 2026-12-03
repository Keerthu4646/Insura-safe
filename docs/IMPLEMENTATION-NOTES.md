# Implementation notes

What was built, how it was verified, and where the code intentionally differs from the Phase 1 specs.

## Built

| Area | Status |
|------|--------|
| 15 microservices (FastAPI, async SQLAlchemy, DB-per-service) | ✅ all implemented, 166 operations, **0 drift** vs OpenAPI (`tools/check_routes_vs_spec.py`) |
| Shared library `libs/insurasafe-common` | settings, RFC 9457 errors, JWT/JWKS + RBAC, transactional outbox, idempotent inbox, Redis Streams + Azure Service Bus drivers, Blob helper (Azurite/Azure, SAS), PII redaction, idempotency keys, ETags |
| Event-driven sagas | buy-policy (quote → proposal → payment → issuance → documents → RAG → notifications), claim settlement (approve → payout → settled → letter), cancellation refunds, lapse |
| 19-product catalog | rating rules, risk schemas, claim documents, wordings (`libs/insurasafe-common/insurasafe_common/catalog.py`) |
| Documents | PDFs for quotes, schedules (versioned on endorsement), certificates, receipts, notices, claim letters, 19 product wordings + staff guide; stored in Blob containers with `v{n}` paths |
| RAG | extract → structure-aware chunk → embed → pgvector HNSW + Postgres full-text → RRF hybrid search → citations; ACL in SQL; eval endpoint |
| AI assistant | guardians (injection, indirect injection, PII, budget, output checks), read-only ACL-scoped tools, SSE streaming, citations, hand-off |
| Frontend | React 18 (now 19) + TS + MUI 6 + Redux Toolkit/RTK Query: customer portal (10 screens) + admin console (10 screens) |
| Local runtime | `infrastructure/docker-compose.yml` (20 containers), `run.ps1`, `.env.example` |
| Verification | `tests/e2e/smoke_test.py` — 59 end-to-end checks covering AC-IDN/CUS/QUO/POL/PAY/CLM/DOC/AI/ADM/AUD; frontend type-check, unit tests and production build |

### How it was verified
The full stack (15 services + PostgreSQL 16 with pgvector + Redis + Azurite) was run and the smoke test passed
**59/59** in both vector modes (`pgvector` with HNSW index, and the portable `pgarray` fallback). The UI was driven in a
headless browser (customer and admin flows). `ruff`, `tsc --noEmit`, `vitest`, `vite build`, `validate_specs.py` and
`check_routes_vs_spec.py` are all clean. The Docker images themselves could not be built in the authoring sandbox
(no access to Docker Hub), so `docker compose ... config` was validated but the first real image build happens on your PC.

## Deliberate differences from the Phase 1 specs (to keep the local release simple)

| Spec | Implemented now | Plan |
|------|-----------------|------|
| Alembic migrations | ✅ done in Phase 3 (`AUTO_CREATE_SCHEMA=false`, migrations on start / Helm Job) | — |
| Hexagonal folder layout per service | Compact `app/main.py` (+ `domain.py`, `models.py`, `rating.py`, `pipeline.py`, `guardians.py` where logic is large) | Split into `api/ domain/ application/ infrastructure/` as services grow (skill.md layout) |
| Service Bus emulator locally | Redis Streams driver locally (`EVENT_BUS_DRIVER=redis`); Service Bus and Kafka drivers for Azure | — |
| WeasyPrint (HTML → PDF) | reportlab layouts (pure Python, no system libraries, works on Windows/Docker) | Template editor for document layouts |
| Payment provider TBD | `PAYMENT_PROVIDER=mock` with real HMAC-signed webhooks and a test checkout page | Provider adapter once chosen (open question) |
| `customer_id` separate from user id | Policies/quotes/claims use the identity user id (token `sub`) as the owner key; the customer profile keeps its own `cus_` id | — |
| Azure AI Foundry LLM + embeddings | Used when `AI_*` variables are set; otherwise local-extractive answers + 384-d local hashing embeddings | Set the variables; re-index RAG |
| Staff MFA mandatory | Implemented (TOTP enroll/confirm/verify); enforcement flag `ENFORCE_STAFF_MFA=false` locally | `true` in test/prod |
| App Configuration feature flags | Stored in admin-service DB with ETag + audit | Azure App Configuration adapter |
| Document template admin (create) | Layouts are code-defined; list endpoint only | Editable templates |

## Phase 3 — production release (this package)

| Area | What was added | Verified by |
|------|----------------|-------------|
| Business features | Configure Risk Rules (premium `risk.py`, maker-checker via admin approvals), Compare Plans, invoices + premium statements (PDF), refunds UI, notifications inbox & preferences | unit tests (premium 31), smoke checks |
| AI tasks | policy summarization, premium explanation, claims analysis (staff-only, advisory), RAG re-index | smoke checks incl. customer 403 on analysis |
| Identity | MSAL / Entra ID token exchange with app-role mapping and JIT provisioning; absolute `jwks_uri` (`PUBLIC_BASE_URL`) for APIM | unit tests with a local JWKS |
| Messaging | Kafka / Event Hubs driver (`EVENT_BUS_DRIVER=kafka`) next to Redis Streams and Service Bus | unit tests (shared lib) |
| Database | Alembic in every service (async env, baseline, pgvector HNSW, audit append-only trigger), `AUTO_CREATE_SCHEMA=false`, SQL schema snapshots, seed SQL, API-driven sample-data generator | `alembic check` clean ×14; full stack on migrated DBs |
| Observability | Prometheus `/metrics` + OpenTelemetry (App Insights / OTLP); alerts; 4 Grafana dashboards | metrics scraped locally; dashboards/alerts YAML + kubeconform |
| Kubernetes | Helm charts (service + frontend), per-service values, rendered dev/prod manifests, restricted Pod Security, NetworkPolicies, KV CSI, Workload Identity, migration Job hook | kubeconform: 202 valid / 0 invalid (60 CRD-skipped) |
| Terraform | 16 files: network/NSGs, AKS, ACR, PostgreSQL (or Azure SQL option), Redis, Service Bus / Event Hubs, Storage (versioning, WORM), Key Vault, AI Foundry, APIM, Monitor/Grafana, identities + RBAC, private endpoints | python-hcl2 parse + reference check; Checkov 212 passed / 0 failed |
| Bicep | `main.bicep` + 11 modules + dev/prod `.bicepparam` | `bicep build` + `build-params` clean |
| CI/CD | GitHub Actions (ci, cd, infra, security) and Azure DevOps multi-stage: Build → Test → Code Quality → Security Scan → Docker Build → Push → Deploy AKS → Smoke Test → Approval Gate → Production Release | YAML parsed; scripts `bash -n` |
| Frontend | React 19, MUI 6, MSAL, dark mode, landing page, compare, notifications, risk-rules admin, policies admin, claim tracker, AI summary/explainer, charts; Jest (9 tests), Cypress (3 specs) | `tsc -b`, Jest, `vite build`, Playwright walkthrough |

**Security fix — please note.** The Phase 2 api-gateway shared one HTTP client whose cookie jar stored the
`refresh_token` cookie returned by identity-service and replayed it on later requests from *other* users. Calling
`/v1/auth/refresh` without a cookie could therefore return a token for the last user who signed in. The upstream client
now uses a cookie policy that stores nothing; a unit test and a smoke check (refresh without cookie → 401) guard it.
If you deployed the Phase 2 package anywhere reachable, rotate the JWT signing key and revoke refresh tokens.

### Current verification results
* `tests/e2e/smoke_test.py`: **70/70** on databases created by Alembic (`AUTO_CREATE_SCHEMA=false`).
* Python unit tests: 64 passing across the shared lib and 10 services; `ruff`: clean.
* `validate_specs.py` (16 OpenAPI files, 315 operations, 65 events) and `check_routes_vs_spec.py` (0 drift): clean.
* Frontend: `tsc` (app + Cypress), Jest 9/9, production build.

### Not executable in the authoring sandbox (run them in CI or on your PC)
`terraform init/validate/plan` and `helm` (downloads blocked — validated with python-hcl2, Checkov, a Go Helm-template
renderer and kubeconform instead), `docker build` (no Docker Hub access — compose config validated), `cypress run`
(binary not installable — flows verified with Playwright), `pwsh` (deploy.ps1 not executed), `k6`.
`python-hcl2` cannot parse the attribute named `for` in `terraform/monitoring_alerts.tf`; that file is valid Terraform
and is why Checkov reports one parsing error. CI runs `terraform fmt -check` as non-blocking until you format once
with a real Terraform binary.

## Remaining open items
Open questions in `context/*.md` still apply (subscription/regions, payment provider, sender domains, Entra tenant,
budget). Azure AI Search adapter for the Azure SQL option is designed (docs/AZURE-SQL-OPTION.md) but not implemented.
