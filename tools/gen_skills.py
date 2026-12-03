#!/usr/bin/env python3
"""Generate skills/<short>-skill.md for every microservice (+ frontend), e.g. skills/identity-skill.md.

Each file is also copied to services/<service>/skill.md so an agent working inside one service finds it locally.

A skill.md is the agent-facing contract for working inside one service: purpose, stack, layout, standards,
commands and Definition of Done. Edit SERVICES below and re-run:  python tools/gen_skills.py
"""
from __future__ import annotations

import pathlib
from typing import TypedDict


class ServiceSkill(TypedDict):
    """Typed shape of one SERVICES entry (lets mypy/Pylance know rules/tests are lists of strings)."""

    port: int
    db: str
    purpose: str
    deps: str
    rules: list[str]
    tests: list[str]


SERVICES: dict[str, ServiceSkill] = {
    "api-gateway": {"port": 8000, "db": "none (Redis only)", "purpose": "Single public entry point: JWT verification, routing, rate limiting, correlation IDs, security headers, circuit breaking.",
                    "deps": "httpx[http2], pybreaker, redis", "rules": ["Never terminate business logic here — routing and cross-cutting concerns only.", "Deny `/v1/internal/*` at the edge.", "Retries only for idempotent methods (GET/PUT/DELETE) and POSTs carrying `Idempotency-Key`.", "Rate-limit keys: `rl:ip:{hash}` and `rl:user:{sub}`; return RFC `RateLimit-*` headers."],
                    "tests": ["JWT with wrong `aud`/`iss`/expired/`alg=none` rejected", "Revoked JTI rejected within 60 s of `identity.session.revoked`", "Circuit opens after 5 consecutive upstream 5xx and half-opens after 30 s"]},
    "identity-service": {"port": 8001, "db": "identity_db", "purpose": "Registration, login, MFA, token issuance/rotation, JWKS, users and roles.",
                         "deps": "argon2-cffi, pyjwt[crypto], pyotp", "rules": ["Argon2id (m=64 MiB, t=3, p=4) for passwords; check against breached-password list (k-anonymity API or offline list).", "Refresh tokens stored hashed; rotation with family reuse detection.", "Generic error messages for login/register/forgot (no account enumeration).", "Signing keys RS256 from Key Vault, `kid` rotation every 90 days with overlap."],
                         "tests": ["AC-IDN-01..05", "Timing of login failure for unknown vs known email within 10 % (no enumeration)"]},
    "customer-service": {"port": 8002, "db": "customer_db", "purpose": "Customer profile, addresses, nominees, KYC and consent records.",
                             "deps": "cryptography (field encryption), phonenumbers", "rules": ["National ID encrypted with AES-256-GCM (key from Key Vault); store last4 separately for display.", "Nominee shares must total 100 (domain invariant).", "Erasure: anonymize where no statutory retention; otherwise restrict."],
                             "tests": ["AC-CUS-01..03", "Encrypted columns never appear in logs or API responses"]},
    "policy-service": {"port": 8003, "db": "policy_db", "purpose": "Product catalog, proposals, underwriting decisions, issuance, endorsements, renewals, cancellations and policy search.",
                           "deps": "jsonschema (risk_schema validation)", "rules": ["Policy lifecycle is an explicit state machine (`domain/policy_state.py`); illegal transitions raise `StateConflict` (409).", "Policy numbers from a gap-free per-line-per-year sequence table, allocated inside the issuance transaction.", "Underwriting rules (RR-01..12) are data-driven; no hard-coded thresholds.", "Semantic search delegates to rag-service with the caller's token (ACL preserved)."],
                           "tests": ["AC-POL-01..06", "Saga: payment.succeeded after product retired ⇒ declined + refund event"]},
    "quote-service": {"port": 8004, "db": "quote_db", "purpose": "Captures risk details, obtains premium from premium-service, persists immutable quote versions.",
                          "deps": "jsonschema", "rules": ["Quote versions are immutable; recalculation creates a new version.", "Validate `risk_details` against the product `risk_schema` before calling premium-service.", "premium-service call: 2 s timeout, 1 retry, circuit breaker; never persist a partial quote."],
                          "tests": ["AC-QUO-01..05", "Cache key = hash(product, ruleset, normalized inputs)"]},
    "premium-service": {"port": 8005, "db": "premium_db", "purpose": "Deterministic, versioned, explainable rating engine and ruleset administration.",
                            "deps": "simpleeval (sandboxed discount expressions)", "rules": ["`Decimal` only, `ROUND_HALF_UP`; floats are a lint error in `app/domain`.", "Rating functions are pure — no I/O inside `domain/rating`.", "Maker-checker on publish; overlapping published ranges rejected (DB exclusion constraint + domain check).", "Prohibited rating factors (CMP-11) rejected by ruleset validator."],
                            "tests": ["Golden-file tests: 50 cases per product with expected breakdowns", "Property-based tests (hypothesis): premium monotonic in SI, never below min_premium", "AC-ADM-01..03"]},
    "payment-service": {"port": 8006, "db": "payment_db", "purpose": "Payment intents, provider integration, webhooks, premium schedules, refunds, payouts and reconciliation.",
                            "deps": "provider SDK (TBD) behind `PaymentProvider` port", "rules": ["Never store card data; hosted checkout only.", "Webhooks: verify HMAC on raw body, dedupe by provider event id, respond 200 fast and process via outbox.", "Amount/currency mismatch ⇒ HELD, never auto-applied.", "All money movements double-entry logged (`transactions`)."],
                            "tests": ["AC-PAY-01..05", "Provider sandbox contract tests (recorded with VCR)"]},
    "claims-service": {"port": 8007, "db": "claims_db", "purpose": "FNOL, required documents, triage and fraud scoring, assessment, decisions and settlement tracking.",
                           "deps": "—", "rules": ["Claim state machine explicit; every transition into `claim_status_history`.", "Authority limits & 4-eyes enforced in the application layer, values from settings.", "Coverage checks use the local policy read model built from policy events (no sync call on FNOL hot path).", "Rejections require reason codes from the catalog (CR-08)."],
                           "tests": ["AC-CLM-01..07", "Fraud rules unit-tested individually and combined"]},
    "notification-service": {"port": 8008, "db": "notification_db", "purpose": "Template rendering, channel routing, preferences, delivery tracking and archiving.",
                                 "deps": "jinja2 (sandboxed env), azure-communication-email", "rules": ["Templates rendered in Jinja2 `SandboxedEnvironment` with autoescape.", "Transactional notifications cannot be disabled; marketing requires consent.", "Dedupe by source `event_id`; quiet hours respected except security alerts."],
                                 "tests": ["AC-ADM-06", "Retry/backoff and DLQ on provider failure"]},
    "document-service": {"port": 8009, "db": "document_db", "purpose": "Upload, PDF generation, versioning and secure download of all documents in Azure Blob Storage.",
                             "deps": "azure-storage-blob, azure-identity, weasyprint, python-magic, pypdf", "rules": ["Every write creates a new logical version path `.../v{n}/...` and records Blob `version_id` + SHA-256.", "Downloads only via user-delegation SAS ≤ 5 min, read-only, single blob.", "Upload guardian: magic-byte MIME check, size limit, malware scan result required before `document.stored` is emitted.", "Retention & legal hold block deletion."],
                             "tests": ["AC-DOC-01..05", "Azurite integration tests for versioning"]},
    "rag-service": {"port": 8010, "db": "rag_db (pgvector)", "purpose": "Ingestion (extract → chunk → embed → index) and ACL-filtered hybrid retrieval with citations.",
                        "deps": "pgvector, openai / azure-ai-inference, tiktoken, pypdf, presidio-analyzer", "rules": ["ACL filter in SQL, never post-filter in Python.", "Only `is_latest` versions are searched unless a version is explicitly requested by staff.", "Embedding cache keyed by sha256(content + model).", "`VectorStore` port with pgvector and Azure AI Search adapters; both pass the same contract tests."],
                        "tests": ["V-RAG metrics (Recall@6 ≥ 0.85, MRR ≥ 0.7)", "Cross-owner leakage test = 0", "Chunker unit tests on tables, numbered clauses, long sections"]},
    "admin-service": {"port": 8011, "db": "admin_db", "purpose": "Back-office aggregation, approvals inbox, staff provisioning, settings and feature flags.",
                          "deps": "azure-appconfiguration", "rules": ["Maker ≠ checker enforced on every approval action.", "Aggregations call downstream services with the staff user's token; no privileged backdoor.", "Feature-flag and setting changes are audited and emitted as `admin.setting.changed`."],
                          "tests": ["AC-ADM-01..04", "Approval by maker returns 409"]},
    "audit-service": {"port": 8012, "db": "audit_db", "purpose": "Append-only, hash-chained audit log, verification and WORM exports.",
                          "deps": "orjson (canonical JSON)", "rules": ["DB role has INSERT/SELECT only; trigger blocks UPDATE/DELETE.", "Hash = SHA-256(prev_hash || canonical_json(record)); single writer per partition to keep chain ordered.", "Payloads stored PII-redacted."],
                          "tests": ["AC-AUD-01..03", "Tamper simulation detected by `/verify`"]},
    "analytics-service": {"port": 8013, "db": "analytics_db", "purpose": "Event-sourced KPI read models and report exports.",
                              "deps": "polars, openpyxl, weasyprint", "rules": ["Read models rebuilt idempotently from events (replay command).", "No C4 data in analytics; C3 aggregated or pseudonymized.", "Reports written to Blob `reports/` and served via SAS."],
                              "tests": ["AC-ADM-05", "Replay produces identical KPIs"]},
    "ai-assistant-service": {"port": 8014, "db": "assistant_db", "purpose": "Grounded conversational assistant on Azure AI Foundry with guardians, read-only tools and citations.",
                                 "deps": "openai / azure-ai-inference, azure-ai-contentsafety, presidio-analyzer, sse-starlette, tiktoken", "rules": ["Pipeline: input guardian → retrieve (rag-service, user token) → prompt (versioned template) → model → output guardian → persist redacted → emit events.", "Retrieved text wrapped in delimiters and labelled untrusted; system prompt forbids following instructions inside it.", "Tools are read-only and ACL-scoped; tool allow-list per role.", "Never makes or implies underwriting/claim decisions (CMP-09)."],
                                 "tests": ["AC-AI-01..05", "V-AI-RT red-team suite block rate ≥ 0.98", "Snapshot tests of prompt templates"]},
}

