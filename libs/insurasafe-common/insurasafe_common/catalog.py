"""Seed product catalog (context/policy-catalog.md) — 19 products.

Single source for: policy-service products (risk_schema, coverages), premium-service initial rulesets (rating definitions),
claims-service required documents, document-service product wordings (public RAG corpus).
Rates are illustrative placeholders for the actuarial team, amounts in tenant currency (INR pending confirmation).
"""
from __future__ import annotations

from typing import Any

GST = [{"tax_code": "GST", "rate_pct": 18}]
ONLINE = {"code": "ONLINE", "pct": 5, "when": {"field": "channel", "eq": "WEB"}, "priority": 50}
LONG_TERM = {"code": "LONG_TERM", "pct": 7.5, "when": {"field": "term_years", "gte": 2}, "priority": 40}
AGE_ADULT = [{"min": 18, "max": 35, "factor": 1.0}, {"min": 36, "max": 45, "factor": 1.35}, {"min": 46, "max": 55, "factor": 1.9},
             {"min": 56, "max": 65, "factor": 2.6}]
ZONE = {"A": 1.1, "B": 1.0, "C": 0.9}


def S(**props: Any) -> dict[str, Any]:
    req = [k for k, v in props.items() if not v.pop("optional", False)]
    return {"type": "object", "properties": props, "required": req, "additionalProperties": True}


def num(lo: float, hi: float, title: str, **kw: Any) -> dict[str, Any]:
    return {"type": "integer" if float(lo).is_integer() and float(hi).is_integer() and not kw.pop("decimal", False) else "number",
            "minimum": lo, "maximum": hi, "title": title, **kw}


def enum(title: str, *vals: str, **kw: Any) -> dict[str, Any]:
    return {"type": "string", "enum": list(vals), "title": title, **kw}


def text(title: str, **kw: Any) -> dict[str, Any]:
    return {"type": "string", "minLength": 1, "maxLength": 120, "title": title, **kw}


def boolean(title: str, **kw: Any) -> dict[str, Any]:
    return {"type": "boolean", "title": title, **kw}


MOTOR_DOCS = ["CLAIM_FORM", "DRIVING_LICENCE", "REGISTRATION_CERTIFICATE", "REPAIR_ESTIMATE", "PHOTOS"]
HEALTH_DOCS = ["CLAIM_FORM", "DISCHARGE_SUMMARY", "HOSPITAL_BILLS", "PRESCRIPTIONS", "INVESTIGATION_REPORTS", "ID_PROOF"]

