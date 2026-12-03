# 01 — Architecture Spec

## 1. Architectural style

* **Microservices**, one bounded context per service, **database-per-service** (no cross-service joins, no shared tables).
* **Synchronous** edge traffic (REST/JSON over HTTPS) via the API Gateway; **asynchronous** service-to-service
  collaboration via domain events (Azure Service Bus topics; Kafka-compatible adapter for Event Hubs/Kafka).
* **Transactional Outbox** on every producer, **Idempotent Inbox** on every consumer → exactly-once *effects*.
* **Sagas (choreography)** for long-running flows (Buy Policy, Claim Settlement); compensation events defined in
  [03-event-architecture](03-event-architecture.md).
* **CQRS-lite**: analytics-service builds read models from events; operational services stay normalized.
* **Cloud-native**: stateless containers on AKS, config via env + Azure App Configuration, secrets via Key Vault
  (CSI driver + Workload Identity), telemetry via OpenTelemetry → Azure Monitor / Application Insights.

## 2. High-level architecture diagram

```mermaid
flowchart LR
  subgraph Clients
    WEB[React SPA<br/>Customer Portal]
    ADM[React SPA<br/>Admin Console]
  end

  subgraph Edge["Azure Edge"]
    AFD[Azure Front Door + WAF]
  end

  subgraph AKS["AKS cluster (namespace: insurasafe)"]
    ING[NGINX Ingress / AGIC]
    GW[api-gateway<br/>JWT verify · rate-limit · routing · correlation-id]

    subgraph Core["Core domain services"]
      IDN[identity-service]
      CUS[customer-service]
      QUO[quote-service]
      PRM[premium-service]
      POL[policy-service]
      PAY[payment-service]
      CLM[claims-service]
    end

    subgraph Support["Supporting services"]
      DOC[document-service]
      NOT[notification-service]
      ADMS[admin-service]
      AUD[audit-service]
      ANA[analytics-service]
    end

    subgraph AI["AI services"]
      RAG[rag-service]
      AIA[ai-assistant-service]
    end
  end

  subgraph Data["Azure data plane"]
    PG[(PostgreSQL Flexible Server<br/>1 database per service<br/>+ pgvector)]
    RED[(Azure Cache for Redis)]
    SB{{Azure Service Bus<br/>topics + subscriptions}}
    BLOB[(Azure Blob Storage<br/>versioning ON)]
    SRCH[(Azure AI Search<br/>optional, flag-gated)]
  end

  subgraph Foundry["Azure AI Foundry"]
    CHAT[Chat model deployment]
    EMB[Embedding model deployment]
    SAFE[Azure AI Content Safety<br/>Prompt Shields]
  end

  KV[Azure Key Vault]
  MON[Azure Monitor · App Insights · Log Analytics]
  PSP[Payment provider TBD]
  MAIL[Email/SMS provider<br/>Azure Communication Services]

  WEB --> AFD
  ADM --> AFD
  AFD --> ING --> GW
  GW --> IDN & CUS & QUO & POL & PAY & CLM & DOC & ADMS & ANA & AIA & NOT
  QUO --> PRM
  AIA --> RAG
  AIA --> CHAT
  AIA --> SAFE
  RAG --> EMB
  RAG --> PG
  RAG -.flag.-> SRCH
  PAY --> PSP
  NOT --> MAIL
  DOC --> BLOB
  Core & Support & AI --> SB
  Core & Support & AI --> PG
  GW --> RED
  QUO --> RED
  AIA --> RED
  AKS -.CSI.-> KV
  AKS -.OTel.-> MON
```

## 3. Components

| Layer | Component | Notes |
|-------|-----------|-------|
| Edge | Azure Front Door Premium + WAF (OWASP CRS 3.2, bot protection) | TLS 1.2+, HSTS, geo-filter optional |
| Ingress | NGINX Ingress Controller (or AGIC) | mTLS to pods optional via service mesh (Phase 3) |
| Gateway | `api-gateway` (FastAPI + httpx) | JWT verification (JWKS cache), Redis token-bucket rate limiting, request size limits, correlation-id, routing table, response header hardening |
| Services | 14 domain/support/AI services (FastAPI) | Stateless, horizontally scaled with HPA |
| Data | PostgreSQL 16 Flexible Server | One logical DB per service, separate DB users, `pgvector` in `rag_db` |
| Cache | Azure Cache for Redis | Sessions blacklist, rate limits, quote cache, chat memory (TTL) |
| Messaging | Azure Service Bus Standard/Premium | Topics per domain, sessions for ordered aggregates, DLQ |
| Storage | Azure Blob Storage (GPv2, versioning + soft delete + change feed) | Containers listed in §8 |
| AI | Azure AI Foundry (chat + embeddings), Azure AI Content Safety | Deployment names in `tenant-context.md` |
| Search | pgvector (default) / Azure AI Search (flag `FF_AZURE_AI_SEARCH`) | Same `VectorStore` port, two adapters |
| Secrets | Azure Key Vault | CSI Secrets Store driver, Workload Identity, no secrets in env files |
| Observability | OpenTelemetry SDK → Azure Monitor exporter | Traces, metrics, structured JSON logs, PII-scrubbed |

