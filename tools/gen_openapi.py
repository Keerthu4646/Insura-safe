#!/usr/bin/env python3
"""Generate OpenAPI 3.1 documents for every InsuraSafe service from a compact spec table.

Usage:  python tools/gen_openapi.py  [--out docs/api/openapi]
The generated YAML files are the API source of truth (see docs/specs/04-api-spec.md).
Re-run after editing SERVICES below; CI fails if generated output differs from committed files.
"""
from __future__ import annotations

import argparse
import copy
import pathlib

import yaml

# ---------------------------------------------------------------- schema helpers
S = {"type": "string"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}
DATE = {"type": "string", "format": "date"}
DT = {"type": "string", "format": "date-time"}
EMAIL = {"type": "string", "format": "email", "maxLength": 254}
DEC = {"type": "string", "pattern": r"^-?\d{1,12}(\.\d{1,2})?$", "description": "Decimal as string"}
JSONOBJ = {"type": "object", "additionalProperties": True}


def ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def arr(item: dict) -> dict:
    return {"type": "array", "items": item}


def enum(*vals: str) -> dict:
    return {"type": "string", "enum": list(vals)}


def idp(prefix: str) -> dict:
    return {"type": "string", "pattern": f"^{prefix}_[0-9A-HJKMNP-TV-Z]{{26}}$"}


def obj(props: dict, required: list[str] | None = None, extra: bool = False) -> dict:
    o = {"type": "object", "properties": props, "additionalProperties": extra}
    if required:
        o["required"] = required
    return o


COMMON_SCHEMAS = {
    "Problem": obj(
        {
            "type": {"type": "string", "format": "uri"},
            "title": S,
            "status": INT,
            "detail": S,
            "instance": S,
            "code": S,
            "correlation_id": S,
            "errors": arr(obj({"field": S, "message": S, "code": S})),
        },
        ["type", "title", "status", "code"],
    ),
    "Money": obj({"amount": DEC, "currency": {"type": "string", "pattern": "^[A-Z]{3}$"}}, ["amount", "currency"]),
    "Health": obj({"status": enum("ok", "degraded", "down"), "checks": JSONOBJ}, ["status"]),
}

ERR = {
    400: "Malformed request",
    401: "Unauthenticated",
    403: "Forbidden",
    404: "Not found",
    409: "State conflict",
    412: "Precondition failed (ETag)",
    413: "Payload too large",
    415: "Unsupported media type",
    422: "Validation or business rule failure",
    423: "Locked",
    429: "Rate limited",
    500: "Internal error",
    503: "Upstream unavailable",
}

# ---------------------------------------------------------------- endpoint DSL
# (method, path, operation, summary, roles, request_schema|None, (status, response_schema|None), options)
# options: idem (Idempotency-Key), public (no auth), page (cursor pagination), etag (If-Match),
#          errs (extra error codes), multipart, sse, redirect, query (list of (name, schema, required))
E = tuple


def page_of(item: str) -> dict:
    return obj({"items": arr(ref(item)), "next_cursor": {"type": ["string", "null"]}}, ["items"])


SERVICES: dict[str, dict] = {}

# ============================================================== api-gateway
SERVICES["api-gateway"] = dict(
    port=8000, title="API Gateway",
    desc="Edge gateway: JWT verification, routing, rate limiting. Proxies /v1/** to services (see docs/specs/04-api-spec.md §3).",
    schemas={"Route": obj({"prefix": S, "upstream": S, "auth": BOOL, "rate_limit_per_min": INT}, ["prefix", "upstream"])},
    endpoints=[E(("get", "/v1/gateway/routes", "gateway.routes.list", "List routing table", ["ADMIN"], None, (200, {"type": "array", "items": ref("Route")}), {}))],
)

# ============================================================== identity
SERVICES["identity-service"] = dict(
    port=8001, title="Identity Service", desc="Authentication, tokens, MFA, users and roles.",
    schemas={
        "RegisterRequest": obj({"email": EMAIL, "password": {"type": "string", "minLength": 12, "maxLength": 128, "writeOnly": True},
                                "first_name": {"type": "string", "maxLength": 80}, "last_name": {"type": "string", "maxLength": 80},
                                "phone_e164": {"type": "string", "pattern": r"^\+[1-9]\d{7,14}$"}, "accept_terms_version": S},
                               ["email", "password", "first_name", "last_name", "accept_terms_version"]),
        "Accepted": obj({"message": S}, ["message"]),
        "LoginRequest": obj({"email": EMAIL, "password": {"type": "string", "writeOnly": True}}, ["email", "password"]),
        "TokenResponse": obj({"access_token": S, "token_type": enum("Bearer"), "expires_in": INT, "id_token": S,
                              "mfa_required": BOOL, "mfa_token": S}, ["token_type"]),
        "MfaVerifyRequest": obj({"mfa_token": S, "code": {"type": "string", "pattern": r"^\d{6}$"}}, ["mfa_token", "code"]),
        "ForgotRequest": obj({"email": EMAIL}, ["email"]),
        "ResetRequest": obj({"token": S, "new_password": {"type": "string", "minLength": 12, "writeOnly": True}}, ["token", "new_password"]),
        "VerifyEmailRequest": obj({"token": S}, ["token"]),
        "Jwks": obj({"keys": arr(JSONOBJ)}, ["keys"]),
        "User": obj({"id": idp("usr"), "email": EMAIL, "email_verified": BOOL, "status": enum("PENDING", "ACTIVE", "LOCKED", "DISABLED"),
                     "user_type": enum("CUSTOMER", "STAFF", "SYSTEM"), "roles": arr(S), "mfa_enabled": BOOL, "created_at": DT},
                    ["id", "email", "status", "user_type", "roles"]),
        "UserPage": page_of("User"),
        "CreateStaffUser": obj({"email": EMAIL, "first_name": S, "last_name": S, "roles": arr(S)}, ["email", "roles"]),
        "UpdateUser": obj({"status": enum("ACTIVE", "DISABLED")}),
        "RoleAssignment": obj({"add": arr(S), "remove": arr(S), "reason": S}, ["reason"]),
        "LockRequest": obj({"reason": S, "until": DT}, ["reason"]),
        "EntraExchangeRequest": obj({"id_token": {"type": "string", "description": "Microsoft Entra ID token obtained by MSAL (aud = SPA client id)"}}, ["id_token"]),
    },
    endpoints=[
        E(("post", "/v1/auth/register", "identity.auth.register", "Register a customer account", [], "RegisterRequest", (202, "Accepted"), {"public": True, "errs": [422, 429]})),
        E(("post", "/v1/auth/verify-email", "identity.auth.verifyEmail", "Verify e-mail with token", [], "VerifyEmailRequest", (204, None), {"public": True, "errs": [422]})),
        E(("post", "/v1/auth/login", "identity.auth.login", "Password login (may require MFA)", [], "LoginRequest", (200, "TokenResponse"), {"public": True, "errs": [401, 423, 429]})),
        E(("post", "/v1/auth/mfa/verify", "identity.auth.mfaVerify", "Complete MFA challenge", [], "MfaVerifyRequest", (200, "TokenResponse"), {"public": True, "errs": [401, 429]})),
        E(("post", "/v1/auth/entra/exchange", "identity.auth.entraExchange", "Exchange a Microsoft Entra ID token (MSAL) for InsuraSafe tokens; app roles map to platform roles, user provisioned just-in-time", [], "EntraExchangeRequest", (200, "TokenResponse"), {"public": True, "errs": [401, 404, 429]})),
        E(("post", "/v1/auth/mfa/enroll", "identity.auth.mfaEnroll", "Start TOTP enrolment (returns secret + otpauth URI)", ["ANY"], None, (200, {"type": "object", "properties": {"secret": S, "otpauth_uri": S}}), {})),
        E(("post", "/v1/auth/mfa/confirm", "identity.auth.mfaConfirm", "Confirm TOTP enrolment with a code", ["ANY"], obj({"code": {"type": "string", "pattern": r"^\d{6}$"}}, ["code"]), (204, None), {"errs": [422]})),
        E(("get", "/.well-known/openid-configuration", "identity.oidc.config", "OIDC discovery (subset)", [], None, (200, JSONOBJ), {"public": True})),
        E(("post", "/v1/auth/refresh", "identity.auth.refresh", "Rotate refresh token (HttpOnly cookie)", [], None, (200, "TokenResponse"), {"public": True, "errs": [401]})),
        E(("post", "/v1/auth/logout", "identity.auth.logout", "Revoke current session", ["ANY"], None, (204, None), {})),
        E(("post", "/v1/auth/password/forgot", "identity.password.forgot", "Request password reset", [], "ForgotRequest", (202, "Accepted"), {"public": True, "errs": [429]})),
        E(("post", "/v1/auth/password/reset", "identity.password.reset", "Reset password with token", [], "ResetRequest", (204, None), {"public": True, "errs": [422]})),
        E(("get", "/.well-known/jwks.json", "identity.jwks.get", "Public signing keys", [], None, (200, "Jwks"), {"public": True})),
        E(("get", "/v1/users/me", "identity.users.me", "Current user", ["ANY"], None, (200, "User"), {})),
        E(("get", "/v1/admin/users", "identity.adminUsers.list", "List users", ["ADMIN", "SUPPORT"], None, (200, "UserPage"), {"page": True, "query": [("status", S, False), ("role", S, False), ("q", S, False)]})),
        E(("post", "/v1/admin/users", "identity.adminUsers.create", "Create staff user (invite)", ["ADMIN"], "CreateStaffUser", (201, "User"), {"idem": True, "errs": [409, 422]})),
        E(("patch", "/v1/admin/users/{user_id}", "identity.adminUsers.update", "Enable/disable user", ["ADMIN"], "UpdateUser", (200, "User"), {"etag": True, "errs": [404, 409]})),
        E(("post", "/v1/admin/users/{user_id}/roles", "identity.adminUsers.assignRoles", "Add/remove roles (ADMIN grants need maker-checker)", ["ADMIN"], "RoleAssignment", (200, "User"), {"errs": [404, 409]})),
        E(("post", "/v1/admin/users/{user_id}/lock", "identity.adminUsers.lock", "Lock user and revoke sessions", ["ADMIN", "SUPPORT"], "LockRequest", (200, "User"), {"errs": [404]})),
        E(("post", "/v1/admin/users/{user_id}/unlock", "identity.adminUsers.unlock", "Unlock user", ["ADMIN", "SUPPORT"], None, (200, "User"), {"errs": [404]})),
    ],
)

