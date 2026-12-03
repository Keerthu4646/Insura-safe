#!/usr/bin/env python3
"""Generate the AsyncAPI 3.0 event catalog (docs/api/asyncapi/asyncapi.yaml) from EVENTS below.

Keep EVENTS in sync with docs/specs/03-event-architecture.md §4 (CI check: tools/validate_specs.py).
"""
from __future__ import annotations

import pathlib

import yaml

# (type without prefix, producer, consumers, {field: json-schema-type})
EVENTS = [
    ("identity.user.registered.v1", "identity", ["customer", "notification"], {"user_id": "string", "email_hash": "string", "channel": "string"}),
    ("identity.user.email_verified.v1", "identity", ["customer"], {"user_id": "string"}),
    ("identity.user.locked.v1", "identity", ["api-gateway", "notification"], {"user_id": "string", "reason": "string"}),
    ("identity.user.roles_changed.v1", "identity", ["api-gateway", "admin"], {"user_id": "string", "roles_added": "array", "roles_removed": "array"}),
    ("identity.session.revoked.v1", "identity", ["api-gateway"], {"user_id": "string", "jti_list": "array"}),
    ("identity.password.reset_requested.v1", "identity", ["notification"], {"user_id": "string", "reset_token_ref": "string", "expires_at": "string"}),
    ("customer.customer.created.v1", "customer", ["analytics"], {"customer_id": "string", "user_id": "string"}),
    ("customer.customer.updated.v1", "customer", ["policy"], {"customer_id": "string", "changed_fields": "array"}),
    ("customer.kyc.submitted.v1", "customer", ["admin"], {"customer_id": "string", "kyc_id": "string"}),
    ("customer.kyc.verified.v1", "customer", ["policy"], {"customer_id": "string", "level": "string"}),
    ("customer.erasure.requested.v1", "customer", ["identity", "policy", "claims", "document", "notification", "ai-assistant"], {"customer_id": "string", "due_by": "string"}),
    ("quote.quote.created.v1", "quote", ["document", "notification"], {"quote_id": "string", "customer_id": "string", "product_code": "string", "total_premium": "string", "currency": "string", "valid_until": "string"}),
    ("quote.quote.recalculated.v1", "quote", ["document"], {"quote_id": "string", "version": "integer"}),
    ("quote.quote.accepted.v1", "quote", ["policy"], {"quote_id": "string", "quote_version": "integer", "customer_id": "string"}),
    ("quote.quote.expired.v1", "quote", ["analytics"], {"quote_id": "string"}),
    ("premium.ruleset.drafted.v1", "premium", ["admin"], {"ruleset_id": "string", "product_code": "string"}),
    ("premium.ruleset.published.v1", "premium", ["quote", "policy"], {"ruleset_id": "string", "product_code": "string", "effective_from": "string"}),
    ("premium.ruleset.retired.v1", "premium", ["quote"], {"ruleset_id": "string"}),
    ("premium.premium.calculated.v1", "premium", ["analytics", "audit"], {"product_code": "string", "purpose": "string", "reference_id": "string", "ruleset_id": "string", "ruleset_version": "string", "total_premium": "string", "currency": "string"}),
    ("premium.risk_ruleset.drafted.v1", "premium", ["admin"], {"ruleset_id": "string", "name": "string", "maker_id": "string"}),
    ("premium.risk_ruleset.published.v1", "premium", ["admin", "audit"], {"ruleset_id": "string", "effective_from": "string"}),
    ("policy.proposal.submitted.v1", "policy", ["analytics"], {"proposal_id": "string", "risk_score": "integer"}),
    ("policy.proposal.referred.v1", "policy", ["admin", "notification"], {"proposal_id": "string", "reasons": "array"}),
    ("policy.proposal.approved.v1", "policy", ["payment"], {"proposal_id": "string", "customer_id": "string", "premium_total": "string", "currency": "string", "plan": "string"}),
    ("policy.proposal.declined.v1", "policy", ["notification", "payment"], {"proposal_id": "string", "reason_code": "string"}),
    ("policy.policy.issued.v1", "policy", ["document", "notification", "claims", "payment"], {"policy_id": "string", "policy_no": "string", "customer_id": "string", "product_code": "string", "start_date": "string", "end_date": "string", "sum_insured": "string"}),
    ("policy.policy.endorsed.v1", "policy", ["document", "claims", "payment"], {"policy_id": "string", "endorsement_id": "string", "premium_delta": "string"}),
    ("policy.policy.cancelled.v1", "policy", ["payment", "claims", "notification"], {"policy_id": "string", "reason": "string", "effective_date": "string", "refund_basis": "string"}),
    ("policy.policy.lapsed.v1", "policy", ["claims", "notification", "document"], {"policy_id": "string"}),
    ("policy.policy.renewal_due.v1", "policy", ["notification", "document", "payment"], {"policy_id": "string", "due_date": "string", "renewal_quote_id": "string"}),
    ("policy.policy.renewed.v1", "policy", ["claims", "analytics"], {"old_policy_id": "string", "new_policy_id": "string"}),
    ("payment.payment.succeeded.v1", "payment", ["policy", "notification", "document"], {"payment_id": "string", "purpose": "string", "reference_id": "string", "amount": "string", "currency": "string"}),
    ("payment.payment.failed.v1", "payment", ["policy", "notification"], {"payment_id": "string", "reference_id": "string", "failure_code": "string"}),
    ("payment.refund.completed.v1", "payment", ["policy", "notification"], {"refund_id": "string", "policy_id": "string", "amount": "string"}),
    ("payment.payout.completed.v1", "payment", ["claims", "notification"], {"payout_id": "string", "claim_id": "string", "amount": "string"}),
    ("payment.instalment.due.v1", "payment", ["notification"], {"schedule_id": "string", "instalment_no": "integer", "due_date": "string"}),
    ("payment.instalment.overdue.v1", "payment", ["policy"], {"schedule_id": "string", "policy_id": "string", "days_overdue": "integer"}),
    ("payment.invoice.issued.v1", "payment", ["document"], {"invoice_id": "string", "invoice_no": "string", "customer_id": "string", "reference_id": "string", "description": "string", "amount": "string", "annual_total": "string", "currency": "string", "plan": "string", "due_date": "string"}),
    ("payment.schedule.created.v1", "payment", ["document"], {"schedule_id": "string", "policy_id": "string", "policy_no": "string", "customer_id": "string", "plan": "string", "total": "string", "currency": "string", "instalments": "array"}),
    ("claims.claim.submitted.v1", "claims", ["notification", "admin"], {"claim_id": "string", "claim_no": "string", "policy_id": "string", "claim_type": "string", "amount_claimed": "string"}),
    ("claims.claim.triaged.v1", "claims", ["admin"], {"claim_id": "string", "fraud_score": "integer", "route": "string"}),
    ("claims.claim.assigned.v1", "claims", ["notification"], {"claim_id": "string", "adjuster_id": "string"}),
    ("claims.claim.approved.v1", "claims", ["payment", "document", "notification"], {"claim_id": "string", "customer_id": "string", "amount_approved": "string"}),
    ("claims.claim.rejected.v1", "claims", ["document", "notification"], {"claim_id": "string", "reason_codes": "array"}),
    ("claims.claim.settled.v1", "claims", ["document", "notification"], {"claim_id": "string", "payout_id": "string"}),
    ("claims.claim.withdrawn.v1", "claims", ["notification"], {"claim_id": "string"}),
    ("document.document.stored.v1", "document", ["rag", "claims", "customer"], {"doc_id": "string", "version": "integer", "container": "string", "blob_path": "string", "doc_type": "string", "owner_id": "string", "visibility": "string"}),
    ("document.document.generated.v1", "document", ["rag", "notification"], {"doc_id": "string", "version": "integer", "doc_type": "string", "entity_ref": "string", "owner_id": "string"}),
    ("document.document.deleted.v1", "document", ["rag"], {"doc_id": "string"}),
    ("document.document.downloaded.v1", "document", ["audit"], {"doc_id": "string", "version": "integer", "by": "string"}),
    ("document.document.legal_hold_changed.v1", "document", ["audit"], {"doc_id": "string", "enabled": "boolean", "reason": "string"}),
    ("rag.document.indexed.v1", "rag", ["document", "analytics"], {"doc_id": "string", "version": "integer", "chunk_count": "integer"}),
    ("rag.document.index_failed.v1", "rag", ["document", "admin"], {"doc_id": "string", "error": "string"}),
    ("notification.delivery.sent.v1", "notification", ["analytics"], {"notification_id": "string", "channel": "string"}),
    ("notification.delivery.failed.v1", "notification", ["analytics"], {"notification_id": "string", "channel": "string", "error": "string"}),
    ("admin.user.provision_requested.v1", "admin", ["identity"], {"email": "string", "roles": "array"}),
    ("admin.approval.decided.v1", "admin", ["policy", "premium", "claims", "payment", "identity"], {"task_id": "string", "type": "string", "subject_ref": "string", "decision": "string"}),
    ("admin.setting.changed.v1", "admin", ["*"], {"key": "string", "scope": "string"}),
    ("audit.integrity.violation.v1", "audit", ["admin", "notification"], {"segment": "string", "expected_hash": "string"}),
    ("analytics.report.generated.v1", "analytics", ["notification"], {"report_id": "string", "blob_path": "string"}),
    ("ai.conversation.started.v1", "ai-assistant", ["analytics"], {"conversation_id": "string", "user_id": "string"}),
    ("ai.message.answered.v1", "ai-assistant", ["analytics"], {"conversation_id": "string", "tokens_in": "integer", "tokens_out": "integer", "latency_ms": "integer", "grounded": "boolean"}),
    ("ai.guardrail.triggered.v1", "ai-assistant", ["analytics", "admin"], {"conversation_id": "string", "guardrail": "string", "action": "string"}),
    ("ai.handoff.requested.v1", "ai-assistant", ["admin", "notification"], {"conversation_id": "string", "reason": "string"}),
    ("ai.task.completed.v1", "ai-assistant", ["analytics", "audit"], {"task": "string", "reference_id": "string", "user_id": "string", "mode": "string", "grounded": "boolean", "tokens": "integer", "prompt_version": "string"}),
]