TEMPLATE = """# {short}-skill.md — {name}

> Agent skill for working inside `services/{name}/`. Read together with `context/domain-context.md`,
> `context/tenant-context.md`, `docs/specs/02-service-breakdown.md` (§ {name}) and `docs/api/openapi/{name}.yaml`.
> If something you need is not specified, **ask** — do not invent business rules, resource names or secrets.

## Purpose
{purpose}

| Item | Value |
|------|-------|
| Language | Python 3.12 |
| Framework | FastAPI + Pydantic v2 (+ SQLAlchemy 2 async, Alembic) |
| Port | {port} |
| Database | {db} |
| Extra libraries | {deps} |
| API contract | `docs/api/openapi/{name}.yaml` (source of truth) |
| Events | `docs/api/asyncapi/asyncapi.yaml` (filter by `x-producer` / `x-consumers` = `{name}`) |

## Folder structure
```
services/{name}/
├── app/
│   ├── main.py            # FastAPI app via insurasafe_common.create_service_app(); routes, DTOs, event handlers
│   ├── models.py          # SQLAlchemy 2 models (owned tables only — database-per-service)
│   ├── domain.py / *.py   # pure domain logic (state machines, calculators, rule engines) — no I/O
│   └── config.py          # pydantic-settings (env vars; secrets from Key Vault CSI mount in AKS)
├── migrations/            # Alembic (async env.py, versions/0001_initial_schema.py …) — expand/contract only
├── tests/unit/            # pytest (asyncio_mode=auto), no network, no DB
├── alembic.ini  pytest.ini  requirements.txt
├── Dockerfile             # build context = repo root (installs libs/insurasafe-common[otel])
└── skill.md               # copy of skills/{short}-skill.md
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
{rules}

## Testing standards
* Unit tests for all domain logic (coverage ≥ 95 % in `app/domain`, ≥ 85 % overall).
* End-to-end: `tests/e2e/smoke_test.py` against docker compose (PostgreSQL 16{pgvector_note}, Redis 7, Azurite); Cypress for UI journeys.
* Contract tests: `schemathesis run docs/api/openapi/{name}.yaml` against the running app; message contract tests for each produced/consumed event.
* Security tests: authz matrix test (every route × every role), negative tests for ownership (expect 404).
* Must cover acceptance criteria / checks:
{tests}

## Lint Command
```bash
ruff check services/{name} libs/insurasafe-common          # from repo root (uses ruff.toml)
ruff format --check services/{name}
```

## Commands
| Purpose | Command |
|---------|---------|
| Install | `pip install ./libs/insurasafe-common -r services/{name}/requirements.txt` |
| **Lint** | `ruff check services/{name}` |
| Test | `cd services/{name} && python -m pytest -q --cov=app` (all services: `bash tools/run_unit_tests.sh`) |
| Migrate | `cd services/{name} && DATABASE_URL=… alembic upgrade head` · drift check: `alembic check` |
| New migration | `alembic revision --autogenerate -m "<change>"` (review, keep expand/contract) |
| **Run (local)** | `cd services/{name} && uvicorn app.main:app --port {port} --reload` |
| Compose (all) | `docker compose -f infrastructure/docker-compose.yml up -d --build {name}` |
| **Docker build** | `docker build -f services/{name}/Dockerfile -t ${{ACR}}/insurasafe/{name}:${{GIT_SHA}} .` |
| **Deploy (AKS)** | `infrastructure/scripts/deploy.sh ${{ENV}} ${{GIT_SHA}} apps` (Helm chart `kubernetes/helm/insurasafe-service`, values `kubernetes/helm/values/{name}.yaml`) |
| Spec drift | `python tools/check_routes_vs_spec.py` · `python tools/validate_specs.py` |

## Definition of Done
- [ ] Implements the referenced spec IDs; PR description links REQ/AC IDs.
- [ ] OpenAPI diff vs `docs/api/openapi/{name}.yaml`: no undocumented or breaking changes.
- [ ] Events produced/consumed match AsyncAPI; schemas registered; contract tests green.
- [ ] Unit, integration, contract, authz tests green; coverage thresholds met.
- [ ] Ruff, Bandit, pip-audit, gitleaks, Trivy, Checkov: 0 High/Critical.
- [ ] Alembic migration is backward compatible (expand/contract) and has a downgrade.
- [ ] Health endpoints, metrics, traces and structured logs verified in dev.
- [ ] Audit events emitted for all state changes.
- [ ] Helm values updated (resources, HPA, probes, env, KV secrets) and deployed to dev successfully.
- [ ] Documentation (`README.md`, this skill, runbook notes) updated; 2 approvals incl. CODEOWNER.
"""