# ============================================================== customer
ADDRESS = obj({"id": idp("adr"), "type": enum("RESIDENTIAL", "CORRESPONDENCE", "RISK_LOCATION"), "line1": {"type": "string", "maxLength": 120},
               "line2": {"type": "string", "maxLength": 120}, "city": S, "state": S, "postal_code": S,
               "country": {"type": "string", "pattern": "^[A-Z]{2}$"}, "is_primary": BOOL}, ["type", "line1", "city", "postal_code", "country"])
SERVICES["customer-service"] = dict(
    port=8002, title="Customer Service", desc="Customer profile, addresses, nominees, KYC and consents.",
    schemas={
        "Customer": obj({"id": idp("cus"), "user_id": idp("usr"), "first_name": S, "last_name": S, "dob": DATE,
                         "gender": enum("FEMALE", "MALE", "OTHER", "UNDISCLOSED"), "phone_e164": S, "email": EMAIL,
                         "national_id_last4": {"type": "string", "pattern": r"^\d{4}$", "readOnly": True},
                         "kyc_status": enum("NONE", "PENDING", "VERIFIED", "REJECTED"), "preferred_language": S, "version": INT, "updated_at": DT},
                        ["id", "first_name", "last_name", "kyc_status"]),
        "CustomerPatch": obj({"first_name": S, "last_name": S, "dob": DATE, "gender": enum("FEMALE", "MALE", "OTHER", "UNDISCLOSED"),
                              "phone_e164": {"type": "string", "pattern": r"^\+[1-9]\d{7,14}$"}, "preferred_language": S}),
        "Address": ADDRESS,
        "Nominee": obj({"id": idp("nom"), "name": S, "relationship": enum("SPOUSE", "CHILD", "PARENT", "SIBLING", "OTHER"), "dob": DATE,
                        "share_pct": {"type": "number", "exclusiveMinimum": 0, "maximum": 100}}, ["name", "relationship", "share_pct"]),
        "NomineeSet": obj({"nominees": {"type": "array", "items": ref("Nominee"), "minItems": 1, "maxItems": 5}}, ["nominees"]),
        "KycSubmission": obj({"method": enum("DOCUMENT", "DIGILOCKER", "VIDEO", "CKYC"), "id_type": S,
                              "id_number": {"type": "string", "writeOnly": True}, "document_id": idp("doc")}, ["method", "id_type"]),
        "KycStatus": obj({"kyc_id": S, "status": enum("PENDING", "VERIFIED", "REJECTED")}, ["kyc_id", "status"]),
        "Consent": obj({"purpose": enum("MARKETING_EMAIL", "MARKETING_SMS", "DATA_PROCESSING", "AI_ASSISTANT"), "granted": BOOL, "policy_version": S, "at": DT}, ["purpose", "granted"]),
        "ConsentList": obj({"items": arr(ref("Consent"))}, ["items"]),
        "CustomerPage": page_of("Customer"),
        "ErasureRequest": obj({"reason": S, "confirm": {"const": True}}, ["confirm"]),
        "Accepted": obj({"message": S, "request_id": S}, ["message"]),
    },
    endpoints=[
        E(("get", "/v1/customers/me", "customer.me.get", "Get my profile", ["CUSTOMER"], None, (200, "Customer"), {})),
        E(("patch", "/v1/customers/me", "customer.me.update", "Update my profile", ["CUSTOMER"], "CustomerPatch", (200, "Customer"), {"etag": True})),
        E(("get", "/v1/customers/me/addresses", "customer.addresses.list", "List my addresses", ["CUSTOMER"], None, (200, {"type": "array", "items": ref("Address")}), {})),
        E(("post", "/v1/customers/me/addresses", "customer.addresses.create", "Add address", ["CUSTOMER"], "Address", (201, "Address"), {})),
        E(("put", "/v1/customers/me/addresses/{address_id}", "customer.addresses.replace", "Replace address", ["CUSTOMER"], "Address", (200, "Address"), {"errs": [404]})),
        E(("delete", "/v1/customers/me/addresses/{address_id}", "customer.addresses.delete", "Delete address", ["CUSTOMER"], None, (204, None), {"errs": [404, 409]})),
        E(("get", "/v1/customers/me/nominees", "customer.nominees.get", "Get nominees", ["CUSTOMER"], None, (200, "NomineeSet"), {})),
        E(("put", "/v1/customers/me/nominees", "customer.nominees.replace", "Replace nominees (shares must total 100)", ["CUSTOMER"], "NomineeSet", (200, "NomineeSet"), {})),
        E(("post", "/v1/customers/me/kyc", "customer.kyc.submit", "Submit KYC", ["CUSTOMER"], "KycSubmission", (202, "KycStatus"), {"idem": True, "errs": [409]})),
        E(("get", "/v1/customers/me/consents", "customer.consents.list", "List consents", ["CUSTOMER"], None, (200, "ConsentList"), {})),
        E(("put", "/v1/customers/me/consents", "customer.consents.replace", "Update consents", ["CUSTOMER"], "ConsentList", (200, "ConsentList"), {})),
        E(("post", "/v1/customers/me/erasure-requests", "customer.erasure.request", "Request data erasure", ["CUSTOMER"], "ErasureRequest", (202, "Accepted"), {"errs": [409]})),
        E(("get", "/v1/admin/customers", "customer.admin.list", "Search customers", ["ADMIN", "SUPPORT", "UNDERWRITER", "CLAIMS_ADJUSTER"], None, (200, "CustomerPage"), {"page": True, "query": [("q", S, False), ("kyc_status", S, False)]})),
        E(("get", "/v1/admin/customers/{customer_id}", "customer.admin.get", "Get customer", ["ADMIN", "SUPPORT", "UNDERWRITER", "CLAIMS_ADJUSTER"], None, (200, "Customer"), {"errs": [404]})),
    ],
)