## 4. Security architecture

### 4.1 Threat model summary (STRIDE)

| Threat | Control |
|--------|---------|
| Spoofing | OIDC-compatible JWT (RS256, `kid` rotation), MFA (TOTP) for staff roles mandatory, customers optional |
| Tampering | TLS everywhere, signed webhooks (HMAC) from payment provider, Blob immutability policy on `audit-files` |
| Repudiation | audit-service append-only hash-chained log; every command carries `actor_id`, `correlation_id` |
| Information disclosure | Field-level encryption for PAN/Aadhaar-like national IDs, bank details (AES-256-GCM, key in Key Vault); PII redaction in logs and LLM prompts |
| Denial of service | Front Door WAF, gateway rate limits per IP + per user, HPA, Service Bus back-pressure |
| Elevation of privilege | RBAC + ABAC (ownership checks) enforced in **each** service (never trust gateway alone); admin endpoints segregated under `/admin/*` |

### 4.2 Data classification

| Class | Examples | Handling |
|-------|----------|----------|
| C4 Restricted | National ID, bank account, medical records, card tokens | Encrypted at field level, never sent to LLM, masked in UI (last 4) |
| C3 Confidential | Name, phone, email, address, DOB, claim narrative | Encrypted at rest (TDE/SSE), RBAC-gated, redacted in logs; LLM only after PII guardian redaction |
| C2 Internal | Premium rules, risk scores | RBAC-gated |
| C1 Public | Product brochures, generic policy wordings | Can be indexed in public RAG namespace |

### 4.3 OWASP ASVS L2 baseline
Input validation (Pydantic strict models), output encoding (React), parameterized SQL (SQLAlchemy), CSRF not applicable
(Bearer tokens, no cookies) except refresh token cookie (`SameSite=Strict`, `HttpOnly`, `Secure`), CSP on SPA,
dependency scanning, container scanning, SAST, secret scanning (see harness).

## 5. Authentication & Authorization

```mermaid
sequenceDiagram
  autonumber
  participant U as User (SPA)
  participant GW as api-gateway
  participant ID as identity-service
  participant S as Any service
  U->>GW: POST /v1/auth/login {email, password}
  GW->>ID: forward
  ID->>ID: Argon2id verify, lockout check, MFA check
  ID-->>U: 200 {access_token (15 min, RS256), id_token}<br/>Set-Cookie refresh_token (7 d, rotating)
  U->>GW: GET /v1/policies (Authorization: Bearer)
  GW->>GW: verify signature via JWKS cache, exp, aud, iss, rate-limit
  GW->>S: forward + X-Correlation-Id + X-User-Claims (signed, internal)
  S->>S: re-verify JWT (defense in depth), RBAC + ownership check
  S-->>U: 200
  U->>GW: POST /v1/auth/refresh (cookie)
  GW->>ID: rotate refresh token (reuse detection → revoke family)
```

* **Token**: `sub`, `tid` (tenant), `roles[]`, `scp[]`, `amr`, `iat`, `exp`, `jti`. Access 15 min, refresh 7 days rotating.
* **Staff SSO (optional)**: Microsoft Entra ID federation for staff (flag `FF_ENTRA_STAFF_SSO`); customers use identity-service.
* **Service-to-service**: Workload Identity (managed identity) for Azure resources; internal calls carry the user JWT
  (on-behalf-of) or a client-credentials token issued by identity-service for system actors (`svc:<name>`).
* **RBAC roles** and permission matrix: see `context/domain-context.md#rbac`.
* **Multi-tenancy**: single-tenant deployment per insurer by default; `tenant_id` column on all aggregates to allow
  multi-brand operation (row-level filter enforced in repository layer).

## 6. Core data flows

### 6.1 Quote → Buy → Issue (happy path)