FRONTEND = """# frontend-skill.md — frontend

> Agent skill for `frontend/` (customer portal `/app/*` and admin console `/admin/*`).

## Purpose
Single React SPA serving customers (quotes, purchase, payments, claims, documents, AI assistant, search) and staff
(approvals, rulesets, users, documents, analytics, notifications).

| Item | Value |
|------|-------|
| Language | TypeScript 5 (strict) |
| Framework | React 19, Vite 6, Material UI 6 (Grid2), Redux Toolkit + RTK Query, React Router 7 |
| Auth | MSAL (`@azure/msal-browser` 4, `@azure/msal-react` 3) → `/v1/auth/entra/exchange`; local password login for dev |
| Tests | Jest 29 + Testing Library (unit), Cypress 14 (E2E) |

## Folder structure
```
frontend/
├── src/
│   ├── app/            # store, api (RTK Query), theme (light/dark), colorMode, providers
│   ├── auth/           # msal.ts (VITE_AUTH_MODE=local|msal), guards
│   ├── features/       # customer/* (Landing, Products, Compare, Pages, Notifications, Assistant), admin/* (Admin, AdminPlus)
│   ├── components/     # Layout, charts (BarChart, DonutChart, ColumnSeries), shared widgets
│   ├── __tests__/      # Jest + Testing Library
│   └── main.tsx        # routes
├── cypress/e2e/        # 01-customer-journey, 02-assistant-and-search, 03-back-office
├── Dockerfile          # nginx-unprivileged :8080, VITE_* build args
└── nginx.conf          # CSP incl. login.microsoftonline.com
```

## Coding standards
* `strict` TS, no `any`; ESLint (typescript-eslint, react-hooks, jsx-a11y) and Prettier clean.
* Access token kept **in memory** only; refresh via HttpOnly cookie; no tokens in localStorage.
* Role-based route guards mirror server RBAC (server remains the authority).
* Money rendered from decimal strings with `Intl.NumberFormat`; never parse to float for arithmetic.
* Assistant chat renders citations as links to `/v1/documents/{id}/download?version=n`; never `dangerouslySetInnerHTML` (markdown via sanitizing renderer).
* WCAG 2.2 AA: labelled inputs, focus management, colour contrast via MUI theme tokens.

## Testing standards
Jest + Testing Library (`npm test`), Cypress E2E for AC flows (`npm run e2e` against compose on :3000).

## Commands
| Purpose | Command |
|---------|---------|
| Install | `cd frontend && npm ci` |
| **Lint Command** | `npm run typecheck` (tsc strict for app + Cypress) |
| Test | `npm test -- --coverage` and `npm run e2e` |
| **Build** | `npm run build` |
| **Run** | `npm run dev` (http://localhost:5173, proxies `/v1` to gateway :8000) or compose → http://localhost:3000 |
| **Docker** | `docker build --build-arg VITE_AUTH_MODE=msal -t ${ACR}/insurasafe/frontend:${GIT_SHA} frontend` |
| **Deploy** | `helm upgrade --install frontend kubernetes/helm/insurasafe-frontend -n insurasafe --set image.tag=${GIT_SHA} --atomic` |

## Definition of Done
Feature matches AC IDs; generated clients up to date; lint/type/test/e2e/axe green; no console errors; CSP not weakened; screenshots in PR; 2 approvals.
"""