# ============================================================== policy
LINES = enum("MOTOR", "HEALTH", "LIFE", "HOME", "TRAVEL", "PERSONAL_ACCIDENT", "CYBER", "PET", "GADGET", "COMMERCIAL")
SERVICES["policy-service"] = dict(
    port=8003, title="Policy Service", desc="Product catalog, proposals, underwriting, issuance, endorsements, renewals, cancellations.",
    schemas={
        "Money": COMMON_SCHEMAS["Money"],
        "Coverage": obj({"code": S, "name": S, "mandatory": BOOL, "max_limit": ref("Money")}, ["code", "name", "mandatory"]),
        "Product": obj({"code": {"type": "string", "pattern": "^[A-Z]{3}-[A-Z0-9-]{2,12}$"}, "line": LINES, "name": S, "summary": S,
                        "version": INT, "coverages": arr(ref("Coverage")), "riders": arr(S), "eligibility": JSONOBJ,
                        "risk_schema": {"type": "object", "description": "JSON Schema for risk_details of this product"},
                        "wording_document_id": idp("doc"), "status": enum("ACTIVE", "WITHDRAWN")},
                       ["code", "line", "name", "version", "status"]),
        "ProposalRequest": obj({"quote_id": idp("quo"), "quote_version": INT, "declarations": obj({"health_disclosed": BOOL, "prior_claims_disclosed": BOOL, "truthful": {"const": True}}, ["truthful"]),
                                "payment_plan": enum("ANNUAL", "HALF_YEARLY", "QUARTERLY", "MONTHLY"), "nominee_ids": arr(S), "start_date": DATE},
                               ["quote_id", "quote_version", "declarations", "payment_plan", "start_date"]),
        "Proposal": obj({"id": idp("pro"), "quote_id": idp("quo"), "status": enum("SUBMITTED", "REFERRED", "APPROVED", "DECLINED", "AWAITING_PAYMENT", "ISSUED", "EXPIRED"),
                         "risk_score": {"type": "integer", "minimum": 0, "maximum": 100}, "risk_reasons": arr(S), "policy_id": {"type": ["string", "null"]}, "created_at": DT},
                        ["id", "status"]),
        "Policy": obj({"id": idp("pol"), "policy_no": {"type": "string", "pattern": r"^POL-[A-Z]{3}-\d{4}-\d{6}$"}, "product_code": S, "product_name": S,
                       "status": enum("ACTIVE", "GRACE", "LAPSED", "CANCELLED", "EXPIRED", "RENEWED"), "start_date": DATE, "end_date": DATE,
                       "sum_insured": ref("Money"), "annual_premium": ref("Money"), "payment_plan": S, "coverages": arr(JSONOBJ),
                       "insured_items": arr(JSONOBJ), "documents": arr(obj({"document_id": S, "doc_type": S, "version": INT})), "renewal_due_date": DATE},
                      ["id", "policy_no", "product_code", "status", "start_date", "end_date"]),
        "PolicyPage": page_of("Policy"),
        "SearchHit": obj({"kind": enum("MY_POLICY", "PRODUCT"), "id": S, "title": S, "snippet": S, "score": {"type": "number"}, "citations": arr(JSONOBJ)}, ["kind", "id", "title"]),
        "SearchResult": obj({"items": arr(ref("SearchHit")), "mode": enum("keyword", "semantic", "hybrid")}, ["items"]),
        "EndorsementRequest": obj({"type": enum("ADDRESS_CHANGE", "ADD_MEMBER", "REMOVE_MEMBER", "SUM_INSURED_CHANGE", "VEHICLE_DETAILS", "NOMINEE_CHANGE", "ADD_RIDER"),
                                   "changes": JSONOBJ, "effective_date": DATE}, ["type", "changes", "effective_date"]),
        "Endorsement": obj({"id": S, "seq": INT, "type": S, "status": enum("PENDING_PAYMENT", "PENDING_APPROVAL", "APPLIED", "REJECTED"), "premium_delta": ref("Money")}, ["id", "seq", "status"]),
        "CancelRequest": obj({"reason": enum("FREE_LOOK", "CUSTOMER_REQUEST", "SOLD_ASSET", "DUPLICATE", "OTHER"), "effective_date": DATE, "comment": S}, ["reason"]),
        "Cancellation": obj({"policy_id": S, "status": S, "refund_estimate": ref("Money")}, ["policy_id", "status"]),
        "RenewalResponse": obj({"renewal_quote_id": idp("quo"), "premium": ref("Money"), "changes": arr(S)}, ["renewal_quote_id"]),
        "ReviewItem": obj({"proposal_id": S, "customer_id": S, "product_code": S, "risk_score": INT, "risk_reasons": arr(S), "submitted_at": DT, "sla_due_at": DT}, ["proposal_id"]),
        "ReviewPage": page_of("ReviewItem"),
        "Decision": obj({"decision": enum("APPROVE", "APPROVE_WITH_LOADING", "DECLINE", "REQUEST_INFO"), "loading_pct": {"type": "number", "minimum": 0, "maximum": 150},
                         "exclusions": arr(S), "reason_code": S, "notes": {"type": "string", "maxLength": 2000}}, ["decision", "reason_code"]),
    },
    endpoints=[
        E(("get", "/v1/products", "policy.products.list", "List catalog products", [], None, (200, {"type": "array", "items": ref("Product")}), {"public": True, "query": [("line", S, False)]})),
        E(("get", "/v1/products/{product_code}", "policy.products.get", "Get product", [], None, (200, "Product"), {"public": True, "errs": [404]})),
        E(("post", "/v1/policies", "policy.proposals.create", "Submit proposal from accepted quote", ["CUSTOMER"], "ProposalRequest", (201, "Proposal"), {"idem": True, "errs": [409, 422]})),
        E(("get", "/v1/proposals/{proposal_id}", "policy.proposals.get", "Get proposal", ["CUSTOMER", "UNDERWRITER"], None, (200, "Proposal"), {"errs": [404]})),
        E(("get", "/v1/proposals", "policy.proposals.list", "My proposals", ["CUSTOMER"], None, (200, page_of("Proposal")), {})),
        E(("get", "/v1/policies/{policy_id}/history", "policy.policies.history", "Status history", ["CUSTOMER", "STAFF"], None, (200, {"type": "array", "items": JSONOBJ}), {"errs": [404]})),
        E(("get", "/v1/admin/policies", "policy.admin.list", "Search all policies", ["STAFF"], None, (200, "PolicyPage"), {"page": True, "query": [("status", S, False), ("q", S, False)]})),
        E(("get", "/v1/policies", "policy.policies.list", "List my policies", ["CUSTOMER"], None, (200, "PolicyPage"), {"page": True, "query": [("status", S, False), ("line", S, False)]})),
        E(("get", "/v1/policies/search", "policy.policies.search", "Search my policies and catalog (keyword + semantic via RAG)", ["CUSTOMER"], None, (200, "SearchResult"), {"query": [("q", {"type": "string", "minLength": 2, "maxLength": 300}, True), ("mode", enum("keyword", "semantic", "hybrid"), False)]})),
        E(("get", "/v1/policies/{policy_id}", "policy.policies.get", "Get policy", ["CUSTOMER", "UNDERWRITER", "CLAIMS_ADJUSTER", "SUPPORT"], None, (200, "Policy"), {"errs": [404]})),
        E(("post", "/v1/policies/{policy_id}/endorsements", "policy.endorsements.create", "Request endorsement", ["CUSTOMER"], "EndorsementRequest", (202, "Endorsement"), {"idem": True, "errs": [404, 409, 422]})),
        E(("post", "/v1/policies/{policy_id}/cancel", "policy.policies.cancel", "Cancel policy", ["CUSTOMER", "ADMIN"], "CancelRequest", (202, "Cancellation"), {"idem": True, "errs": [404, 409]})),
        E(("post", "/v1/policies/{policy_id}/renew", "policy.policies.renew", "Create renewal quote", ["CUSTOMER"], None, (201, "RenewalResponse"), {"idem": True, "errs": [404, 409]})),
        E(("get", "/v1/admin/policies/review-queue", "policy.admin.reviewQueue", "Referred proposals", ["UNDERWRITER", "ADMIN"], None, (200, "ReviewPage"), {"page": True})),
        E(("post", "/v1/admin/policies/{proposal_id}/decision", "policy.admin.decide", "Underwriting decision", ["UNDERWRITER"], "Decision", (200, "Proposal"), {"errs": [404, 409]})),
    ],
)

# ============================================================== quote
BREAKDOWN = obj({"base_premium": DEC, "loadings": arr(obj({"code": S, "amount": DEC})), "discounts": arr(obj({"code": S, "amount": DEC})),
                 "riders": arr(obj({"code": S, "amount": DEC})), "net_premium": DEC, "taxes": arr(obj({"code": S, "rate_pct": {"type": "number"}, "amount": DEC})),
                 "total_premium": DEC, "currency": S, "ruleset_id": S, "ruleset_version": S, "explanations": arr(S)},
                ["base_premium", "net_premium", "total_premium", "currency", "ruleset_version"])
SERVICES["quote-service"] = dict(
    port=8004, title="Quote Service", desc="Risk capture and versioned quotes. risk_details is validated against the product risk_schema.",
    schemas={
        "PremiumBreakdown": BREAKDOWN,
        "QuoteRequest": obj({"product_code": S, "sum_insured": DEC, "term_years": {"type": "integer", "minimum": 1, "maximum": 40},
                             "riders": arr(S), "risk_details": {"type": "object", "description": "Product-specific; see GET /v1/products/{code}.risk_schema"},
                             "channel": enum("WEB", "MOBILE", "AGENT", "ASSISTANT")}, ["product_code", "sum_insured", "risk_details"]),
        "Quote": obj({"id": idp("quo"), "product_code": S, "status": enum("QUOTED", "ACCEPTED", "EXPIRED", "SUPERSEDED"), "version": INT,
                      "valid_until": DATE, "sum_insured": DEC, "premium": ref("PremiumBreakdown"), "document_id": {"type": ["string", "null"]}, "created_at": DT},
                     ["id", "product_code", "status", "version", "valid_until", "premium"]),
        "QuotePage": page_of("Quote"),
        "CompareRequest": obj({"quote_ids": {"type": "array", "items": S, "minItems": 2, "maxItems": 4}}, ["quote_ids"]),
        "Comparison": obj({"quotes": arr(ref("Quote")), "matrix": arr(obj({"feature": S, "values": arr(S)}))}, ["quotes"]),
        "RecalcRequest": obj({"sum_insured": DEC, "riders": arr(S), "risk_details": JSONOBJ}),
    },
    endpoints=[
        E(("post", "/v1/quotes", "quote.quotes.create", "Create quote", ["CUSTOMER", "AGENT"], "QuoteRequest", (201, "Quote"), {"errs": [422, 503]})),
        E(("get", "/v1/quotes", "quote.quotes.list", "List my quotes", ["CUSTOMER", "AGENT"], None, (200, "QuotePage"), {"page": True, "query": [("status", S, False)]})),
        E(("get", "/v1/quotes/{quote_id}", "quote.quotes.get", "Get quote", ["CUSTOMER", "AGENT", "UNDERWRITER"], None, (200, "Quote"), {"errs": [404]})),
        E(("post", "/v1/quotes/{quote_id}/recalculate", "quote.quotes.recalculate", "Recalculate as new version", ["CUSTOMER", "AGENT"], "RecalcRequest", (200, "Quote"), {"errs": [404, 409, 422, 503]})),
        E(("post", "/v1/quotes/{quote_id}/accept", "quote.quotes.accept", "Accept quote", ["CUSTOMER"], None, (200, "Quote"), {"idem": True, "errs": [404, 409, 422]})),
        E(("post", "/v1/quotes/compare", "quote.quotes.compare", "Compare quotes", ["CUSTOMER", "AGENT"], "CompareRequest", (200, "Comparison"), {"errs": [404, 422]})),
    ],
)

