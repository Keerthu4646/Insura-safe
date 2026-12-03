# 03 — Event Architecture

Machine-readable catalog: [`docs/api/asyncapi/asyncapi.yaml`](../api/asyncapi/asyncapi.yaml) (AsyncAPI 3.0).

## 1. Broker topology (Azure Service Bus)

* **One topic per producing domain:** `identity`, `customer`, `quote`, `premium`, `policy`, `payment`, `claims`,
  `document`, `rag`, `notification`, `admin`, `audit`, `analytics`, `ai`.
* **One subscription per consuming service per topic**, with SQL filter on the `type` application property
  (e.g. subscription `notification-service` on topic `policy` with filter `type IN ('policy.policy.issued.v1', ...)`).
* **audit-service** and **analytics-service** have catch-all subscriptions (`1=1`).
* **Sessions** enabled where ordering per aggregate matters: `SessionId = aggregate_id` (policy, claims, payment).
* **DLQ:** max delivery count 10, then dead-letter; `dlq-replayer` job (admin-only) inspects and replays.
* **Kafka/Event Hubs alternative:** topic names identical, partition key = `aggregate_id`, consumer group = service name.
  Selected by `EVENT_BUS_DRIVER=servicebus|kafka`.

## 2. Event envelope (CloudEvents 1.0 compatible)

```json
{
  "specversion": "1.0",
  "id": "01JD7Z4K3X2Q9B6M0N8T5V1W2Y",          // ULID, unique; consumers dedupe on it
  "type": "insurasafe.policy.policy.issued.v1",
  "source": "/services/policy-service",
  "subject": "policy/POL-MOT-2026-000123",
  "time": "2026-12-02T15:22:10.123Z",
  "datacontenttype": "application/json",
  "dataschema": "https://schemas.insurasafe.example/policy/policy.issued/v1.json",
  "tenantid": "default",
  "correlationid": "c0a8012e-...",            // from X-Correlation-Id
  "causationid": "01JD7Z3...",                // id of event/command that caused this
  "actorid": "usr_01J...|svc:payment-service",
  "aggregateid": "pol_01J...",
  "aggregateversion": 4,
  "data": { }                                  // payload; NO C4 data; C3 minimized
}
```

Rules: payloads carry **IDs + minimal facts**, never C4 data; additive changes only within a major version; breaking
change ⇒ new `.v2` type published in parallel for ≥ 1 release.

## 3. Reliability patterns

| Pattern | Implementation |
|---------|----------------|
| Transactional outbox | `outbox(id, type, payload, headers, created_at, published_at, attempts)` written in the same DB tx as the aggregate; relay worker polls with `FOR UPDATE SKIP LOCKED` every 500 ms, publishes, sets `published_at` |
| Idempotent consumer | `inbox(event_id PK, type, processed_at)`; handler + inbox insert in one tx; duplicate ⇒ ack and skip |
| Retry | Broker redelivery with exponential backoff (scheduled re-enqueue 1s, 5s, 30s, 2m, 10m); then DLQ |
| Poison message | Schema validation failure ⇒ immediate DLQ with reason `SCHEMA_INVALID` |
| Ordering | Service Bus sessions / Kafka partition by `aggregate_id`; consumers also check `aggregateversion` monotonicity |

## 4. Event catalog

