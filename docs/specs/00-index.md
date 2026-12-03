# InsuraSafe — Specification Index (Phase 1: Spec-Driven Development)

> **Status: APPROVED → Phase 2 implemented** (local runnable release, see `docs/IMPLEMENTATION-NOTES.md`). Open questions
> remain TBD and are configuration, not code. Every later artifact (code, tests, IaC, pipelines) must trace back to an ID in these documents.

| # | Document | Purpose |
|---|----------|---------|
| 01 | [Architecture Spec](01-architecture-spec.md) | High-level diagram, components, security, authentication, data flow, Blob layout |
| 02 | [Service Breakdown](02-service-breakdown.md) | 15 microservices: responsibility, APIs, DB ownership, events, stack, folders |
| 03 | [Event Architecture](03-event-architecture.md) | Topics, envelope, event catalog, sagas, outbox/inbox, DLQ |
| 04 | [API Spec](04-api-spec.md) + [`/docs/api/openapi`](../api/openapi) | OpenAPI 3.1 per service, error model, versioning, pagination |
| 05 | [Data Model Spec](05-data-model-spec.md) | ER diagrams, relationships, constraints, retention |
| 06 | [RAG Spec](06-rag-spec.md) | Upload → Chunk → Embed → Index → Search → Citation |
| 07 | [Harness Spec](07-harness-spec.md) + [`/harness`](../../harness) | Guardians, verification, governance, release gates |
| 08 | [Acceptance Criteria](08-acceptance-criteria.md) | Positive, negative and edge cases (Gherkin) |
| — | [`/context`](../../context) | `domain-context.md`, `tenant-context.md`, `policy-catalog.md` |
| — | [`/skills`](../../skills) | One `skill.md` per microservice |
| — | [`/docs/adr`](../adr) | Architecture Decision Records |

## Traceability convention

* Requirements: `REQ-<AREA>-<n>` (e.g. `REQ-CLM-04`)
* Acceptance criteria: `AC-<AREA>-<n>` → reference REQ IDs
* Events: `insurasafe.<domain>.<entity>.<verb>.v<major>`
* APIs: `operationId` = `<service>.<resource>.<action>`

## Requirement catalogue (business features)

| ID | Actor | Feature | Owning service(s) |
|----|-------|---------|------------------|
| REQ-CUS-01 | Customer | Register / Login / MFA / password reset | identity |
| REQ-CUS-02 | Customer | Manage profile, KYC, nominees, addresses | customer |
| REQ-CUS-03 | Customer | Request quotes for any catalog product | quote, premium |
| REQ-CUS-04 | Customer | Buy policies (quote → proposal → issuance) | policy, payment |
| REQ-CUS-05 | Customer | Pay premiums (one-time, instalment, renewal) | payment |
| REQ-CUS-06 | Customer | Submit and track claims with evidence | claims, document |
| REQ-CUS-07 | Customer | Download documents (policy schedule, receipts, claim letters) | document |
| REQ-CUS-08 | Customer | AI Assistant chat grounded in own documents + product wordings | ai-assistant, rag |
| REQ-CUS-09 | Customer | Search policies (own policies + product catalog, keyword + semantic) | policy, rag |
| REQ-ADM-01 | Underwriter/Admin | Approve / refer / decline policies | policy, admin |
| REQ-ADM-02 | Admin | Configure premium rules (versioned, effective-dated) | premium, admin |
| REQ-ADM-03 | Admin | Manage users, roles, lock/unlock | identity, admin |
| REQ-ADM-04 | Admin | Manage documents (templates, retention, re-index) | document, rag |
| REQ-ADM-05 | Admin/Analyst | Reporting & analytics dashboards and exports | analytics |
| REQ-ADM-06 | Admin | Notification templates, channels, preferences | notification |
| REQ-NFR-01 | All | Every state change audited, immutable | audit |
| REQ-NFR-02 | All | Every generated document uploaded to Blob, versioned | document |
| REQ-NFR-03 | All | p95 API latency < 300 ms (non-AI), < 6 s first token (AI) | all |
| REQ-NFR-04 | All | 99.9 % availability target for customer-facing paths | platform |

## Approval Gate

Phase 2 (code generation) starts only after:

1. Stakeholder approval of documents 01–08.
2. Answers to the **Open Questions** in [`context/tenant-context.md`](../../context/tenant-context.md#open-questions)
   and [`context/domain-context.md`](../../context/domain-context.md#open-questions). Values marked `TBD` are deliberately
   **not guessed**.
3. Successful run of `tools/validate_specs.py` (OpenAPI 3.1 + AsyncAPI structural validation).
