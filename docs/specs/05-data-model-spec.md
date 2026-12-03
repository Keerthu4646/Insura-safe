# 05 — Data Model Spec

Each service owns its database. Cross-service references are **logical IDs only** (no FK across databases); integrity
across services is maintained by events + read models. Within a service, FKs are enforced.

Common columns on every aggregate table: `id` (text, prefixed ULID, PK), `tenant_id` (text, NOT NULL, default
`'default'`), `created_at`, `updated_at` (timestamptz, NOT NULL), `created_by`, `updated_by`, `version` (int, optimistic
lock). Soft delete only where retention demands (`deleted_at`). Money columns `numeric(14,2)` + `currency char(3)`.

## 1. Platform-level conceptual ER (logical, across services)

```mermaid
erDiagram
  USER ||--o| CUSTOMER : "has profile"
  CUSTOMER ||--o{ QUOTE : requests
  PRODUCT ||--o{ QUOTE : "rated for"
  PRODUCT ||--o{ RULESET : "priced by"
  QUOTE ||--o| PROPOSAL : "accepted into"
  PROPOSAL ||--o| POLICY : "issued as"
  CUSTOMER ||--o{ POLICY : holds
  POLICY ||--o{ ENDORSEMENT : "changed by"
  POLICY ||--o{ PREMIUM_SCHEDULE : "billed by"
  PREMIUM_SCHEDULE ||--o{ INSTALMENT : contains
  INSTALMENT ||--o{ TRANSACTION : "paid by"
  POLICY ||--o{ CLAIM : "claimed under"
  CLAIM ||--o{ PAYOUT : "settled by"
  DOCUMENT ||--o{ DOCUMENT_VERSION : versions
  POLICY ||--o{ DOCUMENT : "has"
  CLAIM ||--o{ DOCUMENT : "has"
  DOCUMENT_VERSION ||--o{ CHUNK : "indexed as"
  USER ||--o{ CONVERSATION : chats
  CONVERSATION ||--o{ MESSAGE : contains
  MESSAGE }o--o{ CHUNK : cites
```

## 2. identity_db

```mermaid
erDiagram
  users ||--|| credentials : has
  users ||--o{ mfa_factors : has
  users ||--o{ refresh_tokens : issues
  users ||--o{ user_roles : assigned
  roles ||--o{ user_roles : grants
  roles ||--o{ role_permissions : has
  permissions ||--o{ role_permissions : in
  users ||--o{ login_attempts : logs
  users {
    text id PK
    text email UK
    bool email_verified
    text status
    timestamptz locked_until
    text user_type
  }
  credentials {
    text user_id PK,FK
    text password_hash
    timestamptz password_changed_at
  }
  mfa_factors {
    text id PK
    text user_id FK
    text type
    bytea secret_enc
    bool confirmed
  }
  refresh_tokens {
    text id PK
    text user_id FK
    text family_id
    text token_hash UK
    timestamptz expires_at
    timestamptz revoked_at
    text replaced_by
  }
  roles {
    text code PK
    text description
  }
  permissions {
    text code PK
  }
  user_roles {
    text user_id PK,FK
    text role_code PK,FK
  }
  role_permissions {
    text role_code PK,FK
    text permission_code PK,FK
  }
  login_attempts {
    bigint id PK
    text user_id
    text ip_hash
    bool success
    timestamptz at
  }
  signing_keys {
    text kid PK
    bytea private_pem_enc
    text public_jwk
    text status
    timestamptz rotated_at
  }
```
Constraints: `lower(email)` unique per tenant; `status IN ('PENDING','ACTIVE','LOCKED','DISABLED')`;
`user_type IN ('CUSTOMER','STAFF','SYSTEM')`; refresh token stored as SHA-256 hash only.

## 3. customer_db