```mermaid
sequenceDiagram
  autonumber
  actor C as Customer
  participant Q as quote-service
  participant P as premium-service
  participant PO as policy-service
  participant PA as payment-service
  participant D as document-service
  participant R as rag-service
  participant N as notification-service
  C->>Q: POST /v1/quotes {product_code, risk_details}
  Q->>P: POST /v1/premium/calculate (sync, 2 s timeout)
  P-->>Q: breakdown {base, loadings, discounts, tax, total, rule_version}
  Q-->>C: 201 quote (valid 30 days)
  Q--)D: quote.created → render quote PDF → Blob quotes/
  C->>PO: POST /v1/policies (from quote_id) → proposal
  PO->>PO: risk score → AUTO_APPROVE | REFER | DECLINE
  PO--)PA: policy.proposal.approved
  C->>PA: POST /v1/payments/intents
  PA-->>C: provider checkout
  PA--)PO: payment.succeeded (webhook verified)
  PO->>PO: issue policy number, status ACTIVE
  PO--)D: policy.issued → schedule PDF → Blob policies/ (versioned)
  D--)R: document.stored → chunk/embed/index
  PO--)N: policy.issued → email/SMS/in-app
```

### 6.2 Claim lifecycle
FNOL → document upload (Blob `claims/`) → triage (rules + fraud score) → assessment → approve/partial/reject →
settlement (payment-service payout) → closure. Every transition emits `claims.claim.*` events; letters are generated
by document-service and indexed by rag-service.

### 6.3 AI Assistant
User question → guardians (input validation, prompt-injection shield, PII redaction) → retrieval (rag-service,
filtered by `owner_id` ACL + public product namespace) → grounded prompt → chat model → output guardian (groundedness,
PII leak check, citation presence) → answer with citations `[doc_id#chunk]` → audit.

## 7. Deployment topology

| Environment | AKS | DB | Service Bus | AI |
|-------------|-----|----|-------------|----|
| dev | 1 node pool, 2× B4ms, spot allowed | Burstable B2s | Standard | shared Foundry project, low TPM |
| test | 2 nodes | B2s | Standard | shared |
| prod | system pool 3× D4s + user pool 3–10× D8s, 3 AZs | GP D4ds HA zone-redundant | Premium (1 MU) | dedicated deployment, quota TBD |

## 8. Azure Blob Storage layout

Storage account: `stinsurasafe<env>` (name TBD — see tenant context). **Versioning, soft delete (30 d), change feed ON.**

| Container | Content | Path convention | Retention / immutability |
|-----------|---------|-----------------|--------------------------|
| `policies` | Policy schedules, wordings, endorsements, certificates | `{tenant}/{policy_no}/{doc_type}/v{n}/{file}` | Life of policy + 10 y (TBD by regulator) |
| `quotes` | Quote PDFs | `{tenant}/{quote_id}/v{n}/quote.pdf` | 1 y after expiry |
| `claims` | FNOL evidence, assessor reports, settlement letters | `{tenant}/{claim_no}/{category}/v{n}/{file}` | 10 y after closure (TBD) |
| `reports` | Analytics exports (CSV/XLSX/PDF) | `{tenant}/{report_type}/{yyyy}/{mm}/{run_id}.{ext}` | 2 y |
| `notifications` | Rendered email/SMS bodies, attachments | `{tenant}/{yyyy}/{mm}/{notification_id}/...` | 1 y |
| `generated-documents` | Receipts, notices (renewal, lapse, grace), endorsements | `{tenant}/{entity_type}/{entity_id}/{doc_type}/v{n}/{file}` | Life of entity + 10 y |
| `audit-files` | Daily hash-chained audit exports | `{tenant}/{yyyy}/{mm}/{dd}/audit-{seq}.jsonl.gz` | **Time-based immutability (WORM) 7 y** |

Versioning rule (REQ-NFR-02): document-service writes a new blob for each logical version (`v{n}` path segment) **and**
Blob native versioning stays on as a safety net. Metadata on every blob: `doc_id`, `doc_type`, `version`, `sha256`,
`owner_id`, `classification`, `content_type`, `generated_by`. Access only through document-service using short-lived
user-delegation SAS (≤ 5 min, read-only, single blob).

## 9. Non-functional requirements

| NFR | Target |
|-----|--------|
| Availability | 99.9 % monthly (customer paths) |
| Latency | p95 < 300 ms (CRUD), quote < 800 ms, AI first token < 6 s |
| Throughput | 200 RPS sustained, 1 000 RPS burst at gateway (prod sizing, adjustable) |
| RPO / RTO | 15 min / 4 h (PITR + geo-redundant backups) |
| Scalability | HPA on CPU 70 % + KEDA on Service Bus queue length for consumers |
| Observability | 100 % requests traced; SLO dashboards per service |
| Accessibility | WCAG 2.2 AA on frontend |

## 10. Key decisions (ADRs)
See `/docs/adr`: ADR-001 microservices + DB-per-service, ADR-002 Service Bus with Kafka-compatible port,
ADR-003 pgvector default / AI Search optional, ADR-004 custom identity-service with optional Entra federation,
ADR-005 FastAPI gateway behind Front Door (instead of APIM, for cost; APIM can replace it without client change).