PRODUCTS: list[dict[str, Any]] = [
    {
        "code": "MOT-PC-COMP", "line": "MOTOR", "name": "Private Car Comprehensive",
        "summary": "Own damage + third-party liability + owner-driver PA for private cars up to 15 years old.",
        "coverages": [("OWN_DAMAGE", "Own damage", True), ("THIRD_PARTY", "Third-party liability", True), ("PA_OWNER", "Owner-driver personal accident", True)],
        "riders": ["ZERO_DEP", "ENGINE_PROTECT", "RTI", "RSA", "CONSUMABLES", "NCB_PROTECT", "KEY_REPLACE"],
        "si": (100000, 10000000), "si_label": "Insured Declared Value (IDV)",
        "risk_schema": S(registration_no=text("Registration number"), make=text("Make"), model=text("Model"),
                         fuel=enum("Fuel", "PETROL", "DIESEL", "CNG", "EV"), cc=num(600, 6000, "Engine cc"),
                         vehicle_age=num(0, 15, "Vehicle age (years)"), zone=enum("City zone", "A", "B", "C"),
                         previous_ncb_pct=enum("Previous NCB %", "0", "20", "25", "35", "45", "50"),
                         claims_last_year=num(0, 10, "Claims last year"), anti_theft_device=boolean("ARAI anti-theft device"),
                         driver_age=num(18, 80, "Main driver age")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 22, "factors": [
            {"code": "ZONE", "field": "zone", "map": {"A": 1.05, "B": 1.0, "C": 0.95}},
            {"code": "VEHICLE_AGE", "field": "vehicle_age", "bands": [{"min": 0, "max": 1, "factor": 1.0}, {"min": 2, "max": 5, "factor": 1.1}, {"min": 6, "max": 10, "factor": 1.25}, {"min": 11, "max": 15, "factor": 1.45}]},
            {"code": "ENGINE_CC", "field": "cc", "bands": [{"min": 600, "max": 1000, "factor": 0.95}, {"min": 1001, "max": 1500, "factor": 1.0}, {"min": 1501, "max": 6000, "factor": 1.12}]},
            {"code": "PRIOR_CLAIMS", "field": "claims_last_year", "bands": [{"min": 0, "max": 0, "factor": 1.0}, {"min": 1, "max": 1, "factor": 1.15}, {"min": 2, "max": 10, "factor": 1.4}]},
            {"code": "YOUNG_DRIVER", "field": "driver_age", "bands": [{"min": 18, "max": 24, "factor": 1.2}, {"min": 25, "max": 80, "factor": 1.0}]}],
            "riders": [{"rider_code": "ZERO_DEP", "basis": "PCT_OF_BASE", "rate": 15}, {"rider_code": "ENGINE_PROTECT", "basis": "PCT_OF_BASE", "rate": 5},
                       {"rider_code": "RTI", "basis": "PCT_OF_BASE", "rate": 6}, {"rider_code": "RSA", "basis": "FLAT", "rate": 299},
                       {"rider_code": "CONSUMABLES", "basis": "PCT_OF_BASE", "rate": 3}, {"rider_code": "NCB_PROTECT", "basis": "PCT_OF_BASE", "rate": 4},
                       {"rider_code": "KEY_REPLACE", "basis": "FLAT", "rate": 199}],
            "discounts": [{"code": "NCB", "type": "field_pct", "field": "previous_ncb_pct", "cap_pct": 50, "priority": 10},
                          {"code": "ANTI_THEFT", "pct": 2.5, "when": {"field": "anti_theft_device", "truthy": True}, "priority": 20}, ONLINE],
            "fixed_addons": [], "taxes": GST, "min_premium": 2500, "max_premium": 1500000},
        "claim_types": ["OWN_DAMAGE", "THEFT", "THIRD_PARTY"], "claim_docs": MOTOR_DOCS,
        "exclusions": ["Normal wear and tear and mechanical breakdown", "Driving under the influence of alcohol or drugs", "Driving without a valid licence",
                       "Consequential loss", "Use outside the permitted purpose", "War and nuclear perils"],
        "deductible": "Compulsory deductible 1,000 (up to 1500 cc) or 2,000 (above 1500 cc) per claim.",
    },
    {
        "code": "MOT-PC-TP", "line": "MOTOR", "name": "Private Car Third-Party Only",
        "summary": "Statutory third-party liability cover only; no own-damage cover.",
        "coverages": [("THIRD_PARTY", "Third-party liability", True)], "riders": ["PA_OWNER"],
        "si": (750000, 750000), "si_label": "Third-party property damage limit",
        "risk_schema": S(registration_no=text("Registration number"), cc=num(600, 6000, "Engine cc")),
        "rating": {"basis": "FLAT", "base_by": {"field": "cc_band", "map": {}}, "factors": [], "riders": [{"rider_code": "PA_OWNER", "basis": "FLAT", "rate": 375}],
                   "discounts": [], "taxes": GST, "min_premium": 2000, "max_premium": 20000, "cc_bands": [(1000, 2094), (1500, 3416), (6000, 7897)]},
        "claim_types": ["THIRD_PARTY"], "claim_docs": ["CLAIM_FORM", "FIR", "DRIVING_LICENCE", "REGISTRATION_CERTIFICATE", "COURT_NOTICE"],
        "exclusions": ["Own damage to the insured vehicle", "Contractual liability", "Driving without a valid licence"],
        "deductible": "Not applicable.",
    },
    {
        "code": "MOT-TW-COMP", "line": "MOTOR", "name": "Two-Wheeler Comprehensive",
        "summary": "Own damage and third-party cover for motorcycles and scooters up to 12 years old; multi-year option.",
        "coverages": [("OWN_DAMAGE", "Own damage", True), ("THIRD_PARTY", "Third-party liability", True)],
        "riders": ["ZERO_DEP", "RSA", "PILLION_PA"], "si": (15000, 500000), "si_label": "IDV",
        "risk_schema": S(registration_no=text("Registration number"), make=text("Make"), cc=num(50, 1500, "Engine cc"),
                         vehicle_age=num(0, 12, "Vehicle age (years)"), zone=enum("City zone", "A", "B", "C"),
                         previous_ncb_pct=enum("Previous NCB %", "0", "20", "25", "35", "45", "50")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 18, "term_multiplies": True, "factors": [
            {"code": "ZONE", "field": "zone", "map": ZONE},
            {"code": "VEHICLE_AGE", "field": "vehicle_age", "bands": [{"min": 0, "max": 5, "factor": 1.0}, {"min": 6, "max": 12, "factor": 1.2}]},
            {"code": "ENGINE_CC", "field": "cc", "bands": [{"min": 50, "max": 150, "factor": 1.0}, {"min": 151, "max": 350, "factor": 1.1}, {"min": 351, "max": 1500, "factor": 1.3}]}],
            "riders": [{"rider_code": "ZERO_DEP", "basis": "PCT_OF_BASE", "rate": 12}, {"rider_code": "RSA", "basis": "FLAT", "rate": 99},
                       {"rider_code": "PILLION_PA", "basis": "FLAT", "rate": 150}],
            "discounts": [{"code": "NCB", "type": "field_pct", "field": "previous_ncb_pct", "cap_pct": 50, "priority": 10}, LONG_TERM, ONLINE],
            "taxes": GST, "min_premium": 750, "max_premium": 100000},
        "claim_types": ["OWN_DAMAGE", "THEFT", "THIRD_PARTY"], "claim_docs": MOTOR_DOCS,
        "exclusions": ["Racing or speed testing", "Riding without a valid licence", "Riding under the influence"],
        "deductible": "Compulsory deductible 100 per claim.",
    },
    {
        "code": "MOT-CV-PKG", "line": "MOTOR", "name": "Commercial Vehicle Package (Goods Carrier)",
        "summary": "Own damage, third-party, driver/cleaner PA and optional goods-in-transit for goods carriers up to 12 t GVW.",
        "coverages": [("OWN_DAMAGE", "Own damage", True), ("THIRD_PARTY", "Third-party liability", True), ("PA_DRIVER", "Driver & cleaner PA", True)],
        "riders": ["GIT", "ZERO_DEP"], "si": (300000, 7500000), "si_label": "IDV",
        "risk_schema": S(registration_no=text("Registration number"), gvw_tonnes=num(1, 12, "Gross vehicle weight (t)"),
                         permit=enum("Permit", "NATIONAL", "STATE", "LOCAL"), vehicle_age=num(0, 15, "Vehicle age"),
                         hazardous_goods=boolean("Carries hazardous goods")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 28, "factors": [
            {"code": "GVW", "field": "gvw_tonnes", "bands": [{"min": 1, "max": 3.5, "factor": 1.0}, {"min": 3.6, "max": 7.5, "factor": 1.15}, {"min": 7.6, "max": 12, "factor": 1.3}]},
            {"code": "PERMIT", "field": "permit", "map": {"NATIONAL": 1.2, "STATE": 1.05, "LOCAL": 1.0}},
            {"code": "HAZARDOUS", "field": "hazardous_goods", "map": {"true": 1.35, "false": 1.0}},
            {"code": "VEHICLE_AGE", "field": "vehicle_age", "bands": [{"min": 0, "max": 5, "factor": 1.0}, {"min": 6, "max": 15, "factor": 1.25}]}],
            "riders": [{"rider_code": "GIT", "basis": "PER_MILLE_SI", "rate": 2}, {"rider_code": "ZERO_DEP", "basis": "PCT_OF_BASE", "rate": 15}],
            "discounts": [], "taxes": GST, "min_premium": 8000, "max_premium": 1000000},
        "claim_types": ["OWN_DAMAGE", "THEFT", "THIRD_PARTY"], "claim_docs": MOTOR_DOCS + ["PERMIT", "FITNESS_CERTIFICATE"],
        "exclusions": ["Overloading beyond permitted GVW", "Use outside permit area", "Driver without commercial licence"],
        "deductible": "Compulsory deductible 2,500 per claim.",
    },
    {
        "code": "HLT-IND", "line": "HEALTH", "name": "Health Shield - Individual",
        "summary": "Indemnity health cover for one adult: hospitalisation, pre/post hospitalisation, day care, AYUSH, restore benefit.",
        "coverages": [("INPATIENT", "In-patient hospitalisation", True), ("PRE_POST", "Pre (60 d) and post (180 d) hospitalisation", True),
                      ("DAY_CARE", "Day-care procedures", True), ("AYUSH", "AYUSH treatment", True), ("RESTORE", "Restore benefit 100%", True)],
        "riders": ["OPD", "MATERNITY", "CI_RIDER", "PA_RIDER", "ROOM_UPGRADE"], "si": (300000, 10000000), "si_label": "Sum insured",
        "risk_schema": S(age=num(18, 65, "Age of insured"), zone=enum("City zone", "A", "B", "C"), tobacco=boolean("Tobacco user"),
                         pre_existing_conditions=num(0, 5, "Number of pre-existing conditions"), bmi=num(12, 60, "BMI", decimal=True),
                         occupation_class=num(1, 3, "Occupation class")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 18, "term_multiplies": True, "si_limits": {"min": 300000, "max": 10000000}, "factors": [
            {"code": "AGE_BAND", "field": "age", "bands": AGE_ADULT}, {"code": "ZONE", "field": "zone", "map": {"A": 1.15, "B": 1.0, "C": 0.9}},
            {"code": "TOBACCO", "field": "tobacco", "map": {"true": 1.25, "false": 1.0}},
            {"code": "PED", "field": "pre_existing_conditions", "bands": [{"min": 0, "max": 0, "factor": 1.0}, {"min": 1, "max": 1, "factor": 1.2}, {"min": 2, "max": 5, "factor": 1.45}]},
            {"code": "SI_BAND", "field": "sum_insured", "bands": [{"min": 0, "max": 500000, "factor": 1.0}, {"min": 500001, "max": 2500000, "factor": 0.6}, {"min": 2500001, "max": 100000000, "factor": 0.35}]}],
            "riders": [{"rider_code": "OPD", "basis": "FLAT", "rate": 3500}, {"rider_code": "MATERNITY", "basis": "FLAT", "rate": 6000},
                       {"rider_code": "CI_RIDER", "basis": "PCT_OF_BASE", "rate": 12}, {"rider_code": "PA_RIDER", "basis": "PER_MILLE_SI", "rate": 0.5},
                       {"rider_code": "ROOM_UPGRADE", "basis": "PCT_OF_BASE", "rate": 8}],
            "discounts": [{"code": "WELLNESS", "type": "field_pct", "field": "wellness_score_pct", "cap_pct": 10, "priority": 30}, LONG_TERM, ONLINE],
            "taxes": GST, "min_premium": 4000, "max_premium": 600000},
        "claim_types": ["HOSPITALISATION_CASHLESS", "HOSPITALISATION_REIMBURSEMENT"], "claim_docs": HEALTH_DOCS,
        "waiting": {"initial_days": 30, "specific_months": 24, "ped_months": 36},
        "exclusions": ["Cosmetic or aesthetic treatment", "Self-inflicted injury", "Substance abuse", "Experimental treatment",
                       "Pre-existing diseases during the 36-month waiting period", "Specified diseases during the 24-month waiting period", "War"],
        "deductible": "No deductible. Co-payment 20% if insured is above 60 at entry.",
    },
    {
        "code": "HLT-FLT", "line": "HEALTH", "name": "Health Shield - Family Floater",
        "summary": "One shared sum insured for up to 2 adults and 4 children, with the same benefits as Health Shield Individual.",
        "coverages": [("INPATIENT", "In-patient hospitalisation", True), ("PRE_POST", "Pre/post hospitalisation", True), ("DAY_CARE", "Day care", True), ("RESTORE", "Restore benefit", True)],
        "riders": ["OPD", "MATERNITY", "ROOM_UPGRADE"], "si": (500000, 10000000), "si_label": "Floater sum insured",
        "risk_schema": S(eldest_age=num(18, 65, "Age of eldest member"), adults=num(1, 2, "Adults"), children=num(0, 4, "Children"),
                         zone=enum("City zone", "A", "B", "C"), pre_existing_conditions=num(0, 10, "Pre-existing conditions (all members)")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 22, "term_multiplies": True, "factors": [
            {"code": "AGE_BAND", "field": "eldest_age", "bands": AGE_ADULT}, {"code": "ZONE", "field": "zone", "map": {"A": 1.15, "B": 1.0, "C": 0.9}},
            {"code": "ADULTS", "field": "adults", "map": {"1": 1.0, "2": 1.6}},
            {"code": "CHILDREN", "field": "children", "bands": [{"min": 0, "max": 0, "factor": 1.0}, {"min": 1, "max": 2, "factor": 1.25}, {"min": 3, "max": 4, "factor": 1.4}]},
            {"code": "PED", "field": "pre_existing_conditions", "bands": [{"min": 0, "max": 0, "factor": 1.0}, {"min": 1, "max": 2, "factor": 1.25}, {"min": 3, "max": 10, "factor": 1.5}]},
            {"code": "SI_BAND", "field": "sum_insured", "bands": [{"min": 0, "max": 1000000, "factor": 0.8}, {"min": 1000001, "max": 100000000, "factor": 0.45}]}],
            "riders": [{"rider_code": "OPD", "basis": "FLAT", "rate": 6000}, {"rider_code": "MATERNITY", "basis": "FLAT", "rate": 9000}, {"rider_code": "ROOM_UPGRADE", "basis": "PCT_OF_BASE", "rate": 8}],
            "discounts": [LONG_TERM, ONLINE], "taxes": GST, "min_premium": 7000, "max_premium": 800000},
        "claim_types": ["HOSPITALISATION_CASHLESS", "HOSPITALISATION_REIMBURSEMENT"], "claim_docs": HEALTH_DOCS,
        "waiting": {"initial_days": 30, "specific_months": 24, "ped_months": 36},
        "exclusions": ["Cosmetic treatment", "Self-inflicted injury", "Substance abuse", "Pre-existing diseases in waiting period"],
        "deductible": "None.",
    },
    {
        "code": "HLT-SNR", "line": "HEALTH", "name": "Senior Care Health",
        "summary": "Health cover for seniors aged 60-80 at entry with mandatory 20% co-payment and reduced PED waiting (12 months).",
        "coverages": [("INPATIENT", "In-patient hospitalisation", True), ("DAY_CARE", "Day care", True), ("DOMICILIARY", "Domiciliary treatment", True)],
        "riders": ["OPD"], "si": (300000, 2500000), "si_label": "Sum insured",
        "risk_schema": S(age=num(60, 80, "Age of insured"), zone=enum("City zone", "A", "B", "C"), pre_existing_conditions=num(0, 6, "Pre-existing conditions")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 55, "factors": [
            {"code": "AGE_BAND", "field": "age", "bands": [{"min": 60, "max": 65, "factor": 1.0}, {"min": 66, "max": 70, "factor": 1.3}, {"min": 71, "max": 80, "factor": 1.7}]},
            {"code": "ZONE", "field": "zone", "map": {"A": 1.1, "B": 1.0, "C": 0.92}},
            {"code": "PED", "field": "pre_existing_conditions", "bands": [{"min": 0, "max": 0, "factor": 1.0}, {"min": 1, "max": 2, "factor": 1.2}, {"min": 3, "max": 6, "factor": 1.4}]}],
            "eligibility": [{"field": "age", "gte": 60, "message": "Senior Care is available from age 60"}],
            "riders": [{"rider_code": "OPD", "basis": "FLAT", "rate": 5000}], "discounts": [ONLINE], "taxes": GST, "min_premium": 12000, "max_premium": 400000},
        "claim_types": ["HOSPITALISATION_CASHLESS", "HOSPITALISATION_REIMBURSEMENT"], "claim_docs": HEALTH_DOCS,
        "waiting": {"initial_days": 30, "specific_months": 24, "ped_months": 12},
        "exclusions": ["Cosmetic treatment", "Experimental treatment", "Cataract above sub-limit of 40,000 per eye", "Knee replacement above sub-limit of 1,50,000"],
        "deductible": "Mandatory co-payment 20% of every admissible claim.",
    },
    {
        "code": "HLT-SUPTOP", "line": "HEALTH", "name": "Super Top-Up",
        "summary": "Pays aggregate hospital expenses in a policy year above the chosen deductible.",
        "coverages": [("AGGREGATE_EXCESS", "Aggregate hospitalisation above deductible", True)], "riders": [],
        "si": (500000, 10000000), "si_label": "Top-up sum insured",
        "risk_schema": S(age=num(18, 65, "Age of eldest insured"), deductible=enum("Deductible", "200000", "300000", "500000", "1000000")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 4.5, "factors": [{"code": "AGE_BAND", "field": "age", "bands": AGE_ADULT},
            {"code": "DEDUCTIBLE", "field": "deductible", "map": {"200000": 1.0, "300000": 0.8, "500000": 0.6, "1000000": 0.4}}],
            "riders": [], "discounts": [ONLINE], "taxes": GST, "min_premium": 1500, "max_premium": 150000},
        "claim_types": ["HOSPITALISATION_REIMBURSEMENT"], "claim_docs": HEALTH_DOCS + ["DEDUCTIBLE_PROOF"],
        "waiting": {"initial_days": 30, "specific_months": 24, "ped_months": 36},
        "exclusions": ["Expenses below the aggregate deductible", "Same exclusions as Health Shield Individual"], "deductible": "As chosen: 2 to 10 lakh aggregate.",
    },
    {
        "code": "HLT-CI", "line": "HEALTH", "name": "Critical Illness Benefit",
        "summary": "Lump-sum benefit on first diagnosis of 32 listed critical illnesses (survival period 30 days).",
        "coverages": [("CI_LUMP_SUM", "Lump sum on diagnosis", True)], "riders": [], "si": (500000, 10000000), "si_label": "Benefit amount",
        "risk_schema": S(age=num(18, 60, "Age"), tobacco=boolean("Tobacco user"), gender=enum("Gender", "FEMALE", "MALE", "OTHER")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 3.2, "term_multiplies": True, "factors": [{"code": "AGE_BAND", "field": "age", "bands": AGE_ADULT},
            {"code": "TOBACCO", "field": "tobacco", "map": {"true": 1.6, "false": 1.0}}, {"code": "GENDER", "field": "gender", "map": {"FEMALE": 0.95, "*": 1.0}}],
            "riders": [], "discounts": [LONG_TERM, ONLINE], "taxes": GST, "min_premium": 1500, "max_premium": 300000},
        "claim_types": ["CRITICAL_ILLNESS"], "claim_docs": ["CLAIM_FORM", "DIAGNOSIS_REPORT", "SPECIALIST_CERTIFICATE", "ID_PROOF", "BANK_DETAILS"],
        "waiting": {"initial_days": 90, "specific_months": 0, "ped_months": 48},
        "exclusions": ["Illness diagnosed within 90 days of inception", "Death within 30-day survival period", "Pre-existing conditions for 48 months"],
        "deductible": "None.",
    },
    {
        "code": "HLT-GRP", "line": "HEALTH", "name": "Group Health (Employer)",
        "summary": "Employer-paid group health for 7+ employees; maternity and PED day-1 options; experience-rated renewal.",
        "coverages": [("INPATIENT", "In-patient hospitalisation", True), ("MATERNITY", "Maternity", False)], "riders": ["MATERNITY_DAY1", "PED_DAY1"],
        "si": (100000, 1000000), "si_label": "Sum insured per member",
        "risk_schema": S(members=num(7, 5000, "Number of members"), average_age=num(18, 60, "Average member age"),
                         industry=enum("Industry", "IT", "MANUFACTURING", "RETAIL", "HEALTHCARE", "OTHER"), claims_ratio_pct=num(0, 300, "Last year claims ratio %", optional=True)),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 9, "factors": [
            {"code": "MEMBERS", "field": "members", "bands": [{"min": 7, "max": 7, "factor": 7}, {"min": 8, "max": 5000, "factor": 1}], "note": "per-member scaling applied via members_factor"},
            {"code": "AVG_AGE", "field": "average_age", "bands": [{"min": 18, "max": 30, "factor": 0.9}, {"min": 31, "max": 40, "factor": 1.0}, {"min": 41, "max": 60, "factor": 1.3}]},
            {"code": "INDUSTRY", "field": "industry", "map": {"IT": 0.95, "MANUFACTURING": 1.15, "RETAIL": 1.0, "HEALTHCARE": 1.1, "OTHER": 1.05}},
            {"code": "MEMBER_COUNT", "field": "members", "bands": [{"min": 7, "max": 7, "factor": 1}, {"min": 8, "max": 5000, "factor": 1}]}],
            "per_member": True, "riders": [{"rider_code": "MATERNITY_DAY1", "basis": "PCT_OF_BASE", "rate": 12}, {"rider_code": "PED_DAY1", "basis": "PCT_OF_BASE", "rate": 15}],
            "discounts": [], "taxes": GST, "min_premium": 25000, "max_premium": 50000000},
        "claim_types": ["HOSPITALISATION_CASHLESS", "HOSPITALISATION_REIMBURSEMENT"], "claim_docs": HEALTH_DOCS + ["EMPLOYEE_ID"],
        "waiting": {"initial_days": 0, "specific_months": 0, "ped_months": 0},
        "exclusions": ["Non-employees and non-declared dependants", "Cosmetic treatment"], "deductible": "None.",
    },
    {
        "code": "PA-IND", "line": "PERSONAL_ACCIDENT", "name": "Personal Accident Guard",
        "summary": "Accidental death, permanent total/partial disablement, optional weekly income and child education benefit.",
        "coverages": [("AD", "Accidental death 100%", True), ("PTD", "Permanent total disablement 100%", True), ("PPD", "Permanent partial disablement (scale)", True)],
        "riders": ["TTD", "HOSPITAL_CASH", "CHILD_EDU"], "si": (500000, 20000000), "si_label": "Capital sum insured",
        "risk_schema": S(age=num(18, 70, "Age"), occupation_class=enum("Occupation class", "1", "2", "3")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 0.8, "factors": [{"code": "OCCUPATION", "field": "occupation_class", "map": {"1": 1.0, "2": 1.5, "3": 2.25}},
            {"code": "AGE", "field": "age", "bands": [{"min": 18, "max": 55, "factor": 1.0}, {"min": 56, "max": 70, "factor": 1.3}]}],
            "riders": [{"rider_code": "TTD", "basis": "PCT_OF_BASE", "rate": 25}, {"rider_code": "HOSPITAL_CASH", "basis": "FLAT", "rate": 600}, {"rider_code": "CHILD_EDU", "basis": "FLAT", "rate": 400}],
            "discounts": [ONLINE], "taxes": GST, "min_premium": 500, "max_premium": 200000},
        "claim_types": ["DEATH", "ACCIDENTAL_DISABILITY"], "claim_docs": ["CLAIM_FORM", "FIR", "POST_MORTEM_REPORT", "DEATH_CERTIFICATE", "DISABILITY_CERTIFICATE", "NOMINEE_BANK_PROOF"],
        "exclusions": ["Suicide or self-injury", "Hazardous sports unless declared", "Influence of alcohol/drugs", "Occupation class 4 activities"],
        "deductible": "TTD: 7-day waiting period per claim.",
    },
    {
        "code": "LIF-TERM", "line": "LIFE", "name": "Term Life Protect",
        "summary": "Pure protection: sum assured on death within term; options level/increasing/return of premium; riders ADB, WOP, CI.",
        "coverages": [("DEATH", "Death benefit", True)], "riders": ["ADB", "WOP", "CI_RIDER", "TERMINAL_ILLNESS"],
        "si": (2500000, 100000000), "si_label": "Sum assured",
        "risk_schema": S(age=num(18, 60, "Age at entry"), gender=enum("Gender", "FEMALE", "MALE", "OTHER"), tobacco=boolean("Tobacco user"),
                         annual_income=num(300000, 100000000, "Annual income"), bmi=num(12, 60, "BMI", decimal=True),
                         option=enum("Benefit option", "LEVEL", "INCREASING", "RETURN_OF_PREMIUM")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 0.9, "factors": [
            {"code": "AGE_BAND", "field": "age", "bands": [{"min": 18, "max": 30, "factor": 1.0}, {"min": 31, "max": 40, "factor": 1.6}, {"min": 41, "max": 50, "factor": 3.0}, {"min": 51, "max": 60, "factor": 5.5}]},
            {"code": "TOBACCO", "field": "tobacco", "map": {"true": 1.8, "false": 1.0}}, {"code": "GENDER", "field": "gender", "map": {"FEMALE": 0.85, "*": 1.0}},
            {"code": "TERM", "field": "term_years", "bands": [{"min": 10, "max": 20, "factor": 1.0}, {"min": 21, "max": 30, "factor": 1.15}, {"min": 31, "max": 40, "factor": 1.3}]},
            {"code": "OPTION", "field": "option", "map": {"LEVEL": 1.0, "INCREASING": 1.35, "RETURN_OF_PREMIUM": 2.1}}],
            "eligibility": [{"field": "term_years", "gte": 10, "message": "Minimum policy term is 10 years"}],
            "riders": [{"rider_code": "ADB", "basis": "PER_MILLE_SI", "rate": 0.5}, {"rider_code": "WOP", "basis": "PCT_OF_BASE", "rate": 4},
                       {"rider_code": "CI_RIDER", "basis": "PCT_OF_BASE", "rate": 18}, {"rider_code": "TERMINAL_ILLNESS", "basis": "FLAT", "rate": 0}],
            "discounts": [ONLINE], "taxes": GST, "min_premium": 3000, "max_premium": 2000000},
        "claim_types": ["DEATH"], "claim_docs": ["CLAIM_FORM", "DEATH_CERTIFICATE", "CLAIMANT_ID", "NOMINEE_BANK_PROOF", "MEDICAL_RECORDS"],
        "exclusions": ["Suicide within 12 months of inception (premiums refunded as per regulation)", "Non-disclosure of material facts"],
        "deductible": "Not applicable.",
    },
    {
        "code": "HOM-STD", "line": "HOME", "name": "Home Secure (Building + Contents)",
        "summary": "Fire and allied perils, earthquake, flood, burglary, alternate accommodation and public liability for homes.",
        "coverages": [("BUILDING", "Building structure", True), ("CONTENTS", "Contents", False), ("ALT_ACCOM", "Alternate accommodation", True), ("LIABILITY", "Public liability", True)],
        "riders": ["CONTENTS_ACCIDENTAL", "JEWELLERY", "EARTHQUAKE"], "si": (1000000, 50000000), "si_label": "Building sum insured",
        "risk_schema": S(construction=enum("Construction", "RCC", "LOAD_BEARING", "KUTCHA"), year_built=num(1950, 2027, "Year built"),
                         zone=enum("Natural catastrophe zone", "LOW", "MEDIUM", "HIGH"), security=boolean("Security guard / alarm"),
                         contents_value=num(0, 5000000, "Contents value", optional=True)),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 0.35, "term_multiplies": True, "factors": [
            {"code": "CONSTRUCTION", "field": "construction", "map": {"RCC": 1.0, "LOAD_BEARING": 1.25, "KUTCHA": 2.0}},
            {"code": "CAT_ZONE", "field": "zone", "map": {"LOW": 1.0, "MEDIUM": 1.2, "HIGH": 1.5}}],
            "riders": [{"rider_code": "CONTENTS_ACCIDENTAL", "basis": "FLAT", "rate": 750}, {"rider_code": "JEWELLERY", "basis": "FLAT", "rate": 1200},
                       {"rider_code": "EARTHQUAKE", "basis": "PCT_OF_BASE", "rate": 20}],
            "discounts": [{"code": "SECURITY", "pct": 5, "when": {"field": "security", "truthy": True}, "priority": 20}, LONG_TERM, ONLINE],
            "taxes": GST, "min_premium": 1000, "max_premium": 300000},
        "claim_types": ["PROPERTY_DAMAGE", "THEFT"], "claim_docs": ["CLAIM_FORM", "PHOTOS", "FIR", "REPAIR_ESTIMATE", "OWNERSHIP_PROOF", "FIRE_BRIGADE_REPORT"],
        "exclusions": ["Wilful damage", "Gradual deterioration", "Burglary when unoccupied over 60 days", "War", "Pollution"],
        "deductible": "5% of claim, minimum 10,000 for catastrophe perils.",
    },
    {
        "code": "TRV-INTL", "line": "TRAVEL", "name": "Global Travel",
        "summary": "Emergency medical and evacuation abroad, trip cancellation, baggage, passport loss and personal liability.",
        "coverages": [("MEDICAL_ABROAD", "Emergency medical & evacuation", True), ("TRIP_CANCEL", "Trip cancellation/curtailment", True),
                      ("BAGGAGE", "Baggage loss/delay", True), ("PASSPORT", "Passport loss", True), ("LIABILITY", "Personal liability", True)],
        "riders": ["ADVENTURE_SPORTS", "GADGET_ABROAD"], "si": (50000, 500000), "si_label": "Medical cover (USD)",
        "risk_schema": S(age=num(1, 70, "Age of traveller"), trip_days=num(1, 180, "Trip length (days)"),
                         destination_zone=enum("Destination", "WORLDWIDE_INCL_US", "WORLDWIDE_EXCL_US", "ASIA", "SCHENGEN")),
        "rating": {"basis": "FLAT", "flat_base": 350, "factors": [
            {"code": "DAYS", "field": "trip_days", "bands": [{"min": 1, "max": 7, "factor": 1.0}, {"min": 8, "max": 15, "factor": 1.7}, {"min": 16, "max": 30, "factor": 2.8}, {"min": 31, "max": 90, "factor": 5.5}, {"min": 91, "max": 180, "factor": 9}]},
            {"code": "ZONE", "field": "destination_zone", "map": {"WORLDWIDE_INCL_US": 2.2, "WORLDWIDE_EXCL_US": 1.5, "ASIA": 1.0, "SCHENGEN": 1.4}},
            {"code": "AGE", "field": "age", "bands": [{"min": 1, "max": 40, "factor": 1.0}, {"min": 41, "max": 60, "factor": 1.5}, {"min": 61, "max": 70, "factor": 2.5}]},
            {"code": "MEDICAL_SI", "field": "sum_insured", "bands": [{"min": 0, "max": 100000, "factor": 1.0}, {"min": 100001, "max": 250000, "factor": 1.3}, {"min": 250001, "max": 500000, "factor": 1.6}]}],
            "riders": [{"rider_code": "ADVENTURE_SPORTS", "basis": "PCT_OF_BASE", "rate": 30}, {"rider_code": "GADGET_ABROAD", "basis": "FLAT", "rate": 250}],
            "discounts": [ONLINE], "taxes": GST, "min_premium": 300, "max_premium": 100000},
        "claim_types": ["MEDICAL_EMERGENCY_ABROAD", "TRIP_CANCELLATION", "BAGGAGE_LOSS"], "claim_docs": ["CLAIM_FORM", "BOARDING_PASS", "PASSPORT_COPY", "MEDICAL_BILLS", "PROPERTY_IRREGULARITY_REPORT", "AIRLINE_LETTER"],
        "exclusions": ["Travel against medical advice", "Pre-existing conditions (except life-threatening emergencies)", "Undeclared adventure sports", "Travel to sanctioned countries"],
        "deductible": "USD 100 per medical claim.",
    },
    {
        "code": "TRV-STU", "line": "TRAVEL", "name": "Student Abroad",
        "summary": "Long-stay cover for students: medical, study interruption, sponsor protection, bail bond, compassionate visit.",
        "coverages": [("MEDICAL_ABROAD", "Medical expenses", True), ("STUDY_INTERRUPTION", "Study interruption", True), ("SPONSOR", "Sponsor protection", True)],
        "riders": [], "si": (100000, 500000), "si_label": "Medical cover (USD)",
        "risk_schema": S(age=num(16, 35, "Age"), duration_months=num(6, 24, "Duration (months)"), destination_zone=enum("Destination", "WORLDWIDE_INCL_US", "WORLDWIDE_EXCL_US")),
        "rating": {"basis": "FLAT", "flat_base": 9000, "factors": [{"code": "DURATION", "field": "duration_months", "bands": [{"min": 6, "max": 12, "factor": 1.0}, {"min": 13, "max": 24, "factor": 1.9}]},
            {"code": "ZONE", "field": "destination_zone", "map": {"WORLDWIDE_INCL_US": 1.6, "WORLDWIDE_EXCL_US": 1.0}},
            {"code": "MEDICAL_SI", "field": "sum_insured", "bands": [{"min": 0, "max": 250000, "factor": 1.0}, {"min": 250001, "max": 500000, "factor": 1.35}]}],
            "riders": [], "discounts": [ONLINE], "taxes": GST, "min_premium": 5000, "max_premium": 200000},
        "claim_types": ["MEDICAL_EMERGENCY_ABROAD", "OTHER"], "claim_docs": ["CLAIM_FORM", "UNIVERSITY_LETTER", "MEDICAL_BILLS", "PASSPORT_COPY"],
        "exclusions": ["Pre-existing conditions", "Pregnancy", "Mental illness unless hospitalised"], "deductible": "USD 100 per claim.",
    },
    {
        "code": "CYB-PERS", "line": "CYBER", "name": "Personal Cyber Protect",
        "summary": "Covers unauthorised digital transactions, identity theft, phishing, cyber-extortion and reputation restoration.",
        "coverages": [("UNAUTH_TXN", "Unauthorised digital transactions", True), ("ID_THEFT", "Identity theft costs", True), ("PHISHING", "Phishing & spoofing loss", True),
                      ("EXTORTION", "Cyber-extortion", True), ("REPUTATION", "Reputation restoration", True), ("LEGAL", "Legal costs", True)],
        "riders": ["FAMILY_COVER"], "si": (50000, 1000000), "si_label": "Sum insured",
        "risk_schema": S(age=num(18, 80, "Age"), mfa_enabled=boolean("MFA enabled on bank/e-mail accounts")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 6, "factors": [{"code": "MFA", "field": "mfa_enabled", "map": {"true": 0.9, "false": 1.15}}],
                   "riders": [{"rider_code": "FAMILY_COVER", "basis": "PCT_OF_BASE", "rate": 60}], "discounts": [ONLINE], "taxes": GST, "min_premium": 400, "max_premium": 50000},
        "claim_types": ["CYBER_FRAUD"], "claim_docs": ["CLAIM_FORM", "BANK_DISPUTE_LETTER", "CYBER_POLICE_COMPLAINT", "TRANSACTION_STATEMENT"],
        "exclusions": ["Credentials knowingly shared for gain", "Business accounts", "Crypto assets", "Losses not reported to bank within 72 hours"],
        "deductible": "1,000 per claim.",
    },
    {
        "code": "PET-STD", "line": "PET", "name": "Pet Care (Dogs & Cats)",
        "summary": "Vet treatment for accident and illness, surgery, third-party liability and death benefit for microchipped pets.",
        "coverages": [("VET", "Vet treatment (accident & illness)", True), ("SURGERY", "Surgery", True), ("TP_LIABILITY", "Third-party liability", True), ("DEATH", "Death benefit", True)],
        "riders": ["THEFT_STRAY"], "si": (25000, 200000), "si_label": "Sum insured",
        "risk_schema": S(species=enum("Species", "DOG", "CAT"), breed_group=enum("Breed group", "SMALL", "MEDIUM", "LARGE", "GIANT", "MIXED"),
                         pet_age_years=num(0, 8, "Pet age (years)"), microchipped=boolean("Microchipped")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 45, "factors": [{"code": "SPECIES", "field": "species", "map": {"DOG": 1.0, "CAT": 0.8}},
            {"code": "BREED", "field": "breed_group", "map": {"SMALL": 0.9, "MEDIUM": 1.0, "LARGE": 1.2, "GIANT": 1.45, "MIXED": 0.9}},
            {"code": "PET_AGE", "field": "pet_age_years", "bands": [{"min": 0, "max": 3, "factor": 1.0}, {"min": 4, "max": 6, "factor": 1.3}, {"min": 7, "max": 8, "factor": 1.7}]}],
            "eligibility": [{"field": "microchipped", "truthy": True, "message": "Pet must be microchipped"}],
            "riders": [{"rider_code": "THEFT_STRAY", "basis": "PER_MILLE_SI", "rate": 5}], "discounts": [ONLINE], "taxes": GST, "min_premium": 1200, "max_premium": 30000},
        "claim_types": ["PET_VET"], "claim_docs": ["CLAIM_FORM", "VET_BILLS", "VET_CERTIFICATE", "PET_PHOTO"],
        "waiting": {"initial_days": 30, "specific_months": 12, "ped_months": 999},
        "exclusions": ["Pre-existing conditions", "Breeding, pregnancy", "Cosmetic procedures", "Vaccinations and routine care"], "deductible": "10% co-pay per claim.",
    },
    {
        "code": "GAD-MOB", "line": "GADGET", "name": "Gadget Protect (Mobile & Laptop)",
        "summary": "Mobile phone, laptop and tablet protection: accidental, liquid and screen damage plus theft for devices bought within the last 6 months.",
        "coverages": [("ACCIDENTAL", "Accidental & liquid damage", True), ("SCREEN", "Screen damage", True), ("THEFT", "Theft (with FIR)", True)],
        "riders": ["EXT_WARRANTY"], "si": (10000, 300000), "si_label": "Invoice value",
        "risk_schema": S(device_type=enum("Device", "MOBILE", "LAPTOP", "TABLET"), brand=text("Brand"), device_age_months=num(0, 6, "Device age (months)")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 55, "factors": [{"code": "DEVICE", "field": "device_type", "map": {"MOBILE": 1.0, "LAPTOP": 0.8, "TABLET": 0.9}}],
                   "riders": [{"rider_code": "EXT_WARRANTY", "basis": "PER_MILLE_SI", "rate": 25}], "discounts": [ONLINE], "taxes": GST, "min_premium": 499, "max_premium": 40000},
        "claim_types": ["GADGET_DAMAGE", "THEFT"], "claim_docs": ["CLAIM_FORM", "INVOICE", "DEVICE_PHOTOS", "FIR"],
        "exclusions": ["Cosmetic scratches", "Unauthorised repairs", "Loss without FIR", "More than 2 claims per year"], "deductible": "Depreciation 5% per month of device age at claim.",
    },
    {
        "code": "COM-SHOP", "line": "COMMERCIAL", "name": "Shopkeeper Package (SME)",
        "summary": "Fire, burglary, money, plate glass, electronic equipment and public liability for retail shops.",
        "coverages": [("FIRE", "Fire & allied perils", True), ("BURGLARY", "Burglary", True), ("MONEY", "Money in transit/safe", True), ("GLASS", "Plate glass", False),
                      ("ELECTRONIC", "Electronic equipment", False), ("LIABILITY", "Public liability", True)],
        "riders": ["FIDELITY", "BUSINESS_INTERRUPTION"], "si": (500000, 50000000), "si_label": "Stock + building sum insured",
        "risk_schema": S(occupancy=enum("Trade", "GROCERY", "APPAREL", "ELECTRONICS", "PHARMACY", "RESTAURANT"), fire_zone=enum("Fire zone", "LOW", "MEDIUM", "HIGH"),
                         sprinklers=boolean("Sprinklers / extinguishers"), cash_in_safe=num(0, 1000000, "Max cash in safe")),
        "rating": {"basis": "PER_MILLE_SI", "base_rate": 1.1, "factors": [
            {"code": "OCCUPANCY", "field": "occupancy", "map": {"GROCERY": 1.0, "APPAREL": 1.1, "ELECTRONICS": 1.3, "PHARMACY": 1.0, "RESTAURANT": 1.6}},
            {"code": "FIRE_ZONE", "field": "fire_zone", "map": {"LOW": 1.0, "MEDIUM": 1.15, "HIGH": 1.35}}],
            "riders": [{"rider_code": "FIDELITY", "basis": "FLAT", "rate": 1500}, {"rider_code": "BUSINESS_INTERRUPTION", "basis": "PCT_OF_BASE", "rate": 25}],
            "discounts": [{"code": "FIRE_PROTECTION", "pct": 7.5, "when": {"field": "sprinklers", "truthy": True}, "priority": 20}], "taxes": GST,
            "min_premium": 2500, "max_premium": 1000000},
        "claim_types": ["PROPERTY_DAMAGE", "THEFT", "OTHER"], "claim_docs": ["CLAIM_FORM", "FIR", "STOCK_REGISTER", "PHOTOS", "FIRE_BRIGADE_REPORT"],
        "exclusions": ["Stock in the open", "Shortages found at stock-taking", "Wilful act of owner", "War"], "deductible": "5% of claim, minimum 5,000.",
    },
]