def _name(t: str) -> str:
    return "".join(p.capitalize() for p in t.replace(".v1", "").replace("_", ".").split("."))


def build() -> dict:
    topics = sorted({t.split(".")[0] for t, *_ in EVENTS})
    channels, operations, messages = {}, {}, {}
    for topic in topics:
        channels[topic] = {"address": topic, "description": f"Service Bus topic `{topic}` (Kafka topic of same name)", "messages": {}}
    for t, producer, consumers, fields in EVENTS:
        m = _name(t)
        props = {k: ({"type": "array", "items": {"type": "string"}} if v == "array" else {"type": v}) for k, v in fields.items()}
        messages[m] = {
            "name": m,
            "title": f"insurasafe.{t}",
            "contentType": "application/cloudevents+json",
            "headers": {"$ref": "#/components/schemas/CloudEventHeaders"},
            "payload": {"allOf": [{"$ref": "#/components/schemas/Envelope"},
                                  {"type": "object", "properties": {"type": {"const": f"insurasafe.{t}"},
                                                                    "data": {"type": "object", "properties": props, "required": list(fields)}}}]},
            "x-producer": f"{producer}-service" if producer not in ("api-gateway",) else producer,
            "x-consumers": [c if c in ("*", "api-gateway") else f"{c}-service" for c in consumers] + ["audit-service", "analytics-service"],
        }
        topic = t.split(".")[0]
        channels[topic]["messages"][m] = {"$ref": f"#/components/messages/{m}"}
        operations[f"publish{m}"] = {"action": "send", "channel": {"$ref": f"#/channels/{topic}"},
                                     "messages": [{"$ref": f"#/channels/{topic}/messages/{m}"}]}
    return {
        "asyncapi": "3.0.0",
        "info": {"title": "InsuraSafe Domain Events", "version": "1.0.0",
                 "description": "CloudEvents 1.0 envelope over Azure Service Bus topics. See docs/specs/03-event-architecture.md."},
        "defaultContentType": "application/cloudevents+json",
        "servers": {"servicebus": {"host": "sb-insurasafe-{env}.servicebus.windows.net", "protocol": "amqps",
                                   "variables": {"env": {"enum": ["dev", "test", "prod"], "default": "dev"}}}},
        "channels": channels,
        "operations": operations,
        "components": {
            "schemas": {
                "Envelope": {"type": "object",
                             "required": ["specversion", "id", "type", "source", "time", "tenantid", "correlationid", "actorid", "aggregateid", "data"],
                             "properties": {"specversion": {"const": "1.0"}, "id": {"type": "string"}, "type": {"type": "string"},
                                            "source": {"type": "string"}, "subject": {"type": "string"}, "time": {"type": "string", "format": "date-time"},
                                            "tenantid": {"type": "string"}, "correlationid": {"type": "string"}, "causationid": {"type": "string"},
                                            "actorid": {"type": "string"}, "aggregateid": {"type": "string"}, "aggregateversion": {"type": "integer"},
                                            "data": {"type": "object"}}},
                "CloudEventHeaders": {"type": "object", "properties": {"type": {"type": "string"}, "SessionId": {"type": "string"}}},
            },
            "messages": messages,
        },
    }


if __name__ == "__main__":
    out = pathlib.Path("docs/api/asyncapi/asyncapi.yaml")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(build(), sort_keys=False, width=120))
    print(f"wrote {out} ({len(EVENTS)} events)")