```mermaid
erDiagram
  customers ||--o{ addresses : has
  customers ||--o{ nominees : names
  customers ||--o{ kyc_records : submits
  customers ||--o{ consents : gives
  customers {
    text id PK
    text user_id UK
    text first_name
    text last_name
    date dob
    text gender
    text phone_e164
    text email
    bytea national_id_enc
    text national_id_last4
    text kyc_status
    text preferred_language
  }
  addresses {
    text id PK
    text customer_id FK
    text type
    text line1
    text line2
    text city
    text state
    text postal_code
    char2 country
    bool is_primary
  }
  nominees {
    text id PK
    text customer_id FK
    text name
    text relationship
    date dob
    numeric share_pct
  }
  kyc_records {
    text id PK
    text customer_id FK
    text method
    text status
    text document_ref
    timestamptz verified_at
  }
  consents {
    text id PK
    text customer_id FK
    text purpose
    bool granted
    text policy_version
    timestamptz at
  }
```
Constraints: `dob <= current_date - interval '18 years'` for policyholders (minors only as insured members);
`sum(share_pct) = 100` per customer enforced in domain + deferred trigger; one primary address per type
(partial unique index); `kyc_status IN ('NONE','PENDING','VERIFIED','REJECTED')`.

## 4. quote_db & premium_db

```mermaid
erDiagram
  quotes ||--|{ quote_versions : versions
  quote_versions ||--|| quote_risk_details : captures
  quotes {
    text id PK
    text customer_id
    text product_code
    text status
    int current_version
    date valid_until
    text accepted_version
  }
  quote_versions {
    text id PK
    text quote_id FK
    int version
    jsonb premium_breakdown
    numeric total_premium
    char3 currency
    text ruleset_id
    text ruleset_version
  }
  quote_risk_details {
    text quote_version_id PK,FK
    jsonb data
    text schema_version
  }

  rulesets ||--o{ rate_tables : contains
  rulesets ||--o{ factor_tables : contains
  rulesets ||--o{ discount_rules : contains
  rulesets ||--o{ rider_rates : contains
  rulesets ||--o{ tax_rules : contains
  rulesets ||--o{ ruleset_approvals : reviewed
  rulesets {
    text id PK
    text product_code
    text version
    text status
    date effective_from
    date effective_to
    numeric min_premium
    numeric max_premium
    text checksum
  }
  rate_tables {
    text id PK
    text ruleset_id FK
    jsonb dimensions
    numeric rate_per_mille
  }
  factor_tables {
    text id PK
    text ruleset_id FK
    text factor_code
    jsonb bands
  }
  discount_rules {
    text id PK
    text ruleset_id FK
    text code
    text expression
    numeric pct
    numeric cap_pct
    int priority
  }
  rider_rates {
    text id PK
    text ruleset_id FK
    text rider_code
    text basis
    numeric rate
  }
  tax_rules {
    text id PK
    text ruleset_id FK
    text tax_code
    numeric rate_pct
  }
  ruleset_approvals {
    text id PK
    text ruleset_id FK
    text maker_id
    text checker_id
    text decision
    timestamptz at
  }
```
Constraints: `quotes.status IN ('DRAFT','QUOTED','ACCEPTED','EXPIRED','SUPERSEDED')`; `unique(quote_id, version)`;
`rulesets.status IN ('DRAFT','PENDING_APPROVAL','PUBLISHED','RETIRED')`; **no overlapping PUBLISHED effective ranges per
product** (`EXCLUDE USING gist (product_code WITH =, daterange(effective_from, effective_to) WITH &&) WHERE status='PUBLISHED'`);
`ruleset_approvals.maker_id <> checker_id` (CHECK). Discount `expression` is evaluated by a sandboxed safe-expression
evaluator (no `eval`).

## 5. policy_db