| Event type (`insurasafe.` prefix omitted) | Producer | Consumers | Key payload fields |
|---|---|---|---|
| identity.user.registered.v1 | identity | customer, notification | user_id, email_hash, channel |
| identity.user.email_verified.v1 | identity | customer | user_id |
| identity.user.locked.v1 | identity | api-gateway, notification | user_id, reason |
| identity.user.roles_changed.v1 | identity | api-gateway, admin | user_id, roles_added, roles_removed |
| identity.session.revoked.v1 | identity | api-gateway | user_id, jti_list |
| identity.password.reset_requested.v1 | identity | notification | user_id, reset_token_ref, expires_at |
| customer.customer.created.v1 | customer | analytics | customer_id, user_id |
| customer.customer.updated.v1 | customer | policy (insured name cache) | customer_id, changed_fields |
| customer.kyc.submitted.v1 | customer | admin | customer_id, kyc_id |
| customer.kyc.verified.v1 | customer | policy | customer_id, level |
| customer.erasure.requested.v1 | customer | all PII holders | customer_id, due_by |
| quote.quote.created.v1 | quote | document, notification | quote_id, product_code, total_premium, valid_until |
| quote.quote.recalculated.v1 | quote | document | quote_id, version |
| quote.quote.accepted.v1 | quote | policy | quote_id, quote_version, customer_id |
| quote.quote.expired.v1 | quote | analytics | quote_id |
| premium.ruleset.drafted.v1 | premium | admin | ruleset_id, product_code |
| premium.ruleset.published.v1 | premium | quote, policy | ruleset_id, product_code, effective_from |
| premium.premium.calculated.v1 | premium | analytics, audit | product_code, purpose (QUOTE/RENEWAL/ENDORSEMENT), reference_id, ruleset_id, ruleset_version, total_premium, currency |
| premium.risk_ruleset.drafted.v1 | premium | admin (creates RISK_RULES_PUBLISH approval task) | ruleset_id, name, maker_id |
| premium.risk_ruleset.published.v1 | premium | admin (closes task), audit | ruleset_id, effective_from |
| premium.ruleset.retired.v1 | premium | quote | ruleset_id |
| policy.proposal.submitted.v1 | policy | analytics | proposal_id, risk_score |
| policy.proposal.referred.v1 | policy | admin, notification | proposal_id, reasons[] |
| policy.proposal.approved.v1 | policy | payment | proposal_id, premium_total, currency, plan |
| policy.proposal.declined.v1 | policy | notification | proposal_id, reason_code |
| policy.policy.issued.v1 | policy | document, notification, claims, payment | policy_id, policy_no, product_code, period, sum_insured |
| policy.policy.endorsed.v1 | policy | document, claims, payment | policy_id, endorsement_id, premium_delta |
| policy.policy.cancelled.v1 | policy | payment, claims, notification | policy_id, reason, effective_date, refund_basis |
| policy.policy.lapsed.v1 | policy | claims, notification, document | policy_id |
| policy.policy.renewal_due.v1 | policy | notification, document, payment | policy_id, due_date, renewal_quote_id |
| policy.policy.renewed.v1 | policy | claims, analytics | old_policy_id, new_policy_id |
| payment.payment.succeeded.v1 | payment | policy, notification, document | payment_id, purpose, reference_id, amount |
| payment.payment.failed.v1 | payment | policy, notification | payment_id, reference_id, failure_code |
| payment.refund.completed.v1 | payment | policy, notification | refund_id, policy_id, amount |
| payment.payout.completed.v1 | payment | claims, notification | payout_id, claim_id, amount |
| payment.instalment.due.v1 | payment | notification | schedule_id, instalment_no, due_date |
| payment.instalment.overdue.v1 | payment | policy (grace → lapse) | schedule_id, days_overdue |
| payment.invoice.issued.v1 | payment | document (INVOICE pdf) | invoice_id, invoice_no, customer_id, reference_id, amount, annual_total, plan, due_date |
| payment.schedule.created.v1 | payment | document (PREMIUM_STATEMENT pdf) | schedule_id, policy_id, policy_no, customer_id, plan, total, instalments[] |
| claims.claim.submitted.v1 | claims | notification, admin | claim_id, policy_id, claim_type, amount_claimed |
| claims.claim.triaged.v1 | claims | admin | claim_id, fraud_score, route |
| claims.claim.assigned.v1 | claims | notification | claim_id, adjuster_id |
| claims.claim.approved.v1 | claims | payment, document, notification | claim_id, amount_approved |
| claims.claim.rejected.v1 | claims | document, notification | claim_id, reason_codes[] |
| claims.claim.settled.v1 | claims | document, notification | claim_id, payout_id |
| claims.claim.withdrawn.v1 | claims | notification | claim_id |
| document.document.stored.v1 | document | rag, claims, customer | doc_id, version, container, blob_path, doc_type, owner_id, visibility |
| document.document.generated.v1 | document | rag, notification | doc_id, version, doc_type, entity_ref |
| document.document.deleted.v1 | document | rag | doc_id |
| rag.document.indexed.v1 | rag | document, analytics | doc_id, version, chunk_count |
| rag.document.index_failed.v1 | rag | document, admin | doc_id, error |
| notification.delivery.sent.v1 / failed.v1 | notification | analytics | notification_id, channel |
| admin.user.provision_requested.v1 | admin | identity | email, roles[] |
| admin.approval.decided.v1 | admin | policy, premium, claims | task_id, subject_ref, decision |
| admin.setting.changed.v1 | admin | all (config refresh) | key, scope |
| audit.integrity.violation.v1 | audit | admin, notification (security on-call) | segment, expected_hash |
| analytics.report.generated.v1 | analytics | notification | report_id, blob_path |
| ai.conversation.started.v1 | ai-assistant | analytics | conversation_id, user_id |
| ai.message.answered.v1 | ai-assistant | analytics | conversation_id, tokens_in, tokens_out, latency_ms, grounded |
| ai.guardrail.triggered.v1 | ai-assistant | analytics, admin | conversation_id, guardrail, action |
| ai.handoff.requested.v1 | ai-assistant | admin, notification | conversation_id, reason |
| ai.task.completed.v1 | ai-assistant | analytics, audit | task (POLICY_SUMMARY / PREMIUM_EXPLANATION / CLAIMS_ANALYSIS), reference_id, user_id, mode, grounded, tokens, prompt_version |