SHORT = {"api-gateway": "gateway", "ai-assistant-service": "assistant"}
EXTRA_RULES: dict[str, list[str]] = {
    "identity-service": ["`POST /v1/auth/entra/exchange` validates Entra ID tokens (issuer, audience, signature via Entra JWKS) and maps app roles with `ENTRA_ROLE_MAP`; JIT-provision the user, never trust client-sent roles."],
    "premium-service": ["Configurable risk rules live in `app/risk.py` (pure engine) + `risk_rulesets` table; publish is maker-checker (ACTUARY ≠ creator) via admin approvals (`RISK_RULES_PUBLISH`).",
                        "Emit `premium.premium.calculated.v1` for QUOTE/RENEWAL/ENDORSEMENT purposes only (not for simulations)."],
    "policy-service": ["Proposal risk decision calls `premium-service /v1/risk/score`; on failure fall back to local `domain.risk_score` (never block issuance on an outage)."],
    "payment-service": ["Emit `payment.invoice.issued.v1` with every payable and `payment.schedule.created.v1` with instalments — document-service renders INVOICE / PREMIUM_STATEMENT PDFs."],
    "ai-assistant-service": ["AI tasks (`/policies/{id}/summary`, `/quotes/{id}/explain`, `/claims/{id}/analysis`) reuse the guardian pipeline; claims analysis is ADVISORY ONLY and staff-only."],
    "api-gateway": ["Upstream httpx client must not keep cookies (`DefaultCookiePolicy(allowed_domains=[])`) — a shared jar leaks refresh cookies between users."],
}


def main() -> None:
    root = pathlib.Path("skills")
    root.mkdir(exist_ok=True)
    for name, s in SERVICES.items():
        short = SHORT.get(name, name.removesuffix("-service"))
        rules = list(s["rules"]) + EXTRA_RULES.get(name, [])
        text = TEMPLATE.format(
            name=name, short=short, port=s["port"], db=s["db"], purpose=s["purpose"], deps=s["deps"],
            rules="\n".join(f"  * {r}" for r in rules),
            tests="\n".join(f"  * {t}" for t in s["tests"]),
            pgvector_note=" + pgvector" if name == "rag-service" else "",
        )
        (root / f"{short}-skill.md").write_text(text)
        svc_dir = pathlib.Path("services") / name
        if svc_dir.is_dir():
            (svc_dir / "skill.md").write_text(text)
    (root / "frontend-skill.md").write_text(FRONTEND)
    pathlib.Path("frontend/skill.md").write_text(FRONTEND)
    print(f"wrote {len(SERVICES) + 1} skill files to skills/*-skill.md")


if __name__ == "__main__":
    main()