```mermaid
erDiagram
  products ||--|{ product_versions : versions
  product_versions ||--|{ coverages : offers
  proposals ||--o| underwriting_decisions : decided
  proposals ||--o| policies : issues
  policies ||--|{ policy_coverages : includes
  policies ||--|{ insured_items : covers
  policies ||--o{ endorsements : amended
  policies ||--o{ policy_status_history : tracks
  products {
    text code PK
    text line
    text name
    text status
  }
  product_versions {
    text id PK
    text product_code FK
    int version
    jsonb risk_schema
    jsonb eligibility
    text wording_doc_id
    date effective_from
  }
  coverages {
    text id PK
    text product_version_id FK
    text code
    text name
    bool mandatory
    numeric max_limit
  }
  proposals {
    text id PK
    text quote_id UK
    int quote_version
    text customer_id
    text product_code
    text status
    int risk_score
    jsonb risk_reasons
  }
  underwriting_decisions {
    text id PK
    text proposal_id FK,UK
    text decision
    text decided_by
    text reason_code
    text notes
  }
  policies {
    text id PK
    text policy_no UK
    text proposal_id FK,UK
    text customer_id
    text product_code
    text product_version_id
    text status
    date start_date
    date end_date
    numeric sum_insured
    numeric annual_premium
    char3 currency
    text payment_plan
    text renewed_from_id
  }
  policy_coverages {
    text id PK
    text policy_id FK
    text coverage_code
    numeric limit_amount
    numeric deductible
  }
  insured_items {
    text id PK
    text policy_id FK
    text item_type
    jsonb attributes
  }
  endorsements {
    text id PK
    text policy_id FK
    int seq
    text type
    jsonb changes
    numeric premium_delta
    date effective_date
    text status
  }
  policy_status_history {
    bigint id PK
    text policy_id FK
    text from_status
    text to_status
    text reason
    text actor_id
    timestamptz at
  }
```
Constraints: `policies.status IN ('ACTIVE','GRACE','LAPSED','CANCELLED','EXPIRED','RENEWED')`; `end_date > start_date`;
`sum_insured > 0`; `unique(policy_id, seq)` on endorsements; state transitions enforced by domain state machine and
audited in `policy_status_history`. Proposal `status IN ('SUBMITTED','REFERRED','APPROVED','DECLINED','AWAITING_PAYMENT','ISSUED','EXPIRED')`.

## 6. payment_db

```mermaid
erDiagram
  premium_schedules ||--|{ instalments : contains
  instalments ||--o{ transactions : paid_by
  payment_intents ||--o{ transactions : results
  transactions ||--o{ refunds : refunded
  premium_schedules {
    text id PK
    text policy_id UK
    text plan
    numeric total
    int instalment_count
  }
  instalments {
    text id PK
    text schedule_id FK
    int seq
    date due_date
    numeric amount
    text status
    date grace_until
  }
  payment_intents {
    text id PK
    text purpose
    text reference_id
    text customer_id
    numeric amount
    char3 currency
    text provider
    text provider_ref UK
    text status
    text idempotency_key UK
  }
  transactions {
    text id PK
    text intent_id FK
    text instalment_id FK
    numeric amount
    text status
    text provider_txn_id UK
    timestamptz at
  }
  refunds {
    text id PK
    text transaction_id FK
    numeric amount
    text reason
    text status
  }
  payouts {
    text id PK
    text claim_id UK
    text customer_id
    numeric amount
    bytea bank_ref_enc
    text status
  }
  webhook_events {
    text provider_event_id PK
    text provider
    jsonb payload
    bool signature_valid
    timestamptz received_at
  }
```
Constraints: `amount > 0`; `sum(refunds.amount) <= transactions.amount` (trigger); one payout per claim;
`instalments.status IN ('DUE','PAID','OVERDUE','WAIVED','CANCELLED')`.

## 7. claims_db

```mermaid
erDiagram
  claims ||--|{ claim_items : includes
  claims ||--o{ claim_documents : evidences
  claims ||--o{ claim_assessments : assessed
  claims ||--o{ claim_reserves : reserves
  claims ||--o| claim_decisions : decided
  claims ||--o{ claim_status_history : tracks
  claims ||--o{ fraud_signals : flags
  claims {
    text id PK
    text claim_no UK
    text policy_id
    text customer_id
    text product_code
    text claim_type
    date loss_date
    timestamptz reported_at
    text status
    numeric amount_claimed
    numeric amount_approved
    text assigned_to
    int fraud_score
    timestamptz sla_due_at
  }
  claim_items {
    text id PK
    text claim_id FK
    text coverage_code
    text description
    numeric amount
  }
  claim_documents {
    text id PK
    text claim_id FK
    text doc_id
    text category
    bool verified
  }
  claim_assessments {
    text id PK
    text claim_id FK
    text assessor_id
    numeric assessed_amount
    jsonb deductions
    text notes
  }
  claim_reserves {
    text id PK
    text claim_id FK
    numeric amount
    text reason
    timestamptz at
  }
  claim_decisions {
    text id PK
    text claim_id FK,UK
    text decision
    numeric amount
    text_array reason_codes
    text decided_by
    text second_approver
  }
  fraud_signals {
    text id PK
    text claim_id FK
    text rule_code
    int weight
  }
```
Constraints: `status IN ('SUBMITTED','DOCS_PENDING','UNDER_REVIEW','ASSESSED','APPROVED','PARTIALLY_APPROVED','REJECTED','SETTLED','WITHDRAWN','REOPENED','CLOSED')`;
`amount_approved <= amount_claimed`; `loss_date <= reported_at::date`; partial unique index preventing a second open
claim for same `(policy_id, loss_date, claim_type)`; decisions above authority limit require `second_approver <> decided_by`.