# Fix-ups that are easier expressed in code
for p in PRODUCTS:
    r = p["rating"]
    r.setdefault("si_limits", {"min": p["si"][0], "max": p["si"][1]})
    if p["code"] == "MOT-PC-TP":
        r["basis"] = "FLAT"
        r.pop("base_by")
        r["flat_base"] = 1000
        r["factors"] = [{"code": "TP_CC_BAND", "field": "cc", "bands": [{"min": 600, "max": 1000, "factor": 2.094},
                         {"min": 1001, "max": 1500, "factor": 3.416}, {"min": 1501, "max": 6000, "factor": 7.897}]}]
    if p["code"] == "HLT-GRP":
        r["factors"] = [f for f in r["factors"] if f["code"] not in ("MEMBERS", "MEMBER_COUNT")]
        r["factors"].insert(0, {"code": "MEMBERS", "field": "members", "bands": [{"min": 7, "max": 5000, "factor": 1}], "multiply_by_value": True})
    r.pop("cc_bands", None)
    r.pop("fixed_addons", None)
    r.pop("per_member", None)


def by_code(code: str) -> dict[str, Any] | None:
    return next((p for p in PRODUCTS if p["code"] == code), None)


def wording_sections(p: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """Product wording text (public RAG corpus)."""
    w = p.get("waiting")
    sections = [
        ("Section 1 - About this policy", [p["summary"], f"Product code {p['code']}, line of business {p['line']}.",
                                          f"{p['si_label']}: from {p['si'][0]:,} to {p['si'][1]:,}."]),
        ("Section 2 - What is covered", [f"{name}{' (optional)' if not mand else ''}." for _, name, mand in p["coverages"]]),
        ("Section 3 - Optional add-ons (riders)", [f"{r.replace('_', ' ').title()} rider is available at extra premium." for r in p["riders"]] or ["No riders are offered."]),
        ("Section 4 - Exclusions: what is not covered", [f"{e}." for e in p["exclusions"]]),
        ("Section 5 - Deductibles and co-payment", [p["deductible"]]),
    ]
    if w:
        sections.append(("Section 6 - Waiting periods", [
            f"Initial waiting period: {w['initial_days']} days from inception, except for accidents.",
            f"Specified diseases waiting period: {w['specific_months']} months." if w["specific_months"] else "No specified disease waiting period.",
            f"Pre-existing disease waiting period: {w['ped_months']} months." if w["ped_months"] < 999 else "Pre-existing conditions are permanently excluded."]))
    sections += [
        ("Section 7 - How to make a claim", [
            f"Claim types under this product: {', '.join(t.replace('_', ' ').lower() for t in p['claim_types'])}.",
            "Notify us through the InsuraSafe app or portal as soon as possible after the loss (motor within 7 days, health planned admissions 48 hours before, emergencies within 24 hours).",
            f"Documents required: {', '.join(x.replace('_', ' ').lower() for x in p['claim_docs'])}.",
            "Claims are settled within 30 days of receipt of the last required document."]),
        ("Section 8 - Premium, grace period and cancellation", [
            "Premium can be paid annually, half-yearly, quarterly or monthly; instalment plans carry a small loading.",
            "A grace period of 30 days (15 days for monthly mode) applies after the due date.",
            "Free-look period: you may cancel within 15 days of receiving the policy (30 days for online sales) for a refund after deducting proportionate risk premium and costs.",
            "Taxes as applicable are added to the premium."]),
        ("Section 9 - Grievances", ["Raise a complaint in the app under Help; we acknowledge within 24 hours and resolve within 14 days."]),
    ]
    return sections