# ============================================================== premium
SERVICES["premium-service"] = dict(
    port=8005, title="Premium Service", desc="Deterministic, versioned, explainable rating engine.",
    schemas={
        "PremiumBreakdown": BREAKDOWN,
        "CalculateRequest": obj({"product_code": S, "as_of": DATE, "sum_insured": DEC, "term_years": INT, "payment_plan": S, "riders": arr(S),
                                 "risk_details": JSONOBJ, "ruleset_id": {"type": "string", "description": "Pin a ruleset (renewal/quote honour)"}},
                                ["product_code", "sum_insured", "risk_details"]),
        "Ruleset": obj({"id": S, "product_code": S, "version": S, "status": enum("DRAFT", "PENDING_APPROVAL", "PUBLISHED", "RETIRED"),
                        "effective_from": DATE, "effective_to": {"type": ["string", "null"], "format": "date"}, "min_premium": DEC, "max_premium": DEC,
                        "base_rates": arr(JSONOBJ), "factors": arr(obj({"factor_code": S, "bands": arr(JSONOBJ)})),
                        "discounts": arr(obj({"code": S, "expression": S, "pct": {"type": "number"}, "cap_pct": {"type": "number"}, "priority": INT})),
                        "riders": arr(obj({"rider_code": S, "basis": enum("PCT_OF_BASE", "PER_MILLE_SI", "FLAT"), "rate": {"type": "number"}})),
                        "taxes": arr(obj({"tax_code": S, "rate_pct": {"type": "number"}})), "checksum": S},
                       ["product_code", "version", "effective_from"]),
        "RulesetPage": page_of("Ruleset"),
        "SimulateRequest": obj({"ruleset_id": S, "cases": {"type": "array", "items": ref("CalculateRequest"), "maxItems": 500}}, ["ruleset_id", "cases"]),
        "SimulateResult": obj({"results": arr(ref("PremiumBreakdown")), "vs_published": arr(obj({"case": INT, "delta_pct": {"type": "number"}}))}, ["results"]),
        "PublishRequest": obj({"comment": S}),
        "RulesetDiff": obj({"changes": arr(obj({"path": S, "from": {}, "to": {}}))}, ["changes"]),
        "RiskCondition": obj({"field": {"type": "string", "description": "dot-path into risk context, e.g. declarations.health_disclosed"},
                              "op": enum("eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "truthy", "falsy", "outside", "gt_field_times"),
                              "value": {}}, ["field", "op"]),
        "RiskRule": obj({"code": S, "description": S, "lines": arr(S), "products": arr(S), "exclude_products": arr(S),
                         "when": {"oneOf": [ref("RiskCondition"), arr(ref("RiskCondition"))], "description": "one condition or an AND-list"},
                         "weight": INT, "per_unit_field": S, "max_weight": INT, "outcome": {"type": ["string", "null"], "enum": ["REFER", "DECLINE", None]}},
                        ["code", "when"]),
        "RiskRulesetDefinition": obj({"bands": obj({"approve_below": INT, "decline_from": INT}, ["approve_below", "decline_from"]), "rules": arr(ref("RiskRule"))}, ["bands", "rules"]),
        "RiskRulesetIn": obj({"name": {"type": "string", "maxLength": 80}, "version": {"type": "string", "minLength": 1, "maxLength": 20},
                              "effective_from": DATE, "definition": ref("RiskRulesetDefinition")}, ["version", "effective_from", "definition"]),
        "RiskRuleset": obj({"id": S, "name": S, "version": S, "status": enum("DRAFT", "PENDING_APPROVAL", "PUBLISHED", "RETIRED"), "effective_from": DATE,
                            "effective_to": {"type": ["string", "null"], "format": "date"}, "definition": ref("RiskRulesetDefinition"), "checksum": S,
                            "maker_id": S, "checker_id": {"type": ["string", "null"]}, "updated_at": DT}, ["id", "version", "status", "definition"]),
        "RiskRulesetPage": page_of("RiskRuleset"),
        "RiskScoreRequest": obj({"product_code": S, "line": S, "sum_insured": {"type": ["string", "number"]}, "risk_details": JSONOBJ, "declarations": JSONOBJ,
                                 "duplicate_active": BOOL, "sanctions_hit": BOOL}, ["product_code", "line", "sum_insured"]),
        "RiskScore": obj({"score": INT, "decision": enum("APPROVE", "REFER", "DECLINE"), "category": enum("LOW", "MEDIUM", "HIGH", "VERY_HIGH"),
                          "hard_outcome": {"type": ["string", "null"]}, "reasons": arr(S), "rules_fired": arr(obj({"code": S, "weight": INT})),
                          "risk_ruleset_id": S, "risk_ruleset_version": S}, ["score", "decision", "category", "reasons"]),
        "RiskTestRequest": obj({"definition": ref("RiskRulesetDefinition"), "cases": {"type": "array", "items": ref("RiskScoreRequest"), "maxItems": 200}}, ["definition", "cases"]),
        "RiskTestResult": obj({"results": arr(ref("RiskScore"))}, ["results"]),
    },
    endpoints=[
        E(("post", "/v1/premium/calculate", "premium.calculate", "Calculate premium (internal & quote-service)", ["SYSTEM", "CUSTOMER", "AGENT"], "CalculateRequest", (200, "PremiumBreakdown"), {"errs": [404, 422]})),
        E(("post", "/v1/premium/simulate", "premium.simulate", "Simulate a draft ruleset over cases", ["PRICING_ANALYST", "ACTUARY"], "SimulateRequest", (200, "SimulateResult"), {"errs": [404, 422]})),
        E(("get", "/v1/admin/rulesets", "premium.rulesets.list", "List rulesets", ["PRICING_ANALYST", "ACTUARY", "ADMIN"], None, (200, "RulesetPage"), {"page": True, "query": [("product_code", S, False), ("status", S, False)]})),
        E(("post", "/v1/admin/rulesets", "premium.rulesets.create", "Create draft ruleset", ["PRICING_ANALYST"], "Ruleset", (201, "Ruleset"), {"errs": [422]})),
        E(("get", "/v1/admin/rulesets/{ruleset_id}", "premium.rulesets.get", "Get ruleset", ["PRICING_ANALYST", "ACTUARY", "ADMIN"], None, (200, "Ruleset"), {"errs": [404]})),
        E(("put", "/v1/admin/rulesets/{ruleset_id}", "premium.rulesets.update", "Update draft ruleset", ["PRICING_ANALYST"], "Ruleset", (200, "Ruleset"), {"etag": True, "errs": [404, 409, 422]})),
        E(("post", "/v1/admin/rulesets/{ruleset_id}/submit", "premium.rulesets.submit", "Submit for approval", ["PRICING_ANALYST"], None, (200, "Ruleset"), {"errs": [404, 409]})),
        E(("post", "/v1/admin/rulesets/{ruleset_id}/publish", "premium.rulesets.publish", "Approve & publish (checker ≠ maker)", ["ACTUARY"], "PublishRequest", (200, "Ruleset"), {"errs": [404, 409]})),
        E(("get", "/v1/admin/rulesets/{ruleset_id}/diff/{other_id}", "premium.rulesets.diff", "Diff two rulesets", ["PRICING_ANALYST", "ACTUARY"], None, (200, "RulesetDiff"), {"errs": [404]})),
        E(("post", "/v1/risk/score", "premium.risk.score", "Score underwriting risk with the published risk ruleset (APPROVE / REFER / DECLINE)", ["ANY"], "RiskScoreRequest", (200, "RiskScore"), {"errs": [422]})),
        E(("get", "/v1/admin/risk-rulesets", "premium.riskRulesets.list", "List risk rulesets", ["UNDERWRITER", "ACTUARY", "PRICING_ANALYST", "ADMIN"], None, (200, "RiskRulesetPage"), {"page": True, "query": [("status", S, False)]})),
        E(("post", "/v1/admin/risk-rulesets", "premium.riskRulesets.create", "Create draft risk ruleset (Configure Risk Rules)", ["UNDERWRITER", "PRICING_ANALYST"], "RiskRulesetIn", (201, "RiskRuleset"), {"errs": [422]})),
        E(("get", "/v1/admin/risk-rulesets/{ruleset_id}", "premium.riskRulesets.get", "Get risk ruleset", ["UNDERWRITER", "ACTUARY", "PRICING_ANALYST", "ADMIN"], None, (200, "RiskRuleset"), {"errs": [404]})),
        E(("put", "/v1/admin/risk-rulesets/{ruleset_id}", "premium.riskRulesets.update", "Update draft risk ruleset", ["UNDERWRITER", "PRICING_ANALYST"], "RiskRulesetIn", (200, "RiskRuleset"), {"etag": True, "errs": [404, 409, 422]})),
        E(("post", "/v1/admin/risk-rulesets/{ruleset_id}/submit", "premium.riskRulesets.submit", "Submit risk ruleset for approval (creates RISK_RULES_PUBLISH task)", ["UNDERWRITER", "PRICING_ANALYST"], None, (200, "RiskRuleset"), {"errs": [404, 409]})),
        E(("post", "/v1/admin/risk-rulesets/{ruleset_id}/publish", "premium.riskRulesets.publish", "Approve & publish risk ruleset (checker ≠ maker)", ["ACTUARY"], "PublishRequest", (200, "RiskRuleset"), {"errs": [403, 404, 409]})),
        E(("post", "/v1/admin/risk-rulesets/test", "premium.riskRulesets.test", "Dry-run a risk ruleset definition over test cases", ["UNDERWRITER", "PRICING_ANALYST", "ACTUARY"], "RiskTestRequest", (200, "RiskTestResult"), {"errs": [422]})),
    ],
)

# ============================================================== payment
SERVICES["payment-service"] = dict(
    port=8006, title="Payment Service", desc="Payment intents, provider checkout, webhooks, schedules, refunds and payouts. No card data stored.",
    schemas={
        "Money": COMMON_SCHEMAS["Money"],
        "IntentRequest": obj({"purpose": enum("NEW_POLICY", "INSTALMENT", "RENEWAL", "ENDORSEMENT"), "reference_id": S,
                              "method": enum("CARD", "UPI", "NETBANKING", "WALLET", "MANDATE"), "return_url": {"type": "string", "format": "uri"}},
                             ["purpose", "reference_id", "method"]),
        "PaymentIntent": obj({"id": idp("pay"), "purpose": S, "reference_id": S, "amount": ref("Money"),
                              "status": enum("CREATED", "PENDING", "SUCCEEDED", "FAILED", "HELD", "EXPIRED"), "provider": S,
                              "checkout": obj({"url": {"type": "string", "format": "uri"}, "client_secret": S, "expires_at": DT}),
                              "receipt_document_id": {"type": ["string", "null"]}, "created_at": DT}, ["id", "purpose", "amount", "status"]),
        "PaymentPage": page_of("PaymentIntent"),
        "Instalment": obj({"seq": INT, "due_date": DATE, "amount": ref("Money"), "status": enum("DUE", "PAID", "OVERDUE", "WAIVED", "CANCELLED"), "grace_until": DATE}, ["seq", "due_date", "amount", "status"]),
        "Schedule": obj({"policy_id": S, "plan": S, "total": ref("Money"), "instalments": arr(ref("Instalment"))}, ["policy_id", "instalments"]),
        "WebhookAck": obj({"received": BOOL}, ["received"]),
        "RefundRequest": obj({"transaction_id": S, "amount": DEC, "reason": enum("FREE_LOOK", "CANCELLATION", "DUPLICATE", "ISSUANCE_FAILED", "GOODWILL"), "comment": S}, ["transaction_id", "amount", "reason"]),
        "Refund": obj({"id": S, "status": enum("PENDING", "COMPLETED", "FAILED"), "amount": ref("Money")}, ["id", "status"]),
        "PayoutRequest": obj({"claim_id": S, "amount": DEC, "beneficiary_ref": S}, ["claim_id", "amount"]),
        "Payout": obj({"id": S, "claim_id": S, "status": enum("PENDING", "COMPLETED", "FAILED"), "amount": ref("Money")}, ["id", "status"]),
        "Reconciliation": obj({"date": DATE, "matched": INT, "unmatched": arr(JSONOBJ), "held": arr(JSONOBJ)}, ["date"]),
    },
    endpoints=[
        E(("post", "/v1/payments/intents", "payment.intents.create", "Create payment intent", ["CUSTOMER"], "IntentRequest", (201, "PaymentIntent"), {"idem": True, "errs": [404, 409, 422]})),
        E(("get", "/v1/payments/payables", "payment.payables.list", "Items I need to pay (first premium, instalments, endorsements)", ["CUSTOMER"], None, (200, {"type": "object", "properties": {"items": arr(JSONOBJ)}}), {})),
        E(("post", "/v1/payments/{payment_id}/mock/complete", "payment.mock.complete", "LOCAL ONLY (PAYMENT_PROVIDER=mock): simulate hosted checkout + signed webhook", ["CUSTOMER"], obj({"outcome": enum("SUCCESS", "FAILURE")}), (200, "PaymentIntent"), {"errs": [404, 422]})),
        E(("get", "/v1/admin/payments", "payment.admin.list", "List payments", ["FINANCE", "ADMIN"], None, (200, "PaymentPage"), {"query": [("status", S, False)]})),
        E(("get", "/v1/payments", "payment.payments.list", "List my payments", ["CUSTOMER"], None, (200, "PaymentPage"), {"page": True})),
        E(("get", "/v1/payments/{payment_id}", "payment.payments.get", "Get payment", ["CUSTOMER", "FINANCE"], None, (200, "PaymentIntent"), {"errs": [404]})),
        E(("post", "/v1/payments/webhooks/{provider}", "payment.webhooks.receive", "Provider webhook (HMAC-signed)", [], None, (200, "WebhookAck"), {"public": True, "webhook": True, "errs": [401]})),
        E(("get", "/v1/policies/{policy_id}/premium-schedule", "payment.schedules.get", "Premium schedule", ["CUSTOMER", "FINANCE"], None, (200, "Schedule"), {"errs": [404]})),
        E(("post", "/v1/admin/refunds", "payment.refunds.create", "Issue refund", ["FINANCE"], "RefundRequest", (201, "Refund"), {"idem": True, "errs": [404, 409, 422]})),
        E(("post", "/v1/admin/payouts", "payment.payouts.create", "Manual payout (normally event-driven)", ["FINANCE"], "PayoutRequest", (201, "Payout"), {"idem": True, "errs": [404, 409]})),
        E(("get", "/v1/admin/reconciliation", "payment.reconciliation.get", "Daily reconciliation", ["FINANCE"], None, (200, "Reconciliation"), {"query": [("date", DATE, True)]})),
    ],
)

# ============================================================== claims
SERVICES["claims-service"] = dict(
    port=8007, title="Claims Service", desc="FNOL, triage, assessment, decision and settlement tracking.",
    schemas={
        "Money": COMMON_SCHEMAS["Money"],
        "ClaimRequest": obj({"policy_id": idp("pol"), "claim_type": enum("OWN_DAMAGE", "THEFT", "THIRD_PARTY", "HOSPITALISATION_CASHLESS", "HOSPITALISATION_REIMBURSEMENT",
                                                                         "CRITICAL_ILLNESS", "DEATH", "ACCIDENTAL_DISABILITY", "PROPERTY_DAMAGE", "TRIP_CANCELLATION",
                                                                         "BAGGAGE_LOSS", "MEDICAL_EMERGENCY_ABROAD", "CYBER_FRAUD", "PET_VET", "GADGET_DAMAGE", "OTHER"),
                             "loss_date": DATE, "loss_location": S, "description": {"type": "string", "minLength": 20, "maxLength": 5000},
                             "amount_claimed": DEC, "items": arr(obj({"coverage_code": S, "description": S, "amount": DEC}, ["coverage_code", "amount"])),
                             "police_report_no": S, "hospital_name": S}, ["policy_id", "claim_type", "loss_date", "description", "amount_claimed"]),
        "Claim": obj({"id": idp("clm"), "claim_no": {"type": "string", "pattern": r"^CLM-\d{4}-\d{7}$"}, "policy_id": S, "claim_type": S,
                      "status": enum("SUBMITTED", "DOCS_PENDING", "UNDER_REVIEW", "ASSESSED", "APPROVED", "PARTIALLY_APPROVED", "REJECTED", "SETTLED", "WITHDRAWN", "REOPENED", "CLOSED"),
                      "loss_date": DATE, "amount_claimed": ref("Money"), "amount_approved": {"oneOf": [ref("Money"), {"type": "null"}]},
                      "required_documents": arr(obj({"category": S, "received": BOOL})), "reason_codes": arr(S), "sla_due_at": DT, "created_at": DT},
                     ["id", "claim_no", "policy_id", "status", "loss_date"]),
        "ClaimPage": page_of("Claim"),
        "AttachDocument": obj({"document_id": idp("doc"), "category": S}, ["document_id", "category"]),
        "WithdrawRequest": obj({"reason": S}, ["reason"]),
        "TimelineEntry": obj({"at": DT, "from_status": S, "to_status": S, "note": S}, ["at", "to_status"]),
        "QueueItem": obj({"claim_id": S, "claim_no": S, "product_code": S, "amount_claimed": ref("Money"), "fraud_score": INT, "route": enum("FAST_TRACK", "STANDARD", "SIU"), "sla_due_at": DT}, ["claim_id"]),
        "QueuePage": page_of("QueueItem"),
        "AssignRequest": obj({"adjuster_id": idp("usr")}, ["adjuster_id"]),
        "Assessment": obj({"assessed_amount": DEC, "deductions": arr(obj({"code": S, "amount": DEC, "reason": S})), "notes": S, "reserve_amount": DEC}, ["assessed_amount"]),
        "ClaimDecision": obj({"decision": enum("APPROVE", "PARTIAL", "REJECT"), "amount": DEC, "reason_codes": arr(S), "notes": S}, ["decision", "reason_codes"]),
    },
    endpoints=[
        E(("post", "/v1/claims", "claims.claims.create", "Submit claim (FNOL)", ["CUSTOMER"], "ClaimRequest", (201, "Claim"), {"idem": True, "errs": [404, 409, 422]})),
        E(("get", "/v1/claims", "claims.claims.list", "List my claims", ["CUSTOMER"], None, (200, "ClaimPage"), {"page": True, "query": [("status", S, False)]})),
        E(("get", "/v1/claims/{claim_id}", "claims.claims.get", "Get claim", ["CUSTOMER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER"], None, (200, "Claim"), {"errs": [404]})),
        E(("post", "/v1/claims/{claim_id}/documents", "claims.documents.attach", "Attach uploaded document", ["CUSTOMER", "CLAIMS_ADJUSTER"], "AttachDocument", (200, "Claim"), {"errs": [404, 409]})),
        E(("post", "/v1/claims/{claim_id}/withdraw", "claims.claims.withdraw", "Withdraw claim", ["CUSTOMER"], "WithdrawRequest", (200, "Claim"), {"errs": [404, 409]})),
        E(("get", "/v1/claims/{claim_id}/timeline", "claims.claims.timeline", "Status timeline", ["CUSTOMER", "CLAIMS_ADJUSTER"], None, (200, {"type": "array", "items": ref("TimelineEntry")}), {"errs": [404]})),
        E(("get", "/v1/admin/claims/queue", "claims.admin.queue", "Work queue", ["CLAIMS_ADJUSTER", "CLAIMS_MANAGER"], None, (200, "QueuePage"), {"page": True, "query": [("route", S, False), ("assigned_to", S, False)]})),
        E(("post", "/v1/admin/claims/{claim_id}/assign", "claims.admin.assign", "Assign adjuster", ["CLAIMS_MANAGER"], "AssignRequest", (200, "Claim"), {"errs": [404, 409]})),
        E(("post", "/v1/admin/claims/{claim_id}/assessment", "claims.admin.assess", "Record assessment", ["CLAIMS_ADJUSTER"], "Assessment", (200, "Claim"), {"errs": [404, 409, 422]})),
        E(("post", "/v1/admin/claims/{claim_id}/decision", "claims.admin.decide", "Decide claim (authority limits, 4-eyes above limit)", ["CLAIMS_ADJUSTER", "CLAIMS_MANAGER"], "ClaimDecision", (200, "Claim"), {"errs": [403, 404, 409, 422]})),
    ],
)

# ============================================================== notification
SERVICES["notification-service"] = dict(
    port=8008, title="Notification Service", desc="Templates, channels, preferences and delivery tracking.",
    schemas={
        "Notification": obj({"id": idp("ntf"), "category": S, "title": S, "body": S, "link": S, "read": BOOL, "created_at": DT}, ["id", "title", "read"]),
        "NotificationPage": page_of("Notification"),
        "Preference": obj({"channel": enum("EMAIL", "SMS", "IN_APP", "PUSH"), "category": enum("TRANSACTIONAL", "REMINDERS", "MARKETING"), "enabled": BOOL,
                           "quiet_hours": obj({"start": S, "end": S, "tz": S})}, ["channel", "category", "enabled"]),
        "Preferences": obj({"items": arr(ref("Preference"))}, ["items"]),
        "Template": obj({"id": S, "code": S, "channel": S, "locale": S, "subject": S, "body": S, "version": INT, "status": enum("DRAFT", "ACTIVE", "RETIRED")}, ["code", "channel", "locale", "body"]),
        "TemplatePage": page_of("Template"),
        "TestSend": obj({"template_code": S, "channel": S, "to": S, "sample_data": JSONOBJ}, ["template_code", "channel", "to"]),
        "Delivery": obj({"notification_id": S, "channel": S, "status": enum("QUEUED", "SENT", "DELIVERED", "FAILED", "SUPPRESSED"), "attempts": INT, "error": S, "at": DT}, ["notification_id", "status"]),
        "DeliveryPage": page_of("Delivery"),
        "Accepted": obj({"message": S}, ["message"]),
    },
    endpoints=[
        E(("get", "/v1/notifications", "notification.inbox.list", "My in-app notifications", ["ANY"], None, (200, "NotificationPage"), {"page": True, "query": [("unread", BOOL, False)]})),
        E(("post", "/v1/notifications/{notification_id}/read", "notification.inbox.read", "Mark read", ["ANY"], None, (204, None), {"errs": [404]})),
        E(("get", "/v1/notifications/preferences", "notification.preferences.get", "Get preferences", ["ANY"], None, (200, "Preferences"), {})),
        E(("put", "/v1/notifications/preferences", "notification.preferences.put", "Update preferences (transactional cannot be disabled)", ["ANY"], "Preferences", (200, "Preferences"), {"errs": [422]})),
        E(("get", "/v1/admin/notification-templates", "notification.templates.list", "List templates", ["ADMIN", "MARKETING"], None, (200, "TemplatePage"), {"page": True})),
        E(("post", "/v1/admin/notification-templates", "notification.templates.create", "Create template", ["ADMIN"], "Template", (201, "Template"), {"errs": [409, 422]})),
        E(("put", "/v1/admin/notification-templates/{template_id}", "notification.templates.update", "New template version", ["ADMIN"], "Template", (200, "Template"), {"etag": True, "errs": [404, 422]})),
        E(("post", "/v1/admin/notifications/test", "notification.test.send", "Send test notification", ["ADMIN"], "TestSend", (202, "Accepted"), {"errs": [404, 422]})),
        E(("get", "/v1/admin/notifications/deliveries", "notification.deliveries.list", "Delivery log", ["ADMIN", "SUPPORT"], None, (200, "DeliveryPage"), {"page": True, "query": [("status", S, False)]})),
    ],
)

# ============================================================== document
DOC = obj({"id": idp("doc"), "doc_type": enum("POLICY_SCHEDULE", "POLICY_WORDING", "CERTIFICATE", "ENDORSEMENT", "QUOTE", "RECEIPT", "RENEWAL_NOTICE",
                                             "GRACE_NOTICE", "LAPSE_NOTICE", "CLAIM_EVIDENCE", "CLAIM_LETTER", "KYC", "BROCHURE", "REPORT", "OTHER"),
           "title": S, "entity_type": enum("POLICY", "QUOTE", "CLAIM", "CUSTOMER", "PRODUCT", "PAYMENT"), "entity_id": S,
           "visibility": enum("PRIVATE", "PUBLIC_PRODUCT", "STAFF_ONLY"), "current_version": INT, "content_type": S, "size_bytes": INT,
           "sha256": S, "index_status": enum("PENDING", "INDEXED", "FAILED", "SKIPPED"), "legal_hold": BOOL, "created_at": DT},
          ["id", "doc_type", "title", "current_version"])
SERVICES["document-service"] = dict(
    port=8009, title="Document Service", desc="Upload, generation, versioning and secure download of documents in Azure Blob Storage.",
    schemas={
        "Document": DOC,
        "DocumentPage": page_of("Document"),
        "DocumentVersion": obj({"version": INT, "container": S, "blob_path": S, "sha256": S, "size_bytes": INT, "source": enum("UPLOAD", "GENERATED"), "created_at": DT, "created_by": S}, ["version", "sha256"]),
        "UploadForm": obj({"file": {"type": "string", "contentMediaType": "application/octet-stream"}, "doc_type": S, "entity_type": S, "entity_id": S, "title": S},
                          ["file", "doc_type", "entity_type", "entity_id"]),
        "LegalHold": obj({"enabled": BOOL, "reason": S}, ["enabled", "reason"]),
        "Template": obj({"id": S, "code": S, "doc_type": S, "version": INT, "status": S, "body": {"type": "string", "description": "Jinja2 HTML"}}, ["code", "doc_type"]),
        "TemplatePage": page_of("Template"),
        "Accepted": obj({"message": S}, ["message"]),
    },
    endpoints=[
        E(("post", "/v1/documents", "document.documents.upload", "Upload document (scanned, versioned)", ["CUSTOMER", "CLAIMS_ADJUSTER", "ADMIN"], "UploadForm", (201, "Document"), {"multipart": True, "idem": True, "errs": [413, 415, 422]})),
        E(("get", "/v1/documents", "document.documents.list", "List my documents", ["ANY"], None, (200, "DocumentPage"), {"page": True, "query": [("entity_type", S, False), ("entity_id", S, False), ("doc_type", S, False)]})),
        E(("get", "/v1/documents/{document_id}", "document.documents.get", "Get metadata", ["ANY"], None, (200, "Document"), {"errs": [404]})),
        E(("get", "/v1/documents/{document_id}/versions", "document.versions.list", "List versions", ["ANY"], None, (200, {"type": "array", "items": ref("DocumentVersion")}), {"errs": [404]})),
        E(("get", "/v1/documents/{document_id}/download", "document.documents.download", "Redirect to short-lived SAS URL", ["ANY"], None, (302, None), {"redirect": True, "errs": [404], "query": [("version", INT, False), ("mode", enum("redirect", "json"), False)]})),
        E(("get", "/v1/admin/documents", "document.admin.list", "Search all documents", ["ADMIN", "COMPLIANCE", "SUPPORT"], None, (200, "DocumentPage"), {"query": [("doc_type", S, False), ("index_status", S, False), ("q", S, False)]})),
        E(("post", "/v1/admin/documents/{document_id}/legal-hold", "document.admin.legalHold", "Set/clear legal hold", ["ADMIN", "COMPLIANCE"], "LegalHold", (200, "Document"), {"errs": [404]})),
        E(("post", "/v1/admin/documents/{document_id}/reindex", "document.admin.reindex", "Re-emit for RAG indexing", ["ADMIN"], None, (202, "Accepted"), {"errs": [404]})),
        E(("delete", "/v1/admin/documents/{document_id}", "document.admin.delete", "Delete (blocked by retention/legal hold)", ["ADMIN", "COMPLIANCE"], None, (204, None), {"errs": [404, 409]})),
        E(("get", "/v1/admin/document-templates", "document.templates.list", "List templates", ["ADMIN"], None, (200, "TemplatePage"), {"page": True})),
    ],
)

# ============================================================== rag
CITATION = obj({"n": INT, "doc_id": S, "version": INT, "title": S, "section": S, "page": INT, "download_url": S}, ["n", "doc_id", "version"])
SERVICES["rag-service"] = dict(
    port=8010, title="RAG Service", desc="Ingestion (chunk/embed/index) and ACL-filtered hybrid retrieval with citations.",
    schemas={
        "Citation": CITATION,
        "SearchRequest": obj({"query": {"type": "string", "minLength": 2, "maxLength": 1000}, "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 6},
                              "filters": obj({"doc_types": arr(S), "product_codes": arr(S), "policy_ids": arr(S)}), "mode": enum("vector", "keyword", "hybrid")}, ["query"]),
        "Chunk": obj({"chunk_id": S, "doc_id": S, "version": INT, "title": S, "section_path": S, "page_from": INT, "page_to": INT, "content": S, "score": {"type": "number"}}, ["chunk_id", "doc_id", "content", "score"]),
        "SearchResponse": obj({"chunks": arr(ref("Chunk")), "citations": arr(ref("Citation"))}, ["chunks"]),
        "IngestRequest": obj({"doc_id": S, "version": INT, "force": BOOL}, ["doc_id", "version"]),
        "IngestJob": obj({"job_id": S, "status": enum("QUEUED", "RUNNING", "INDEXED", "FAILED"), "stage": S}, ["job_id", "status"]),
        "RagStats": obj({"sources": INT, "chunks": INT, "failed_jobs": INT, "by_doc_type": JSONOBJ}, ["sources", "chunks"]),
        "EvalRequest": obj({"dataset": S}, ["dataset"]),
        "EvalResult": obj({"run_id": S, "metrics": obj({"recall_at_6": {"type": "number"}, "mrr": {"type": "number"}, "groundedness": {"type": "number"}, "leakage": INT})}, ["run_id", "metrics"]),
    },
    endpoints=[
        E(("post", "/v1/rag/search", "rag.search", "ACL-filtered hybrid search", ["ANY"], "SearchRequest", (200, "SearchResponse"), {"errs": [422]})),
        E(("post", "/v1/rag/ingest", "rag.ingest", "Queue ingestion of a document version", ["SYSTEM", "ADMIN"], "IngestRequest", (202, "IngestJob"), {"errs": [404]})),
        E(("get", "/v1/rag/documents/{doc_id}/chunks", "rag.chunks.list", "Inspect chunks", ["ADMIN"], None, (200, {"type": "array", "items": ref("Chunk")}), {"errs": [404]})),
        E(("delete", "/v1/rag/documents/{doc_id}", "rag.documents.delete", "Remove from index", ["SYSTEM", "ADMIN"], None, (204, None), {"errs": [404]})),
        E(("post", "/v1/admin/rag/reindex", "rag.admin.reindex", "Re-index all or by filter", ["ADMIN"], obj({"doc_types": arr(S)}), (202, "IngestJob"), {})),
        E(("get", "/v1/admin/rag/stats", "rag.admin.stats", "Index statistics", ["ADMIN"], None, (200, "RagStats"), {})),
        E(("post", "/v1/admin/rag/eval", "rag.admin.eval", "Run evaluation dataset", ["ADMIN", "AI_OWNER"], "EvalRequest", (202, "EvalResult"), {})),
    ],
)

# ============================================================== admin
SERVICES["admin-service"] = dict(
    port=8011, title="Admin Service", desc="Back-office aggregation, approvals inbox (maker-checker), staff provisioning, settings and feature flags.",
    schemas={
        "Dashboard": obj({"pending_approvals": INT, "referred_proposals": INT, "open_claims": INT, "claims_breaching_sla": INT, "gwp_mtd": DEC, "policies_in_force": INT, "ai_guardrail_hits_24h": INT}, ["pending_approvals"]),
        "ApprovalTask": obj({"id": S, "type": enum("PROPOSAL_REFERRAL", "RULESET_PUBLISH", "CLAIM_ABOVE_AUTHORITY", "ROLE_GRANT", "REFUND_ABOVE_LIMIT"), "subject_ref": S, "status": enum("OPEN", "APPROVED", "REJECTED", "EXPIRED"),
                             "maker_id": S, "required_role": S, "summary": S, "due_at": DT}, ["id", "type", "status"]),
        "ApprovalPage": page_of("ApprovalTask"),
        "ApprovalDecision": obj({"decision": enum("APPROVE", "REJECT"), "comment": {"type": "string", "maxLength": 2000}}, ["decision", "comment"]),
        "StaffProvision": obj({"email": EMAIL, "first_name": S, "last_name": S, "roles": {"type": "array", "items": S, "minItems": 1}, "justification": S}, ["email", "roles", "justification"]),
        "Accepted": obj({"message": S, "task_id": S}, ["message"]),
        "FeatureFlag": obj({"key": S, "enabled": BOOL, "description": S, "scope": S}, ["key", "enabled"]),
        "FeatureFlags": obj({"items": arr(ref("FeatureFlag"))}, ["items"]),
        "Setting": obj({"key": S, "value": {}, "scope": S}, ["key", "value"]),
        "Settings": obj({"items": arr(ref("Setting"))}, ["items"]),
    },
    endpoints=[
        E(("get", "/v1/admin/dashboard", "admin.dashboard.get", "Operational dashboard", ["STAFF"], None, (200, "Dashboard"), {})),
        E(("get", "/v1/admin/approvals", "admin.approvals.list", "My approval inbox", ["STAFF"], None, (200, "ApprovalPage"), {"page": True, "query": [("type", S, False), ("status", S, False)]})),
        E(("post", "/v1/admin/approvals/{task_id}/decide", "admin.approvals.decide", "Decide task (checker ≠ maker)", ["STAFF"], "ApprovalDecision", (200, "ApprovalTask"), {"errs": [403, 404, 409]})),
        E(("post", "/v1/admin/staff", "admin.staff.provision", "Request staff provisioning", ["ADMIN"], "StaffProvision", (202, "Accepted"), {"idem": True, "errs": [409, 422]})),
        E(("get", "/v1/admin/feature-flags", "admin.flags.list", "List feature flags", ["ADMIN"], None, (200, "FeatureFlags"), {})),
        E(("put", "/v1/admin/feature-flags", "admin.flags.update", "Update feature flags", ["SUPER_ADMIN"], "FeatureFlags", (200, "FeatureFlags"), {"etag": True})),
        E(("get", "/v1/admin/settings", "admin.settings.list", "List settings", ["ADMIN"], None, (200, "Settings"), {})),
        E(("put", "/v1/admin/settings", "admin.settings.update", "Update settings", ["SUPER_ADMIN"], "Settings", (200, "Settings"), {"etag": True, "errs": [422]})),
    ],
)

# ============================================================== audit
SERVICES["audit-service"] = dict(
    port=8012, title="Audit Service", desc="Append-only, hash-chained audit log with WORM exports.",
    schemas={
        "AuditEvent": obj({"seq": INT, "id": S, "occurred_at": DT, "actor_id": S, "actor_type": enum("USER", "STAFF", "SYSTEM"), "action": S, "entity_type": S, "entity_id": S,
                           "correlation_id": S, "payload_redacted": JSONOBJ, "prev_hash": S, "hash": S}, ["seq", "id", "occurred_at", "action", "hash"]),
        "AuditPage": page_of("AuditEvent"),
        "AuditRecord": obj({"action": S, "actor_id": S, "entity_type": S, "entity_id": S, "correlation_id": S, "payload": JSONOBJ}, ["action", "actor_id", "entity_type"]),
        "VerifyResult": obj({"from_seq": INT, "to_seq": INT, "valid": BOOL, "first_broken_seq": {"type": ["integer", "null"]}}, ["valid"]),
        "Export": obj({"id": S, "date": DATE, "blob_path": S, "sha256": S, "records": INT}, ["id", "date", "blob_path"]),
    },
    endpoints=[
        E(("get", "/v1/admin/audit/events", "audit.events.search", "Search audit events", ["AUDITOR", "COMPLIANCE"], None, (200, "AuditPage"), {"page": True, "query": [("actor_id", S, False), ("entity_type", S, False), ("entity_id", S, False), ("from", DT, False), ("to", DT, False)]})),
        E(("get", "/v1/admin/audit/verify", "audit.chain.verify", "Verify hash chain", ["AUDITOR"], None, (200, "VerifyResult"), {"query": [("from_seq", INT, False), ("to_seq", INT, False)]})),
        E(("post", "/v1/internal/audit/records", "audit.records.write", "Synchronous audit write (internal only)", ["SYSTEM"], "AuditRecord", (201, "AuditEvent"), {"errs": [422]})),
        E(("get", "/v1/admin/audit/exports", "audit.exports.list", "WORM exports", ["AUDITOR"], None, (200, {"type": "array", "items": ref("Export")}), {})),
        E(("post", "/v1/admin/audit/exports", "audit.exports.run", "Export a day to Blob audit-files (immutable)", ["AUDITOR"], None, (201, "Export"), {"errs": [409], "query": [("day", DATE, False)]})),
    ],
)

# ============================================================== analytics
SERVICES["analytics-service"] = dict(
    port=8013, title="Analytics Service", desc="KPI read models and report exports.",
    schemas={
        "Kpis": obj({"period": S, "gwp": DEC, "policies_in_force": INT, "new_policies": INT, "quote_conversion_pct": {"type": "number"}, "loss_ratio_pct": {"type": "number"},
                     "claim_tat_days_p50": {"type": "number"}, "renewal_ratio_pct": {"type": "number"}, "ai_grounded_pct": {"type": "number"}}, ["period"]),
        "Series": obj({"metric": S, "granularity": S, "points": arr(obj({"t": S, "v": {"type": "number"}, "dims": JSONOBJ}))}, ["metric", "points"]),
        "ReportRequest": obj({"type": enum("GWP_BY_PRODUCT", "CLAIMS_REGISTER", "LOSS_RATIO", "RENEWALS_DUE", "AI_USAGE", "REGULATORY_RETURN"), "from": DATE, "to": DATE,
                              "format": enum("CSV", "XLSX", "PDF"), "filters": JSONOBJ}, ["type", "from", "to", "format"]),
        "Report": obj({"id": S, "type": S, "status": enum("QUEUED", "RUNNING", "READY", "FAILED"), "blob_path": S, "created_at": DT}, ["id", "type", "status"]),
        "ReportPage": page_of("Report"),
    },
    endpoints=[
        E(("get", "/v1/admin/analytics/kpis", "analytics.kpis.get", "KPI summary", ["ANALYST", "ADMIN", "FINANCE"], None, (200, "Kpis"), {"query": [("from", DATE, True), ("to", DATE, True), ("product_code", S, False)]})),
        E(("get", "/v1/admin/analytics/timeseries", "analytics.series.get", "Time series", ["ANALYST", "ADMIN"], None, (200, "Series"), {"query": [("metric", S, True), ("granularity", enum("day", "week", "month"), False), ("from", DATE, True), ("to", DATE, True)]})),
        E(("post", "/v1/admin/reports", "analytics.reports.run", "Run report", ["ANALYST", "FINANCE", "COMPLIANCE"], "ReportRequest", (202, "Report"), {"idem": True, "errs": [422]})),
        E(("get", "/v1/admin/reports", "analytics.reports.list", "List reports", ["ANALYST", "FINANCE", "COMPLIANCE"], None, (200, "ReportPage"), {"page": True})),
        E(("get", "/v1/admin/reports/{report_id}/download", "analytics.reports.download", "Download report (SAS redirect)", ["ANALYST", "FINANCE", "COMPLIANCE"], None, (302, None), {"redirect": True, "errs": [404, 409]})),
    ],
)

# ============================================================== ai-assistant
SERVICES["ai-assistant-service"] = dict(
    port=8014, title="AI Assistant Service", desc="Grounded conversational assistant (Azure AI Foundry) with guardians and citations. Message endpoint streams Server-Sent Events.",
    schemas={
        "Citation": CITATION,
        "NewConversation": obj({"title": {"type": "string", "maxLength": 120}, "context": obj({"policy_id": S, "claim_id": S, "quote_id": S})}),
        "Conversation": obj({"id": idp("cnv"), "title": S, "status": enum("ACTIVE", "HANDED_OFF", "CLOSED"), "created_at": DT, "messages": arr(ref("Message"))}, ["id", "status"]),
        "ConversationPage": page_of("Conversation"),
        "UserMessage": obj({"content": {"type": "string", "minLength": 1, "maxLength": 4000}}, ["content"]),
        "Message": obj({"id": S, "role": enum("user", "assistant", "tool"), "content": S, "citations": arr(ref("Citation")), "grounded": BOOL,
                        "guardrail_flags": arr(S), "suggested_actions": arr(obj({"type": enum("OPEN_POLICY", "START_CLAIM", "GET_QUOTE", "HANDOFF"), "ref": S})), "created_at": DT},
                       ["id", "role", "content"]),
        "Feedback": obj({"rating": enum("UP", "DOWN"), "comment": {"type": "string", "maxLength": 1000}}, ["rating"]),
        "AiTaskResult": obj({"task": enum("POLICY_SUMMARY", "PREMIUM_EXPLANATION", "CLAIMS_ANALYSIS"), "content": S, "citations": arr(ref("Citation")),
                             "grounded": BOOL, "advisory_only": BOOL, "checks": arr(obj({"code": S, "status": enum("PASS", "WARN", "FAIL"), "detail": S})),
                             "model": S, "generated_at": DT}, ["task", "content"]),
        "AssistantMetrics": obj({"conversations": INT, "messages": INT, "grounded_pct": {"type": "number"}, "guardrail_hits": INT, "handoffs": INT, "tokens": INT, "thumbs_up_pct": {"type": "number"}}, ["conversations"]),
    },
    endpoints=[
        E(("post", "/v1/assistant/conversations", "assistant.conversations.create", "Start conversation", ["CUSTOMER", "STAFF"], "NewConversation", (201, "Conversation"), {"errs": [429]})),
        E(("get", "/v1/assistant/conversations", "assistant.conversations.list", "My conversations", ["CUSTOMER", "STAFF"], None, (200, "ConversationPage"), {"page": True})),
        E(("get", "/v1/assistant/conversations/{conversation_id}", "assistant.conversations.get", "Get conversation", ["CUSTOMER", "STAFF"], None, (200, "Conversation"), {"errs": [404]})),
        E(("post", "/v1/assistant/conversations/{conversation_id}/messages", "assistant.messages.send", "Send message; streams SSE events: token, citation, done, error", ["CUSTOMER", "STAFF"], "UserMessage", (200, "Message"), {"sse": True, "errs": [404, 409, 422, 429]})),
        E(("post", "/v1/assistant/messages/{message_id}/feedback", "assistant.messages.feedback", "Rate an answer", ["CUSTOMER", "STAFF"], "Feedback", (204, None), {"errs": [404]})),
        E(("post", "/v1/assistant/conversations/{conversation_id}/handoff", "assistant.conversations.handoff", "Hand off to a human (creates support task)", ["CUSTOMER", "STAFF"], None, (200, JSONOBJ), {"errs": [404]})),
        E(("post", "/v1/assistant/policies/{policy_id}/summary", "assistant.tasks.policySummary", "Plain-language policy summary with citations (owner or staff)", ["CUSTOMER", "STAFF"], None, (200, "AiTaskResult"), {"errs": [403, 404, 429]})),
        E(("post", "/v1/assistant/quotes/{quote_id}/explain", "assistant.tasks.premiumExplanation", "Explain how a quote premium was calculated", ["CUSTOMER", "STAFF"], None, (200, "AiTaskResult"), {"errs": [403, 404, 429]})),
        E(("post", "/v1/assistant/claims/{claim_id}/analysis", "assistant.tasks.claimsAnalysis", "Advisory claims analysis (coverage, waiting period, documents, fraud signals) — never auto-decides", ["CLAIMS_ADJUSTER", "CLAIMS_MANAGER"], None, (200, "AiTaskResult"), {"errs": [403, 404, 429]})),
        E(("get", "/v1/admin/assistant/metrics", "assistant.admin.metrics", "Assistant metrics", ["ADMIN", "AI_OWNER"], None, (200, "AssistantMetrics"), {"query": [("from", DATE, True), ("to", DATE, True)]})),
    ],
)


# ---------------------------------------------------------------- builder
def _schema(x):
    if x is None:
        return None
    return ref(x) if isinstance(x, str) else x


def build(name: str, svc: dict) -> dict:
    comps = copy.deepcopy(COMMON_SCHEMAS)
    comps.update(copy.deepcopy(svc["schemas"]))
    doc = {
        "openapi": "3.1.0",
        "info": {
            "title": f"InsuraSafe {svc['title']}",
            "version": "1.0.0",
            "description": svc["desc"] + "\n\nErrors follow RFC 9457 (application/problem+json). Conventions: docs/specs/04-api-spec.md.",
            "contact": {"name": "InsuraSafe Platform Team"},
            "license": {"name": "Proprietary", "identifier": "LicenseRef-Proprietary"},
        },
        "servers": [
            {"url": "https://api.insurasafe.example", "description": "Production via gateway (domain TBD)"},
            {"url": f"http://localhost:{svc['port']}", "description": "Local service"},
        ],
        "tags": [{"name": svc["title"]}],
        "security": [{"bearerAuth": []}],
        "paths": {
            "/health/live": {"get": {"operationId": f"{name}.health.live", "summary": "Liveness", "security": [], "tags": ["Health"],
                                     "responses": {"200": {"description": "Alive", "content": {"application/json": {"schema": ref("Health")}}}}}},
            "/health/ready": {"get": {"operationId": f"{name}.health.ready", "summary": "Readiness", "security": [], "tags": ["Health"],
                                      "responses": {"200": {"description": "Ready", "content": {"application/json": {"schema": ref("Health")}}},
                                                    "503": {"$ref": "#/components/responses/E503"}}}},
        },
        "components": {
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
                "webhookSignature": {"type": "apiKey", "in": "header", "name": "X-Webhook-Signature", "description": "HMAC-SHA256 of raw body"},
            },
            "parameters": {
                "IdempotencyKey": {"name": "Idempotency-Key", "in": "header", "required": True, "schema": {"type": "string", "minLength": 16, "maxLength": 128}},
                "IfMatch": {"name": "If-Match", "in": "header", "required": True, "schema": S},
                "CorrelationId": {"name": "X-Correlation-Id", "in": "header", "required": False, "schema": {"type": "string", "format": "uuid"}},
                "Limit": {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}},
                "Cursor": {"name": "cursor", "in": "query", "required": False, "schema": S},
            },
            "responses": {f"E{c}": {"description": d, "content": {"application/problem+json": {"schema": ref("Problem")}}} for c, d in ERR.items()},
            "schemas": comps,
        },
    }
    for (method, path, op, summary, roles, req, (status, resp), opt) in svc["endpoints"]:
        o: dict = {"operationId": op, "summary": summary, "tags": [svc["title"]],
                   "parameters": [{"$ref": "#/components/parameters/CorrelationId"}]}
        if roles:
            o["description"] = "Roles: " + ", ".join(roles)
            o["x-roles"] = roles
        if opt.get("public"):
            o["security"] = [{"webhookSignature": []}] if opt.get("webhook") else []
        for p in [seg[1:-1] for seg in path.split("/") if seg.startswith("{")]:
            o["parameters"].append({"name": p, "in": "path", "required": True, "schema": S})
        if opt.get("idem"):
            o["parameters"].append({"$ref": "#/components/parameters/IdempotencyKey"})
        if opt.get("etag"):
            o["parameters"].append({"$ref": "#/components/parameters/IfMatch"})
        if opt.get("page"):
            o["parameters"] += [{"$ref": "#/components/parameters/Limit"}, {"$ref": "#/components/parameters/Cursor"}]
        for (qn, qs, qr) in opt.get("query", []):
            o["parameters"].append({"name": qn, "in": "query", "required": qr, "schema": qs})
        if req is not None:
            ct = "multipart/form-data" if opt.get("multipart") else "application/json"
            o["requestBody"] = {"required": True, "content": {ct: {"schema": _schema(req)}}}
        elif opt.get("webhook"):
            o["requestBody"] = {"required": True, "content": {"application/json": {"schema": JSONOBJ}}}
        responses: dict = {}
        if opt.get("redirect"):
            responses[str(status)] = {"description": "Redirect to time-limited SAS URL",
                                      "headers": {"Location": {"schema": {"type": "string", "format": "uri"}}}}
        elif opt.get("sse"):
            responses[str(status)] = {"description": "SSE stream; final `done` event carries the Message JSON",
                                      "content": {"text/event-stream": {"schema": {"type": "string"}},
                                                  "application/json": {"schema": _schema(resp)}}}
        elif resp is None:
            responses[str(status)] = {"description": "No content"}
        else:
            hdrs = {"ETag": {"schema": S}} if opt.get("etag") or method == "get" and not opt.get("page") else None
            r = {"description": "Success", "content": {"application/json": {"schema": _schema(resp)}}}
            if hdrs:
                r["headers"] = hdrs
            responses[str(status)] = r
        errs = set(opt.get("errs", [])) | {400, 429, 500}
        if not opt.get("public"):
            errs |= {401, 403}
        if req is not None and not opt.get("multipart"):
            errs.add(422)
        for c in sorted(errs):
            responses[str(c)] = {"$ref": f"#/components/responses/E{c}"}
        o["responses"] = responses
        doc["paths"].setdefault(path, {})[method] = o
    return doc


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):  # no YAML anchors in output
        return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/api/openapi")
    out = pathlib.Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for name, svc in SERVICES.items():
        (out / f"{name}.yaml").write_text(yaml.dump(build(name, svc), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=120))
        print(f"wrote {out / name}.yaml  ({len(svc['endpoints'])} operations)")


if __name__ == "__main__":
    main()
