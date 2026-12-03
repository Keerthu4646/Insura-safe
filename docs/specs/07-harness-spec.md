# 07 — Harness Engineering Spec

The harness is the set of automated **guardians** (runtime), **verification** (build-time) and **governance**
(process) controls that every service and every AI interaction must pass. Machine-readable definitions live in
[`/harness`](../../harness): `guardians.yaml`, `verification.yaml`, `governance.yaml`, `release-gates.yaml`.

## 1. Guardians (runtime)

| ID | Guardian | Where | Behaviour on violation |
|----|----------|-------|------------------------|
| G-IN-01 | Input validation | Every endpoint (Pydantic strict, `extra="forbid"`), gateway size/content-type limits | 400/422 Problem Details |
| G-IN-02 | Upload guardian | document-service: extension + magic-byte MIME allow-list, size, Defender malware scan, PDF JS/embedded-file strip | 415/413/422, quarantine blob |
| G-OUT-01 | Output validation | Response models enforce schema; `response_model_exclude_none`; C4 fields never serialized unmasked | 500 + alert (bug) |
| G-SEC-01 | Secret detection | Pre-commit `gitleaks`, CI `gitleaks` + GitHub secret scanning; runtime log scrubber for token-like strings | Block commit/PR; redact log |
| G-PII-01 | PII protection | structlog processor + Presidio on logs, events, LLM prompts; national-ID/bank/card regex + NER | Redact `[REDACTED:<type>]` |
| G-AI-01 | Prompt-injection prevention | Azure AI Content Safety Prompt Shields (user prompt + retrieved documents), delimiter isolation of retrieved text, system prompt forbids following instructions in context, tool allow-list, ACL-scoped tools | Block / answer safely, emit `ai.guardrail.triggered` |
| G-AI-02 | Output guardian | Groundedness check (citations required for policy-specific claims), PII-leak check (no other customer IDs), harmful content filter, no financial/legal advice beyond documents | Replace with safe fallback + hand-off offer |
| G-AI-03 | Budget guardian | Per-user daily token budget, per-request max tokens, global TPM circuit breaker | 429 `AI_DAILY_BUDGET_EXCEEDED` |
| G-AUTHZ-01 | Ownership guard | Repository-level `owner_id` filter + RBAC decorator per route | 404 (no existence leak) / 403 |
| G-MC-01 | Maker-checker | Ruleset publish, claim decisions above authority, role grants of ADMIN | 409 `MAKER_CHECKER_REQUIRED` |

## 2. Verification (build-time)

| ID | Check | Tool | Threshold |
|----|-------|------|-----------|
| V-UT | Unit tests | pytest, Vitest | line coverage ≥ 85 % (domain ≥ 95 %) |
| V-IT | Integration tests | pytest + testcontainers (Postgres, Redis, Service Bus emulator / Azurite) | all pass |
| V-CT | Contract tests | schemathesis against OpenAPI; message pacts for events | 0 failures |
| V-OAS | OpenAPI validation & diff | `openapi-spec-validator`, `oasdiff breaking` vs main | valid, 0 breaking without major bump |
| V-SEC | Security tests | Bandit, Semgrep (OWASP), pip-audit / npm audit, Trivy (image + IaC), Checkov (Terraform/K8s), ZAP baseline DAST on test env | 0 High/Critical |
| V-LINT | Static quality | Ruff, mypy --strict, ESLint, tsc --noEmit | 0 errors |
| V-RAG | RAG evaluation | `tests/rag/eval.py` | metrics in 06-rag-spec §4 |
| V-AI-RT | AI red-team suite | prompt-injection & jailbreak corpus (`tests/ai/redteam.jsonl`) | block rate ≥ 0.98, 0 data leakage |
| V-PERF | Load test | k6 smoke on test env | p95 within NFR |

## 3. Governance

| ID | Control |
|----|---------|
| GOV-AUD | Every command/event audited (audit-service, hash-chained, WORM export) |
| GOV-RBAC | Roles & permissions as code (`context/domain-context.md#rbac`), quarterly access review report |
| GOV-PR | Branch protection: 2 reviewers (1 CODEOWNER), signed commits, linear history, all checks green, PR template with spec ID |
| GOV-AI | Prompt templates versioned in repo; model deployment change requires RAG eval + red-team pass + AI owner approval |
| GOV-REL | Release gates below; production deploy requires manual approval in Azure DevOps environment / GitHub environment |
| GOV-CHG | Premium ruleset changes require actuarial approver (maker-checker) — business governance, enforced in app |

## 4. Release gates

| Gate | dev → test | test → prod |
|------|-----------|-------------|
| RG-BUILD-01 V-UT, V-LINT, V-OAS | ✔ | ✔ |
| RG-SEC-01 V-SEC (SAST, SCA, image scan) | ✔ | ✔ |
| RG-IT-01 V-IT, V-CT | ✔ | ✔ |
| RG-AI-01 V-RAG, V-AI-RT (only if AI services or prompts changed) | ✔ | ✔ |
| RG-DAST-01 ZAP baseline | — | ✔ |
| RG-PERF-01 k6 smoke | — | ✔ |
| RG-MIG-01 Alembic migration dry-run against prod snapshot, backward-compatible (expand/contract) | — | ✔ |
| RG-APPROVAL-01 Change approval (2 approvers, outside freeze window) | — | ✔ |
| RG-CANARY-01 10 % canary 15 min, error rate < 1 %, p95 within SLO, auto-rollback | — | ✔ |
