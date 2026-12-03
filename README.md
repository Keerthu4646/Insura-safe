# InsuraSafe (`insura-safe`)

Cloud-native, event-driven **Insurance Management Platform** on Azure — 15 Python/FastAPI microservices, a React 19 +
TypeScript + MUI frontend with MSAL sign-in, a RAG-grounded AI assistant on Azure AI Foundry — built with Spec-Driven
Development, Context Engineering, Agent Skills and Harness Engineering, and shipped with Terraform/Bicep, Helm, AKS
manifests, Azure DevOps and GitHub Actions pipelines.

## Delivery phases

| Phase | Content | Status |
|-------|---------|--------|
| 1 — Specs | Architecture, services, events, OpenAPI, data models, RAG, harness, acceptance criteria, context, skills | ✅ |
| 2 — Runnable local app | 15 services + shared lib, frontend, 19-product catalog + RAG corpus, docker compose, Windows runner, E2E smoke | ✅ |
| **3 — Production release** | Risk rules, Compare Plans, invoices & premium statements, AI tasks, MSAL, Kafka driver, Alembic + SQL + seed + sample data, Prometheus/OTel, Grafana dashboards, Helm/K8s, Terraform + Bicep (AKS, PostgreSQL, Blob, AI Foundry, Key Vault, APIM, Monitor), CI/CD (10 stages), enhanced React 19 frontend with Jest + Cypress | ✅ **this package** |

## Quick start (Windows PowerShell)

```powershell
cd insura-safe
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\run.ps1 up          # then open http://localhost:3000  (customer@insurasafe.local / InsuraSafe@2026)
.\run.ps1 test        # 70 end-to-end checks through the gateway
```
Full guide: **[RUN-ON-WINDOWS.md](RUN-ON-WINDOWS.md)**. macOS/Linux: copy `infrastructure/.env.example` to
`infrastructure/.env`, then `docker compose -f infrastructure/docker-compose.yml --env-file infrastructure/.env up -d --build`.
Azure: **[docs/DEPLOY-TO-AZURE.md](docs/DEPLOY-TO-AZURE.md)**. Git & GitHub: **[docs/GIT-AND-GITHUB.md](docs/GIT-AND-GITHUB.md)**.

## Services

| Port | Service | Owns | Highlights |
|------|---------|------|-----------|
| 8000 | api-gateway | — | routing, JWT, rate limits, correlation IDs |
| 8001 | identity-service | identity_db | register/login, MFA, RS256/JWKS, **MSAL/Entra exchange** |
| 8002 | customer-service | customer_db | profile, KYC, nominees, consents (AES-GCM fields) |
| 8003 | policy-service | policy_db | 19 products, proposals, underwriting, issuance, endorsements, renewals |
| 8004 | quote-service | quote_db | immutable quote versions, recalculation, acceptance |
| 8005 | premium-service | premium_db | rating rulesets, **configurable risk rules** (maker-checker) |
| 8006 | payment-service | payment_db | checkout, webhooks, **invoices**, instalments, refunds, payouts |
| 8007 | claims-service | claims_db | FNOL, documents, triage/fraud, authority limits, settlement |
| 8008 | notification-service | notification_db | e-mail/SMS/in-app templates, preferences |
| 8009 | document-service | document_db | versioned PDFs in 7 Blob containers (incl. **invoice, premium statement**) |
| 8010 | rag-service | rag_db (pgvector) | Upload → Chunk → Embed → Index → Search → Citation |
| 8011 | admin-service | admin_db | approvals (four-eyes), settings, users |
| 8012 | audit-service | audit_db | append-only, hash-chained audit log |
| 8013 | analytics-service | analytics_db | KPIs, reports |
| 8014 | ai-assistant-service | assistant_db | assistant, **policy summary, premium explanation, claims analysis** |

## ZIP package structure

```
insura-safe/
├── README.md  RUN-ON-WINDOWS.md  run.ps1  ruff.toml  .gitignore
├── .github/                      # workflows: ci.yml, cd.yml, infra.yml, security.yml · CODEOWNERS · dependabot.yml
├── pipelines/azure-devops/       # azure-pipelines.yml (10 stages) + templates/
├── context/                      # domain-context.md, tenant-context.md, policy-catalog.md
├── skills/                       # identity-skill.md … assistant-skill.md, gateway-skill.md, frontend-skill.md
├── harness/                      # guardians, verification, governance, release gates (YAML)
├── docs/
│   ├── specs/                    # 00–08 specifications (+ §11 release-2 design, OWASP Top 10)
│   ├── api/openapi/              # 15 service specs + public-api.yaml (APIM import)
│   ├── api/asyncapi/             # AsyncAPI 3.0 event catalog (65 events)
│   ├── adr/  DEPLOY-TO-AZURE.md  GIT-AND-GITHUB.md  AZURE-SQL-OPTION.md  IMPLEMENTATION-NOTES.md
├── libs/insurasafe-common/       # shared platform library (auth, events: Redis/Service Bus/Kafka, outbox, blob, metrics/OTel)
├── services/<15 services>/       # app/, migrations/ (Alembic), tests/unit/, Dockerfile, requirements.txt, skill.md
├── frontend/                     # React 19 + MUI + RTK Query + MSAL · Jest (__tests__) · Cypress (cypress/e2e) · Dockerfile · nginx.conf
├── database/                     # sql/ (create DBs + schema snapshots) · seed/ (products, rulesets, templates) · README
├── infrastructure/
│   ├── docker-compose.yml  .env.example  db/
│   ├── bicep/                    # main.bicep + modules/ + parameters/
│   └── scripts/                  # deploy.sh, deploy.ps1, build-push.sh
├── terraform/                    # AKS, ACR, PostgreSQL, Redis, Service Bus/Event Hubs, Storage, Key Vault, AI Foundry,
│                                 # APIM (+ apim-policies/), Monitor/Grafana, identities, private endpoints, envs/
├── kubernetes/
│   ├── helm/insurasafe-service/  helm/insurasafe-frontend/  helm/values/   # charts + per-service/env values
│   ├── manifests/                # 00-namespace.yaml + rendered dev/ and prod/ manifests
│   └── observability/            # kube-prometheus-stack values, alerts, Grafana dashboards (+ ConfigMaps)
├── tests/e2e/smoke_test.py       # 70 end-to-end checks
├── tests/perf/smoke.js           # k6 performance smoke
└── tools/                        # spec generators/validators, merge_openapi, route drift check, sample data, manifest renderer
```

## Start here
1. `docs/specs/00-index.md` — requirement catalogue, traceability, approval gate.
2. `docs/specs/01-architecture-spec.md` — diagrams, security model, §11 release-2 design.
3. `context/*.md` — domain rules (risk categories, business constraints, audit requirements) and tenant settings.
4. `skills/<service>-skill.md` — how to work inside a service (lint command, tests, run, deploy).

## Regenerate & validate
```bash
pip install pyyaml openapi-spec-validator
python tools/gen_openapi.py && python tools/gen_asyncapi.py && python tools/gen_skills.py
python tools/merge_openapi.py        # public API for APIM
python tools/validate_specs.py       # spec gate
python tools/check_routes_vs_spec.py # implemented routes == documented routes
bash tools/run_unit_tests.sh         # Python unit tests, all services
```
