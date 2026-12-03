#!/usr/bin/env python3
"""Generate realistic sample data through the public API (so every event, document, RAG index and audit record is real).

Usage:  python tools/generate_sample_data.py --customers 20 [--base http://localhost:8000]
Creates customers with KYC, quotes across all 19 products, issued policies (paid), some referred proposals, and claims
in various states (submitted, settled, rejected). Requires: pip install httpx
"""
from __future__ import annotations

import argparse
import base64
import random
import time
import uuid
from datetime import date

import httpx

PW = "InsuraSafe@2026"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ishita", "Vihaan", "Ananya", "Arjun", "Saanvi", "Kiran", "Neha", "Farhan", "Leela"]
LAST = ["Sharma", "Iyer", "Khan", "Patel", "Reddy", "Das", "Menon", "Gupta", "Fernandes", "Singh", "Nair", "Bose"]


def risk_for(p: dict, rnd: random.Random) -> dict:
    out = {}
    for k, v in p["risk_schema"]["properties"].items():
        if "enum" in v:
            out[k] = rnd.choice(v["enum"])
        elif v["type"] == "boolean":
            out[k] = True if k in ("microchipped", "mfa_enabled") else rnd.random() < 0.2
        elif v["type"] == "integer":
            lo, hi = v["minimum"], v["maximum"]
            out[k] = rnd.randint(lo, min(hi, lo + 25)) if "age" in k else rnd.randint(lo, min(hi, lo + 3))
        elif v["type"] == "number":
            out[k] = round(rnd.uniform(v["minimum"], min(v["maximum"], v["minimum"] + 14)), 1) if k != "bmi" else round(rnd.uniform(19, 29), 1)
        else:
            out[k] = f"KA{rnd.randint(1, 99):02d}AB{rnd.randint(1000, 9999)}" if k == "registration_no" else rnd.choice(["Maruti", "Hyundai", "Apple", "Tata"])
    if "annual_income" in out:
        out["annual_income"] = rnd.choice([1200000, 1800000, 2500000])
    if p["code"] == "HLT-SNR":
        out["age"] = rnd.randint(60, 72)
    return out


class Client:
    def __init__(self, base: str) -> None:
        self.c = httpx.Client(base_url=base, timeout=30)
        self.h: dict[str, str] = {}

    def login(self, email: str) -> None:
        r = self.c.post("/v1/auth/login", json={"email": email, "password": PW})
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def get(self, path: str):
        return self.c.get(path, headers=self.h)

    def post(self, path: str, body=None, idem=False):
        h = {**self.h, **({"Idempotency-Key": str(uuid.uuid4())} if idem else {})}
        return self.c.post(path, json=body, headers=h)


def wait(fn, t=30):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(1)
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--customers", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    products = httpx.get(a.base + "/v1/products").json()
    adj = Client(a.base)
    adj.login("adjuster@insurasafe.local")
    stats = {"customers": 0, "quotes": 0, "policies": 0, "referred": 0, "claims": 0}
    for i in range(a.customers):
        fn, ln = rnd.choice(FIRST), rnd.choice(LAST)
        email = f"{fn.lower()}.{ln.lower()}.{uuid.uuid4().hex[:5]}@insurasafe.local"
        c = Client(a.base)
        c.c.post("/v1/auth/register", json={"email": email, "password": PW, "first_name": fn, "last_name": ln, "accept_terms_version": "v1",
                                            "phone_e164": f"+9198{rnd.randint(10000000, 99999999)}"})
        c.login(email)
        wait(lambda c=c: c.get("/v1/customers/me").status_code == 200)
        c.post("/v1/customers/me/kyc", {"method": "DOCUMENT", "id_type": "PAN", "id_number": f"ABCDE{rnd.randint(1000, 9999)}F"}, idem=True)
        stats["customers"] += 1
        for p in rnd.sample(products, k=3):
            si = str(rnd.choice([p["sum_insured_range"]["min"], str(min(float(p["sum_insured_range"]["max"]), float(p["sum_insured_range"]["min"]) * 2))]))
            q = c.post("/v1/quotes", {"product_code": p["code"], "sum_insured": si, "term_years": 15 if p["line"] == "LIFE" else 1,
                                      "risk_details": risk_for(p, rnd), "riders": rnd.sample(p["riders"], k=min(1, len(p["riders"])))})
            if q.status_code != 201:
                print(f"  {p['code']}: quote rejected ({q.json().get('code')}: {q.json().get('detail')})")
                continue
            stats["quotes"] += 1
            q = q.json()
            if rnd.random() >= 0.75:  # some quotes are never bought
                continue
            if True:  # noqa: SIM108 - keeps the purchase flow block readable
                c.post(f"/v1/quotes/{q['id']}/accept", idem=True)
                prop = c.post("/v1/policies", {"quote_id": q["id"], "quote_version": q["version"], "declarations": {"truthful": True},
                                               "start_date": str(date.today())}, idem=True).json()
                if "status" not in prop:
                    print("  proposal not created:", prop.get("code"), prop.get("detail"))
                if "status" not in prop:
                    print(f"  {p['code']}: proposal not created ({prop.get('code')}: {prop.get('detail')})")
                if prop.get("status") == "REFERRED":
                    stats["referred"] += 1
                if prop.get("status") != "AWAITING_PAYMENT":
                    continue
                payable = wait(lambda c=c, pid=prop["id"]: next((x for x in c.get("/v1/payments/payables").json()["items"] if x["reference_id"] == pid), None))
                if not payable:
                    print(f"  {p['code']}: no payable for {prop['id']}")
                    continue
                intent = c.post("/v1/payments/intents", {"purpose": "NEW_POLICY", "reference_id": prop["id"]}, idem=True).json()
                c.post(f"/v1/payments/{intent['id']}/mock/complete", {"outcome": "SUCCESS"})
                pol = wait(lambda c=c, pid=prop["id"]: c.get(f"/v1/proposals/{pid}").json().get("policy_id"))
                if not pol:
                    print(f"  {p['code']}: policy not issued for {prop['id']}")
                    continue
                stats["policies"] += 1
                product = next(x for x in products if x["code"] == p["code"])
                if rnd.random() < 0.6:
                    amt = str(round(float(si) * rnd.uniform(0.02, 0.2), 2))
                    clm = c.post("/v1/claims", {"policy_id": pol, "claim_type": product["claim_types"][0], "loss_date": str(date.today()),
                                                "description": "Sample loss generated for demo data: accidental damage reported by customer.",
                                                "amount_claimed": amt}, idem=True)
                    if clm.status_code != 201:
                        continue
                    stats["claims"] += 1
                    clm = clm.json()
                    for d in clm["required_documents"]:
                        c.c.post("/v1/documents", headers=c.h, files={"file": ("e.png", PNG, "image/png")},
                                 data={"doc_type": "CLAIM_EVIDENCE", "entity_type": "CLAIM", "entity_id": clm["id"], "category": d["category"]})
                    roll = rnd.random()
                    if roll < 0.4:
                        adj.post(f"/v1/admin/claims/{clm['id']}/assessment", {"assessed_amount": amt})
                        adj.post(f"/v1/admin/claims/{clm['id']}/decision", {"decision": "APPROVE", "reason_codes": ["COVERED"]})
                    elif roll < 0.6:
                        adj.post(f"/v1/admin/claims/{clm['id']}/decision", {"decision": "REJECT", "reason_codes": ["EXCLUDED_PERIL"], "notes": "Peril excluded under the wording."})
        print(f"customer {i + 1}/{a.customers}: {email}")
    print("done:", stats)


if __name__ == "__main__":
    main()
