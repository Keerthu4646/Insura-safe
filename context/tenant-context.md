# tenant-context.md — InsuraSafe Environment & Tenant Context

> Single source for environment configuration. Agents and pipelines read names from here; **values marked `TBD` must be
> supplied by the platform owner — do not guess them** (see [Open Questions](#open-questions)). Secrets are never written
> here: only the Key Vault **secret names**.

## 1. Tenant

| Key | Value |
|-----|-------|
| Application name | `insura-safe` (display: **InsuraSafe**) |
| Default tenant id | `default` |
| Brand / legal entity name | TBD |
| Jurisdiction & regulator | TBD |
| Currency / locale / timezone | TBD / TBD / TBD |
| Public domain(s) | TBD (`app.<domain>`, `admin.<domain>`, `api.<domain>`) |

## 2. Azure resources (naming: `<type>-insurasafe-<env>[-<suffix>]`, provisioned by `terraform/` or `infrastructure/bicep/`)

| Resource | Name pattern | dev | test | prod |
|----------|--------------|-----|------|------|
| Subscription | — | TBD | TBD | TBD |
| Region (primary / DR) | — | TBD | TBD | TBD / TBD |
| Resource group | `rg-insurasafe-<env>` | | | |
| AKS | `aks-insurasafe-<env>` | 1 pool | 2 nodes | system + user pools, 3 AZ |
| Container registry | `acrinsurasafe<env>` (alnum) | | | |
| PostgreSQL Flexible Server | `psql-insurasafe-<env>` (pgvector extension allow-listed) | | | |
| Azure Cache for Redis | `redis-insurasafe-<env>` | | | |
| Service Bus namespace (default bus) | `sb-insurasafe-<env>-<suffix>` | Standard | Standard | Premium |
| Event Hubs namespace (Kafka option) | `evh-insurasafe-<env>-<suffix>` | off | off | `event_driver=kafka` |
| API Management | `apim-insurasafe-<env>-<suffix>` | Developer | Developer | Premium |
| Azure Monitor workspace + Managed Grafana | `amw-insurasafe-<env>` / `graf-<env>-<suffix>` | | | |
| Storage account (documents) | `stinsurasafe<env>` | | | |
| Key Vault | `kv-insurasafe-<env>` | | | |
| App Configuration | `appcs-insurasafe-<env>` | | | |
| Log Analytics workspace | `log-insurasafe-<env>` | | | |
| Application Insights | `appi-insurasafe-<env>` | | | |
| Front Door + WAF | `afd-insurasafe` (shared) | | | |
| Azure AI Foundry hub / project | `aih-insurasafe` / `aip-insurasafe-<env>` | | | |
| Azure AI Content Safety | `cs-insurasafe-<env>` | | | |
| Azure AI Search (optional) | `srch-insurasafe-<env>` | off | off | flag |
| Communication Services (email/SMS) | `acs-insurasafe-<env>` | | | |
| Managed identities | `id-<service>-<env>` (one per service, Workload Identity federated) | | | |
| Terraform state | `stinsurasafetfstate` / container `tfstate` | | | |

## 3. Environment variables (all services)

| Variable | Example | Source |
|----------|---------|--------|
| `APP_NAME` | `policy-service` | Helm values |
| `APP_ENV` | `dev` \| `test` \| `prod` | Helm values |
| `TENANT_ID` | `default` | Helm values |
| `LOG_LEVEL` | `INFO` | ConfigMap |
| `PORT` | `8003` | Helm values |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Key Vault `<svc>-database-url` |
| `REDIS_URL` | `rediss://...:6380/0` | Key Vault `redis-url` |
| `EVENT_BUS_DRIVER` | `servicebus` \| `kafka` | ConfigMap |
| `SERVICEBUS_FQDN` | `sb-insurasafe-dev.servicebus.windows.net` | ConfigMap (auth via managed identity) |
| `KAFKA_BOOTSTRAP` | `...:9093` | ConfigMap (only if kafka) |
| `JWT_ISSUER` | `https://api.<domain>/identity` | ConfigMap |
| `JWT_AUDIENCE` | `insurasafe-api` | ConfigMap |
| `JWKS_URL` | `http://identity-service:8001/.well-known/jwks.json` | ConfigMap |
| `OTEL_EXPORTER_OTLP_ENDPOINT` / `APPLICATIONINSIGHTS_CONNECTION_STRING` | — | Key Vault `appinsights-connection-string` |
| `APP_CONFIG_ENDPOINT` | `https://appcs-insurasafe-dev.azconfig.io` | ConfigMap |
| `FIELD_ENCRYPTION_KEY_ID` | Key Vault key URI | ConfigMap |
| `CORS_ALLOWED_ORIGINS` | `https://app.<domain>,https://admin.<domain>` | ConfigMap |

Service-specific:

| Service | Variables |
|---------|-----------|
| api-gateway | `ROUTES_FILE`, `RATE_LIMIT_ANON_RPM=100`, `RATE_LIMIT_USER_RPM=600`, `MAX_BODY_MB=10` |
| identity | `ACCESS_TOKEN_TTL_MIN=15`, `REFRESH_TOKEN_TTL_DAYS=7`, `LOCKOUT_THRESHOLD=5`, `LOCKOUT_MINUTES=15`, `PASSWORD_MIN_LENGTH=12`, `ENTRA_TENANT_ID` (flag) |
| document | `STORAGE_ACCOUNT_URL`, `SAS_TTL_SECONDS=300`, `MAX_UPLOAD_MB=25`, `ALLOWED_MIME=application/pdf,image/jpeg,image/png,image/heic` |
| payment | `PAYMENT_PROVIDER` (TBD), KV `payment-provider-key`, `payment-webhook-secret` |
| notification | `ACS_ENDPOINT`, `EMAIL_FROM` (TBD), `SMS_SENDER_ID` (TBD) |
| rag | `VECTOR_STORE=pgvector` \| `azure_ai_search`, `CHUNK_TOKENS=512`, `CHUNK_OVERLAP=64`, `TOP_K=6`, `AZURE_SEARCH_ENDPOINT` (flag) |
| ai-assistant | see §6 |

## 4. Feature flags (Azure App Configuration, label = env)

| Flag | Default dev / prod | Purpose |
|------|--------------------|---------|
| `FF_AI_ASSISTANT` | on / on | Enable chat UI & API |
| `FF_AI_TOOL_CALLING` | on / off | Agent tools (read-only) in assistant |
| `FF_AZURE_AI_SEARCH` | off / off | Use Azure AI Search instead of pgvector |
| `FF_DOC_INTELLIGENCE_OCR` | off / off | OCR of scanned uploads for RAG |
| `FF_SEMANTIC_POLICY_SEARCH` | on / on | Semantic mode in `/v1/policies/search` |
| `FF_AUTO_UNDERWRITING` | on / on | Auto-approve band |
| `FF_FAST_TRACK_CLAIMS` | on / off | Auto-route low-risk claims |
| `FF_AGENT_PORTAL` | off / off | Agent role & flows |
| `FF_ENTRA_STAFF_SSO` | off / TBD | Staff SSO via Entra ID |
| `FF_INSTALMENTS` | on / on | Non-annual payment plans |
| `FF_KAFKA_BUS` | off / off | Kafka adapter |

## 5. Blob containers

Storage account `stinsurasafe<env>`; versioning ON, soft delete 30 d, change feed ON, public access disabled,
Defender for Storage malware scanning ON, private endpoint only.

| Container | Writer | Readers (via SAS from document/analytics/audit service) | Immutability |
|-----------|--------|-------------------------------------------------------|--------------|
| `policies` | document-service | owner, staff | — (legal hold per blob) |
| `quotes` | document-service | owner, staff | — |
| `claims` | document-service | owner, claims staff | — |
| `reports` | analytics-service | ANALYST, FINANCE, COMPLIANCE | — |
| `notifications` | notification-service (via document-service API) | SUPPORT | — |
| `generated-documents` | document-service | owner, staff | — |
| `audit-files` | audit-service | AUDITOR | Time-based retention 7 y (locked in prod) |

## 6. AI settings (Azure AI Foundry)

| Key | Value |
|-----|-------|
| `AI_FOUNDRY_ENDPOINT` | TBD (`https://<project>.services.ai.azure.com/...` or Azure OpenAI endpoint) |
| Auth | Managed identity (`Cognitive Services OpenAI User` role); API key only as dev fallback in Key Vault `ai-foundry-key` |
| `AI_CHAT_DEPLOYMENT` | TBD — chat model deployment name (a small, low-cost GPT model for the free/credit tier) |
| `AI_CHAT_API_VERSION` | TBD |
| `AI_EMBEDDING_DEPLOYMENT` | TBD — embedding model deployment name |
| `AI_EMBEDDING_DIMENSIONS` | TBD (must match pgvector column; e.g. 1536 for small OpenAI embedding models) |
| `AI_TEMPERATURE` | 0.2 |
| `AI_MAX_OUTPUT_TOKENS` | 800 |
| `AI_CONTEXT_TOKEN_BUDGET` | 3000 |
| `AI_USER_DAILY_TOKEN_BUDGET` | 50 000 |
| `AI_GLOBAL_TPM_LIMIT` | TBD (from deployment quota) |
| `AI_CONTENT_SAFETY_ENDPOINT` | TBD |
| `AI_PROMPT_SHIELDS` | on |
| `AI_PROMPT_VERSION` | `assistant-v1` (prompts in `services/ai-assistant-service/app/prompts/`) |
| `AI_CONVERSATION_TTL_HOURS` | 24 |

## 7. Key Vault secret names (as created by Terraform and mapped in `kubernetes/helm/values/*.yaml`)

`identity|customer|quote|premium|policy|claims|payment|document|notification|rag|assistant|analytics|audit|admin-database-url`,
`redis-url`, `appinsights-connection-string`, `field-encryption-key`, `payment-webhook-secret`, `acs-smtp-username`,
`acs-smtp-password`, `kafka-sasl-connection-string` (Kafka option only), `postgres-admin-password`; key `jwt-signing` (RSA 3072, rotated).
No Service Bus / OpenAI / Storage keys exist: those use Workload Identity (local auth disabled).

## 8. Tenant settings (admin-service `GET/PUT /v1/admin/settings`, ETag-protected)

| Key | Default | Meaning |
|-----|---------|---------|
| `currency` | `INR` | display & calculation currency (env `CURRENCY`) |
| `free_look_days` | 30 | CMP-03 / BC-08 |
| `grace_days` | 30 | CMP-04 / BC-09 |
| `quote_validity_days` | 30 | BC-01 |
| `uw_approve_below` / `uw_decline_from` | 40 / 70 | informational mirror of the published risk ruleset bands |
| `claims_adjuster_limit` / `claims_manager_limit` | 200000 / 2000000 | BC-06 authority limits |

## 9. Database connections

One PostgreSQL 16 Flexible Server, **one database per service** (no cross-database joins; services talk via API/events):

| Service | Database | Extensions |
|---------|----------|-----------|
| identity / customer / quote / premium / policy / claims / payment | `identity_db` … `payment_db` | pgcrypto, citext |
| document / notification / admin / analytics / assistant | `document_db`, `notification_db`, `admin_db`, `analytics_db`, `assistant_db` | — |
| rag | `rag_db` | **vector** (HNSW index, 384-d local / 1536-d Azure OpenAI), pg_trgm |
| audit | `audit_db` | append-only trigger |

URL format `postgresql+asyncpg://<user>:<pwd>@<server>.postgres.database.azure.com:5432/<db>?ssl=require` (from Key Vault).
Schema is owned by Alembic (`services/<svc>/migrations`, `RUN_MIGRATIONS=true` locally, Helm pre-upgrade Job in AKS,
`AUTO_CREATE_SCHEMA=false`). Pool: SQLAlchemy async, `pool_size=10`, `max_overflow=10`, `pool_pre_ping`.
**Azure SQL** is supported as an infrastructure option (`database_engine = "azuresql"`) for OLTP-only estates; the RAG
store must then move to Azure AI Search — see `docs/AZURE-SQL-OPTION.md`.

## 10. Messaging, telemetry and sign-in settings

| Setting | Values | Notes |
|---------|--------|-------|
| `EVENT_BUS_DRIVER` | `redis` (local) · `servicebus` (default Azure) · `kafka` | same topics everywhere: one per domain |
| `SERVICEBUS_FQDN` | `sb-…servicebus.windows.net` | Workload Identity, no keys |
| `KAFKA_BOOTSTRAP` / `KAFKA_SASL_CONNECTION_STRING` | `evh-…servicebus.windows.net:9093` / KV secret | Event Hubs Kafka endpoint, SASL PLAIN |
| `METRICS_ENABLED` | `true` | Prometheus `/metrics` scraped by ServiceMonitor |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | KV secret | OpenTelemetry → Azure Monitor |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | e.g. `http://otel-collector:4317` | alternative OTLP exporter |
| `ENTRA_ENABLED`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_ROLE_MAP` | identity-service | MSAL token exchange; app roles `InsuraSafe.*` → platform roles |
| `PUBLIC_BASE_URL` | `https://api.<domain>` | absolute `jwks_uri` for APIM `validate-jwt` |
| `VITE_AUTH_MODE`, `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_AUTHORITY`, `VITE_LOCAL_LOGIN` | frontend build args | `msal` in Azure, `local` for compose |

## Open questions

1. Azure **subscription IDs**, **primary/DR regions**, and data-residency constraints?
2. Is "Azure AI Foundry free tier" meaning a **free Azure account with credits** or an existing subscription? Which
   **chat and embedding models** are deployed/available in your region, and their deployment names and TPM quotas?
3. pgvector (default, lowest cost) acceptable for release 1, or must Azure AI Search be used from day 1?
4. **Payment provider** (Razorpay, Stripe, PayU, Adyen, other)?
5. Email/SMS: Azure Communication Services acceptable? Sender domain and SMS sender ID?
6. **Domains** for app/admin/api, and TLS certificate source (Front Door managed vs own)?
7. CI/CD: Azure DevOps **and** GitHub Actions both required, or one primary? GitHub org/repo name for the push step?
8. Service Bus vs Kafka: Service Bus as primary acceptable (Kafka adapter kept)?
9. Staff identity: federate with your Microsoft Entra ID tenant (tenant ID)?
10. Budget ceiling per environment (to size AKS/Postgres SKUs)?