## 11. Release 2 system-design additions

### 11.1 Edge and gateway layering
`Client → Azure API Management → AKS ingress (managed NGINX, web app routing) → api-gateway (FastAPI) → services`.
APIM does coarse edge control (Entra/InsuraSafe JWT pre-validation via `validate-jwt`, per-key rate limits and quotas,
tighter limits on `/v1/assistant`, CORS, body-size guard, security headers, partner product with subscription keys —
`terraform/apim-policies/*.xml`). NGINX terminates TLS inside the cluster. The api-gateway keeps routing, JWT
verification, per-user rate limiting and correlation IDs, so the platform still works without APIM (local compose,
Kong as an alternative edge). The public contract imported into APIM is generated by `tools/merge_openapi.py`.

### 11.2 Messaging options
`EVENT_BUS_DRIVER` selects the transport behind the same outbox/inbox code: `redis` (local), `servicebus` (default in
Azure: topic per domain, subscription per consuming service, duplicate detection, DLQ after 10 deliveries) or `kafka`
(Azure Event Hubs Kafka endpoint or any Kafka: topic per domain, consumer group per service, key = aggregate id,
poison messages to `<topic>.dlq` after 5 attempts).

### 11.3 Identity
Customers: local accounts (Argon2id, TOTP MFA) or Microsoft Entra External ID. Staff: Microsoft Entra ID via **MSAL**
in the SPA → `POST /v1/auth/entra/exchange` → identity-service validates the Entra ID token and issues InsuraSafe RS256
tokens with roles mapped from Entra app roles. Downstream services only ever trust InsuraSafe tokens (single JWKS).

### 11.4 Observability
Every service exposes Prometheus metrics (`insurasafe_http_requests_total`, `insurasafe_http_request_duration_seconds`,
`insurasafe_events_total`) scraped by Azure Monitor managed Prometheus (or kube-prometheus-stack) and exports
OpenTelemetry traces/logs to Application Insights. Dashboards (`kubernetes/observability/dashboards/*.json`): Platform
RED, Event bus, Business flow, AI assistant & RAG. Alerts: 5xx > 1 %, p95 > 300 ms, event handler errors, crash loops,
guardrail spikes.

### 11.5 New business capabilities
* **Configure Risk Rules** — versioned risk rulesets with four-eyes publishing (premium-service `risk.py`), used for
  every proposal decision (APPROVE / REFER / DECLINE + risk category).
* **Compare Plans** — side-by-side product and quote comparison in the customer portal.
* **Invoice / Refund / Premium statement** — `payment.invoice.issued.v1` and `payment.schedule.created.v1` drive
  INVOICE and PREMIUM_STATEMENT PDFs; refunds via `/v1/admin/refunds` (maker-checker).
* **AI tasks** — premium explanation, policy summarization, claims analysis (advisory only), RAG search and the
  customer assistant, all through the same guardian pipeline with citations.

### 11.6 OWASP Top 10 (2021) mapping

| Risk | Controls in InsuraSafe |
|------|------------------------|
| A01 Broken access control | `require_roles` on every route, ownership filters (404 for others' data), maker ≠ checker, staff-only AI claims analysis, APIM + gateway JWT validation |
| A02 Cryptographic failures | TLS 1.2+ everywhere, Argon2id passwords, RS256 keys in Key Vault, AES-256-GCM field encryption, refresh tokens stored hashed, storage infra encryption |
| A03 Injection | SQLAlchemy parameterised queries only, Pydantic strict DTOs (`extra="forbid"`), prompt-injection guardians + Prompt Shields for LLM input, untrusted RAG text delimited |
| A04 Insecure design | spec-driven threat model (§4.1), sagas with compensations, idempotency keys, ETag/If-Match concurrency |
| A05 Security misconfiguration | restricted Pod Security, non-root containers, default-deny NetworkPolicy, security headers + CSP, Checkov/Trivy gates, local auth disabled on PaaS |
| A06 Vulnerable components | Dependabot, pip-audit, npm audit, Trivy image scan (fail on fixable HIGH/CRITICAL), pinned base images |
| A07 Identification & authentication failures | lockout, generic auth errors (no enumeration), MFA for staff, refresh rotation with reuse detection, no cookie sharing in the gateway's upstream client |
| A08 Software & data integrity failures | signed images (cosign) + SBOM/provenance, hash-chained append-only audit log, HMAC-verified payment webhooks, four-eyes ruleset publication |
| A09 Logging & monitoring failures | structured logs with PII redaction, correlation ids, audit for all state changes, alerts + dashboards |
| A10 SSRF | services call only configured internal URLs (`*_URL` settings); no user-supplied URLs fetched; egress limited by NetworkPolicy and private endpoints |
