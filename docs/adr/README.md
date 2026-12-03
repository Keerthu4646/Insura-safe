# Architecture Decision Records

| ADR | Title | Status |
|-----|-------|--------|
| 001 | Microservices with database-per-service | Proposed |
| 002 | Azure Service Bus as event broker behind a Kafka-compatible port | Proposed |
| 003 | pgvector as default vector store, Azure AI Search optional | Proposed |
| 004 | Custom identity-service with optional Entra ID federation for staff | Proposed |
| 005 | FastAPI gateway behind Azure Front Door instead of API Management | Proposed |

---

## ADR-001 Microservices with database-per-service
**Context.** 15 bounded contexts with different change rates (pricing changes weekly, identity rarely), scaling
profiles (AI and quote spiky) and compliance needs (audit immutability).
**Decision.** One deployable per bounded context; each owns a logical PostgreSQL database and DB user; integration via
REST (queries) and events (state changes). Shared code limited to a small internal library (`libs/insurasafe-common`:
auth, problem details, outbox/inbox, telemetry, harness).
**Consequences.** + independent deploys/scaling, blast-radius isolation; − eventual consistency, saga complexity,
more infra. Mitigated by outbox/inbox, AsyncAPI contracts and one Postgres server per env (cost) with separate DBs.

## ADR-002 Azure Service Bus behind a Kafka-compatible port
**Context.** Requirement lists "Azure Service Bus / Kafka". Need ordered per-aggregate delivery, DLQ, filtering.
**Decision.** Service Bus topics/subscriptions with sessions as primary; `EventBus` port with `ServiceBusEventBus`
and `KafkaEventBus` (Event Hubs Kafka endpoint or Confluent) adapters, selected by `EVENT_BUS_DRIVER`.
**Consequences.** + native DLQ, SQL filters, managed identity; − Kafka-specific features (log compaction, replay) only
with the Kafka adapter; analytics replay uses its own event store (inbox history).

## ADR-003 pgvector default, Azure AI Search optional
**Context.** "Azure AI Search or pgvector"; free/low-cost tier requested; ACL filtering must be exact.
**Decision.** pgvector (HNSW) + Postgres full-text for hybrid search with SQL ACL filter; Azure AI Search adapter behind
`FF_AZURE_AI_SEARCH` for scale or semantic ranker.
**Consequences.** + zero extra service cost, transactional consistency with metadata; − manual tuning of hybrid
ranking, scale limits beyond ~10 M chunks (then switch adapter).

## ADR-004 Custom identity-service, optional Entra federation
**Context.** Customers need self-registration; staff ideally use corporate SSO.
**Decision.** identity-service issues platform JWTs for everyone; staff can federate via Entra ID (OIDC) and receive
the same platform token with mapped roles. Alternative (Entra External ID for customers) recorded as option for Phase 3.
**Consequences.** + uniform token for all services, full control of RBAC claims; − we own password security (Argon2id,
lockout, breached-password check, MFA) — covered by harness tests.

## ADR-005 FastAPI gateway behind Front Door
**Context.** Need JWT verification, rate limiting and routing; APIM cost is high for dev/test and "free tier" goal.
**Decision.** Lightweight `api-gateway` service (FastAPI + httpx + Redis) behind Front Door WAF. Path and contract
conventions keep the door open to Azure API Management later without client changes.
**Consequences.** + low cost, full control, testable; − we operate it (HA via ≥ 3 replicas, PodDisruptionBudget).