### 4.1 Business event names → canonical event types

The master prompt names business events in PascalCase. They map 1:1 onto the versioned CloudEvents types above
(the canonical names are what travel on the bus; the PascalCase names are used in user stories and dashboards).

| Business event | Canonical type (`insurasafe.` + …) | Notes |
|---|---|---|
| CustomerCreated | customer.customer.created.v1 | after identity.user.registered.v1 is consumed |
| PolicyCreated | policy.policy.issued.v1 | policy number allocated, schedule PDF generated |
| QuoteGenerated | quote.quote.created.v1 | also quote.quote.recalculated.v1 on edits |
| ClaimSubmitted | claims.claim.submitted.v1 | FNOL |
| PaymentCompleted | payment.payment.succeeded.v1 | purpose = PREMIUM / INSTALMENT / ENDORSEMENT |
| DocumentGenerated | document.document.generated.v1 | every generation is a new blob version |
| NotificationSent | notification.delivery.sent.v1 | failures: notification.delivery.failed.v1 |
| PolicyApproved | policy.proposal.approved.v1 | auto (score below refer band) or underwriter decision |
| PolicyRejected | policy.proposal.declined.v1 | hard-decline rule or underwriter decision |
| PremiumCalculated | premium.premium.calculated.v1 | emitted for QUOTE / RENEWAL / ENDORSEMENT purposes |
| EmbeddingGenerated | rag.document.indexed.v1 | chunk_count embeddings written to pgvector |

## 5. Sagas

### 5.1 Buy Policy (choreography)

```mermaid
stateDiagram-v2
  [*] --> QuoteAccepted: quote.accepted
  QuoteAccepted --> ProposalSubmitted: policy creates proposal
  ProposalSubmitted --> Referred: risk 40-69
  ProposalSubmitted --> Approved: risk < 40
  ProposalSubmitted --> Declined: risk >= 70 / hard rule
  Referred --> Approved: admin.approval.decided(APPROVE)
  Referred --> Declined: admin.approval.decided(DECLINE)
  Approved --> AwaitingPayment: payment intent created
  AwaitingPayment --> Issued: payment.succeeded
  AwaitingPayment --> PaymentFailed: payment.failed
  PaymentFailed --> AwaitingPayment: retry (≤ 3, ≤ quote validity)
  PaymentFailed --> Expired: timeout 72h
  Issued --> [*]
  Declined --> [*]
  Expired --> [*]
```
Compensation: if issuance fails after `payment.succeeded` (e.g. product retired), policy-service emits
`policy.proposal.declined.v1{reason:ISSUANCE_FAILED}` → payment-service auto-refunds → `payment.refund.completed.v1`.

### 5.2 Claim settlement
`claims.claim.approved` → payment-service creates payout → `payment.payout.completed` → claims marks SETTLED →
`claims.claim.settled` → document letter + notification. Payout failure ⇒ claim stays APPROVED with `payout_failed`
flag, admin task raised; no automatic re-approval.

### 5.3 Premium lapse
`payment.instalment.overdue` (days > grace) → policy LAPSED → claims read model rejects new FNOL with loss date after
lapse → notice generated.

## 6. Schema governance
* JSON Schemas live in `docs/api/asyncapi/schemas/` (generated in Phase 2 from Pydantic event models).
* Contract tests (Pact-style, message pacts) between producer and each consumer in CI; producer build fails on breaking change.