## 8. document_db

```mermaid
erDiagram
  documents ||--|{ document_versions : versions
  templates ||--|{ template_versions : versions
  documents {
    text id PK
    text owner_id
    text entity_type
    text entity_id
    text doc_type
    text visibility
    text classification
    int current_version
    bool legal_hold
    date retain_until
    text index_status
  }
  document_versions {
    text id PK
    text document_id FK
    int version
    text container
    text blob_path UK
    text blob_version_id
    text sha256
    bigint size_bytes
    text content_type
    text source
    text template_version_id
  }
  templates {
    text id PK
    text code UK
    text doc_type
    text status
  }
  template_versions {
    text id PK
    text template_id FK
    int version
    text body_blob_path
    text checksum
  }
```
Constraints: `unique(document_id, version)`; `visibility IN ('PRIVATE','PUBLIC_PRODUCT','STAFF_ONLY')`;
`source IN ('UPLOAD','GENERATED')`; `index_status IN ('PENDING','INDEXED','FAILED','SKIPPED')`; deletion blocked when
`legal_hold` or `retain_until > now()`.

## 9. rag_db (pgvector)

```mermaid
erDiagram
  sources ||--|{ chunks : split_into
  ingestion_jobs }o--|| sources : processes
  sources {
    text id PK
    text doc_id
    int doc_version
    text doc_type
    text owner_id
    text visibility
    text product_code
    text policy_id
    text title
    text sha256
    bool is_latest
  }
  chunks {
    text id PK
    text source_id FK
    int ordinal
    text section_path
    int page_from
    int page_to
    text content
    int token_count
    vector embedding
    tsvector tsv
    jsonb metadata
  }
  ingestion_jobs {
    text id PK
    text source_id FK
    text status
    text stage
    text error
    int attempts
  }
  eval_runs {
    text id PK
    text dataset
    jsonb metrics
    timestamptz at
  }
```
Indexes: `HNSW (embedding vector_cosine_ops) WITH (m=16, ef_construction=64)`; `GIN(tsv)`; btree on
`(owner_id, visibility, is_latest)`. `unique(doc_id, doc_version)` on sources.

## 10. assistant_db, notification_db, audit_db, admin_db, analytics_db (summary)

* **assistant_db:** `conversations(id, user_id, title, status, summary)`, `messages(id, conversation_id, role, content_redacted, citations jsonb, tokens_in, tokens_out, grounded bool, guardrail_flags text[])`, `tool_calls`, `feedback(message_id, rating, comment)`, `usage_ledger(user_id, date, tokens)` with `unique(user_id, date)`.
* **notification_db:** `templates`, `template_versions(locale, channel, subject, body)`, `notifications(id, user_id, event_id UK, template_code, channel, status)`, `deliveries(attempt, provider_msg_id, status, error)`, `preferences(user_id, channel, category, enabled, quiet_hours)`.
* **audit_db:** `audit_events(seq bigserial, id, occurred_at, actor_id, actor_type, action, entity_type, entity_id, correlation_id, ip_hash, payload_redacted jsonb, prev_hash, hash)` partitioned by month; DB role for the app has INSERT/SELECT only; trigger rejects UPDATE/DELETE.
* **admin_db:** `approval_tasks(id, type, subject_ref, status, maker_id, required_role, due_at)`, `approval_actions(task_id, actor_id, decision, comment)` with CHECK actor ≠ maker, `settings`, `staff_provisioning`.
* **analytics_db:** star schema `fact_quotes`, `fact_policies`, `fact_payments`, `fact_claims` + `dim_date`, `dim_product`, `dim_channel`, `dim_region`; `report_runs`.

## 11. Retention & erasure
Erasure requests (`customer.erasure.requested.v1`) anonymize C3 fields where no legal retention applies; policies and
claims under statutory retention are **restricted** (access-flagged) not deleted. Retention periods are TBD per
regulator — see `context/domain-context.md#compliance-rules`.
